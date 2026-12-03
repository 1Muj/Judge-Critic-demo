#!/usr/bin/env python3
"""Install the per-user Critic local service. Never writes keys into the project."""
import getpass,json,os,plistlib,shutil,subprocess,sys
from pathlib import Path
SOURCE=Path(__file__).resolve().parent
BASE=Path.home()/'Library/Application Support/CriticDemo'
RUNTIME=BASE/'runtime'
CONFIG=BASE/'config.json'
LABEL='local.critic.demo'
AGENT=Path.home()/'Library/LaunchAgents'/f'{LABEL}.plist'

def main():
 BASE.mkdir(parents=True,exist_ok=True);BASE.chmod(0o700)
 cfg=json.loads(CONFIG.read_text()) if CONFIG.exists() else {}
 if '--save-key' in sys.argv or not cfg.get('apiKey'):
  key=getpass.getpass('GPT API key（保存到本机私有配置，不写入HTML）: ').strip()
  if not key:raise SystemExit('没有输入密钥，未修改服务')
  cfg.update(apiKey=key,baseUrl='https://api.1keyapi.com/v1',model='gpt-6.1-sol')
  fd=os.open(CONFIG,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
  with os.fdopen(fd,'w') as f:json.dump(cfg,f)
  CONFIG.chmod(0o600)
 RUNTIME.mkdir(exist_ok=True)
 for f in ['server.py','agent_workflow.py','review_contract.py','delivery_visual_review.py','live_service.py','run_gpt_browser_pilot.py','resume_review_result.py','locate_critic_regions.py','process_utils.py']:shutil.copy2(SOURCE/f,RUNTIME/f)
 shutil.copytree(SOURCE/'dist',RUNTIME/'dist',dirs_exist_ok=True)
 AGENT.parent.mkdir(parents=True,exist_ok=True)
 env={'PATH':os.environ.get('PATH','/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin'),'CRITIC_CONFIG_FILE':str(CONFIG),'CRITIC_PORT':'8766'}
 conf={'Label':LABEL,'ProgramArguments':[sys.executable,str(RUNTIME/'server.py')],'WorkingDirectory':str(RUNTIME),'EnvironmentVariables':env,'RunAtLoad':True,'KeepAlive':True,'ThrottleInterval':10,'StandardOutPath':str(BASE/'service.log'),'StandardErrorPath':str(BASE/'service-error.log')}
 AGENT.write_bytes(plistlib.dumps(conf));AGENT.chmod(0o600)
 domain=f'gui/{os.getuid()}'
 subprocess.run(['launchctl','bootout',domain+'/'+LABEL],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 r=subprocess.run(['launchctl','bootstrap',domain,str(AGENT)],capture_output=True,text=True)
 if r.returncode:raise SystemExit('本地服务注册失败：'+r.stderr)
 print('Critic 本地服务已配置。双击HTML会连接 http://127.0.0.1:8766/ 。密钥只在本机私有配置中。')
if __name__=='__main__':main()
