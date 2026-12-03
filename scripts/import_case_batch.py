"""Import case-batch results into the runs directory the UI reads."""
import hashlib, json, shutil
from datetime import datetime, timezone
from pathlib import Path

PROJ = Path('/Users/muj666/Documents/AI-UI/critic-demo-20261104')
BATCH = Path('/Users/muj666/Documents/AI-UI/outputs/case-batch')
RUNS = Path('/Users/muj666/Documents/AI-UI/outputs/critic_live_reviews')
INPUTS = Path('/Users/muj666/Documents/AI-UI/outputs/critic-skill-factorial-20261123/inputs')

TITLES = {
    'takeout': '附近外卖', 'shop': '生活选物商店', 'poetry-kimi': '诗词闯关',
    'notebook': '错题本工具', 'nuanyu-glm': '暖语 · AI 倾诉伴侣', 'zhiyu-gpt': '知语 · AI 倾诉伴侣',
    'poetry-glm': '诗韵闯关', 'human-course': '大学选课 · 交付对照',
}
ASSETS = {
    'notebook': 'notebook.html', 'nuanyu-glm': '341_I0049_glm-5.2-thinking_thinking.html',
    'zhiyu-gpt': '338_I0049_gpt-5.6-sol.html', 'poetry-kimi': '328_I0047_kimi-k3.html',
    'poetry-glm': '327_I0047_glm-5.2-thinking_thinking.html',
}


def html_for(name):
    if name in ('takeout',):
        return json.loads((INPUTS / 'takeout.json').read_text())['html']
    if name == 'human-course':
        return (PROJ / 'dist/assets/M4_S1-D1_gpt-6.1-sol.html').read_text(encoding='utf-8')
    if name == 'shop':
        p = Path('/tmp/case-shop.html')
        return p.read_text(encoding='utf-8') if p.is_file() else None
    asset = ASSETS.get(name)
    return (PROJ / 'dist/assets' / asset).read_text(encoding='utf-8') if asset else None


def prompt_for(name):
    if name in ('takeout',):
        return json.loads((INPUTS / 'takeout.json').read_text())['generationPrompt']
    return ''


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


imported = []
for name, title in TITLES.items():
    src = BATCH / name
    if not (src / 'critic.json').is_file():
        print(f'  跳过 {name}: 无 critic.json')
        continue
    html = html_for(name)
    if not html:
        print(f'  跳过 {name}: 找不到原始 HTML')
        continue
    # Deterministic id so re-running the importer updates rather than duplicates.
    rid = hashlib.md5(f'case-batch:{name}'.encode()).hexdigest()
    dst = RUNS / rid
    (dst / 'target').mkdir(parents=True, exist_ok=True)
    (dst / 'workflow').mkdir(exist_ok=True)

    critic = json.loads((src / 'critic.json').read_text())
    judge = json.loads((src / 'judge-result.json').read_text())
    evidence = json.loads((src / 'critic-evidence.json').read_text())

    (dst / 'target' / 'index.html').write_text(html, encoding='utf-8')
    save(dst / 'context.json', {
        'inputId': name, 'name': title, 'requirement': prompt_for(name), 'task': '',
        'agentWorkflow': 'judge-critic', 'model': critic.get('model') or 'qwen3.8-max'})
    save(dst / 'workflow' / 'judge-result.json', judge)

    catalog = [{k: v for k, v in e.items() if k not in ('dataUrl', 'content')} for e in evidence]
    review_model = critic.get('model') or 'qwen3.8-max'
    review = dict(critic)
    review.update(
        inputId=name, reviewId=rid, model=review_model,
        reviewedAt=datetime.now(timezone.utc).isoformat(), evidenceCatalog=catalog,
        provenance='Judge 浏览器取证与判断 → Critic 具体评论（批量导入，需人工复核）',
        agentWorkflow={'version': 'judge-critic/1.3', 'runId': rid, 'order': ['judge', 'critic'],
                       'judgeResult': judge},
        coverage=judge.get('coverage', []),
        limitations=(critic.get('limitations') or []) + (judge.get('limitations') or []),
        executorFacts=['由批量脚本导入的历史结果；Judge 阶段与 Critic 阶段均已真实执行。',
                       'Critic 复用真实截图与完整 HTML，未重复操作浏览器。'])
    save(dst / 'review.json', review)

    # Action list and screenshots so the UI can show steps and images.
    manifest = src / 'bridge-manifest.json'
    actions = json.loads(manifest.read_text())['actions'] if manifest.is_file() else []
    save(dst / 'actions.json', actions)
    for png in src.glob('*.png'):
        shutil.copy2(png, dst / png.name)
    save(dst / 'status.json', {'status': 'draft_returned', 'model': review['model'],
                              'judgeModel': judge.get('model'), 'error': None})
    save(dst / 'progress.json', {'phase': 'completed',
                                 'message': '批量导入的历史结果：Judge → Critic 已完成。'})
    imported.append((rid, title, len(review.get('issues') or []),
                     len(review.get('designerCritiques') or []), len(actions)))

print(f'\n导入 {len(imported)} 条：')
for rid, title, ni, nc, na in imported:
    print(f'  {rid[:8]}… {title:<22} {na:>3}步 {ni}条评论 {nc}条设计师评价')
