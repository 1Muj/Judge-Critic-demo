"""Persistent local browser-review jobs and recovery. Credentials never enter responses."""
import hashlib,json,os,re,subprocess,sys,threading,uuid,signal,shutil
from process_utils import child_options,terminate_tree,windows_identity
from pathlib import Path
from datetime import datetime,timezone
PROJECT=Path(__file__).resolve().parent
RUNS=Path(os.getenv('CRITIC_RUNS_DIR',str(PROJECT.parent/'outputs/critic_live_reviews')))
LEGACY_RUNS=Path(os.getenv('CRITIC_LEGACY_RUNS_DIR',str(Path.home()/'Documents/AI-UI/outputs/critic_live_reviews')))
JOBS={};LOCK=threading.RLock()

def read_json(p,default=None):
 try:return json.loads(p.read_text(encoding='utf-8'))
 except (OSError,ValueError):return default

def write_json(path,data):
 tmp=path.with_suffix(path.suffix+'.'+uuid.uuid4().hex+'.tmp');tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(path)

def unavailable_reason():
 if os.getenv('CRITIC_REVIEW_WORKFLOW')=='judge-critic':
  if not os.getenv('CRITIC_API_KEY'):return '未配置 Critic 模型接口'
  try:
   from judge_demo_adapter import load_judge_config
   load_judge_config()
   import playwright.sync_api
   from agent_workflow import workflow_status
   if not workflow_status()['ready']:return workflow_status()['reason']
  except Exception:return 'Judge 运行环境或百炼配置未就绪，请使用双智能体启动入口。'
  return ''
 if not os.getenv('CRITIC_GPT_API_KEY'):return '未配置模型API密钥'
 if os.getenv('CRITIC_BROWSER_READY')=='0':return '未找到Google Chrome：可以查看历史记录，安装Chrome并重新启动后台后可运行新评审。'
 node=os.getenv('CRITIC_NODE_BINARY') or shutil.which('node')
 if not node or not Path(node).is_file():return '未找到Node.js：可先查看历史结果，安装Node.js后重新启动以运行真实评审。'
 cli=os.getenv('CRITIC_PLAYWRIGHT_CLI_JS')
 if cli and not Path(cli).is_file():return '浏览器执行器文件缺失，请完整解压演示包。'
 return ''
def configured():return not unavailable_reason()
def _folder(id):
 if not re.fullmatch(r'[a-f0-9]{32}',id):raise ValueError('任务标识无效')
 for base in dict.fromkeys([RUNS,LEGACY_RUNS]):
  if (base/id/'context.json').is_file():return base/id
 raise ValueError('未找到已保存的评审任务')
def _job(id):
 if id not in JOBS:
  folder=_folder(id);c=read_json(folder/'context.json',{});s=read_json(folder/'status.json',{});m=read_json(folder/'job.json',{})
  saved=(folder/'target/index.html').read_text(encoding='utf-8') if (folder/'target/index.html').exists() else ''
  title=re.search(r'<title[^>]*>(.*?)</title>',saved,re.I|re.S)
  legacy_name='暖语 · AI 倾诉伴侣' if '倾诉' in c.get('task','') else '错题本工具' if '错题' in c.get('task','') else title.group(1).strip() if title else '已保存评审'
  JOBS[id]={'process':None,'folder':folder,'inputId':c.get('inputId',''),'name':c.get('name') or legacy_name,'startedAt':m.get('startedAt') or s.get('at') or datetime.fromtimestamp(folder.stat().st_mtime,timezone.utc).isoformat(),'cancelled':m.get('cancelled',False),'stream':None,'mode':m.get('mode','browser'),'pid':m.get('pid'),'pidBirth':m.get('pidBirth')}
 return JOBS[id]
