"""Run one case end to end: harness Judge (plan/explore/L2) then skill Critic."""
import json, os, sys, time, traceback
from pathlib import Path

PROJ = '/Users/muj666/Documents/AI-UI/critic-demo-20261104'
sys.path.insert(0, PROJ); os.chdir(PROJ)

CASES = {
    'course':       {'prompt': 'inputs', 'file': 'course'},
    'takeout':      {'prompt': 'inputs', 'file': 'takeout'},
    'notebook':     {'prompt': '', 'asset': 'notebook.html'},
    'nuanyu-glm':   {'prompt': '', 'asset': '341_I0049_glm-5.2-thinking_thinking.html'},
    'zhiyu-gpt':    {'prompt': '', 'asset': '338_I0049_gpt-5.6-sol.html'},
    'poetry-kimi':  {'prompt': '', 'asset': '328_I0047_kimi-k3.html'},
    'poetry-glm':   {'prompt': '', 'asset': '327_I0047_glm-5.2-thinking_thinking.html'},
    'human-course': {'prompt': '', 'asset': 'M4_S1-D1_gpt-6.1-sol.html'},
    'human-takeout':{'prompt': '', 'asset': 'M1_S1-D1_claude-opus-5.5.html'},
    'shop':         {'prompt': '', 'local': '/tmp/case-shop.html'},
}

arg = sys.argv[1]
case_dir = Path(arg) if Path(arg).is_dir() else None
if case_dir:
    # 目录案例：index.html + 生成输入.txt（原始需求）+ assets/
    name = case_dir.name
    spec = {'prompt': 'dir'}
else:
    name = arg
    spec = CASES[name]
if spec['prompt'] == 'dir':
    html = (case_dir / 'index.html').read_text(encoding='utf-8')
    req = case_dir / '生成输入.txt'
    prompt = req.read_text(encoding='utf-8') if req.is_file() else ''
elif spec['prompt'] == 'inputs':
    data = json.loads(Path(f'/Users/muj666/Documents/AI-UI/outputs/critic-skill-factorial-20261123/inputs/{spec["file"]}.json').read_text())
    html, prompt = data['html'], data['generationPrompt']
elif 'local' in spec:
    html, prompt = Path(spec['local']).read_text(encoding='utf-8'), ''
else:
    html, prompt = (Path(PROJ) / 'dist/assets' / spec['asset']).read_text(encoding='utf-8'), ''

tag = os.getenv('RUN_CASE_TAG', '').strip()
out = Path('/Users/muj666/Documents/AI-UI/outputs/case-batch') / (name + ('-' + tag if tag else ''))
out.mkdir(parents=True, exist_ok=True)
if case_dir and (case_dir / 'assets').is_dir():
    import shutil
    shutil.copytree(case_dir / 'assets', out / 'site' / 'A' / 'assets', dirs_exist_ok=True)
log = out / 'run.log'
def note(msg):
    with log.open('a', encoding='utf-8') as f: f.write(f'{time.strftime("%H:%M:%S")} {msg}\n')

from judge_demo_adapter import load_judge_config, judge
load_judge_config()
from server import call_model, load_model_config
load_model_config()
from review_contract import build_evidence, validate_generated_review, fill_missing_scores

payload = {'schemaVersion': 'critic-review/1.0', 'inputId': name, 'type': 'html',
           'html': html, 'generationPrompt': prompt, 'operationNotes': '', 'screenshots': []}
evidence = build_evidence(payload)
note(f'start case={name} html={len(html)} prompt={len(prompt)}')
started = time.time()
try:
    outcome = judge(payload, evidence, run_dir=out, progress=lambda m: note(str(m)))
    (out / 'judge-result.json').write_text(json.dumps(outcome.result, ensure_ascii=False, indent=2), encoding='utf-8')
    note('judge done: ' + json.dumps([(s['dimensionId'], s['score']) for s in outcome.result['scores']], ensure_ascii=False))
    raw = call_model(payload, outcome.evidence, judge_result=outcome.result)
    raw = fill_missing_scores(raw, outcome.evidence, outcome.result)
    (out / 'critic-draft.json').write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding='utf-8')
    reviewed = validate_generated_review(raw, outcome.evidence)
    from region_snap import snap_saved_review
    site_html = out / 'site' / 'A' / 'index.html'
    if site_html.is_file():
        note('region snap: ' + json.dumps(snap_saved_review(reviewed, site_html, outcome.evidence), ensure_ascii=False)[:400])
    (out / 'critic.json').write_text(json.dumps(reviewed, ensure_ascii=False, indent=2), encoding='utf-8')
    note(f'CRITIC issues={len(reviewed["issues"])} critiques={len(reviewed.get("designerCritiques") or [])} '
         f'elapsed={round(time.time()-started)}s')
    for i in reviewed['issues']:
        note(f'   issue {i["dimensionId"]}[{i["impactSeverity"]}] {i["title"]}')
    note('OK')
except Exception:
    note('FAILED\n' + traceback.format_exc())
    raise
