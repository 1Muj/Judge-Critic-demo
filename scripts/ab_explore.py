import json, os, sys, time, traceback
from pathlib import Path
PROJ='/Users/muj666/Documents/AI-UI/critic-demo-20261104'
sys.path.insert(0,PROJ); os.chdir(PROJ)
import judge_engine.pipeline as P
from judge_engine.schemas import Plan
FIXED = Plan.model_validate(json.loads(Path('/Users/muj666/Documents/AI-UI/outputs/critic-skill-factorial-20261123/judges/course/v2/plan_a.json').read_text()))
P.plan_ui = lambda llm, prompt, stage='plan': FIXED.model_copy(deep=True)
from judge_demo_adapter import load_judge_config, judge
load_judge_config()
from server import call_model, load_model_config
load_model_config()
from review_contract import build_evidence, validate_generated_review
label=sys.argv[1]
folder=Path('/Users/muj666/Documents/AI-UI/outputs/ab2-explore-html')/label
folder.mkdir(parents=True,exist_ok=True)
payload=json.loads(Path('/Users/muj666/Documents/AI-UI/outputs/critic-skill-factorial-20261123/inputs/course.json').read_text())
evidence=build_evidence(payload)
log=folder/'ab.log'
def note(m):
    with log.open('a',encoding='utf-8') as f: f.write(f'{time.strftime("%H:%M:%S")} {m}\n')
note(f'start explore_html_chars={os.getenv("UI_JUDGE_EXPLORE_HTML_CHARS")} tasks={len(FIXED.tasks)}')
try:
    outcome=judge(payload, evidence, run_dir=folder, progress=lambda m: note(str(m)))
    json.dump(outcome.result,(folder/'judge-result.json').open('w'),ensure_ascii=False,indent=2)
    note('judge scores: '+json.dumps([(s['dimensionId'],s['score']) for s in outcome.result['scores']],ensure_ascii=False))
    raw=call_model(payload,outcome.evidence,judge_result=outcome.result)
    json.dump(raw,(folder/'critic-draft.json').open('w'),ensure_ascii=False,indent=2)
    reviewed=validate_generated_review(raw,outcome.evidence)
    json.dump(reviewed,(folder/'critic.json').open('w'),ensure_ascii=False,indent=2)
    note(f'CRITIC_ISSUES={len(reviewed["issues"])} actions={sum(1 for _ in outcome.evidence if _.get("kind")=="runtime")}')
    for i in reviewed['issues']: note(f'  {i["id"]} {i["dimensionId"]} [{i["impactSeverity"]}] {i["title"]}')
    note('OK')
except Exception:
    note('FAILED\n'+traceback.format_exc()); raise
