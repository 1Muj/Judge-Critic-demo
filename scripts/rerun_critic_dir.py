"""Re-run only the Critic on a finished run directory, keeping earlier results.

    ../.venv-agent-workflow/bin/python scripts/rerun_critic_dir.py <run_dir> <case_dir> <tag>

Reads <run_dir>/critic-evidence.json and judge-result.json (Judge is not re-run).
Writes critic-<tag>.json, critic-calls-<tag>.jsonl and appends to run.log.
"""
import json, os, sys, time, traceback
from pathlib import Path

PROJ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJ)); os.chdir(PROJ)

run_dir, case_dir, tag = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), sys.argv[3]
os.environ['UI_JUDGE_CRITIC_LOG'] = str(run_dir / f'critic-calls-{tag}.jsonl')

from server import call_model, load_model_config
load_model_config()
from review_contract import validate_generated_review, fill_missing_scores

evidence_name = sys.argv[4] if len(sys.argv) > 4 else 'critic-evidence.json'
evidence = json.loads((run_dir / evidence_name).read_text())
judge = json.loads((run_dir / 'judge-result.json').read_text())
html = (case_dir / 'index.html').read_text(encoding='utf-8')
req = case_dir / '生成输入.txt'
payload = {'schemaVersion': 'critic-review/1.0', 'inputId': case_dir.name, 'type': 'html', 'html': html,
           'generationPrompt': req.read_text(encoding='utf-8') if req.is_file() else '',
           'operationNotes': '', 'screenshots': []}


def note(m):
    with (run_dir / 'run.log').open('a', encoding='utf-8') as f:
        f.write(f'{time.strftime("%H:%M:%S")} [{tag}] {m}\n')


started = time.time()
note(f'critic-only rerun: evidence={len(evidence)}')
try:
    raw = call_model(payload, evidence, judge_result=judge, evidence_dir=run_dir)
    raw = fill_missing_scores(raw, evidence, judge)
    reviewed = validate_generated_review(raw, evidence)
    (run_dir / f'critic-{tag}.json').write_text(json.dumps(reviewed, ensure_ascii=False, indent=2), encoding='utf-8')
    h = reviewed.get('criticHarness') or {}
    fell_back = any('工具循环未完成' in x for x in reviewed.get('limitations') or [])
    forced = any('强制收尾' in x for x in reviewed.get('limitations') or [])
    status = 'FALLBACK' if fell_back else 'FORCED-FINISH' if forced else 'FINISHED'
    note(f'CRITIC {status} issues={len(reviewed["issues"])} turns={h.get("turns")} calls={h.get("calls")} '
         f'elapsed={round(time.time() - started)}s stop={h.get("stopReason")}')
    print(json.dumps({'status': status, 'elapsed': round(time.time() - started),
                      'scores': [s['score'] for s in reviewed['scores']],
                      'issues': [f"{i['dimensionId']} {i['impactSeverity']} {i['title'][:60]}" for i in reviewed['issues']]},
                     ensure_ascii=False, indent=1))
except Exception:
    note('FAILED\n' + traceback.format_exc())
    raise
