"""Local model gateway. Configure env vars; replace call_model() for other providers."""
import json
import getpass
import live_service
from urllib.parse import urlparse,unquote
import os
import re
import socket
import ssl
import urllib.error
import urllib.request
import uuid
from datetime import datetime,timezone
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from review_contract import SCHEMA,PROMPT,build_evidence,validate_generated_review,generation_reminder,RUBRIC_VERSION,TAXONOMY
from agent_workflow import workflow_status,run_demo_workflow,judge_context_text,agent_settings,WorkflowUnavailable,WorkflowExecutionError
ROOT=Path(__file__).resolve().parent/'dist'


def model_opener():
    context=ssl.create_default_context()
    try:
        import certifi
        context.load_verify_locations(cafile=certifi.where())
    except ImportError:pass
    return urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=context))


def _skill_adapter(name):
    """Resolve one skill package to its retrieval, prompt and validation hooks."""
    if name == 'designer-ui-critic-v2':
        import designer_skill_v2 as module
    else:
        import designer_skill as module
    return {'prepare_skill': module.prepare_skill,
            'skill_instructions': module.skill_instructions,
            'validate_skill_review': module.validate_skill_review}


def _critic_harness_on():
    """Critic runs as a tool loop by default; UI_JUDGE_CRITIC_HARNESS=0 reverts."""
    value = os.getenv('UI_JUDGE_CRITIC_HARNESS', '').strip().lower()
    return value not in ('0', 'false', 'no', 'off')


def call_model(payload,evidence,*,judge_result=None,critic_skill_bundle=None,evidence_dir=None,progress=None):
    """Adapter boundary: return the model's scores+issues JSON; no fabricated fallback."""
    from judge_engine import evidence_split
    if evidence_split.enabled() and payload.get('type') == 'html':
        load_model_config()
        from critic_qwen_adapter import CriticResponse, critic_turn_asker
        ask, close = critic_turn_asker()
        try:
            return evidence_split.critic_groups(
                lambda instructions, content, suffix: ask(
                    CriticResponse, instructions, content, 'critic_split_' + suffix).model_dump(),
                payload, evidence)
        finally:
            close()
    prompt=PROMPT+(judge_context_text(judge_result) if judge_result is not None else '')
    if any(e.get('kind') == 'measurement' for e in evidence):
        from judge_engine import paper_mode
        prompt += '\n' + paper_mode.RULES + '\n' + paper_mode.MEASURE_NOTE
    shared = judge_result.get('sharedContext') if judge_result is not None else None
    from review_profiles import skill_name
    selected_skill = skill_name(payload, agent_settings())
    skill_bundle = critic_skill_bundle if selected_skill else None
    if selected_skill:
        adapter = _skill_adapter(selected_skill)
        skill_bundle = skill_bundle or adapter['prepare_skill'](judge_result or {})
        prompt += adapter['skill_instructions'](skill_bundle)
    if _critic_harness_on() and not shared:
        # Tool-driven critic: the model pulls the evidence it needs instead of
        # receiving the whole pack, so a large page no longer becomes one
        # oversized request. Output still passes the same reference checks.
        from critic_harness import run_critic_harness
        from critic_qwen_adapter import critic_turn_asker
        ask, close = critic_turn_asker()
        try:
            result = run_critic_harness(ask, payload, evidence, judge_result,
                                        skill_bundle=skill_bundle, evidence_dir=evidence_dir,
                                        progress=progress)
        finally:
            close()
        if skill_bundle:
            result['criticSkill'] = {'name': skill_bundle['name'],
                                     'packageHashes': skill_bundle['packageHashes'],
                                     'retrievedRefIds': [r['id'] for r in skill_bundle['records']]}
        return result
    from judge_engine import evidence_priority
    if evidence_priority.enabled():
        prompt += evidence_priority.GUIDANCE
    if shared:
        from judge_engine.visual_context import critic_evidence, SHARED_INSTRUCTIONS
        evidence_text = critic_evidence(evidence, shared)
        prompt += SHARED_INSTRUCTIONS
    else:
        evidence_text = [{k:v for k,v in e.items() if k!='dataUrl'} for e in evidence]
    content=[{'type':'text','text':json.dumps({'inputId':payload['inputId'],'evidence':evidence_text},ensure_ascii=False)}]
    for e in evidence:
        if not shared and e.get('dataUrl') and (e['kind']=='screenshot' or e.get('hasImage') is True):
            content += [{'type':'text','text':'截图证据 id：'+e['id']},{'type':'image_url','image_url':{'url':e['dataUrl']}}]
    content.append({'type':'text','text':generation_reminder(any(e['id']=='requirement' for e in evidence))})
    if agent_settings().get('criticModelSource') == 'judge':
        load_model_config()
        if shared and shared.get('model') != os.environ['CRITIC_MODEL']:
            raise WorkflowUnavailable('共享上下文的模型与当前 Critic 模型不同，请创建新评测')
        from critic_qwen_adapter import call_judge_model_critic
        result = call_judge_model_critic(prompt, content)
        if skill_bundle:
            _skill_adapter(selected_skill)['validate_skill_review'](result, skill_bundle, evidence)
            result['criticSkill'] = {'name': skill_bundle['name'], 'packageHashes': skill_bundle['packageHashes'],
                                    'retrievedRefIds': [r['id'] for r in skill_bundle['records']]}
        if shared:
            result['sharedContext'] = {**shared, 'criticImageCount': 0}
        return result
    if shared:
        raise WorkflowUnavailable('共享视觉工作流要求 Critic 继续使用 Judge 模型；请检查 criticModelSource')
    body={'model':os.environ['CRITIC_MODEL'],'messages':[{'role':'system','content':prompt},{'role':'user','content':content if len(content)>1 else content[0]['text']}]}
    temperature=os.getenv('CRITIC_TEMPERATURE','')
    if temperature:body['temperature']=float(temperature)
    responses=os.getenv('CRITIC_API_STYLE','responses')=='responses'
    if responses:
        content=[{'type':'input_text','text':prompt+'\n'+json.dumps({'inputId':payload['inputId'],'evidence':evidence_text},ensure_ascii=False)}]
        for e in evidence:
            if not shared and e.get('dataUrl') and (e['kind']=='screenshot' or e.get('hasImage') is True):
                content.extend([{'type':'input_text','text':'截图证据 id：'+e['id']},{'type':'input_image','image_url':e['dataUrl']}])
        content.append({'type':'input_text','text':generation_reminder(any(e['id']=='requirement' for e in evidence))})
        body={'model':os.environ['CRITIC_MODEL'],'input':[{'role':'user','content':content}],'max_output_tokens':10000 if judge_result is not None else 6000}
    request=urllib.request.Request(os.environ['CRITIC_BASE_URL'].rstrip('/')+('/responses' if responses else '/chat/completions'),data=json.dumps(body).encode(),headers={'Authorization':'Bearer '+os.environ['CRITIC_API_KEY'],'Content-Type':'application/json'})
    opener=model_opener()
    with opener.open(request,timeout=180) as response:result=json.load(response)
    text='\n'.join(c.get('text','') for item in result.get('output',[]) if item.get('type')=='message' for c in item.get('content',[]) if c.get('type')=='output_text') if responses else result['choices'][0]['message']['content']
    if not isinstance(text,str):raise ValueError('适配器需要返回 JSON 文本，请调整 call_model() 以匹配供应商输出')
    return json.loads(re.sub(r'^\s*```(?:json)?\s*|\s*```\s*$','',text))


