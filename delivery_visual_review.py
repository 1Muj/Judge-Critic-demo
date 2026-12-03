"""Independent screenshot review and evidence-based synthesis for delivery critiques."""
import base64,hashlib,json,struct
from pathlib import Path
from review_contract import PROMPT,RUBRIC_VERSION,TAXONOMY,validate_generated_review,normalize_report_metadata,runtime_evidence
METHOD_VERSION='delivery-visual-20261116-v1'
# General categories abstracted from the supplied 92 human critiques.
# No case-specific human score, observation, or expected answer is supplied.
DELIVERY_FOCUS='''【交付复核关注点】
从页面真实表现检查可执行的交付问题：
- 信息和组件的视觉层级：主次信息、关键数值、状态、主操作能否快速区分。
- 单个元素的字体、对比、尺寸、边框及不同状态的样式是否适宜；多个元素之间的对齐、间距、分组、顺序属于S4。
- 实际可见的长文字、多字段、密集卡片、不同数据和选中/不可用/错误状态是否造成截断、重叠、挤压或歧义；未出现的状态只能记为未覆盖，不能假设有问题。
- 桌面和手机分别检查：关键内容、金额、状态及操作入口是否完整可见，是否需要不合理的横向移动，长列表与筛选/详情/返回的关联是否清楚。
- 配色和风格是否符合产品与场景；没有明确品牌要求时，不因“缺少品牌感”主观扣分。默认控件本身不是缺陷，必须指出实际层级、辨识、可读性或一致性问题。
- 名称、数值与状态含义有无矛盾；入口是否明确，操作是否按规则执行，结果反馈和返回后的任务上下文是否对应。
每条写清“哪个页面/状态、哪个对象、实际现象、任务影响、可执行改法”，避免泛泛的“优化布局/提升美观”。独立问题分别写，同一根因同一对象不换词重复。无条目配额、不强迫严重问题，也不无证据提高或压低分数。'''

DELIVERY_FOCUS += '\n视觉证据规则：runtime-N若对应实际附带的操作截图，可以用于S3/S5，不能仅因ID不是screenshot开头就撤回评论；只有动作文字的runtime不能作为视觉证据。S4应结合初始双端截图与相同操作状态的双端补拍，逐一说明覆盖页面，不能从首页适配推断答题页、详情页也适配。\n'

DELIVERY_FOCUS += '\n【本批真人交付评论归纳：关注方向，不是当前案例答案】\n优先查看桌面与手机的导航、搜索/排序/筛选、内容卡片、详情、清单/收藏入口之间的层级和组织。检查图标与文字的相对尺寸、控件内图标安全边距、顶部与板块之间的间距、标签换行后的顶端/基线对齐、筛选板块是否挤占首屏、卡片是否过高、窄屏是否只是压缩桌面结构造成竖排/遮挡。检查主操作入口是否被放在弱关联区域，或与标签、信息色块难以区分。\n根据原始需求识别重复信息及无必要的新模块，并说明它们对任务与信息负担的影响；不是所有未要求的合理补充都算缺陷。对于收藏、选中等操作，主动采集连续帧观察接收与状态反馈，必要时等待后再次截图；没有时间证据不能断言响应慢。\n细小但实际可见的样式/布局问题也可报告：不影响功能时如实说明影响仅为视觉层级、整齐度或辨识成本，并按轻微判断，不必编造严重任务后果。判断依据须说明位置、视口、状态和现象。设计建议具体但不要臆造像素测量。原始人工标签可能与最新维度不同，始终依核心判断对象归类，不追求标签表面相同。\n'

def text_output(response):
 return '\n'.join(c.get('text','') for x in response.get('output',[]) if x.get('type')=='message' for c in x.get('content',[]) if c.get('type')=='output_text')
def parse(text):return json.loads(text.strip().removeprefix('```json').removeprefix('```').removesuffix('```').strip())

