"""Compare the three course-page runs: calls, image sends, time, scores, critic."""
import json, sys
from pathlib import Path

BASE = Path('/Users/muj666/Documents/AI-UI/outputs/ab2-explore-html')
LABELS = [('baseline2', '旧循环·不读代码'), ('variant', '旧循环·读代码'), ('harness', 'harness·工具驱动')]

def calls(label):
    path = BASE / label / 'model_calls.jsonl'
    if not path.is_file():
        return None
    rows = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    ends = [r for r in rows if r.get('event') == 'end']
    repair = [r for r in ends if 'repair' in str(r.get('stage', ''))]
    return {
        'calls': len(ends),
        'repairs': len(repair),
        'images': sum(r.get('image_count') or 0 for r in ends),
        'seconds': round(sum((r.get('duration_ms') or 0) for r in ends) / 1000),
    }

def scored(label):
    try:
        j = json.loads((BASE / label / 'l2_A.json').read_text())
        c = json.loads((BASE / label / 'critic.json').read_text())
    except FileNotFoundError:
        return None
    return {
        'ratings': sum(1 for s in j['scores'] if s['score'] is not None),
        'scores': {s['dimension']: s['score'] for s in j['scores']},
        'issues': [(i['dimensionId'], i['impactSeverity'], i['title']) for i in c['issues']],
    }

rows = []
for label, name in LABELS:
    c, s = calls(label), scored(label)
    if c is None:
        print(f'{name}: 无产出'); continue
    rows.append((name, c, s))
    print(f"\n=== {name} ===")
    print(f"  调用 {c['calls']} 次（其中修复 {c['repairs']}）· 发图 {c['images']} 张 · 累计 {c['seconds']}s")
    if s:
        print(f"  Judge 已评分 {s['ratings']}/10 · Critic {len(s['issues'])} 条")
        for d, sev, t in s['issues']:
            print(f"    {d} [{sev}] {t}")
if len(rows) >= 2:
    print('\n=== 汇总 ===')
    print(f"{'运行':<18} {'调用':>5} {'修复':>5} {'发图':>5} {'耗时s':>7} {'评分':>5} {'评论':>4}")
    for name, c, s in rows:
        print(f"{name:<18} {c['calls']:>5} {c['repairs']:>5} {c['images']:>5} {c['seconds']:>7} "
              f"{(s or {}).get('ratings', '-'):>5} {len((s or {}).get('issues', [])):>4}")
