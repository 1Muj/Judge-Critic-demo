"""Compare old pipeline and v2 against human annotations.

Matching a model issue to a human critic is a judgment call, so this script prints
side by side and computes only mechanical metrics (time, calls, images, score diff);
issue-level hits are recorded by hand in the HITS table below after reading.
"""
import json, sys
from pathlib import Path

ROOT = Path('/Users/muj666/Documents/AI-UI/outputs')
ORDER = ['内容功能需求', '元素语义', '元素样式', '页面布局', '配色风格',
         '操作前线索', '操作中执行', '操作后反馈', '跨页面接续', '动画效果']


def old_run(case):
    d = ROOT / 'case-batch' / case
    if not (d / 'critic.json').is_file():
        return None
    critic = json.loads((d / 'critic.json').read_text())
    log = (d / 'run.log').read_text()
    elapsed = next((int(l.split('elapsed=')[1].rstrip('s')) for l in log.splitlines() if 'elapsed=' in l), None)
    calls = [json.loads(l) for l in (d / 'model_calls.jsonl').read_text().splitlines() if '"end"' in l]
    crit_calls = list((d).glob('**/critic*calls*.jsonl'))
    scores = {s.get('dimension') or s.get('name'): s.get('score') for s in critic.get('scores', [])}
    issues = [f"{i.get('dimension') or i.get('dimensionId')}·{i.get('impactSeverity')} {i.get('title', '')}" for i in critic['issues']]
    return {'seconds': elapsed, 'judge_calls': len(calls), 'judge_images': sum(c.get('image_count', 0) for c in calls),
            'scores': scores, 'issues': issues}


def v2_runs(case):
    out = []
    for d in sorted((ROOT / 'fast-review-v2').glob(case + '-run*')):
        f = d / 'review-v2.json'
        if f.is_file():
            r = json.loads(f.read_text())
            out.append({'run': d.name, 'seconds': r['total_seconds'], 'calls': r['model_calls']['count'],
                        'images': r['model_calls']['images'], 'class': r['stats']['classification']['interaction_class'],
                        'scores': {s['dimension']: s['score'] for s in r['scores']},
                        'issues': [f"{i['dimension']}·{i['severity']}·{i['constraint']} {i['observation'][:90]}" for i in r['issues']],
                        'timings': r['timings']})
    return out


for case in sys.argv[1:]:
    human = json.loads((ROOT / 'human-eval-cases' / case / 'human.json').read_text())
    hs = {ORDER[int(s['dimensionId'][1:]) - 1]: s['score'] for s in human['scores']}
    print('=' * 100, '\n', case)
    print('人工评论：')
    for c in human['critics']:
        print(f"  H [{ORDER[int(c['dimensionId'][1:]) - 1]}·{c['severity']}] {c['text'].splitlines()[0][5:]}")
    o = old_run(case)
    runs = v2_runs(case)
    print('\n十维分数（人工 | 旧流程 | v2 各次）')
    for dim in ORDER:
        row = [str(hs.get(dim)), str((o or {}).get('scores', {}).get(dim, '-'))] + [str(r['scores'].get(dim)) for r in runs]
        print(f'  {dim:8} ' + ' | '.join(row))
    if o:
        print(f"\n旧流程：{o['seconds']}s；Judge 调用 {o['judge_calls']} 次 / 图 {o['judge_images']} 张（不含 Critic）")
        for i in o['issues']:
            print('  O', i)
    for r in runs:
        print(f"\n{r['run']}：{r['seconds']:.0f}s；调用 {r['calls']} 次 / 图 {r['images']} 张；分类 {r['class']}")
        print('  阶段', {k: v['seconds'] for k, v in r['timings'].items()})
        for i in r['issues']:
            print('  N', i)
    mae = lambda s: round(sum(abs(s[d] - hs[d]) for d in ORDER if s.get(d) is not None) /
                          max(1, sum(1 for d in ORDER if s.get(d) is not None)), 2)
    print('\n与人工分的平均分差：', '旧', mae(o['scores']) if o else '-', '| v2', [mae(r['scores']) for r in runs])