def _alive(j):
 if j.get('process') is not None:return j['process'].poll() is None
 batch=read_json(j['folder']/'job.json',{}) if j.get('process') is None else {}
 if batch.get('batchCase'):
  # 批量脚本跑的案例：进程命令行里是案例目录名，不是记录目录
  try:
   r=subprocess.run(['/bin/ps','-ax','-o','command='],capture_output=True,text=True,timeout=2)
   lines=r.stdout.splitlines()
   if any(batch['batchCase'] in line and ('run_case.py' in line or 'rerun_critic.py' in line) for line in lines):return True
   return bool(batch.get('batchQueued')) and any('run_batch5.sh' in line for line in lines)
  except (OSError,subprocess.SubprocessError):return False
 pid=j.get('pid')
 if not isinstance(pid,int):return False
 if os.name=='nt':return bool(j.get('pidBirth')) and windows_identity(pid)==j['pidBirth']
 try:
  r=subprocess.run(['/bin/ps','-p',str(pid),'-o','command='],capture_output=True,text=True,timeout=2)
  return r.returncode==0 and str(j['folder']) in r.stdout and any(x in r.stdout for x in ('run_gpt_browser_pilot.py','resume_review_result.py','run_judge_critic_live.py'))
 except (OSError,subprocess.SubprocessError):return False

def _spawn(id,j,args,mode):
 j['cancelled']=False;j['mode']=mode
 stream=(j['folder']/('resume-worker.log' if mode=='result' else 'worker.log')).open('a',encoding='utf-8')
 proc=subprocess.Popen([sys.executable,*args],cwd=PROJECT,env=os.environ.copy(),stdout=stream,stderr=subprocess.STDOUT,**child_options())
 j.update(process=proc,pid=proc.pid,pidBirth=windows_identity(proc.pid),stream=stream)
 write_json(j['folder']/'job.json',{'pid':proc.pid,'pidBirth':j.get('pidBirth'),'mode':mode,'startedAt':j['startedAt'],'cancelled':False})
 def reap():
  proc.wait();stream.close()
  if j.get('pid')!=proc.pid:return
  progress=read_json(j['folder']/'progress.json',{})
  if not (j['folder']/'review.json').is_file() and proc.returncode and not j['cancelled']:
   if progress.get('phase')!='failed':
    progress.update(phase='failed',message='任务已停止；已有动作和截图已保存，可从历史继续生成结果。');write_json(j['folder']/'progress.json',progress)
 threading.Thread(target=reap,daemon=True).start()

def _ensure_idle():
 for base in dict.fromkeys([RUNS,LEGACY_RUNS]):
  if base.exists():
   for f in base.iterdir():
    if f.is_dir() and re.fullmatch(r'[a-f0-9]{32}',f.name) and (f/'context.json').is_file():_job(f.name)
 if any(_alive(j) for j in JOBS.values()):raise ValueError('已有任务运行中，请先停止当前任务或等待结束；可在评审历史查看。')

def context_invalid(context):
 return '生活选物商店' in context.get('name','') and '错题' in context.get('task','')

