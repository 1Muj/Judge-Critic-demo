"""Adapt the supplied UI Judge's real pipeline to the Judge -> Critic graph."""
import base64
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import shutil
import uuid

from agent_workflow import JudgeAssessment, WorkflowUnavailable, agent_settings

ROOT = Path(__file__).resolve().parent


def load_judge_config():
    """Reuse only the existing workspace's DashScope configuration, never print it."""
    path = ROOT.parent / '.env'
    if path.is_file():
        from dotenv import dotenv_values
        values = dotenv_values(path)
        for name in ('DASHSCOPE_API_KEY', 'DASHSCOPE_BASE_URL', 'UI_JUDGE_MODEL'):
            if values.get(name):
                os.environ.setdefault(name, values[name])
    os.environ.setdefault('UI_JUDGE_MODEL', agent_settings().get('judgeModel', 'qwen3.8-max'))
    os.environ.setdefault('UI_JUDGE_STREAM', 'true')
    if not all(os.getenv(name) for name in ('DASHSCOPE_API_KEY', 'DASHSCOPE_BASE_URL')):
        raise WorkflowUnavailable('Judge 需要配置现有百炼 DASHSCOPE_API_KEY 和 DASHSCOPE_BASE_URL')
    chrome = Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
    if chrome.is_file():
        os.environ.setdefault('CHROMIUM_EXECUTABLE', str(chrome))