def run_visual_review(out,context,logs,sequences,interaction_draft,model,request,save):
 out=Path(out)
 evidence=[{'id':'screenshot-desktop','kind':'screenshot'},{'id':'screenshot-mobile','kind':'screenshot'}]+runtime_evidence(logs,out)+sequences
 if context.get('requirement'):evidence.append({'id':'requirement','kind':'requirement'})
 images=[('screenshot-desktop','desktop.png'),('screenshot-mobile','mobile.png')]
 # Prefer a variety of actual visual states, bounded so the request stays reviewable.
 candidates=[('runtime-'+str(x['step']),x['after']) for x in logs if x.get('after') and (out/x['after']).is_file()]
 unique=[];seen=set()
 for ref,name in candidates:
  digest=hashlib.sha256((out/name).read_bytes()).hexdigest()
  if digest not in seen:seen.add(digest);unique.append((ref,name))
 if len(unique)>10:unique=[unique[round(i*(len(unique)-3)/7)] for i in range(8)]+unique[-2:]
 images+=unique
 content=[];sizes={}
 for ref,name in images:
  if not (out/name).is_file():continue
  raw=(out/name).read_bytes();w,h=struct.unpack('>II',raw[16:24]);sizes[ref]={'width':w,'height':h}
  content.extend([{'type':'input_text','text':f'实际截图 {ref}，尺寸 {w}×{h}；标注坐标只能按本图尺寸。'},{'type':'input_image','image_url':'data:image/png;base64,'+base64.b64encode(raw).decode()}])
 visual_prompt=('你负责独立的视觉交付检查，这是与交互评审分开的新请求，不提供上一轮Critic。逐项检查S1–S5：先看桌面，再看手机，再看实际操作后不同状态截图。'+DELIVERY_FOCUS+'\n'+PROMPT+
  '\n本轮只对S1–S5给出视觉证据支持的分数及具体Critic；D1–D5分数一律null，理由写“本轮专门检查非交互视觉表现，交互结论由实际操作评审提供”，不要在本轮臆测交互缺陷。仍返回完整十维格式。原始需求：'+(context.get('requirement') or '未提供；必要需求按页面用途推断并标明假设。')+'\n截图尺寸：'+json.dumps(sizes,ensure_ascii=False)+'\n证据目录：'+json.dumps(evidence,ensure_ascii=False))
 save('visual-review-input.json',{'methodVersion':METHOD_VERSION,'rubricVersion':RUBRIC_VERSION,'prompt':visual_prompt,'images':[{'evidenceId':r,'file':n} for r,n in images],'interactionDraftProvided':False})
 save('progress.json',{'phase':'visual-review','message':'独立视觉检查：逐项审查桌面、手机和已操作状态，重点检查S1–S5。'})
 visual=None;visual_error=None
 for attempt in range(1,3):
  attempt_prompt=visual_prompt+('\n上一输出校验问题：'+str(visual_error)+'；据真实截图修正，不虚构。' if visual_error else '')
  response=request({'model':model,'input':[{'role':'user','content':[{'type':'input_text','text':attempt_prompt}]+content}],'max_output_tokens':10000});save('visual-review-response-'+str(attempt)+'.json',response)
  try:visual=parse(text_output(response));validate_generated_review(visual,evidence);break
  except (ValueError,TypeError,KeyError) as exc:visual_error=str(exc);visual=None;save('visual-review-error-'+str(attempt)+'.json',{'error':visual_error})
 if visual is None:raise ValueError('独立视觉轮未通过校验：'+str(visual_error))
 if any(i['dimensionId'] not in ('S1','S2','S3','S4','S5') for i in visual['issues']):raise ValueError('视觉轮输出了未授权的交互问题')
 save('visual-review.json',visual)
 merge_prompt=('合并真实交互评审和独立视觉检查，形成同一页面完整最终报告。两份都是模型草稿，不是人工答案。'+DELIVERY_FOCUS+'\n'+PROMPT+
  '\n核对两个草稿与已附截图、真实动作证据：保留有证据的独立交付问题，语义相同且对象相同的条目去重；不能因为数量多而删掉不同问题，也不能为了更像人工标注而编造。若删除或合并候选，额外用mergeAudit字符串数组说明理由。S1–S5结合独立视觉轮复核；D1–D5只据实际动作与原评审已引用的连续帧，不凭静态图片新增动效结论。未覆盖项明确标明。返回完整十维JSON，coverage和limitations也保留。'+
  '\n原始需求：'+(context.get('requirement') or '未提供')+'\n交互草稿：'+interaction_draft+'\n视觉草稿：'+json.dumps(visual,ensure_ascii=False)+'\n动作：'+json.dumps(logs,ensure_ascii=False)+'\n证据目录：'+json.dumps(evidence,ensure_ascii=False))
 save('visual-merge-input.json',{'methodVersion':METHOD_VERSION,'prompt':merge_prompt,'rubricVersion':RUBRIC_VERSION});save('progress.json',{'phase':'synthesizing','message':'正在合并交互与视觉发现、核对证据并去重。'})
 last_error=None
 for attempt in range(1,3):
  prompt=merge_prompt+ ('\n上一输出校验错误：'+str(last_error)+'，据真实证据修正，不要编造。' if last_error else '')
  result=request({'model':model,'input':[{'role':'user','content':[{'type':'input_text','text':prompt}]+content}],'max_output_tokens':12000});save('visual-merge-response-'+str(attempt)+'.json',result)
  try:
   merged=parse(text_output(result));validate_generated_review(merged,evidence);normalize_report_metadata(merged);merged['reviewMethodVersion']=METHOD_VERSION
   merged['reviewStages']={'interaction':True,'independentVisual':True,'evidenceSynthesis':True,'humanAnswersProvided':False,'guidanceSource':'ui_samples_1112_20通用主题','purpose':'development-comparison'};save('visual-merged-review.json',merged);return json.dumps(merged,ensure_ascii=False)
  except (ValueError,TypeError,KeyError) as exc:last_error=str(exc);save('visual-merge-error-'+str(attempt)+'.json',{'error':last_error})
 raise ValueError('视觉合并未通过校验：'+str(last_error))
