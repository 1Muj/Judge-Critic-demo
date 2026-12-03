"""Build the teacher's runnable bundle. Current key inclusion is explicitly authorized."""
import ast,hashlib,html,json,os,re,shutil,urllib.request,zipfile
from pathlib import Path
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parent
WORK=ROOT.parent
NAME='Critic_Demo_老师运行包_20261113'
DEST=WORK/'交付包'/NAME
DEST.mkdir(parents=True,exist_ok=True)
PRIVATE=DEST/'API配置';PRIVATE.mkdir(exist_ok=True)
config_src=Path.home()/'Library/Application Support/CriticDemo/config.json'
config=json.loads(config_src.read_text(encoding='utf-8'))
assert config.get('apiKey'),'已授权配置中没有密钥'
(PRIVATE/'模型配置.json').write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8');(PRIVATE/'模型配置.json').chmod(0o600)
project=DEST/'项目文件';project.mkdir(exist_ok=True)
files=['server.py','agent_workflow.py','live_service.py','run_gpt_browser_pilot.py','resume_review_result.py','locate_critic_regions.py','review_contract.py','delivery_visual_review.py','process_utils.py']
for name in files:
 ast.parse((ROOT/name).read_text());shutil.copy2(ROOT/name,project/name)
shutil.copytree(ROOT/'dist',project/'dist',dirs_exist_ok=True)
(project/'docs').mkdir(exist_ok=True)
for name in ['model-response.schema.json','MODEL_API.md','20261111-failure-audit.md']:
 if (ROOT/'docs'/name).exists():shutil.copy2(ROOT/'docs'/name,project/'docs'/name)
