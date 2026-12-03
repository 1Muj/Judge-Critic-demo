"""Run the supplied Judge then the existing Critic as a persistent demo job."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import signal

from agent_workflow import run_workflow, load_judge_adapter
from review_contract import (SCHEMA, RUBRIC_VERSION, TAXONOMY, build_evidence,
                              validate_generated_review, normalize_report_metadata)


def save(folder, name, data):
    path = folder / name
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(path)


def publish_evidence(source, target):
    """Expose actual Judge screenshots/actions through existing demo history URLs."""
    manifest_path = source / 'bridge-manifest.json'
    if not manifest_path.is_file():
        return
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    files = list(manifest['screenshots'].values()) + [x['after'] for x in manifest['actions']]
    for name in files:
        path = (source / name).resolve()
        if not path.is_relative_to(source.resolve()) or Path(name).name != name:
            raise ValueError('Judge 产物路径无效')
        shutil.copy2(path, target / name)
    save(target, 'actions.json', manifest['actions'])
    save(target, 'sequences.json', [])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--resume', action='store_true')
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    folder = args.run.resolve()
    workflow = folder / 'workflow'
    from server import call_model, load_model_config
    load_model_config()
    context = json.loads((folder / 'context.json').read_text(encoding='utf-8'))
    if (folder / 'review.json').is_file():
        return 0
    if args.resume:
        original = json.loads((workflow / 'input.json').read_text(encoding='utf-8'))
        payload, evidence = original['payload'], original['evidence']
        publish_evidence(workflow / 'judge', folder)
    else:
        payload = {'schemaVersion': SCHEMA, 'inputId': context['inputId'], 'type': 'html',
                   'html': (folder / 'target/index.html').read_text(encoding='utf-8'),
                   'generationPrompt': context.get('requirement', ''),
                   'operationNotes': '', 'screenshots': []}
        evidence = build_evidence(payload)
    adapter = load_judge_adapter()

    def judge(input_payload, input_evidence, *, run_dir=None, progress=None):
        result = adapter(input_payload, input_evidence, run_dir=run_dir, progress=progress)
        publish_evidence(run_dir, folder)
        save(folder, 'judge-result.json', result.result)
        return result

    def critic(input_payload, input_evidence, judge_result):
        save(folder, 'progress.json', {'phase': 'critic', 'message': 'Judge 已完成，Critic 正在复用共享视觉记录与操作证据，生成具体评论。'})
        save(folder, 'critic-progress.json', {'percent': 2, 'turn': 0, 'findings': [], 'finished': False})
        raw=call_model(input_payload, input_evidence, judge_result=judge_result,
                       evidence_dir=workflow / 'judge',
                       progress=lambda d: save(folder, 'critic-progress.json', d))
        from review_contract import fill_missing_scores
        raw = fill_missing_scores(raw, input_evidence, judge_result)
        save(folder, 'critic-draft.json', raw)
        try:return validate_generated_review(raw, input_evidence)
        except ValueError as exc:
            save(folder, 'critic-validation.json', {'error':str(exc)})
            raise

    try:
        save(folder, 'progress.json', {'phase': 'judge', 'message': '先运行 Judge：规划任务、浏览器取证与十维判断。'})
        output = run_workflow(payload, evidence, judge=judge, critic=critic, run_dir=workflow, resume=args.resume)
        raw = output['criticResult']
        judgment = output['judgeResult']
        normalize_report_metadata(raw)
        raw.update(rubricVersion=RUBRIC_VERSION, rubricSnapshot=TAXONOMY,
                   inputId=payload['inputId'], reviewId=folder.name, model=os.environ['CRITIC_MODEL'],
                   reviewedAt=datetime.now(timezone.utc).isoformat(), evidenceCatalog=output['evidenceCatalog'],
                   provenance='Judge 浏览器取证与判断 → Critic 具体评论（需人工复核）',
                   agentWorkflow={'version': output['version'], 'runId': folder.name,
                                  'order': ['judge', 'critic'], 'judgeResult': judgment},
                   coverage=judgment['coverage'],
                   limitations=raw.get('limitations', []) + judgment.get('limitations', []),
                   executorFacts=['Judge 与 Critic 是两个独立节点，先完成 Judge 再执行 Critic；Critic 复用实际证据，没有重复操作浏览器。',
                                  '相同截图按原始像素去重，仅首次提取视觉记录；后续 Judge 阶段与 Critic 使用同一份记录，不重复传图。',
                                  'Judge 分数仅供参考；最终十维分数、具体 Critic 和严重度由 Critic 独立核对，仍需人工复核。'])
        from region_snap import snap_saved_review
        snap_saved_review(raw, folder / 'target' / 'index.html', evidence)
        save(folder, 'review.json', raw)
        save(folder, 'status.json', {'status': 'draft_returned', 'model': os.environ['CRITIC_MODEL'],
                                     'judgeModel': judgment['model'], 'error': None})
        save(folder, 'progress.json', {'phase': 'completed', 'message': 'Judge → Critic 已完成，原始判断与最终评论均已保存。'})
        return 0
    except KeyboardInterrupt:
        save(folder, 'progress.json', {'phase': 'cancelled', 'message': '评审已停止，已有 Judge 检查点和证据保留。'})
        return 130
    except Exception as exc:
        # Provider errors are not written to public job status, but an operator
        # action (billing, credentials, size limits) must stay readable: a generic
        # "stage failed" leaves the user unable to fix it.
        from agent_workflow import WorkflowUnavailable
        stage = json.loads((workflow / 'progress.json').read_text()).get('stage') if (workflow / 'progress.json').is_file() else None
        if isinstance(exc, WorkflowUnavailable) and str(exc).strip():
            message = f'{stage or "工作流"} 阶段未完成：{str(exc)[:400]}'
        else:
            message = f'{stage or "工作流"} 阶段未完成（{type(exc).__name__}）；可从历史继续，已完成的节点不重复运行。'
        save(folder, 'status.json', {'status': 'failed', 'error': message})
        save(folder, 'progress.json', {'phase': 'failed', 'message': message})
        print(message, flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
