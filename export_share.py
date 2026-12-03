"""Export the current Critic UI as one HTML and a source ZIP (stdlib only)."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import base64
import json
import re

ROOT = Path(__file__).resolve().parent
DIST = ROOT / 'dist'
html = (DIST / 'index.html').read_text()
app = (DIST / 'app.js').read_text()
css = (DIST / 'style.css').read_text()
examples = {p.name: p.read_text() for p in (DIST / 'assets').glob('*.html')}
app = app.replace("const r=await fetch('assets/'+c.file);", "const r=new Response(embeddedExamples[c.file]||'',{status:embeddedExamples[c.file]?200:404});")
runtime_url = 'data:application/json;base64,' + base64.b64encode((DIST / 'assets/runtime-example.json').read_bytes()).decode()
app = app.replace('assets/runtime-example.json', runtime_url)
app = app.replace("const status=await fetch('/api/status.json');", "const status=new Response(JSON.stringify({configured:false,model:''}),{headers:{'Content-Type':'application/json'}});")
assert '</script' not in app.lower()
embedded = json.dumps(examples, ensure_ascii=False).replace('<', '\\u003c').replace('\u2028', '\\u2028').replace('\u2029', '\\u2029')
html = re.sub(r'<link rel="stylesheet"[^>]*>', lambda _: '<style>' + css + '</style>', html)
icon = 'data:image/svg+xml;base64,' + base64.b64encode((DIST / 'favicon.svg').read_bytes()).decode()
html = html.replace('href="favicon.svg"', 'href="' + icon + '"')
html = re.sub(r'<script src="app\.js[^\"]*"></script>', lambda _: '<script>const embeddedExamples=' + embedded + ';\n' + app + '</script>', html)
review = (DIST / 'review.js').read_text()
assert '</script' not in review.lower()
html = re.sub(r'<script src="review\.js[^\"]*"></script>', lambda _: '<script>' + review + '</script>', html)
live=(DIST/'live.js').read_text()
replay=(DIST/'assets/recorded-notebook.json').read_text().replace('<','\\u003c')
html=re.sub(r'<script src="live\.js[^\"]*"></script>',lambda _:'<script>window.embeddedLiveReplay='+replay+';\n'+live+'</script>',html)
html = html.replace('href="./"', 'href="#"').replace('S1–S5、D1–D5 十维版', 'S1–S5、D1–D5 单文件版')
standalone = ROOT.parent / 'Critic_Demo_交互与非交互_单文件版.html'
standalone.write_text(html)
archive = ROOT.parent / 'Critic_Demo_v0.1.zip'
with ZipFile(archive, 'w', ZIP_DEFLATED) as z:
    for p in ROOT.rglob('*'):
        rel = p.relative_to(ROOT)
        if p.is_file() and not any(x in ('.git', '__pycache__', '.DS_Store', '.playwright-cli') or x.startswith('.env') for x in rel.parts):
            z.write(p, Path(ROOT.name) / rel)
print(standalone)
print(archive)
