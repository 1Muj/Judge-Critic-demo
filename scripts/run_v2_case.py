"""Run the paper-faithful v2 review on a case directory (index.html + 生成输入.txt [+ assets/]).

    ../.venv-agent-workflow/bin/python scripts/run_v2_case.py ../outputs/human-eval-cases/M6_S1-D1_claude-opus-5.5
    --measure-only   Playwright property extraction + screenshots only (no model calls)
    --tag NAME       suffix for the output directory (e.g. run1, run2)
"""
import json, os, sys, time
from pathlib import Path

PROJ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJ)); os.chdir(PROJ)

args = [a for a in sys.argv[1:] if not a.startswith('--')]
case = Path(args[0]).resolve()
tag = sys.argv[sys.argv.index('--tag') + 1] if '--tag' in sys.argv else time.strftime('%m%d-%H%M')
if '--tag' in sys.argv:
    args = [a for a in args if a != tag]
html = (case / 'index.html').read_text(encoding='utf-8')
req = case / '生成输入.txt'
prompt = req.read_text(encoding='utf-8') if req.is_file() else ''
out = PROJ.parent / 'outputs' / 'fast-review-v2' / f'{case.name}-{tag}'

from judge_demo_adapter import load_judge_config
load_judge_config()

if '--measure-only' in sys.argv:
    from fast_review.v2 import capture_static
    from judge_engine.browser import chromium, local_site
    (out / 'site').mkdir(parents=True, exist_ok=True); (out / 'evidence').mkdir(exist_ok=True)
    (out / 'site' / 'index.html').write_text(html, encoding='utf-8')
    t = time.monotonic(); errors = []
    with local_site(out / 'site') as url, chromium() as b:
        shots, props = capture_static(b, url, out / 'evidence', errors)
    (out / 'evidence.json').write_text(json.dumps({'props': props, 'errors': errors}, ensure_ascii=False, indent=1), encoding='utf-8')
    print(out, f'{time.monotonic() - t:.1f}s', [s['id'] for s in shots], errors)
    sys.exit(0)

from fast_review.v2 import run_v2
r = run_v2(html, prompt, out, case / 'assets')
print(out)
print(json.dumps({'total_seconds': r['total_seconds'], 'timings': r['timings'], 'model_calls': r['model_calls'],
                  'class': r['stats']['classification']['interaction_class'],
                  'scores': {s['dimension']: s['score'] for s in r['scores']},
                  'issues': [f"{i['dimension']}·{i['severity']} {i['observation'][:70]}" for i in r['issues']],
                  'errors': r['errors']}, ensure_ascii=False, indent=1))