def start(payload):
 if not isinstance(payload,dict):raise ValueError('请求必须为对象')
 if not configured():raise ValueError(unavailable_reason())
 html=payload.get('html','')
 if not isinstance(html,str) or not html.strip() or len(html)>400000:raise ValueError('需要不超过400000字符的单文件HTML')
 if not isinstance(payload.get('inputId'),str) or len(payload['inputId'])>100:raise ValueError('缺少输入标识')
 requirement=payload.get('requirement','');task=payload.get('task','')
 if not isinstance(task,str) or not isinstance(requirement,str) or len(task)>6000 or len(requirement)>12000:raise ValueError('评审目标或需求过长')
 if context_invalid(payload):raise ValueError('当前为生活选物商店，但交互目标仍是错题本。请清空本次交互目标后重新开始。')
 workflow=os.getenv('CRITIC_REVIEW_WORKFLOW')=='judge-critic'
 if workflow and len(html)>120000:raise ValueError('Judge → Critic 当前支持不超过120000字符的单文件HTML')
 with LOCK:
  _ensure_idle();id=uuid.uuid4().hex;folder=RUNS/id;target=folder/'target';target.mkdir(parents=True)
  html=re.sub(r'(<head\b[^>]*>)',r'\1<meta charset="UTF-8">',html,count=1,flags=re.I)
  (target/'index.html').write_text(html,encoding='utf-8');write_json(folder/'context.json',{'inputId':payload['inputId'],'name':str(payload.get('name','当前UI'))[:150],'requirement':requirement,'task':task,'agentWorkflow':'judge-critic' if workflow else None,'fileName':re.sub(r'[^\w.\-]','',str(payload.get('fileName') or ''))[:120] or None,'model':os.getenv('CRITIC_MODEL','') if workflow else os.getenv('CRITIC_GPT_MODEL','gpt-6.1-sol'),'retryOf':payload.get('retryOf') if re.fullmatch(r'[a-f0-9]{32}',str(payload.get('retryOf',''))) else None})
  j={'process':None,'folder':folder,'inputId':payload['inputId'],'name':str(payload.get('name','当前UI'))[:150],'startedAt':datetime.now(timezone.utc).isoformat(),'cancelled':False,'mode':'browser'};JOBS[id]=j
  write_json(folder/'progress.json',{'phase':'starting','message':'正在启动浏览器评审，结果将自动保存在评审历史。'})
  if workflow:_spawn(id,j,[str(PROJECT/'run_judge_critic_live.py'),'--run',str(folder)],'workflow')
  else:_spawn(id,j,[str(PROJECT/'run_gpt_browser_pilot.py'),'--output',str(folder),'--target',str(target/'index.html'),'--context',str(folder/'context.json'),'--full-review','--max-rounds','16','--model',os.getenv('CRITIC_GPT_MODEL','gpt-6.1-sol'),'--base-url',os.getenv('CRITIC_GPT_BASE_URL','https://api.1keyapi.com/v1')],'browser')
 return snapshot(id)