class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*a,**kw):super().__init__(*a,directory=str(ROOT),**kw)
    def end_headers(self):
        if not self.path.startswith('/api/'):self.send_header('Cache-Control','no-store')
        super().end_headers()
    def reply(self,status,data):
        raw=json.dumps(data,ensure_ascii=False).encode();self.send_response(status)
        self.send_header('Content-Type','application/json; charset=utf-8');
        if urlparse(self.path).path in ('/api/status','/api/status.json') and self.headers.get('Origin')=='null':self.send_header('Access-Control-Allow-Origin','null')
        self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
    def do_GET(self):
        path=urlparse(self.path).path
        if path=='/api/agent-workflow':return self.reply(200,workflow_status())
        if path=='/api/runs':return self.reply(200,{'runs':live_service.list_runs()})
        site=re.fullmatch(r'/api/runs/([a-f0-9]{32})/site/((?:[\w.\-]+/)*[\w.\-]*)',path)
        if site:
            try:
                file,kind=live_service.site_file(site.group(1),unquote(site.group(2)))
                raw=file.read_bytes();self.send_response(200);self.send_header('Content-Type',kind);self.send_header('Cache-Control','no-store')
                # 被评审页面只能访问自己的本地文件，不能调用评审服务接口
                if kind.startswith('text/html'):
                    me='http://'+self.headers.get('Host','127.0.0.1')
                    self.send_header('Content-Security-Policy',f"default-src {me} data: blob: https:; script-src {me} 'unsafe-inline' https:; style-src {me} 'unsafe-inline' https:; img-src {me} data: blob: https:; font-src {me} data: https:; connect-src 'none'; form-action 'none'; frame-ancestors {me}")
                self.send_header('Content-Length',str(len(raw)));self.end_headers();return self.wfile.write(raw)
            except ValueError as e:return self.reply(404,{'error':str(e)})
        match=re.fullmatch(r'/api/runs/([a-f0-9]{32})(?:/(export|input|images/([\w.-]+)))?',path)
        if match:
            try:
                id,kind,name=match.groups()
                if name:
                    raw=live_service.image_path(id,name).read_bytes();self.send_response(200);self.send_header('Content-Type','image/png');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(raw)));self.end_headers();return self.wfile.write(raw)
                if kind=='input':return self.reply(200,live_service.saved_input(id))
                data=live_service.snapshot(id)
                if kind=='export':data['artifactsNote']='截图需通过本地任务页面查看；本JSON保留动作与模型原稿。'
                return self.reply(200,data)
            except ValueError as e:return self.reply(404,{'error':str(e)})
        if path in ('/api/status','/api/status.json'):
            self.reply(200,{'configured':all(os.getenv(k) for k in ('CRITIC_API_KEY','CRITIC_BASE_URL','CRITIC_MODEL')),'model':os.getenv('CRITIC_MODEL',''),'schemaVersion':SCHEMA,'appId':'critic-demo-local','bundleId':os.getenv('CRITIC_BUNDLE_ID',''),'liveUnavailableReason':live_service.unavailable_reason(),'liveConfigured':live_service.configured(),'liveModel':os.getenv('CRITIC_MODEL','') if os.getenv('CRITIC_REVIEW_WORKFLOW')=='judge-critic' else os.getenv('CRITIC_GPT_MODEL','gpt-6.1-sol'),'workflow':os.getenv('CRITIC_REVIEW_WORKFLOW',''),'judgeModel':os.getenv('UI_JUDGE_MODEL',agent_settings().get('judgeModel','')),'criticSkill':(agent_settings().get('criticSkill') or ''),'harness':__import__('judge_engine.harness',fromlist=['harness_enabled']).harness_enabled()})
        else:super().do_GET()
    def do_POST(self):
        if self.path=='/api/shutdown' and os.getenv('CRITIC_ALLOW_SHUTDOWN')=='1':
            if self.headers.get('Origin')!='http://'+self.headers.get('Host',''):return self.reply(403,{'error':'仅允许本地操作'})
            if any(r['state']=='running' for r in live_service.list_runs()):return self.reply(409,{'error':'请先在页面停止运行中的评审，再关闭后台。'})
            self.reply(200,{'stopped':True})
            import threading
            threading.Thread(target=self.server.shutdown,daemon=True).start()
            return
        if self.path=='/api/runs' or re.fullmatch(r'/api/runs/[a-f0-9]{32}/(?:cancel|resume)',self.path):
            if self.headers.get('Origin')!='http://'+self.headers.get('Host',''):return self.reply(403,{'error':'请通过本地服务页面启动交互评审'})
            try:
                size=int(self.headers.get('Content-Length','0'))
                if not 0<size<=2*1024*1024:raise ValueError('请求为空或过大')
                payload=json.loads(self.rfile.read(size))
                result=live_service.cancel(self.path.split('/')[3]) if self.path.endswith('/cancel') else live_service.resume(self.path.split('/')[3]) if self.path.endswith('/resume') else live_service.start(payload)
                return self.reply(200,result)
            except (ValueError,TypeError) as e:return self.reply(400,{'error':str(e)})
        if self.path not in ('/api/critic','/api/critic-only','/api/judge-critic'):return self.reply(404,{'error':'Not found'})
        if (self.headers.get('Origin') and self.headers['Origin']!='http://'+self.headers.get('Host','')) or self.headers.get('Sec-Fetch-Site')=='cross-site':return self.reply(403,{'error':'请通过本地服务页面使用同源模型接口'})
        use_workflow=self.path=='/api/judge-critic' or (self.path!='/api/critic-only' and os.getenv('CRITIC_REVIEW_WORKFLOW')=='judge-critic')
        if use_workflow and not workflow_status()['ready']:return self.reply(503,{'error':workflow_status()['reason'],'workflow':workflow_status()})
        if not all(os.getenv(k) for k in ('CRITIC_API_KEY','CRITIC_BASE_URL','CRITIC_MODEL')):return self.reply(503,{'error':'模型尚未配置，请设置 CRITIC_API_KEY、CRITIC_BASE_URL、CRITIC_MODEL；不会生成替代分数'})
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=12*1024*1024:return self.reply(413,{'error':'请求为空或超过12MB'})
            payload=json.loads(self.rfile.read(size));evidence=build_evidence(payload)
            if use_workflow:
                result=run_demo_workflow(payload,evidence,call_model)
                raw={**result['criticResult'],'agentWorkflow':{'version':result['version'],'runId':result['runId'],'order':result['order'],'judgeResult':result['judgeResult']}}
            else:raw=validate_generated_review(call_model(payload,evidence),evidence)
            catalog=result['evidenceCatalog'] if use_workflow else [{k:v for k,v in e.items() if k not in ('dataUrl','content')} for e in evidence]
            self.reply(200,{**raw,'rubricVersion':RUBRIC_VERSION,'rubricSnapshot':TAXONOMY,'inputId':payload['inputId'],'reviewId':str(uuid.uuid4()),'model':os.environ['CRITIC_MODEL'],'reviewedAt':datetime.now(timezone.utc).isoformat(),'evidenceCatalog':catalog})
        except WorkflowUnavailable as e:self.reply(503,{'error':str(e)})
        except WorkflowExecutionError as e:self.reply(502,{'error':str(e),'workflowRunId':e.run_id})
        except urllib.error.HTTPError as e:self.reply(502,{'error':f'供应商返回 HTTP {e.code}；检查模型、协议与额度'})
        except (urllib.error.URLError,socket.timeout,TimeoutError):self.reply(504,{'error':'模型服务连接失败或超时，原结果保持不变'})
        except json.JSONDecodeError:self.reply(422,{'error':'请求或模型输出不是有效 JSON，未写入结果'})
        except ValueError as e:self.reply(422,{'error':str(e)})
        except Exception:self.reply(502,{'error':'模型适配器返回格式异常，检查 call_model()；未生成替代结果'})

