"""Portable launcher for the explicitly authorized teacher handoff package."""
import argparse,json,os,shutil,socket,subprocess,sys,time,urllib.request,webbrowser
from pathlib import Path
ROOT=Path(__file__).resolve().parent
META=ROOT/'包信息.json'

def notify(title,message,error=False):
 print(title+'\n'+message,flush=True)
 try:
  import tkinter as tk
  from tkinter import messagebox
  w=tk.Tk();w.withdraw()
  (messagebox.showerror if error else messagebox.showwarning)(title,message);w.destroy()
 except Exception:pass

def status(port):
 try:
  opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
  with opener.open('http://127.0.0.1:'+str(port)+'/api/status.json',timeout=.5) as r:return json.load(r)
 except Exception:return None

def chrome_exists():
 if sys.platform=='darwin':
  return any(p.exists() for p in [Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'),Path.home()/'Applications/Google Chrome.app/Contents/MacOS/Google Chrome'])
 if os.name=='nt':
  return any((Path(os.environ.get(k,''))/'Google/Chrome/Application/chrome.exe').is_file() for k in ['PROGRAMFILES','PROGRAMFILES(X86)','LOCALAPPDATA'] if os.environ.get(k))
 return True

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--no-open',action='store_true');a=parser.parse_args()
 if sys.version_info<(3,10):raise RuntimeError('请安装Python 3.10或更新版本，再重新双击启动入口。')
 info=json.loads(META.read_text(encoding='utf-8'));bundle_id=info['bundleId']
 conf=ROOT/'API配置/模型配置.json';cfg=json.loads(conf.read_text(encoding='utf-8'))
 if not cfg.get('apiKey'):raise RuntimeError('API配置缺少密钥，请联系发送者。不要在网页或聊天中公开粘贴密钥。')
 node=shutil.which('node')
 if not node and sys.platform=='darwin':
  node=next((str(p) for p in [Path('/opt/homebrew/bin/node'),Path('/usr/local/bin/node')] if p.exists()),None)
 if node:
  r=subprocess.run([node,'--version'],capture_output=True,text=True,timeout=5)
  if r.returncode or int(r.stdout.strip().lstrip('v').split('.')[0])<18:node=None
 missing=[]
 if not node:missing.append('Node.js 18或更新版本（新评审的浏览器执行器需要）')
 if not chrome_exists():missing.append('Google Chrome（新评审的隔离浏览器需要）')
 state=ROOT/'启动地址.json';ports=[]
 if state.exists():
  try:ports.append(json.loads(state.read_text(encoding='utf-8'))['port'])
  except Exception:pass
 ports.extend(p for p in range(8766,8786) if p not in ports)
 port=None;already=False
 for candidate in ports:
  s=status(candidate)
  if s and s.get('bundleId')==bundle_id:
   # Moving/renaming a running bundle leaves the old process serving stale paths.
   try:
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open('http://127.0.0.1:'+str(candidate)+'/',timeout=2) as response:
     valid_page=response.status==200 and b'agentStart' in response.read()
   except Exception:valid_page=False
   if valid_page:port=candidate;already=True;break
   continue
  if s:continue
  with socket.socket() as sock:
   try:sock.bind(('127.0.0.1',candidate));port=candidate;break
   except OSError:continue
 if port is None:raise RuntimeError('8766至8785端口均被占用，请关闭其他Demo后重试。')
 env=os.environ.copy();env.update(CRITIC_CONFIG_FILE=str(conf),CRITIC_PORT=str(port),CRITIC_BUNDLE_ID=bundle_id,CRITIC_RUNS_DIR=str(ROOT/'outputs/critic_live_reviews'),CRITIC_LEGACY_RUNS_DIR=str(ROOT/'outputs/critic_live_reviews'),CRITIC_PLAYWRIGHT_CLI_JS=str(ROOT/'浏览器工具/node_modules/@playwright/cli/playwright-cli.js'),CRITIC_ALLOW_SHUTDOWN='1',CRITIC_BROWSER_READY='1' if chrome_exists() else '0',PYTHONUTF8='1')
 # This package must use its own authorized configuration rather than inherited API settings.
 for key in ['CRITIC_GPT_API_KEY','CRITIC_API_KEY','CRITIC_GPT_BASE_URL','CRITIC_BASE_URL','CRITIC_GPT_MODEL','CRITIC_MODEL']:env.pop(key,None)
 if node:env['CRITIC_NODE_BINARY']=node;env['PATH']=str(Path(node).parent)+os.pathsep+env.get('PATH','')
 if not already:
  (ROOT/'日志').mkdir(exist_ok=True)
  opts={'creationflags':subprocess.CREATE_NO_WINDOW|subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=='nt' else {'start_new_session':True}
  with (ROOT/'日志/服务运行.log').open('ab') as log:
   child=subprocess.Popen([sys.executable,str(ROOT/'项目文件/server.py')],cwd=ROOT/'项目文件',env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,**opts)
  for _ in range(100):
   s=status(port)
   if s and s.get('bundleId')==bundle_id:break
   if child.poll() is not None:raise RuntimeError('后台服务未能启动。请将“日志/服务运行.log”发回发送者排查。')
   time.sleep(.1)
  else:raise RuntimeError('服务启动超时。请查看“日志/服务运行.log”。')
 url='http://127.0.0.1:'+str(port)+'/?resume='+info['defaultRunId']
 state.write_text(json.dumps({'port':port,'bundleId':bundle_id,'url':url},ensure_ascii=False,indent=2),encoding='utf-8')
 (ROOT/'连接地址.js').write_text('window.CRITIC_DEMO_URL='+json.dumps(url)+';',encoding='utf-8')
 print('Demo已启动：'+url,flush=True)
 if not a.no_open:webbrowser.open(url)
 if missing and not a.no_open:notify('历史记录已可查看；新评审还缺依赖','请安装：\n'+'\n'.join(missing)+'\n\n安装后运行“停止后台服务”，再双击启动入口。详细步骤见使用说明。')

if __name__=='__main__':
 try:main()
 except Exception as exc:
  notify('启动未完成',str(exc),error=True);sys.exit(1)