def snapshot(id):
 j=_job(id);folder=j['folder'];s=read_json(folder/'status.json',{});actions=read_json(folder/'actions.json',[]);review=read_json(folder/'review.json');running=_alive(j);progress=read_json(folder/'progress.json',{});diagnosis=read_json(folder/'diagnosis.json',{})
 state='cancelled' if j['cancelled'] or diagnosis.get('kind')=='interrupted' else 'running' if running else 'completed' if review else 'failed'
 workflow=read_json(folder/'context.json',{}).get('agentWorkflow')=='judge-critic'
 graph_progress=read_json(folder/'workflow/progress.json',{})
 if workflow and running and graph_progress.get('status')=='running':
  progress={'phase':graph_progress.get('stage'),'message':graph_progress.get('message') or ('Judge 已完成，Critic 正在生成评论。' if graph_progress.get('stage')=='critic' else 'Judge 正在规划、操作并评分。')}
 frames=sorted(p.name for p in folder.glob('*.png') if re.fullmatch(r'\d{3}\.png',p.name))
 def img(name):return f'/api/runs/{id}/images/{name}'
 can_resume=not running and not review and bool(actions) and (folder/'desktop.png').exists()
 if workflow:can_resume=not running and not review and (folder/'workflow/checkpoints.sqlite').is_file()
 error=s.get('error') or diagnosis.get('message') or (progress.get('message') if state=='failed' else None) or ('任务中断或未生成有效报告；已保存的操作可继续整理。' if state=='failed' else None)
 judge_result=read_json(folder/'workflow/judge-result.json')
 judge_progress=critic_progress=None
 if workflow:
  if judge_result:judge_progress={'percent':100,'detail':'评估完成'}
  else:
   jp=graph_progress if graph_progress.get('stage')=='judge' else {}
   judge_progress={'percent':jp.get('percent',2 if running else 0),'detail':jp.get('detail') or ('准备中' if running else '')}
  cp=read_json(folder/'critic-progress.json',{}) or {}
  findings=cp.get('findings') if isinstance(cp.get('findings'),list) else []
  if review:critic_progress={'percent':100,'detail':'已完成','findings':findings}
  elif judge_result:
   detail=(f'第 {cp["turn"]} 轮 · 已记录 {len(findings)} 条问题' if cp.get('turn') else '正在核对证据') if running else ''
   critic_progress={'percent':cp.get('percent',2 if running else 0),'detail':detail,'findings':findings}
  else:critic_progress={'percent':0,'detail':'等待 Judge 完成' if running else '','findings':[]}
 queued=bool(running and read_json(folder/'job.json',{}).get('batchQueued'))
 return {'queued':queued,'batch':bool(read_json(folder/'context.json',{}).get('batch')),'judgeProgress':judge_progress,'criticProgress':critic_progress,'contextInvalid':context_invalid(read_json(folder/'context.json',{})),'id':id,'inputId':j['inputId'],'name':j['name'],'state':state,'startedAt':j['startedAt'],'model':s.get('model') or (review or {}).get('model') or read_json(folder/'context.json',{}).get('model') or (os.getenv('CRITIC_MODEL','') if workflow else os.getenv('CRITIC_GPT_MODEL','gpt-6.1-sol')),'workflow':'judge-critic' if workflow else None,'judgeResult':read_json(folder/'workflow/judge-result.json'),'mode':'Judge → Critic · 先判断再评论' if workflow else '正在继续生成报告（不重跑操作）' if running and j.get('mode')=='result' else '模型自主操作 · 自定义浏览器工具','phase':progress.get('phase'),'progressMessage':progress.get('message') if running else None,'canResume':can_resume,'canRestart':not running,'actions':[{'step':x['step'],'round':x.get('round',0),'input':x.get('input',{}),'success':x.get('success',False),'error':x.get('error') or x.get('screenshotError'),'before':img(x['before']) if x.get('before') else None,'image':img(x['after']) if x.get('after') else None,'execution':x.get('execution','')} for x in actions],'sequences':[{**seq,'frames':[{**f,'image':img(f['file'])} for f in seq.get('frames',[])]} for seq in read_json(folder/'sequences.json',[])],'latestImage':img(frames[-1]) if frames else None,'screenshots':{k:img(k+'.png') for k in ('desktop','mobile') if (folder/(k+'.png')).is_file()},'review':review,'error':error if not running and not review else None,'coverage':review.get('coverage',[]) if review else read_json(folder/'workflow/judge-result.json',{}).get('coverage',[]),'limitations':review.get('limitations',[]) if review else [],'exportUrl':f'/api/runs/{id}/export','frameCount':len(frames),'evidenceAudit':review.get('evidenceAudit',[]) if review else []}

def ui_key(id):
 j=_job(id);p=j['folder']/'target/index.html'
 if not p.is_file():return 'name:'+re.sub(r'\s+','',j['name'])
 content=p.read_text(encoding='utf-8')
 content=re.sub(r'<meta\b[^>]*charset[^>]*>','',content,flags=re.I).strip()
 return 'html:'+hashlib.sha256(content.encode('utf-8')).hexdigest()

def list_runs():
 ids=set(JOBS)
 for base in dict.fromkeys([RUNS,LEGACY_RUNS]):
  if base.exists():ids.update(p.name for p in base.iterdir() if p.is_dir() and re.fullmatch(r'[a-f0-9]{32}',p.name) and (p/'context.json').exists())
 rows=[]
 for id in ids:
  try:
   d=snapshot(id);rows.append({k:d[k] for k in ('id','name','state','startedAt','model','error','canResume','canRestart','phase','queued','batch') }|{'uiKey':ui_key(id),'archived':ui_key(id) in read_json(PROJECT/'dist/assets/retired-ui-keys.json',[]),'contextInvalid':d.get('contextInvalid',False),'actionCount':len(d['actions']),'criticCount':len(d['review'].get('issues',[])) if d['review'] else None,'hasInput':(JOBS[id]['folder']/'target/index.html').exists(),'retryOf':read_json(JOBS[id]['folder']/'context.json',{}).get('retryOf'),'replacementRunId':read_json(JOBS[id]['folder']/'diagnosis.json',{}).get('retryRunId'),'fileName':read_json(JOBS[id]['folder']/'context.json',{}).get('fileName') or 'index.html','severityCounts':{k:sum(1 for i in d['review'].get('issues',[]) if i.get('impactSeverity')==k) for k in ('严重','中等','轻微')} if d['review'] else None})
  except (ValueError,KeyError,TypeError):continue
 return sorted(rows,key=lambda x:x['startedAt'],reverse=True)

