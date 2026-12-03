"""Run the fast (dual-stream + checklist routing) review on one case.

    ../.venv-agent-workflow/bin/python scripts/run_fast_case.py notebook
    ../.venv-agent-workflow/bin/python scripts/run_fast_case.py takeout
    ../.venv-agent-workflow/bin/python scripts/run_fast_case.py /path/to/case_dir   # index.html + 生成输入.txt + assets/
    add --evidence-only to run stage A only (no model calls)
"""
import json, os, sys, time
from pathlib import Path

PROJ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJ)); os.chdir(PROJ)

CASES = {
    'course':      {'inputs': 'course'},
    'takeout':     {'inputs': 'takeout'},
    'notebook':    {'asset': 'notebook.html'},
    'nuanyu-glm':  {'asset': '341_I0049_glm-5.2-thinking_thinking.html'},
    'zhiyu-gpt':   {'asset': '338_I0049_gpt-5.6-sol.html'},
    'poetry-kimi': {'asset': '328_I0047_kimi-k3.html'},
    'poetry-glm':  {'asset': '327_I0047_glm-5.2-thinking_thinking.html'},
}

args = [a for a in sys.argv[1:] if not a.startswith('--')]
arg = args[0]
assets = None
if Path(arg).is_dir():
    d = Path(arg); name = d.name
    html = (d / 'index.html').read_text(encoding='utf-8')
    req = d / '生成输入.txt'
    prompt = req.read_text(encoding='utf-8') if req.is_file() else ''
    assets = d / 'assets'
else:
    name, spec = arg, CASES[arg]
    if 'inputs' in spec:
        data = json.loads(Path(f'/Users/muj666/Documents/AI-UI/outputs/critic-skill-factorial-20261123/inputs/{spec["inputs"]}.json').read_text())
        html, prompt = data['html'], data['generationPrompt']
    else:
        html, prompt = (PROJ / 'dist/assets' / spec['asset']).read_text(encoding='utf-8'), ''

out = PROJ.parent / 'outputs' / 'fast-review' / (name + time.strftime('-%m%d-%H%M'))

from judge_demo_adapter import load_judge_config
load_judge_config()

if '--evidence-only' in sys.argv:
    from fast_review import evidence as ev
    from judge_engine.browser import chromium, local_site
    out.mkdir(parents=True, exist_ok=True)
    (out / 'site').mkdir(exist_ok=True)
    (out / 'site' / 'index.html').write_text(html, encoding='utf-8')
    t = time.monotonic(); errors = []
    with local_site(out / 'site') as url, chromium() as b:
        cap = ev.capture(b, url, out / 'evidence', errors)
    facts = {'code': ev.code_facts(html), 'capture': cap, 'errors': errors}
    (out / 'evidence.json').write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding='utf-8')
    print(out, f'{time.monotonic() - t:.1f}s', [s['id'] for s in cap['screenshots']])
    sys.exit(0)

from fast_review.run import run_fast_review
report = run_fast_review(html, prompt, out, assets)
print(out)
print(json.dumps({'total_seconds': report['total_seconds'], 'timings': report['timings'], 'stats': report['stats'],
                  'scores': {s['dimension']: s['score'] for s in report['final']['scores']},
                  'issues': len(report['final']['issues'])}, ensure_ascii=False, indent=1))