cli_roots=list((Path.home()/'.npm/_npx').glob('*/node_modules/@playwright/cli/playwright-cli.js'))
cli=max(cli_roots,key=lambda p:p.stat().st_mtime)
modules=cli.parents[2]
shutil.copytree(modules,DEST/'浏览器工具/node_modules',dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','.bin','.DS_Store'))
shutil.copy2(ROOT/'portable_launcher.py',DEST/'启动程序.py')
roots=[Path.home()/'Library/Application Support/CriticDemo/outputs/critic_live_reviews',WORK/'outputs/critic_live_reviews']
try:
 op=urllib.request.build_opener(urllib.request.ProxyHandler({}))
 with op.open('http://127.0.0.1:8766/api/runs',timeout=5) as response:history={x['id']:x for x in json.load(response)['runs']}
except Exception:history={}
rows=[];seen=set();png_count=0
for base in roots:
 if not base.exists():continue
 for folder in base.iterdir():
  if folder.name in seen or not re.fullmatch(r'[a-f0-9]{32}',folder.name) or not (folder/'context.json').exists():continue
  seen.add(folder.name);out=DEST/'outputs/critic_live_reviews'/folder.name;out.mkdir(parents=True,exist_ok=True)
  for f in folder.iterdir():
   if f.is_file() and f.suffix in ('.json','.png','.md','.log') and f.name!='checkpoint.json':
    shutil.copy2(f,out/f.name);png_count+=f.suffix=='.png'
  if (folder/'target').is_dir():shutil.copytree(folder/'target',out/'target',dirs_exist_ok=True)
  def read(name,default):
   try:return json.loads((folder/name).read_text(encoding='utf-8'))
   except Exception:return default
  c=read('context.json',{});s=read('status.json',{});r=read('review.json',None);a=read('actions.json',[]);job=read('job.json',{})
  row=history.get(folder.name,{})
  text=(folder/'target/index.html').read_text(encoding='utf-8') if (folder/'target/index.html').exists() else ''
  title=re.search(r'<title[^>]*>(.*?)</title>',text,re.S|re.I)
  name=row.get('name') or c.get('name') or (title.group(1).strip() if title else '已保存任务')
  state='completed' if r else row.get('state','failed')
  # A copied PID belongs to the sender's machine, never to the receiver.
  if state=='running':state='failed'
  created=row.get('startedAt') or job.get('startedAt') or s.get('at') or datetime.fromtimestamp(folder.stat().st_mtime,timezone.utc).isoformat()
  job.update(pid=None,pidBirth=None,startedAt=created,cancelled=state=='cancelled')
  (out/'job.json').write_text(json.dumps(job,ensure_ascii=False,indent=2),encoding='utf-8')
  c['name']=name;(out/'context.json').write_text(json.dumps(c,ensure_ascii=False,indent=2),encoding='utf-8')
  rows.append({'id':folder.name,'name':name,'state':state,'startedAt':created,'actions':len(a),'critics':len(r['issues']) if r else None,'rated':sum(x.get('score') is not None for x in r['scores']) if r else 0})
rows.sort(key=lambda r:r['startedAt'],reverse=True)
completed=[r for r in rows if r['state']=='completed']
assert completed
info={'bundleId':'critic-teacher-20261113-'+hashlib.sha256(str(DEST).encode()).hexdigest()[:12],'defaultRunId':completed[0]['id'],'createdDate':'2026-11-13','tasks':rows,'completedCount':len(completed),'criticCount':sum(r['critics'] for r in completed),'screenshotCount':png_count,'apiIncluded':True,'model':config.get('model','gpt-6.1-sol'),'pythonMinimum':'3.10','nodeMinimum':'18'}
(DEST/'包信息.json').write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf-8')
mac='''#!/bin/zsh
cd -- "$(dirname "$0")"
if command -v python3 >/dev/null 2>&1; then
  exec python3 -X utf8 "启动程序.py"
fi
if [[ -x /opt/homebrew/bin/python3 ]]; then
  exec /opt/homebrew/bin/python3 -X utf8 "启动程序.py"
fi
if [[ -x /usr/local/bin/python3 ]]; then
  exec /usr/local/bin/python3 -X utf8 "启动程序.py"
fi
open "02_详细使用说明.html"
echo "未找到Python 3，请先按使用说明安装，再重新双击启动。"
read "?按回车关闭窗口"
'''
(DEST/'启动Demo_Mac.command').write_text(mac,encoding='utf-8');(DEST/'启动Demo_Mac.command').chmod(0o755)
win='''@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel% equ 0 (
  py -3 -X utf8 "启动程序.py"
  if errorlevel 1 pause
  exit /b
)
where python >nul 2>nul
if %errorlevel% equ 0 (
  python -X utf8 "启动程序.py"
  if errorlevel 1 pause
  exit /b
)
start "" "02_详细使用说明.html"
echo 请先安装Python 3.10或更新版本，再重新启动。
pause
'''
(DEST/'启动Demo_Windows.bat').write_bytes(win.replace('\n','\r\n').encode('utf-8'))
stop='''import json,urllib.request
from pathlib import Path
root=Path(__file__).resolve().parent
try:
 state=json.loads((root/'启动地址.json').read_text(encoding='utf-8'));url='http://127.0.0.1:'+str(state['port'])
 op=urllib.request.build_opener(urllib.request.ProxyHandler({}))
 with op.open(url+'/api/status.json',timeout=3) as r:status=json.load(r)
 if status.get('bundleId')!=state['bundleId']:raise RuntimeError('此端口不是本包的服务，不会关闭。')
 req=urllib.request.Request(url+'/api/shutdown',data=b'{}',headers={'Content-Type':'application/json','Origin':url})
 with op.open(req,timeout=5) as r:json.load(r)
 print('后台已关闭，所有记录保留。')
except Exception as e:print('未关闭后台：请先停止页面中运行的评审，或查看详细说明。',type(e).__name__)
'''
(DEST/'停止后台服务.py').write_text(stop,encoding='utf-8')
(DEST/'停止后台_Mac.command').write_text('#!/bin/zsh\ncd -- "$(dirname "$0")"\npython3 -X utf8 "停止后台服务.py"\n',encoding='utf-8');(DEST/'停止后台_Mac.command').chmod(0o755)
(DEST/'停止后台_Windows.bat').write_bytes('@echo off\r\nchcp 65001 >nul\r\ncd /d "%~dp0"\r\nwhere py >nul 2>nul\r\nif %errorlevel% equ 0 (py -3 -X utf8 "停止后台服务.py") else (python -X utf8 "停止后台服务.py")\r\npause\r\n'.encode('utf-8'))
(DEST/'连接地址.js').write_text('window.CRITIC_DEMO_URL="http://127.0.0.1:8766/?resume='+info['defaultRunId']+'";',encoding='utf-8')
styles='body{max-width:960px;margin:38px auto;padding:0 24px;color:#263c34;font:16px/1.85 system-ui,-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;background:#f7f8f4}h1,h2,h3{line-height:1.4}section,.card{background:white;border:1px solid #dde5d7;border-radius:10px;padding:24px;margin:18px 0}a{color:#176b56}table{border-collapse:collapse;width:100%;font-size:14px}td,th{padding:10px;border:1px solid #dce3d5;text-align:left}code,pre{background:#eef3e8;padding:3px 6px;overflow-wrap:anywhere}pre{white-space:pre-wrap;padding:14px}.button{display:inline-block;padding:12px 22px;background:#176b56;color:white;text-decoration:none;border-radius:6px;margin:6px}img{max-width:100%;height:auto;border:1px solid #dce3d5}small{color:#6c7f68}@media print{body{background:white;font-size:12px}.button{color:black;background:white;border:1px solid #ccc}section{break-inside:avoid}}'
landing='''<h1>UI Critic Demo · 完整运行包</h1><section><h2>第一次使用</h2><ol><li>先完整解压整个压缩包。</li><li>Mac 双击 <b>启动Demo_Mac.command</b>；Windows 双击 <b>启动Demo_Windows.bat</b>。</li><li>启动器会自动打开工作台；以后也可点下面按钮。</li></ol><p>本包包含发送者授权的API配置、全部历史任务及截图。新评审使用发送者的API额度。</p><a id="openDemo" class="button" href="http://127.0.0.1:8766/">打开评审工作台</a><a class="button" href="02_详细使用说明.html">详细使用说明</a><a href="03_已有记录清单.html">查看本包记录清单</a><p>仅双击此HTML不能启动后台；请先运行对应系统的启动入口。查看历史需要Python，新评审另需Node.js和Chrome。</p></section>'''
(DEST/'打开Demo.html').write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>打开 Critic Demo</title><style>'+styles+'</style>'+landing+'<script src="连接地址.js"></script><script>document.getElementById("openDemo").href=window.CRITIC_DEMO_URL||"http://127.0.0.1:8766/";</script></html>',encoding='utf-8')
labels={'completed':'已完成','failed':'未完成（保留证据）','cancelled':'已停止'}
table='<table><tr><th>案例</th><th>状态</th><th>操作数</th><th>Critic数</th><th>已评分维度</th><th>任务ID</th></tr>'+''.join('<tr><td>'+html.escape(r['name'])+'</td><td>'+labels.get(r['state'],r['state'])+'</td><td>'+str(r['actions'])+'</td><td>'+str(r['critics'] if r['critics'] is not None else '未生成')+'</td><td>'+str(r['rated'])+'/10</td><td><code>'+r['id']+'</code></td></tr>' for r in rows)+'</table>'
(DEST/'03_已有记录清单.html').write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>已有记录清单</title><style>'+styles+'</style><h1>本包已有记录</h1><p>截至2026-11-13，'+str(len(rows))+'个任务；'+str(len(completed))+'份有效报告；共'+str(info['criticCount'])+'条Critic。原失败与停止任务也保留，不伪装成已完成。</p>'+table+'<p>在工作台的“评审历史与恢复”中按时间、案例和任务ID对应查看。任务是不同试跑，Critic总数不代表去重后的独立问题数。</p></html>',encoding='utf-8')
(DEST/'00_请先阅读.txt').write_text('UI Critic Demo 完整运行包（2026-11-13）\n\n1. 请完整解压，不要在压缩包预览里直接打开。\n2. Mac：双击“启动Demo_Mac.command”。Windows：双击“启动Demo_Windows.bat”。\n3. 工作台会自动打开。已有'+str(len(completed))+'份有效报告、共'+str(info['criticCount'])+'条Critic，以及原失败/停止任务。点击“评审历史与恢复”查看。\n4. 新评审已接入发送者授权的API配置，使用发送者额度。仅交给指定接收人，勿公开上传本包。\n5. 查看历史需要Python 3.10+。运行新评审需要Node.js 18+、Google Chrome和可用网络。浏览器执行器已随包附带。\n6. 详细步骤、故障处理、结果解释、目录说明见“02_详细使用说明.html”。\n7. 不要删除“项目文件”“outputs”“浏览器工具”“API配置”；不要只转发一个HTML。\n',encoding='utf-8')
# The guide is authored separately and inserted by the packaging step below.
(DEST/'构建摘要.json').write_text(json.dumps({'taskCount':len(rows),'completedCount':len(completed),'criticCount':info['criticCount'],'screenshotCount':png_count,'defaultRunId':info['defaultRunId']},ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'folder':str(DEST),'tasks':len(rows),'completed':len(completed),'critics':info['criticCount'],'screenshots':png_count},ensure_ascii=False))