def saved_input(id):
 j=_job(id);p=j['folder']/'target/index.html'
 if not p.is_file():raise ValueError('此旧任务未保存HTML，请先载入相同案例。操作和评分仍可查看。')
 return {'html':p.read_text(encoding='utf-8'),'context':read_json(j['folder']/'context.json',{})}

def resume(id):
 if not configured():raise ValueError(unavailable_reason())
 with LOCK:
  _ensure_idle();j=_job(id)
  if not snapshot(id)['canResume']:raise ValueError('本任务无可恢复的操作证据，或已经生成有效结果')
  write_json(j['folder']/'progress.json',{'phase':'finalizing','message':'复用已有动作与截图，正在继续生成Critic报告；未重新操作浏览器。'})
  if read_json(j['folder']/'context.json',{}).get('agentWorkflow')=='judge-critic':_spawn(id,j,[str(PROJECT/'run_judge_critic_live.py'),'--run',str(j['folder']),'--resume'],'workflow')
  else:_spawn(id,j,[str(PROJECT/'resume_review_result.py'),'--run',str(j['folder'])],'result')
 return snapshot(id)

def cancel(id):
 j=_job(id);j['cancelled']=True
 if _alive(j):
  try:terminate_tree(j['pid'])
  except ProcessLookupError:pass
  stopping_pid=j['pid']
  def force_stop():
   threading.Event().wait(3)
   if j.get('pid')==stopping_pid and _alive(j):
    try:terminate_tree(stopping_pid,hard=True)
    except ProcessLookupError:pass
  threading.Thread(target=force_stop,daemon=True).start()
 m=read_json(j['folder']/'job.json',{});m['cancelled']=True;write_json(j['folder']/'job.json',m)
 write_json(j['folder']/'progress.json',{'phase':'cancelled','message':'用户已停止；动作和截图已保留。'})
 return snapshot(id)

def image_path(id,name):
 j=_job(id)
 if not re.fullmatch(r'(?:\d{3}|desktop|mobile|round-\d{2}|transition-\d+-\d+)\.png',name):raise ValueError('图片不存在')
 path=j['folder']/name
 if not path.is_file():raise ValueError('图片尚未生成')
 return path

SITE_TYPES={'.html':'text/html; charset=utf-8','.htm':'text/html; charset=utf-8','.css':'text/css; charset=utf-8','.js':'text/javascript; charset=utf-8',
 '.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.gif':'image/gif','.webp':'image/webp','.svg':'image/svg+xml','.json':'application/json',
 '.woff':'font/woff','.woff2':'font/woff2','.ttf':'font/ttf','.ico':'image/x-icon'}
def site_file(id,rel):
 """The saved page and its own assets, so a reviewer can operate the real UI. Confined to target/."""
 j=_job(id);root=(j['folder']/'target').resolve()
 rel=rel or 'index.html'
 path=(root/rel).resolve()
 if root not in path.parents and path!=root/'index.html':raise ValueError('文件不存在')
 if not path.is_file():raise ValueError('文件不存在')
 kind=SITE_TYPES.get(path.suffix.lower())
 if not kind:raise ValueError('不支持的文件类型')
 return path,kind
