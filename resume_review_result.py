"""Resume final model assessment from immutable browser evidence, without rerunning actions."""
import argparse,base64,json,os,urllib.request,urllib.error,socket
from pathlib import Path
from datetime import datetime,timezone
from review_contract import PROMPT,FINAL_CHECKLIST,generation_reminder,validate_generated_review,RUBRIC_VERSION,TAXONOMY,normalize_report_metadata,runtime_evidence
from delivery_visual_review import DELIVERY_FOCUS

def main():
 p=argparse.ArgumentParser();p.add_argument('--run',type=Path,required=True);a=p.parse_args();folder=a.run.resolve()
 def read(name):return json.loads((folder/name).read_text(encoding='utf-8'))
 def save(name,data):
  temp=folder/(name+'.tmp');temp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(folder/name)
 config=json.loads(Path(os.getenv('CRITIC_CONFIG_FILE',str(Path.home()/'Library/Application Support/CriticDemo/config.json'))).read_text());key=config['apiKey'];model=config.get('model','gpt-6.1-sol')
 status=read('status.json') if (folder/'status.json').exists() else {};context=read('context.json');actions=read('actions.json');draft=read('model_draft_raw.json') if (folder/'model_draft_raw.json').exists() else {};sequences=read('sequences.json') if (folder/'sequences.json').exists() else []
 if (folder/'review.json').exists():raise ValueError('本任务已经有有效结果，不重复调用模型')
 if not actions:raise ValueError('没有已保存的动作，无法续接；请重新启动评审')
 if not (folder/'status.before-resume.json').exists():save('status.before-resume.json',status)
 evidence=[{'id':'screenshot-'+view,'kind':'screenshot'} for view in ('desktop','mobile') if (folder/(view+'.png')).exists()]+runtime_evidence(actions,folder)+sequences
 if context.get('requirement'):evidence.append({'id':'requirement','kind':'requirement'})
 save('resume-rubric-snapshot.json',{'rubricVersion':RUBRIC_VERSION,'dimensions':TAXONOMY})
 text='这是已完成浏览器操作后的评审结果续接，只补全最终报告。禁止声称新增操作。所有原始动作、原稿、证据保持不变。对每个1–3分维度检查至少一条有证据的具体Critic；如证据不支持原分，应据实修正或null并解释，不能为满足校验虚构问题。每条Critic独立给score与scoreRationale、严重度与理由。最终返回完整JSON。\n'+PROMPT+'\n上下文：'+json.dumps(context,ensure_ascii=False)+'\n原校验错误：'+str(status.get('error'))+'\n原模型草稿：'+json.dumps(draft,ensure_ascii=False)+'\n证据目录：'+json.dumps(evidence,ensure_ascii=False)+'\n真实动作：'+json.dumps(actions,ensure_ascii=False)
 if (folder/'critic_candidates.json').exists():text+='\n操作期间记录的模型候选Critic（须复核去重）：'+json.dumps(read('critic_candidates.json'),ensure_ascii=False)
 if (folder/'diagnosis.json').exists():text+='\n执行器故障诊断（不是UI缺陷）：'+json.dumps(read('diagnosis.json'),ensure_ascii=False)
 if (folder/'visual-review.json').exists():text+='\n已独立完成的视觉检查（需核对去重并与交互结果合并）：'+json.dumps(read('visual-review.json'),ensure_ascii=False)
 text+='\n'+generation_reminder(bool(context.get('requirement','').strip()))
 text+='\n工具失败、被恢复入口页、未成功截图的动作均不能直接当作UI缺陷；不要把缺少验证证据直接认定功能损坏。没有缺陷可返回空issues，不为凑数量虚构Critic。\n注意：下方图片仅为部分关键截图，只有实际附图才可作为本轮直接视觉核对；其余历史证据可参考原稿与动作记录，但不能声称本轮重新看到了未附的截图。'
 text+='\n'+DELIVERY_FOCUS
 content=[{'type':'input_text','text':text}]
 selected={actions[round(n*(len(actions)-1)/9)]['step'] for n in range(10)}
 # Preserve screenshots supporting existing findings instead of accidentally
 # dropping their evidence while sampling a recovery request.
 if isinstance(draft,dict):
  for issue in draft.get('issues',[]):
   for ref in issue.get('evidenceIds',[]):
    if isinstance(ref,str) and ref.startswith('runtime-') and ref[8:].isdigit():selected.add(int(ref[8:]))
 files=[('screenshot-desktop','desktop.png'),('screenshot-mobile','mobile.png')]+[(f'runtime-{x["step"]}',x['after']) for x in actions if x['step'] in selected and x.get('after')]
 files += [(seq['id']+' offsetMs='+str(frame['offsetMs']),frame['file']) for seq in sequences for frame in (seq.get('frames',[])[:1]+seq.get('frames',[])[-1:])]
 for label,name in files:
  image=folder/name
  if image.is_file():content.extend([{'type':'input_text','text':label},{'type':'input_image','image_url':'data:image/png;base64,'+base64.b64encode(image.read_bytes()).decode()}])
 history=[{'role':'user','content':content}];opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
 for attempt in range(1,4):
  save('progress.json',{'phase':'finalizing','message':'正在复用已有证据生成报告，第'+str(attempt)+'次尝试；不重跑操作。'})
  print('补全最终报告，第',attempt,'次请求；复用',len(actions),'条动作。',flush=True)
  body={'model':model,'input':history,'max_output_tokens':8000}
  req=urllib.request.Request(config.get('baseUrl','https://api.1keyapi.com/v1').rstrip('/')+'/responses',data=json.dumps(body).encode(),headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'})
  try:
   with opener.open(req,timeout=180) as r:response=json.load(r)
  except (urllib.error.URLError,TimeoutError,socket.timeout,urllib.error.HTTPError) as exc:
   reason='模型接口HTTP '+str(exc.code) if isinstance(exc,urllib.error.HTTPError) else '模型连接超时或中断'
   save('resume-validation-'+str(attempt)+'.json',{'error':reason});print(reason+'；保留证据。',flush=True)
   if isinstance(exc,urllib.error.HTTPError) and exc.code not in (408,429,500,502,503,504):break
   continue
  save('resume-response-'+str(attempt)+'.json',response)
  final=''.join(c.get('text','') for item in response.get('output',[]) for c in item.get('content',[]) if c.get('type')=='output_text')
  try:
   raw=json.loads(final.strip().removeprefix('```json').removeprefix('```').removesuffix('```').strip());validate_generated_review(raw,evidence)
   for issue in raw['issues']:
    if 'score' not in issue or not str(issue.get('scoreRationale','')).strip():raise ValueError('每条Critic还须提供独立score和scoreRationale')
  except (ValueError,TypeError,KeyError) as exc:
   if isinstance(locals().get('raw'),dict):
    missing=[v.get('dimensionId') for v in raw.get('scores',[]) if type(v.get('score')) is int and v['score']<=3 and not any(i.get('dimensionId')==v.get('dimensionId') for i in raw.get('issues',[]))]
    if missing:exc=ValueError(str(exc)+'；缺少具体评论的全部低分维度：'+','.join(missing))
   save('resume-validation-'+str(attempt)+'.json',{'error':str(exc)});print('校验未通过：',str(exc),flush=True)
   history.extend([{'role':'assistant','content':final},{'role':'user','content':'校验未通过：'+str(exc)+'。依据已有证据修正，返回完整JSON，不得虚构。'}]);continue
  save('model_draft_resumed.json',raw)
  raw.update(rubricVersion=RUBRIC_VERSION,rubricSnapshot=TAXONOMY,inputId=context.get('inputId',''),model=model,reviewId=folder.name,evidenceCatalog=evidence,provenance='真实操作记录与截图的模型结果续接',executorFacts=['复用原任务'+str(len(actions))+'条动作与已保存截图，续接阶段未执行新浏览器操作。'],coverage=raw.get('coverage',[]),limitations=raw.get('limitations',[]),evidenceAudit=[])
  if (folder/'visual-review.json').exists():
   raw['reviewMethodVersion']='delivery-visual-20261116-v1';raw['reviewStages']={'interaction':True,'independentVisual':True,'evidenceSynthesis':True,'humanAnswersProvided':False}
  normalize_report_metadata(raw)
  save('review.json',raw)
  save('progress.json',{'phase':'completed','message':'报告已生成并通过校验。'})
  status.update(status='draft_returned',error=None,final=final,resumedAt=datetime.now(timezone.utc).isoformat(),resumeUsage=response.get('usage',{}));save('status.json',status)
  (folder/'report-resumed.md').write_text('# 模型评审结果续接\n\n复用原任务全部操作与截图，未重新操作。原始草稿和校验失败状态已保留。\n\n'+json.dumps(raw,ensure_ascii=False,indent=2),encoding='utf-8')
  print('续接成功：评分校验通过；',len(raw['issues']),'条具体Critic；原动作保留。',flush=True);return
 status.update(status='result_retry_failed',error='报告整理尚未成功；动作与截图已保留，可稍后继续生成结果。');save('status.json',status)
 save('progress.json',{'phase':'failed','message':status['error']})
 raise RuntimeError(status['error'])
if __name__=='__main__':main()
