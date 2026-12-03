"""Run the harness Critic on a saved evidence pack."""
import json, os, sys, time
from pathlib import Path
PROJ = '/Users/muj666/Documents/AI-UI/critic-demo-20261104'
sys.path.insert(0, PROJ); os.chdir(PROJ)
os.environ['UI_JUDGE_CRITIC_HARNESS'] = '1'
from server import call_model, load_model_config
load_model_config()

name = sys.argv[1]
runs = {
    'course': Path('/Users/muj666/Documents/AI-UI/outputs/critic_live_reviews/c59fa2b2610a490f9eb3c55c9d1232ff'),
    'human-takeout': Path('/Users/muj666/Documents/AI-UI/outputs/case-batch/human-takeout'),
}
root = runs[name]
ev_dir = root / 'workflow' / 'judge' if (root / 'workflow' / 'judge').is_dir() else root
wf = root / 'workflow' if (root / 'workflow').is_dir() else root
evidence = json.loads((ev_dir / 'critic-evidence.json').read_text())
judge_path = ev_dir / 'judge-result.json'
if not judge_path.is_file():
    judge_path = wf / 'judge-result.json'
judge = json.loads(judge_path.read_text())
html = (root / 'target' / 'index.html').read_text(encoding='utf-8') if (root / 'target/index.html').is_file() else ''
payload = {'schemaVersion': 'critic-review/1.0', 'inputId': name, 'type': 'html',
           'html': html, 'generationPrompt': '', 'operationNotes': '', 'screenshots': []}

print(f'== {name} ==', flush=True)
print('证据', len(evidence), '条 | 内嵌图片', sum(1 for e in evidence if e.get('dataUrl')), flush=True)
started = time.time()
raw = call_model(payload, evidence, judge_result=judge, evidence_dir=ev_dir)
out = root / 'critic-harness.json'
out.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding='utf-8')
h = raw.get('criticHarness') or {}
print(f'耗时 {round(time.time()-started)}s | 轮次 {h.get("turns")} | 工具调用 {h.get("calls")} '
      f'| 看过 {len(h.get("lookedAt") or [])} 张图', flush=True)
print('问题', len(raw['issues']), '条 | 已评分维度', sum(1 for s in raw['scores'] if s['score'] is not None), '/10', flush=True)
for i in raw['issues']:
    print(f"  {i['dimensionId']}[{i['impactSeverity']}] {i['title']}", flush=True)
