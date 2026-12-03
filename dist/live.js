// Real asynchronous browser reviews and explicitly labelled recorded runs.
const liveState={job:null,epoch:null,poll:null,applied:null,view:'page',image:null,configured:false,follow:true,workflow:null,judgeModel:null,criticModel:null,criticSkill:null,harness:false};
const actionLabels={click:'点击',type:'输入',keypress:'按键',scroll:'滚动',reload:'刷新',wait:'等待',screenshot:'截图',back:'返回上一页',observe_transition:'观察页面过渡'};
// Intent describes what the model planned; it is not a verified outcome.
function actionDescription(x){
 const v=x.input||{};if(typeof v.intent==='string'&&v.intent.trim())return v.intent.trim();
 switch(v.action){
 case 'click':return '点击页面位置（历史记录未注明目标）';
 case 'scroll':return Number(v.deltaY??500)===0?'滚动距离为零':Number(v.deltaY??500)>0?'向下滚动查看页面内容':'向上滚动查看页面内容';
 case 'type':return '在当前输入位置填写文本';
 case 'keypress':return ({Enter:'按回车键',Escape:'按退出键',Tab:'切换到下一个控件','Shift+Tab':'切换到上一个控件','Meta+a':'选中全部文本',Backspace:'删除前一个字符',End:'按 End 键',Home:'按 Home 键'})[v.keys]||'执行键盘操作';
 case 'reload':return '刷新页面';case 'back':return '返回上一页';case 'wait':return '等待页面响应';case 'screenshot':return '查看当前页面截图';case 'observe_transition':return '观察页面变化与过渡';default:return '执行页面操作';
 }
}
function actionParameters(x){
 const v=x.input||{};const parts=['操作类型：'+(actionLabels[v.action]||v.action||'未知')];
 if(v.action==='click'){if(Number.isFinite(v.x)&&Number.isFinite(v.y))parts.push(`截图坐标：(${v.x}, ${v.y})，相对于 ${v.viewport?.width||1024} × ${v.viewport?.height||768} 操作视口`);else if(v.elementId)parts.push('Judge 可见控件标识：'+v.elementId);}
 if(v.action==='scroll'){const raw=Number(v.deltaY??500);parts.push(`滚动方向：${raw>0?'向下':raw<0?'向上':'无位移'}；请求距离：${Math.abs(raw)} px；执行距离：${Math.abs(Math.max(-1500,Math.min(1500,raw)))} px`)}
 if(v.text!==undefined)parts.push('输入内容：'+v.text);if(v.keys)parts.push('按键：'+v.keys);
 if(v.captureTransition)parts.push('采集操作前后连续帧');
 if(v.intent)parts.push('说明来源：模型操作意图，实际目标和结果请核对截图');
 else parts.push('说明来源：操作参数；历史记录未提供目标名称');
 parts.push(x.success?'执行状态：工具已执行，不代表任务一定成功':'执行状态：未完成');if(x.error)parts.push('错误：'+x.error);if(/urlAfter[^\n]*about:blank/.test(x.execution||''))parts.push('注意：此步浏览器已进入 about:blank 空白页，不能据此判断原页面的功能。');
 return parts.map(t=>`<p>${esc(t)}</p>`).join('');
}
function liveExport(){return liveState.job?JSON.parse(JSON.stringify(liveState.job)):null}
window.liveExport=liveExport;
function showLiveView(view){
 liveState.view=view;const agent=view==='agent'&&!!liveState.image;
 $('agentFrame').hidden=!agent;$('previewStage').hidden=agent;$('imageEmpty').hidden=agent||mode!=='image'||imageReady;
 $('showPageView').classList.toggle('active',!agent);$('showAgentView').classList.toggle('active',agent);
 if(agent){$('agentFrameImage').src=liveState.image;document.querySelector('.preview-scroll').scrollTo({top:0,left:0,behavior:'instant'})}else fitPreview();
}
function liveFrame(image,caption){if(!image)return;if($('modelRegionOverlay'))$('modelRegionOverlay').hidden=true;liveState.image=image;$('showAgentView').disabled=false;$('agentFrameCaption').textContent=caption;$('agentFrameNote').textContent=liveState.job?.recorded?'历史真实试跑截图 · 不是当前页面的现场执行':'独立浏览器运行截图 · 与左侧原始页面预览分别展示';showLiveView('agent')}
function resetLiveReview(){
 clearTimeout(liveState.poll);liveState.epoch=null;liveState.applied=null;try{sessionStorage.removeItem('critic-active-run')}catch{}
 // An active job may continue on the backend; never attach its result to a different input.
 if(liveState.job?.state!=='running')liveState.job=null;
 $('agentPanel').hidden=true;window.renderRoleWorkspace?.();$('liveScoreNote').hidden=true;liveState.image=null;$('showAgentView').disabled=true;showLiveView('page');
}
window.resetLiveReview=resetLiveReview;
async function api(path,body){let r;try{r=await fetch(path,{method:body===undefined?'GET':'POST',headers:body===undefined?{}:{'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)})}catch{throw Error('本地评审服务连接失败，请先启动项目包中的启动脚本')}if(!r.headers.get('Content-Type')?.includes('application/json'))throw Error('未连接本地评审服务，请打开 http://127.0.0.1:8766/');const d=await r.json();if(!r.ok)throw Error(d.error||'评审请求失败');return d}
function renderJudgeStage(j){window.renderJudgeWorkspace?.(j)}

function renderLive(){
 const j=liveState.job;if(!j)return;$('agentPanel').hidden=false;renderJudgeStage(j);
 $('agentTitle').textContent='任务验证与操作记录';$('agentBadge').textContent=j.recorded?'历史真实试跑回放':j.state==='running'?'现场运行中':j.state==='completed'?'现场运行已结束':j.state==='cancelled'?'已停止':'运行未完成';
 $('agentBadge').className=j.recorded?'recorded':'live';
 $('agentProgress').textContent=`${j.model} · ${j.actions.length} 个已记录动作 · ${j.mode}${j.recorded&&j.startedAt?' · '+new Date(j.startedAt).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'}):''}${j.progressMessage?' · '+j.progressMessage:''}${j.error?' · '+j.error:''}${j.contextInvalid?' · 无效记录：任务与页面不符，请重新评审':''}`;
 $('agentResume').hidden=j.recorded||!j.canResume;$('agentStop').hidden=j.recorded||j.state!=='running';$('agentStart').disabled=!liveState.configured||j.state==='running';
 const note=$('liveScoreNote');note.hidden=j.recorded||j.state==='completed';note.textContent=j.state==='running'?'本次评审进行中，评分尚未更新；已有评分为上一版初稿。':'本次未生成新的有效评分；已有评分仍为上一版初稿。';
 const coverage=j.coverage||[];const verified=coverage.filter(x=>x.verified===true).length;
 $('agentCoverage').innerHTML=coverage.length?`<p class="coverage-summary">本次覆盖：${verified}/${coverage.length} 项有已验证结果，其余为未验证。</p><div class="coverage-items">${coverage.map(x=>`<div class="coverage-item ${x.verified===true?'verified':''}"><strong>${x.verified===true?'已验证':'未验证'} · ${esc(x.task)}</strong><p>${esc(x.result)}</p></div>`).join('')}</div>`:`<p class="coverage-summary">${j.state==='running'?'正在观察页面并执行操作，完成后展示覆盖情况。':'尚未形成可验证的任务结果。'}</p>`;
 $('agentSequences').innerHTML=(j.sequences||[]).map(seq=>`<div class="sequence-block"><strong>连续帧证据 ${esc(seq.id)} · 操作第${seq.step}步</strong><div class="sequence-frames">${seq.frames.map((f,n)=>`<button type="button" data-sequence="${esc(seq.id)}" data-frame="${n}"><img src="${esc(f.image)}" alt="${esc(seq.id)} 第${n+1}帧"><span>${f.offsetMs} ms</span></button>`).join('')}</div></div>`).join('');
 const audits=j.review?.evidenceAudit||j.evidenceAudit||[];
 $('agentLimits').innerHTML=[...(j.review?.executorFacts||[]),...(j.limitations||[]),...audits.map(x=>x.dimensionId+'：'+(x.reason||''))].map(x=>`<p>${esc(x)}</p>`).join('');
 $('agentTimeline').innerHTML=j.actions.map((x,n)=>`<div class="action-entry"><div class="action-entry-head"><span class="action-step">${String(x.step).padStart(2,'0')}</span><strong>${esc(actionDescription(x))}</strong><span class="action-status">${x.success?'已执行':'未完成'}</span><button type="button" data-live-step="${n}">查看截图 ↗</button></div><details class="action-parameters"><summary>操作详情</summary>${actionParameters(x)}</details></div>`).join('');
}
function applyLiveReview(){
 const j=liveState.job;if(!j?.review||liveState.applied===j.id||liveState.epoch!==caseEpoch)return;
 if(j.contextInvalid){toast('此记录的交互目标与页面不符，结果已隔离，请重新评审');return;}
 const draft={...j.review,inputId:reviewState.inputId,reviewId:j.id};
 validateModelDraft(draft,reviewState.inputId);applyModelDraft(draft,j.recorded?'历史真实试跑回放（非现场生成）':'真实浏览器操作后的模型初稿');liveState.applied=j.id;
}
async function pollLive(){
 const id=liveState.job?.id;if(!id||liveState.job.recorded)return;
 try{const j=await api('/api/runs/'+id);if(liveState.job?.id!==id)return;liveState.job=j;
  if(liveState.epoch===caseEpoch){renderLive();if(j.latestImage&&liveState.follow)liveFrame(j.latestImage,`当前已记录 ${j.actions.length} 步 · 最新操作截图`);if(j.state==='completed')applyLiveReview()}
  refreshHistory();
  if(j.state==='running')liveState.poll=setTimeout(pollLive,1800);
  else if(liveState.epoch!==caseEpoch)toast('上一输入的交互评审已结束，结果未应用到当前页面');
 }catch(e){$('agentProgress').textContent='进度连接中断：'+e.message+'。可稍后刷新进度。';liveState.poll=setTimeout(pollLive,5000)}
}
$('agentStart').onclick=()=>{
 if(mode!=='html')return toast('真实交互需要可运行的HTML；截图只能评审视觉表现');
 if(!liveState.configured)return toast('请启动本地演示服务后再运行');
 if(liveState.workflow==='judge-critic')modal('启动 Judge → Critic 评审',`<div class="guide-content"><p>评审对象：${esc(currentName)}。</p><p><b>第一阶段 Judge：</b>${esc(liveState.judgeModel)} 用工具驱动的方式探索页面：每步带着当前截图操作，需要时按需检索源码，形成任务验证与十维判断。</p><p><b>第二阶段 Critic：</b>${esc(liveState.criticModel)} 复用真实截图与操作证据核对判断，生成具体评论${liveState.criticSkill?`，并由 ${esc(liveState.criticSkill)} 补充设计师角度的优点与问题`:''}。</p><p>两个阶段会使用模型 API 额度。Judge 与 Critic 的结果分别保存，可在评审历史恢复。</p><button class="button primary" id="confirmAgentStart">开始 Judge → Critic 评审</button></div>`);
 else modal('启动真实交互评审',`<div class="guide-content"><p>评审对象：${esc(currentName)}。将把需求、页面截图及操作记录发送给 ${esc('GPT-6.1 Sol')}，模型调用会使用你的 API 额度。</p><p><b>本次交互目标：</b>${esc($('agentTask').value.trim()||'根据当前页面用途探索主要操作')}</p><p>本次使用新的独立浏览器运行HTML。模型可点击、输入、滚动和刷新，最多16轮；完成后返回十维评分初稿和任务覆盖。</p><p>未执行成功的任务不作为UI缺陷。S1由模型结合需求或推断用途判断；会主动检查页面／视图间的任务接续，并采集部分内容变化的连续帧。证据不足时才待评估。</p><button class="button primary" id="confirmAgentStart">开始现场评审</button></div>`);
 $('confirmAgentStart').onclick=async()=>{$('modal').close();$('agentStart').disabled=true;
 try{const task=$('agentTask').value.trim()||(currentName.includes('错题本')?'错题本：尝试空白保存；输入一条明确标为GPT演示测试的完整错题并保存；尝试筛选匹配与恢复；刷新确认保存状态。不删除记录。':'探索页面主要输入、提交、切换和反馈；优先测试空输入或无结果状态，不删除数据。');
 const j=await api('/api/runs',{inputId:reviewState.inputId,html:currentHtml,name:currentName,fileName:window.currentFileName?.()||'',requirement:$('generationPrompt').value,task});clearTimeout(liveState.poll);liveState.job=j;liveState.epoch=caseEpoch;liveState.applied=null;liveState.follow=true;try{sessionStorage.setItem('critic-active-run',j.id)}catch{}renderLive();$('agentDetails').open=false;rememberRun(j.id);refreshHistory();window.showReviewRole?.('judge');pollLive();
 }catch(e){toast(e.message);$('agentStart').disabled=false}};
};
$('agentStop').onclick=async()=>{try{liveState.job=await api('/api/runs/'+liveState.job.id+'/cancel',{});clearTimeout(liveState.poll);renderLive()}catch(e){toast(e.message)}};
$('agentReplay').onclick=async()=>{
 if(liveState.job?.state==='running')return toast('请先完成或停止当前评审，再回看历史试跑');
 try{const data=window.embeddedLiveReplay||await fetch('assets/recorded-notebook.json').then(r=>r.json());await loadCase('notebook');liveState.job=JSON.parse(JSON.stringify(data));liveState.epoch=caseEpoch;liveState.applied=null;liveState.follow=true;renderLive();applyLiveReview();$('agentDetails').open=false;liveFrame(liveState.job.latestImage,`历史试跑 · 第${liveState.job.actions.at(-1)?.step||0}步截图`);window.revealWorkspaceSection?.($('agentPanel'));$('agentPanel').scrollIntoView({block:'start',behavior:'smooth'})}catch(e){toast('历史记录读取失败：'+e.message)}
};
function openActionScreenshot(image,title,before=null,parameters=''){
 if(!image)return toast('这一步的截图尚未保存，请稍后再试');
 liveState.follow=false;liveFrame(image,title);
 modal(title,`${parameters?'<details class="action-parameters"><summary>操作详情</summary>'+parameters+'</details>':''}<div class="action-shot-toolbar"><span id="actionShotStatus" role="status">正在加载截图…</span>${before?'<button type="button" id="actionShotBefore">操作前</button>':''}<button type="button" id="actionShotAfter" class="active">操作后</button><a href="${esc(image)}" target="_blank" rel="noopener">新标签查看原图 ↗</a></div><img id="actionShotImage" class="action-shot-image" alt="${esc(title)}"><p class="action-shot-note">${liveState.job?.recorded?'历史真实试跑截图':'本次实际操作截图'}。截图记录页面可见状态，不表示任务一定成功。</p>`);
 const img=$('actionShotImage');img.onload=()=>{$('actionShotStatus').textContent='截图已加载'};img.onerror=()=>{$('actionShotStatus').textContent='截图加载失败，请确认本地服务仍在运行，或在新标签中查看';};img.src=image;
 const switchTo=(url,b)=>{$('actionShotStatus').textContent='正在加载截图…';img.src=url;$('actionShotBefore')?.classList.toggle('active',b);$('actionShotAfter').classList.toggle('active',!b)};
 if(before)$('actionShotBefore').onclick=()=>switchTo(before,true);$('actionShotAfter').onclick=()=>switchTo(image,false);
}
$('agentSequences').onclick=e=>{const b=e.target.closest('[data-sequence]');if(!b)return;const seq=liveState.job.sequences.find(x=>x.id===b.dataset.sequence);const f=seq?.frames[Number(b.dataset.frame)];if(f)openActionScreenshot(f.image,`${seq.id} · ${f.offsetMs} ms`)};
$('agentTimeline').onclick=e=>{const b=e.target.closest('[data-live-step]');if(!b)return;const x=liveState.job.actions[Number(b.dataset.liveStep)];openActionScreenshot(x.image,`第${x.step}步 · ${actionDescription(x)} · ${x.success?'已执行':'未完成'}`,x.before,actionParameters(x))};
$('agentExport').onclick=()=>{if(liveState.job)download('critic-browser-review.json',JSON.stringify(liveExport(),null,2),'application/json')};
$('showPageView').onclick=()=>{liveState.follow=false;showLiveView('page')};$('showAgentView').onclick=()=>{liveState.follow=true;showLiveView('agent')};
function showModelRegion(i){
 const r=i?.region;if(!r)return false;
 let image;if(/^runtime-\d+$/.test(r.evidenceId))image=liveState.job?.actions.find(x=>x.step===Number(r.evidenceId.split('-')[1]))?.image;
 else if(r.evidenceId==='screenshot-desktop')image=liveState.job?.screenshots?.desktop||reviewState.screenshots.desktop?.dataUrl;
 else if(r.evidenceId==='screenshot-mobile')image=liveState.job?.screenshots?.mobile||reviewState.screenshots.mobile?.dataUrl;
 if(!image&&r.evidenceId==='screenshot-primary'&&mode==='image')image=$('screen').src;
 if(!image)return false;
 liveState.follow=false;liveFrame(image,`问题范围 · ${r.label||i.title}`);
 if(!liveState.job)$('agentFrameNote').textContent='模型基于提供的截图框选，仍需人工复核。';
 const box=$('modelRegionOverlay');box.hidden=false;box.style.left=(100*r.x/r.imageWidth)+'%';box.style.top=(100*r.y/r.imageHeight)+'%';box.style.width=(100*r.width/r.imageWidth)+'%';box.style.height=(100*r.height/r.imageHeight)+'%';box.textContent='';box.setAttribute('aria-label',r.label||'问题范围');box.title=r.label||'问题范围';return true;
}
window.showLiveIssue=i=>{
 if(!i?.modelReviewId)return false;
 if(showModelRegion(i))return true;
 const id=i.evidenceIds?.find(x=>/^runtime-\d+$/.test(x));
 if(id&&liveState.job){const x=liveState.job.actions.find(x=>x.step===Number(id.split('-')[1]));if(x?.image){liveFrame(x.image,`问题证据 · 第${x.step}步操作截图`);return true;}}
 else{const view=i.evidenceIds?.includes('screenshot-mobile')?'mobile':'desktop';const image=liveState.job?.screenshots?.[view];if(image){liveFrame(image,`问题视觉证据 · ${view==='mobile'?'手机':'桌面'}截图`);return true;}}
 return false;
};

async function checkLiveService(){
 if(location.protocol==='file:'){
  $('agentConnection').textContent='正在连接本机评审服务…';$('agentStart').disabled=true;
  try{const r=await fetch('http://127.0.0.1:8766/api/status.json',{credentials:'omit',signal:AbortSignal.timeout(1800)});const s=await r.json();if(s.appId==='critic-demo-local'&&s.liveConfigured){location.replace('http://127.0.0.1:8766/?from=html');return}}catch{}
  $('agentConnection').textContent='本机服务未连接 · 可先回看历史记录';return
 }
 try{const s=await api('/api/status.json');liveState.configured=!!s.liveConfigured;liveState.workflow=s.workflow;liveState.judgeModel=s.judgeModel;liveState.criticModel=s.model;liveState.criticSkill=s.criticSkill||null;liveState.harness=!!s.harness;$('agentStart').textContent=s.workflow==='judge-critic'?'▶ 开始 Judge → Critic 评审':'▶ 开始真实评审';if(s.workflow==='judge-critic'){if(reviewState.endpoint==='/api/critic')reviewState.endpoint='/api/critic-only';$('agentTask').closest('details').hidden=true;}$('agentConnection').textContent=s.liveConfigured?(s.workflow==='judge-critic'?'已连接':'已连接'):(s.liveUnavailableReason||'本地服务尚未配置GPT密钥');$('agentStart').disabled=!s.liveConfigured;if(s.appId==='critic-demo-local'){$('agentLocal').hidden=true;let resume=new URLSearchParams(location.search).get('resume');try{resume=resume||sessionStorage.getItem('critic-active-run')||localStorage.getItem('critic-last-run')}catch{}if(resume&&/^[a-f0-9]{32}$/.test(resume)){try{await restoreLiveRun(resume)}catch(e){$('historyNotice').textContent='任务恢复失败：'+e.message}}}}catch{$('agentConnection').textContent='当前为静态展示 · 现场运行请启动本地服务';$('agentStart').disabled=true}
}
async function restoreLiveRun(id){
 const j=await api('/api/runs/'+id);let saved=null;try{saved=await api('/api/runs/'+id+'/input')}catch{}
 if(saved?.context&&saved.context.name?.includes('生活选物商店')&&saved.context.task?.includes('错题'))j.contextInvalid=true;
 if(saved?.html){
  window.resetModelReview?.();++caseEpoch;mode='html';imageReady=false;runtimeIssues=[];currentName=j.name;source='已保存评审输入 · '+new Date(j.startedAt).toLocaleString('zh-CN');
  $('htmlMode').classList.add('active');$('imageMode').classList.remove('active');$('preview').hidden=false;$('screen').hidden=true;$('canvas').hidden=false;$('imageEmpty').hidden=true;document.querySelectorAll('.case').forEach(x=>x.classList.remove('selected'));mount(saved.html,true);updateMeta();$('generationPrompt').value=saved.context?.requirement||'';$('agentTask').value=saved.context?.task||'';
 }else{
  const key=j.name==='生活选物商店'?'shop':Object.keys(exampleCases).find(k=>exampleCases[k].title===j.name);
  if(key)await loadCase(key);
  else{window.resetModelReview?.();++caseEpoch;currentName=j.name;source='历史评审（原HTML未保留）';mount('<p>该旧任务未保留HTML，可查看已保存的模型截图与结果。</p>');updateMeta()}
 }
 liveState.job=j;liveState.epoch=caseEpoch;liveState.applied=null;liveState.follow=false;rememberRun(id);renderLive();$('agentDetails').open=j.state!=='completed';
 if(j.latestImage)liveFrame(j.latestImage,`历史任务 · 最新第${j.actions.length}步截图`);
 if(j.state==='completed')applyLiveReview();else if(j.state==='running')pollLive();
}
function rememberRun(id){try{sessionStorage.setItem('critic-active-run',id);localStorage.setItem('critic-last-run',id)}catch{}const url=new URL(location.href);url.searchParams.set('resume',id);history.replaceState(null,'',url)}
const historyLabels={completed:'已完成',running:'运行中',failed:'未完成',cancelled:'已停止'};
function historyErrorLabel(error){if(/校验|协议/.test(error))return '最终报告尚未通过校验，可继续生成结果。';if(/TimeoutExpired|浏览器命令/.test(error))return '本地浏览器启动或操作超时；原任务记录已保留。';if(/TimeoutError|timed out|连接|超时/.test(error))return '模型连接中断或超时；已有证据可继续使用。';return '任务未完成，已保存的记录仍可查看。'}
let historyRunGroups=new Map();
function groupHistoryRuns(runs){
 const groups=new Map();
 for(const r of runs){
  if(r.archived)continue;
  if(!r.actionCount&&r.criticCount===null&&r.state!=='running'&&(!r.hasInput||r.name==='已保存评审'))continue;
  const key=r.uiKey||r.name.replace(/\s/g,'');
  if(!groups.has(key))groups.set(key,[]);groups.get(key).push(r);
 }
 return [...groups.values()].map(items=>{
  items.sort((a,b)=>String(b.startedAt).localeCompare(String(a.startedAt)));
  const latest=items[0],current=items.find(r=>r.state==='running')||items.find(r=>r.state==='completed'&&!r.contextInvalid)||latest;
  return {key:current.id,items,current,latest};
 }).sort((a,b)=>String(b.latest.startedAt).localeCompare(String(a.latest.startedAt)));
}
function historyRunButtons(r){return `<button data-history-open="${r.id}">${r.contextInvalid?'查看无效记录':r.state==='completed'?'查看结果':'查看进度'}</button>${r.canResume&&!r.contextInvalid?`<button data-history-resume="${r.id}">继续生成结果</button>`:''}${r.state!=='running'&&r.hasInput&&!r.contextInvalid?`<button data-history-restart="${r.id}">重新评审</button>`:''}`}
function showPreviousRuns(key){
 const g=historyRunGroups.get(key);if(!g)return;
 modal(g.current.name+' · 评审批次',`<p>同一个页面的不同版本和历史批次保存在这里。选择 V1、V2 或带 Skill 的结果后，可分别查看 Judge 评估与 Critic 建议。</p><div id="previousRunList">${g.items.map(r=>`<div class="history-past-item"><p><strong>${esc(r.name)}</strong></p><p>${esc(new Date(r.startedAt).toLocaleString('zh-CN'))} · ${r.contextInvalid?'无效：目标与页面不符':historyLabels[r.state]||r.state} · ${r.actionCount} 步${r.criticCount!==null?' · '+r.criticCount+' 条 Critic':''}</p>${historyRunButtons(r)}</div>`).join('')}</div>`);
 $('previousRunList').onclick=historyClick;
}
async function historyClick(e){
 const more=e.target.closest('[data-history-previous]');if(more){showPreviousRuns(more.dataset.historyPrevious);return;}
 const open=e.target.closest('[data-history-open]'),resume=e.target.closest('[data-history-resume]'),restart=e.target.closest('[data-history-restart]');
 try{if(open){$('modal').close();await restoreLiveRun(open.dataset.historyOpen);if(window.revealRestoredReview)window.revealRestoredReview();else{window.revealWorkspaceSection?.($('agentPanel'));$('agentPanel').scrollIntoView({block:'start',behavior:'smooth'})}}else if(resume)requestResume(resume.dataset.historyResume);else if(restart){$('modal').close();await restoreLiveRun(restart.dataset.historyRestart);window.revealWorkspaceSection?.($('agentStart'));$('agentStart').click()}}catch(err){toast('评审载入失败：'+err.message)}
}
async function refreshHistory(){
 if(location.protocol==='file:')return;
 try{const d=await api('/api/runs');const groups=groupHistoryRuns(d.runs);historyRunGroups=new Map(groups.map(g=>[g.key,g]));$('historyCount').textContent=groups.length+' 个 UI';$('historyNotice').textContent='';
 $('historyRows').innerHTML=groups.map(g=>{const r=g.current,last=g.latest;return `<tr><td><strong>${esc(r.name)}</strong><small>更新于 ${esc(new Date(r.startedAt).toLocaleString('zh-CN'))}</small></td><td><span class="history-state ${esc(r.state)}">${r.contextInvalid?'结果无效':historyLabels[r.state]||r.state}</span>${last.id!==r.id?`<small>${last.contextInvalid?'最近一次任务配置错误':last.state==='cancelled'?'最近一次已停止':'最近一次未完成'}，保留上次有效结果。</small>`:''}${r.error?`<small>${historyErrorLabel(r.error)}</small>`:''}</td><td>${r.actionCount} 步${r.criticCount!==null?' · '+r.criticCount+' 条 Critic':''}</td><td><div class="history-actions">${historyRunButtons(r)}${g.items.length>1?`<button data-history-previous="${g.key}">以往批次</button>`:''}</div></td></tr>`}).join('')||'<tr><td colspan="4">尚无评审结果。每个 UI 的评审进度和结果会在这里更新。</td></tr>';
 }catch(e){$('historyNotice').textContent='评审列表读取失败：'+e.message+'。请点击刷新列表。'}
}
async function requestResume(id){
 const savedJob=liveState.job?.id===id?liveState.job:await api('/api/runs/'+id);
 const resumeNote=savedJob.workflow==='judge-critic'?'按 Judge → Critic 的检查点继续。已经完成的节点直接复用；尚未完成的 Judge 取证或 Critic 评论会继续运行。会使用模型 API 额度。':'复用该任务已保存的动作和截图，只调用模型整理或修正最终Critic，不重新执行浏览器操作。会使用模型API额度。';
 modal('继续生成评审结果',`<p>${resumeNote}</p><button class="button primary" id="confirmResume">继续生成结果</button>`);
 $('confirmResume').onclick=async()=>{$('modal').close();try{await api('/api/runs/'+id+'/resume',{});await restoreLiveRun(id);refreshHistory();window.revealWorkspaceSection?.($('agentPanel'));$('agentPanel').scrollIntoView({block:'start',behavior:'smooth'})}catch(e){toast(e.message);refreshHistory()}};
}
$('agentHistory').onclick=()=>{$('reviewHistory').open=true;refreshHistory();$('reviewHistory').scrollIntoView({block:'start',behavior:'smooth'})};
$('refreshHistory').onclick=refreshHistory;
$('agentResume').onclick=()=>requestResume(liveState.job.id);
$('historyRows').onclick=historyClick;

checkLiveService();refreshHistory();
setInterval(()=>{if(location.protocol!=='file:'&&!document.hidden)refreshHistory()},10000);

document.addEventListener('click',e=>{if(liveState.job?.state!=='running')return;if(e.target.closest('.case,#htmlMode,#imageMode,#upload')){e.preventDefault();e.stopImmediatePropagation();toast('当前评审正在运行，请先停止或等待完成，再切换输入');window.revealWorkspaceSection?.($('agentPanel'));$('agentPanel').scrollIntoView({block:'nearest'})}},true);
