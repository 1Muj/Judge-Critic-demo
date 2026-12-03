"""Run the Critic 3x on byte-identical input to isolate sampling variance."""
import json, os, sys, time, traceback
from pathlib import Path
PROJ = '/Users/muj666/Documents/AI-UI/critic-demo-20261104'
sys.path.insert(0, PROJ); os.chdir(PROJ)
from server import call_model, load_model_config
load_model_config()
from review_contract import validate_generated_review

OUT = Path('/Users/muj666/Documents/AI-UI/outputs/critic-variance')
OUT.mkdir(exist_ok=True)
payload = json.loads(Path('/Users/muj666/Documents/AI-UI/outputs/critic-skill-factorial-20261123/inputs/course.json').read_text())
evidence = json.loads(Path('/Users/muj666/Documents/AI-UI/outputs/ab2-explore-html/harness3/critic-evidence.json').read_text())
judge = json.loads(Path('/Users/muj666/Documents/AI-UI/outputs/ab2-explore-html/harness3/judge-result.json').read_text())

print('input fingerprint:', json.dumps({
    'payload_keys': sorted(payload), 'evidence': len(evidence),
    'images': sum(1 for e in evidence if e.get('dataUrl')),
    'html_chars': len(next(e['content'] for e in evidence if e['kind'] == 'html')),
    'judge_has_shared': 'sharedContext' in judge,
}, ensure_ascii=False), flush=True)

log = OUT / 'runs.log'
def note(msg):
    with log.open('a', encoding='utf-8') as f: f.write(f'{time.strftime("%H:%M:%S")} {msg}\n')

for run in (1, 2, 3):
    started = time.time()
    try:
        raw = call_model(payload, evidence, judge_result=judge)
        (OUT / f'run{run}-raw.json').write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding='utf-8')
        result = validate_generated_review(raw, evidence)
        issues = result['issues']
        d3 = next(s for s in result['scores'] if s['dimensionId'] == 'S3')
        note(f'run{run}: OK issues={len(issues)} d3={d3["score"]} elapsed={round(time.time()-started)}s')
        note(f'   titles: ' + ' | '.join(f"{i['dimensionId']}[{i['impactSeverity']}]{i['title'][:28]}" for i in issues))
        note(f'   d3 rationale: {d3.get("rationale","")[:200]}')
    except Exception as exc:
        (OUT / f'run{run}-error.txt').write_text(traceback.format_exc(), encoding='utf-8')
        note(f'run{run}: FAILED {type(exc).__name__}: {str(exc)[:200]} elapsed={round(time.time()-started)}s')
print('done', flush=True)