def _save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def _image(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError('Judge 截图不在本次任务目录内，拒绝作为证据')
    data = path.read_bytes()
    if not data.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError('Judge 截图不是有效 PNG 文件')
    return path, 'data:image/png;base64,' + base64.b64encode(data).decode('ascii')


def _dimensions(path):
    from PIL import Image
    with Image.open(path) as image:
        return {'imageWidth': image.width, 'imageHeight': image.height}


def _short_task(task):
    """Keep what identifies the task and drop per-state repetition."""
    return {'id': task.get('id'), 'goal': (task.get('goal') or '')[:200],
            'priority': task.get('priority')}


def _short_verification(verification):
    return {'status': verification.get('status'),
            'reason': (verification.get('reason') or '')[:300]}


def bridge_report(report, original_evidence, run_dir, *, input_id, visual_context=None, visual_client=None):
    """Map actual Judge state IDs to the Critic's existing evidence contract.

    Raw Judge scores are kept as reference. No Judge score becomes a Critic
    score, no human annotations enter model inputs, and no animation is invented.
    """
    root = Path(run_dir).resolve()
    evidence = deepcopy(original_evidence)
    used = {x['id'] for x in evidence}
    mapping, screenshots, timeline = {}, {}, []
    numbers = [int(x[8:]) for x in used if re.fullmatch(r'runtime-\d+', x)]
    next_step = max(numbers, default=0) + 1
    view = report['evidence']['A']
    tasks = view.get('tasks', [])
    coverage = [{'task': t['task']['goal'], 'verified': t['verification']['status'] in ('PASS', 'FAIL'),
                 'result': t['verification']['status'] + '：' + t['verification']['reason']}
                for t in tasks]
    # Keep all actual state metadata; send a bounded, diverse set of images.
    from judge_engine.pipeline import select_evidence
    preferred = list(report['l2']['A'].get('image_evidence_ids', []))
    for score in report['l2']['A']['scores']:
        preferred.extend(score.get('evidence_ids', []))
    # Layouts are attached separately below. Reserve exactly ten runtime slots,
    # so chronological copying cannot evict a late, explicitly cited image.
    # Large pages need a smaller image budget: screenshots dominate the request
    # size, and an oversized critic prompt risks running into the call timeout.
    html_len = sum(len(e.get('content') or '') for e in evidence if e.get('kind') == 'html')
    limit = 10 if html_len <= int(os.getenv('UI_JUDGE_LARGE_HTML', '30000')) else int(
        os.getenv('UI_JUDGE_CRITIC_IMAGES_LARGE', '6'))
    chosen = select_evidence({'extras': [], 'task_results': tasks},
                             limit, preferred_ids=preferred, image_root=root)
    selected = {item['id'] for item in chosen}
    image_count = 0
    for visual in view.get('extras', []):
        name = 'desktop' if visual.get('kind') in ('desktop_layout', 'full_page_desktop') else 'mobile' if visual.get('kind') == 'mobile_layout' else None
        if not name:
            continue
        path, uri = _image(root, visual['screenshot'])
        target = root / (name + '.png')
        shutil.copy2(path, target)
        screenshots[name] = target.name
        eid = 'screenshot-' + name
        # A submitted screenshot keeps its original identity. The Judge's own
        # captures remain available through its report if that identity exists.
        if eid in used:
            original = next(item for item in evidence if item['id'] == eid)
            if original.get('dataUrl') != uri:
                eid = 'judge-' + eid
        if eid not in used:
            evidence.append({'id': eid, 'kind': 'screenshot', 'view': name, 'dataUrl': uri,
                             'source': 'judge-browser', 'imageFile': target.name, **_dimensions(path)})
            used.add(eid)
        mapping[visual['id']] = eid
    for task in tasks:
        incoming = {x.get('after_id'): x for x in task.get('actions', []) if x.get('after_id')}
        for state in task.get('states', []):
            step = next_step
            next_step += 1
            eid = f'runtime-{step}'
            mapping[state['id']] = eid
            path, uri = _image(root, state['screenshot'])
            filename = f'{step:03d}.png'
            shutil.copy2(path, root / filename)
            operation = incoming.get(state['id'])
            item = {'id': eid, 'kind': 'runtime', 'source': 'judge-browser',
                    'content': json.dumps({'state': state, 'incomingAction': operation,
                                           'task': _short_task(task['task']),
                                           'verification': _short_verification(task['verification'])},
                                          ensure_ascii=False),
                    'imageFile': filename, 'hasImage': False, **_dimensions(path)}
            if state['id'] in selected and image_count < limit:
                item.update(hasImage=True, dataUrl=uri)
                image_count += 1
            evidence.append(item)
            action = operation.get('action', {}) if operation else {}
            kind = action.get('kind', 'screenshot')
            names = {'fill': 'type', 'press': 'keypress', 'finish': 'screenshot'}
            ui_action = {'action': names.get(kind, kind), 'intent': action.get('reason') or 'Judge 采集任务初始状态',
                         'elementId': action.get('element_id', ''), 'text': action.get('value', ''),
                         'viewport': {'width': 1440, 'height': 900}, 'source': 'judge'}
            if kind == 'press':ui_action['keys'] = action.get('value', '')
            if kind == 'scroll':ui_action['deltaY'] = action.get('amount', 550) * (-1 if action.get('direction') == 'up' else 1)
            before_ref = mapping.get(operation.get('before_id')) if operation else None
            before_file = f'{int(before_ref[8:]):03d}.png' if before_ref and before_ref.startswith('runtime-') else None
            timeline.append({'step': step, 'round': 0, 'input': ui_action,
                             'success': operation.get('outcome') == 'ok' if operation else True,
                             'error': operation.get('error') if operation else None,
                             'after': filename, 'before': before_file, 'execution': 'Judge 原始浏览器状态 ' + state['id']})
    if not mapping:
        raise ValueError('Judge 未提供可复用的浏览器证据')
    from review_contract import TAXONOMY
    dimensions = {x['name']: x['id'] for x in TAXONOMY}
    score_refs = {**mapping}
    if any(item.get('id') == 'html' and item.get('kind') == 'html' for item in evidence):
        score_refs['html'] = 'html'
    scores = [{'dimensionId': dimensions[x['dimension']], 'score': x['score'], 'applicable': x['applicable'],
               'rationale': x['reason'], 'confidence': x['confidence'],
               'evidenceIds': [score_refs[r] for r in x['evidence_ids'] if r in score_refs],
               'highlight': x.get('highlight', '')}
              for x in report['l2']['A']['scores']]
    measured = root / 'measurements.json'
    if measured.is_file() and 'measure-dom' not in {e['id'] for e in evidence}:
        from judge_engine import paper_mode
        evidence.append({'id': 'measure-dom', 'kind': 'measurement', 'source': 'playwright',
                         'content': paper_mode.summary(json.loads(measured.read_text(encoding='utf-8')))})
    if isinstance(evidence, list):
        from judge_engine.pipeline import _html_digest
        html_limit = int(os.getenv('UI_JUDGE_CRITIC_HTML_CHARS', '14000'))
        for item in evidence:
            if item.get('kind') == 'html' and isinstance(item.get('content'), str):
                if len(item['content']) > html_limit:
                    item['content'] = _html_digest(item['content'], html_limit) + \
                        '\n（原始HTML共%d字符，此处为摘取；完整文件见任务目录 target/index.html）' % len(
                            item['content'])
    result = {'schemaVersion': 'judge-assessment/1.0', 'inputId': input_id, 'engine': 'supplied-ui-judge-demo',
              'model': report['model'], 'mode': report['mode'], 'scores': scores,
              'logicVersion': report.get('logicVersion', 'v2' if visual_context is not None else 'v1'),
              'rubricVersion': report['l2']['A'].get('rubricVersion'),
              'evidenceAudit': report['l2']['A'].get('evidence_audit', []),
              'summary': report['l2']['A'].get('summary', ''), 'coverage': coverage,
              'limitations': report.get('limitations', []) + report['l2']['A'].get('limitations', []) +
                             ['Judge 本轮未提供带时间戳连续帧：D5 分数依据静态截图、CSS 与代码给出，依据有限，置信度已调低；Critic 的 D5 不得仅凭静态截图评分。'],
              'evidenceMapping': mapping, 'rawReportFile': 'report.json'}
    if visual_context is not None:
        # Covers original user screenshots and any selected browser image not
        # previously requested by action/verification/L2. Identical pixels reuse
        # the exact same saved facts, even with a new path or evidence ID.
        for item in evidence:
            if item.get('dataUrl') and (item['kind'] == 'screenshot' or item.get('hasImage') is True):
                item['visualContext'] = visual_context.resolve(
                    {'type': 'image_url', 'image_url': {'url': item['dataUrl']}},
                    visual_client._ask_raw, stage='critic-handoff')
        result['sharedContext'] = visual_context.metadata()
        result['limitations'].append('Judge 与 Critic 共用首次读图的结构化视觉记录；视觉提取可能遗漏信息，依据偏弱时应在理由中写明局限并调低置信度。')
    _save(root / 'critic-evidence.json', evidence)
    _save(root / 'bridge-manifest.json', {'inputId': input_id, 'screenshots': screenshots,
                                         'actions': timeline, 'evidenceMapping': mapping})
    return JudgeAssessment(result=result, evidence=evidence)


def judge(payload, evidence, *, run_dir=None, progress=None):
    if payload.get('type') != 'html' or not payload.get('html'):
        raise WorkflowUnavailable('本次提供的 Judge demo 需要可运行的 HTML；截图请使用原 Critic 入口')
    load_judge_config()
    from review_profiles import logic_version
    version = logic_version(payload, agent_settings())
    from judge_engine.harness import harness_enabled
    from judge_engine import evidence_split
    if harness_enabled() or evidence_split.enabled():
        # The harness keeps images inline and never writes them up as text, so the
        # handoff must pass real screenshots to the Critic instead of expecting
        # shared visual records that were never produced.
        version = 'v1'
    from judge_engine.pipeline import run_pipeline
    folder = Path(run_dir) if run_dir else ROOT.parent / 'outputs/judge_demo_runs' / uuid.uuid4().hex
    folder.mkdir(parents=True, exist_ok=True)
    prompt = payload.get('generationPrompt', '').strip()
    inferred = not bool(prompt)
    if inferred:
        prompt = ('未提供原始需求。请先依据实际页面可见用途推断核心任务，再进行探索与十维评价；'
                  '明确标注推断，不把可选增强功能当作缺失要求。')
    from judge_engine.models import JudgeServiceUnavailable
    try:
        report = run_pipeline({'prompt_a': prompt, 'html_a': payload['html'], 'prompt_b': None,
                                'html_b': None, 'model': os.environ['UI_JUDGE_MODEL'], 'allow_external': False,
                                'requirements_inferred': inferred, 'logic_version': version},
                              folder, progress or (lambda _: None))
    except JudgeServiceUnavailable as exc:
        raise WorkflowUnavailable(str(exc)) from None
    from judge_engine.models import QwenClient
    from judge_engine.visual_context import VisualContext
    if version == 'v1':
        outcome = bridge_report(report, evidence, folder, input_id=payload['inputId'])
        outcome.result['assessmentBasis'] = 'inferred' if inferred else 'provided'
        return outcome
    visual_context = VisualContext(folder / 'visual-context.json', report['model'])
    visual_client = QwenClient(model=report['model'], log_path=folder / 'model_calls.jsonl')
    try:
        outcome = bridge_report(report, evidence, folder, input_id=payload['inputId'],
                                visual_context=visual_context, visual_client=visual_client)
    except JudgeServiceUnavailable as exc:
        raise WorkflowUnavailable(str(exc)) from None
    finally:
        visual_client.close()
    outcome.result['assessmentBasis'] = 'inferred' if inferred else 'provided'
    return outcome
