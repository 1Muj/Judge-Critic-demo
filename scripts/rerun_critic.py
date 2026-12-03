"""Re-run only the Critic for a case whose Judge already finished."""
import json, sys, time, traceback
from pathlib import Path
PROJ = '/Users/muj666/Documents/AI-UI/critic-demo-20261104'
sys.path.insert(0, PROJ)
import os; os.chdir(PROJ)
from server import call_model, load_model_config
load_model_config()
from review_contract import validate_generated_review, fill_missing_scores

arg = sys.argv[1]
case_dir = Path(arg) if Path(arg).is_dir() else None
name = case_dir.name if case_dir else arg
SPECS = {'human-course': 'M4_S1-D1_gpt-6.1-sol.html',
         'human-takeout': 'M1_S1-D1_[REDACTED].5.html'}
out = Path('/Users/muj666/Documents/AI-UI/outputs/case-batch') / name
evidence = json.loads((out / 'critic-evidence.json').read_text())
judge = json.loads((out / 'judge-result.json').read_text())
if case_dir:
    html = (case_dir / 'index.html').read_text(encoding='utf-8')
    req = case_dir / '生成输入.txt'
    prompt = req.read_text(encoding='utf-8') if req.is_file() else ''
else:
    html = (Path(PROJ) / 'dist/assets' / SPECS[name]).read_text(encoding='utf-8')
    prompt = ''
payload = {'schemaVersion': 'critic-review/1.0', 'inputId': name, 'type': 'html',
           'html': html, 'generationPrompt': prompt, 'operationNotes': '', 'screenshots': []}
log = out / 'run.log'
def note(m):
    with log.open('a', encoding='utf-8') as f: f.write(f'{time.strftime("%H:%M:%S")} {m}\n')
started = time.time()
note(f'critic-only retry: evidence={len(evidence)} images={sum(1 for e in evidence if e.get("dataUrl"))}')
try:
    raw = call_model(payload, evidence, judge_result=judge, evidence_dir=out)
    raw = fill_missing_scores(raw, evidence, judge)
    (out / 'critic-draft.json').write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding='utf-8')
    reviewed = validate_generated_review(raw, evidence)
    from region_snap import snap_saved_review
    site_html = out / 'site' / 'A' / 'index.html'
    if site_html.is_file():
        note('region snap: ' + json.dumps(snap_saved_review(reviewed, site_html, evidence), ensure_ascii=False)[:400])
    (out / 'critic.json').write_text(json.dumps(reviewed, ensure_ascii=False, indent=2), encoding='utf-8')
    note(f'CRITIC issues={len(reviewed["issues"])} critiques={len(reviewed.get("designerCritiques") or [])} elapsed={round(time.time()-started)}s')
    for i in reviewed['issues']:
        note(f'   issue {i["dimensionId"]}[{i["impactSeverity"]}] {i["title"]}')
    note('OK')
except Exception:
    note('FAILED\n' + traceback.format_exc()); raise