def load_model_config():
    """Load model settings, but never keep the UI from starting.

    A new checkout has no key yet; the page must still open so the reviewer can see
    existing records and read where to put DASHSCOPE_API_KEY. Requests that really
    need the model report the missing configuration themselves.
    """
    try:
        _load_model_config()
    except (WorkflowUnavailable, KeyError, OSError, ValueError) as exc:
        print(f'模型配置未就绪，前端仍可打开（历史记录只读）：{exc}', flush=True)


def _load_model_config():
    settings=agent_settings()
    if settings.get('workflow'):os.environ.setdefault('CRITIC_REVIEW_WORKFLOW',settings['workflow'])
    if settings.get('criticModelSource') == 'judge':
        from judge_demo_adapter import load_judge_config
        load_judge_config()
        # Replace inherited Critic values too, so new workers cannot retain GPT.
        os.environ.update(CRITIC_API_KEY=os.environ['DASHSCOPE_API_KEY'],
                          CRITIC_BASE_URL=os.environ['DASHSCOPE_BASE_URL'],
                          CRITIC_MODEL=os.environ['UI_JUDGE_MODEL'],
                          CRITIC_API_STYLE='chat')
        return
    config_path=Path(os.getenv('CRITIC_CONFIG_FILE',str(Path.home()/'Library/Application Support/CriticDemo/config.json')))
    if config_path.is_file():
        cfg=json.loads(config_path.read_text())
        for env_name,key in [('CRITIC_GPT_API_KEY','apiKey'),('CRITIC_GPT_BASE_URL','baseUrl'),('CRITIC_GPT_MODEL','model')]:
            if cfg.get(key):os.environ.setdefault(env_name,cfg[key])
    if '--ask-key' in __import__('sys').argv and not os.getenv('CRITIC_GPT_API_KEY'):
        os.environ['CRITIC_GPT_API_KEY']=getpass.getpass('GPT API key（仅本次服务内存，不保存文件）: ')
    if os.getenv('CRITIC_GPT_API_KEY'):
        os.environ.setdefault('CRITIC_API_KEY',os.environ['CRITIC_GPT_API_KEY']);os.environ.setdefault('CRITIC_BASE_URL',os.getenv('CRITIC_GPT_BASE_URL','https://api.1keyapi.com/v1'));os.environ.setdefault('CRITIC_MODEL',os.getenv('CRITIC_GPT_MODEL','gpt-6.1-sol'))

if __name__=='__main__':
    load_model_config()
    port=int(os.getenv('CRITIC_PORT','8766'));print(f'Critic Demo: http://127.0.0.1:{port}',flush=True)
    if '--open-browser' in __import__('sys').argv:
        import threading,webbrowser
        threading.Timer(.8,lambda:webbrowser.open(f'http://127.0.0.1:{port}/')).start()
    ThreadingHTTPServer(('127.0.0.1',port),Handler).serve_forever()
