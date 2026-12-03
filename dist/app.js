const $=id=>document.getElementById(id);const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));const dims=['交互','非交互'];

const l2RubricVersion="20261116-l2-user-detailed-v1";
const l2Dimensions=[{"id": "S1", "name": "内容功能需求", "fullName": "内容与需求一致性", "category": "非交互", "description": "需求中的信息、功能是否齐全、没有缺失、冗余或不必要的增补，且符合功能逻辑？", "rubricVersion": "20261116-l2-user-detailed-v1"}, {"id": "S2", "name": "元素语义", "fullName": "元素语义准确性", "category": "非交互", "description": "元素（文字、数值、图片、图标等）所表达的语义（对象、功能或含义）是否准确？", "rubricVersion": "20261116-l2-user-detailed-v1"}, {"id": "S3", "name": "元素样式", "fullName": "元素样式适宜性", "category": "非交互", "description": "元素样式（如字体、颜色、形状、尺寸、圆角、边框等）是否适宜？", "rubricVersion": "20261116-l2-user-detailed-v1"}, {"id": "S4", "name": "页面布局", "fullName": "信息层级与布局组织", "category": "非交互", "description": "页面中多个元素的对齐、间距、分组、顺序和信息层级是否合理，布局关系在不同屏幕尺寸下是否保持合理？", "rubricVersion": "20261116-l2-user-detailed-v1"}, {"id": "S5", "name": "配色风格", "fullName": "配色表现与风格契合", "category": "非交互", "description": "页面的配色/风格是否符合产品、品牌或使用场景的调性？", "rubricVersion": "20261116-l2-user-detailed-v1"}, {"id": "D1", "name": "操作前线索", "fullName": "交互线索与状态清晰性", "category": "交互", "description": "用户操作前，操作入口、当前状态是否容易辨认？", "rubricVersion": "20261116-l2-user-detailed-v1"}, {"id": "D2", "name": "操作中执行", "fullName": "操作设计与执行有效性", "category": "交互", "description": "当前页面内，操作方式、条件和步骤是否合理，操作能否正确完成对应功能？", "rubricVersion": "20261116-l2-user-detailed-v1"}, {"id": "D3", "name": "操作后反馈", "fullName": "操作结果反馈明确性", "category": "交互", "description": "用户操作后，系统是否通过弹窗、文字提示、状态变色等方式，清楚、准确地反馈操作是否被接收、处理情况及结果？", "rubricVersion": "20261116-l2-user-detailed-v1"}, {"id": "D4", "name": "跨页面接续", "fullName": "跨页面任务完成性", "category": "交互", "description": "用户完成跨页面任务时，信息、选择、进度或结果能否在页面之间正确接续，使任务顺利完成？", "rubricVersion": "20261116-l2-user-detailed-v1"}, {"id": "D5", "name": "动画效果", "fullName": "动效表现适宜性", "category": "交互", "description": "动画的时长、方向、幅度、节奏或过渡方式是否适宜？", "rubricVersion": "20261116-l2-user-detailed-v1"}];
const ruleDimensions={'accessible-name':'S2','image-alt':'S2','text-contrast':'S3','small-text':'S3','zoom-restricted':'S4','horizontal-overflow':'S4','target-size':'S3','placeholder-link':'D2','keyboard-entry':'D1','input-autocomplete':'D2'};
function resolveL2(value){return l2Dimensions.find(d=>d.id===value||d.name===value||`${d.id} ${d.name}`===value)}
function severityBadge(i){
 const map={'严重':'severe','中等':'moderate','轻微':'minor'};
 const cls=map[i.impactSeverity];
 if(!cls||!impactDescriptions[i.impactSeverity])return '';
 return `<span class="severity-badge severity-${cls}" title="${esc(impactDescriptions[i.impactSeverity])}">${esc(i.impactSeverity)}</span>`;
}
function classifyIssue(i){
 let d=resolveL2(i.dimensionId)||resolveL2(i.dimension);
 if(!d){let id=ruleDimensions[i.rule];if(i.rule==='accessible-name'&&!/输入|字段/.test(i.title||''))id='D1';d=resolveL2(id)||resolveL2('D2')}
 return {...i,category:d.category,dimensionId:d.id,dimension:`${d.id} ${d.name}`};
}
function matchesFilters(i){return ($('filter').value==='all'||i.category===$('filter').value)&&($('dimensionFilter').value==='all'||i.dimensionId===$('dimensionFilter').value)}
function refreshDimensionOptions(){const previous=$('dimensionFilter').value;const options=l2Dimensions.filter(d=>$('filter').value==='all'||d.category===$('filter').value);$('dimensionFilter').innerHTML='<option value="all">全部二级维度</option>'+options.map(d=>`<option value="${d.id}">${d.id} ${d.name}</option>`).join('');if(options.some(d=>d.id===previous))$('dimensionFilter').value=previous}
function selectFilteredFirst(){const n=issues.findIndex(matchesFilters);if(n>=0)selectIssue(n);else{selected=-1;clearLocation();render()}}
function renderTaxonomy(){
 $('taxonomyOverview').innerHTML=['非交互','交互'].map(category=>`<div class="taxonomy-group"><strong>${category}</strong><div>${l2Dimensions.filter(d=>d.category===category).map(d=>`<button class="taxonomy-chip ${$('dimensionFilter').value===d.id?'selected':''}" data-dimension="${d.id}" title="${esc(d.description)}">${d.id} ${d.name}<span>${scanned?issues.filter(i=>i.dimensionId===d.id).length:'—'}</span></button>`).join('')}</div></div>`).join('');
}
let drawing=false,dragStart=null,pendingRegion=null;let previewScale=1;let previewRunsScripts=false;let mode='html',issues=[],selected=-1,ready=false,scanned=false,currentName='生活选物商店',source='构造演示案例',currentHtml='',runtimeIssues=[],nonce='',caseEpoch=0,scanTimer=null,imageReady=false;
const demo=`<!doctype html><html lang="zh"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>*{box-sizing:border-box}body{margin:0;font-family:Arial,"PingFang SC",sans-serif;color:#233c35;background:#f9f8f3}nav{padding:24px 42px;display:flex;align-items:center;border-bottom:1px solid #e7e7dc;font-size:12px;gap:30px}.logo{font-family:Georgia,serif;font-size:25px;margin-right:auto}main{padding:38px 42px}.crumb{font-size:10px;color:#8a958a;margin-bottom:28px}.product{display:grid;grid-template-columns:1.1fr 1fr;gap:36px}.photo{background:#e6e7dc;min-height:300px;display:flex;align-items:center;justify-content:center;border-radius:3px;position:relative}.vase{width:115px;height:145px;border-radius:26px 26px 45px 45px;background:linear-gradient(100deg,#ad8664,#cfb599 45%,#bfa080);box-shadow:20px 24px 25px #72775230;position:relative;margin-top:45px}.vase:before{content:'';position:absolute;top:-38px;left:28px;width:60px;height:48px;border-radius:12px 12px 6px 6px;background:linear-gradient(100deg,#ad8664,#cfb599 45%,#bfa080)}.stem{position:absolute;height:135px;width:3px;background:#75846a;top:28px;left:50%;transform:rotate(18deg)}.leaf{width:66px;height:26px;position:absolute;background:#8f9f7b;border-radius:100% 0 100% 0;top:45px;left:48%;transform:rotate(-18deg)}.tag{font-size:9px;letter-spacing:2px;color:#718164}.info h1{font-size:26px;font-weight:500;margin:15px 0}.desc{color:#bdc4b8;font-size:12px;line-height:1.9}.price{font-size:24px;margin:24px 0}.small{font-size:11px;color:#7d8979}.quantity{display:flex;align-items:center;gap:18px;margin:15px 0}.tiny{width:20px;height:20px;border:1px solid #d8ded1;background:transparent;color:#46634e}.buy{border:0;background:#284f3b;color:white;padding:14px;width:100%;font-size:12px;border-radius:2px}.email{margin-top:32px;border-top:1px solid #e0e3d9;padding-top:22px;font-size:12px}input{border:1px solid #d6ddce;padding:10px;background:#fff;width:75%;margin-top:14px}.newsletter{padding:10px;border:0;background:#e4ebdf;color:#385b3b}footer{display:flex;gap:35px;padding:25px 42px;font-size:10px;border-top:1px solid #e2e5da}a{color:#6d806b}button{cursor:pointer}@media(max-width:600px){main{padding:24px}.product{grid-template-columns:1fr}.photo{min-height:240px}nav{padding:20px;gap:15px}footer{padding:22px}}</style></head><body><nav><span class="logo">mori.</span><span>日常器物</span><span>关于我们</span><span>购物袋 0</span></nav><main><div class="crumb">首页 / 日常器物 / 手作陶器</div><div class="product"><div class="photo"><div class="stem"></div><div class="leaf"></div><div class="vase"></div></div><div class="info"><span class="tag">THE EVERYDAY COLLECTION</span><h1>留一点自然，在日常里</h1><p class="desc" id="product-description">手工烧制陶瓷花器。温润的砂岩色泽，<br>让每一束花，都有安放的地方。</p><div class="price">¥ 268 <span class="small">/ 件</span></div><div class="small">数量</div><div class="quantity"><button class="tiny" aria-label="减少数量">−</button><span>1</span><button class="tiny" aria-label="增加数量">+</button></div><button class="buy">加入购物袋</button><div class="email">订阅器物与日常的来信<div><input type="email" id="subscribe-email" placeholder="输入你的邮箱"><button class="newsletter">订阅</button></div></div></div></div></main><footer><span>为日常，做一点好的设计。</span><a href="#" id="delivery-link">配送与退换</a><a href="#" id="contact-link">联系我们</a></footer></body></html>`;
function toast(t){$('toast').textContent=t;$('toast').style.display='block';clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('toast').style.display='none',3500)}
// Runs inside the isolated preview. Only measured DOM evidence is returned.
function inspector(token){
 const send=(type,payload)=>parent.postMessage({critic:token,type,...payload},'*');
 const textOf=e=>(e.innerText||e.textContent||'').trim().replace(/\s+/g,' ');
 const labelOf=e=>e===document.body?'页面整体':name(e)||e.getAttribute('placeholder')||e.getAttribute('alt')||textOf(e).slice(0,60)||e.tagName.toLowerCase();
 const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>0&&r.height>0&&s.visibility!=='hidden'&&s.display!=='none'&&(!e.checkVisibility||e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true}))};
 function selector(e){if(e.id)return '#'+CSS.escape(e.id);if(e===document.body)return 'body';const p=e.parentElement;if(!p)return e.tagName.toLowerCase();return selector(p)+' > '+e.tagName.toLowerCase()+':nth-child('+(Array.from(p.children).indexOf(e)+1)+')'}
 function color(s){const n=s.match(/[\d.]+/g)?.map(Number);return n&&n.length>=3?n:null}function lum(c){return c.slice(0,3).map(x=>{x/=255;return x<=.04045?x/12.92:((x+.055)/1.055)**2.4}).reduce((a,x,i)=>a+x*[.2126,.7152,.0722][i],0)}
 const name=e=>{const labelled=e.getAttribute('aria-labelledby')?.split(/\s+/).map(id=>document.getElementById(id)?.textContent||'').join(' ');return e.getAttribute('aria-label')?.trim()||labelled?.trim()||e.labels?.[0]?.textContent?.trim()||(/^(BUTTON|A)$/.test(e.tagName)?e.textContent?.trim():'')||e.getAttribute('title')?.trim()||(e.tagName==='INPUT'&&/submit|button/.test(e.type)?e.value:'')||e.querySelector('img')?.alt?.trim()};
 function scan(){const findings=[];const add=(e,title,dimension,severity,evidence,fix,rule)=>{
  const r=e.getBoundingClientRect(),label=labelOf(e).slice(0,80),quoted='“'+label+'”';
  const technical=evidence+'\n实现建议：'+fix;let impact='该发现需要结合实际使用场景进一步复核。';
  if(rule==='accessible-name'){
   severity='medium';
   if(/^(INPUT|TEXTAREA|SELECT)$/.test(e.tagName)){
    const hint=e.getAttribute('placeholder');
    title=hint?quoted+'输入框缺少固定的字段说明':'这个输入区域缺少明确的字段名称';
    evidence=hint?`输入框内的“${hint}”是占位提示，填写后会消失。源码检查还发现，当前没有能让读屏软件识别这个输入框的字段名称。`:'这个输入区域没有能让读屏软件识别的字段名称，需要补充明确的用途说明。';
    impact='用户填写后可能不容易确认字段用途；使用读屏软件的人也可能不知道这里应填写什么。';
    fix=`在输入区域旁边增加始终可见的${e.type==='email'?'“邮箱地址”':'字段名称'}，并将名称与输入区域关联。填写内容后，再确认名称仍然可见且能被读屏软件识别。`;
   }else{title='这个操作入口没有清楚的名称';evidence='源码检查未找到能让读屏软件识别的操作名称。仅靠一个图形，可能无法表达按钮或链接的用途。';impact='使用读屏软件的人可能不知道按下后会发生什么。';fix='补充能说明用途的名称，例如“关闭窗口”或“提交表单”；图标保持不变时，也要让读屏软件能读出这个名称。'}
  }
  if(rule==='target-size'){
   evidence=`${quoted}按钮的可点击区域只有 ${Math.round(r.width)} × ${Math.round(r.height)} 像素，操作范围较小。本次未测试用户是否实际发生误触。`;
   impact='在手机上用手指操作时，可能较难点中，或容易碰到邻近按钮。';
   fix=`扩大${quoted}按钮可点击的范围，并与相邻按钮留出间隔。图标本身可以保持原大小，修改后在手机上检查是否容易点中。`;
  }
  if(rule==='placeholder-link'){
   title=quoted+'链接还没有填入具体去向';
   evidence=`页面提供了${quoted}这个链接，但源码中没有填写具体的页面或联系方式。本次只检查链接配置，未实际点击验证。`;
   impact=`用户可能以为这里能打开${quoted}的内容，但当前配置还不能说明会去哪里。`;
   fix=`如果${quoted}需要打开新内容，就补上实际页面或联系方式；如果只在当前页弹出内容，就补上对应操作，并检查点击后是否出现预期内容。`;
  }
  if(rule==='text-contrast'){
   evidence=`${quoted}这段文字与背景颜色较接近。颜色测量结果低于本演示采用的可读性检查阈值。`;
   impact='阅读时可能需要更费力，尤其在屏幕亮度较低或观看环境较亮时。';
   fix=`加深${quoted}的文字颜色，或调整其背景色，让文字更清晰。修改后在桌面和手机预览中复查。`;
  }
  if(rule==='image-alt'){
   title='这张图片缺少给读屏用户的内容说明';evidence='源码中没有说明这张图片展示什么，也没有明确标为纯装饰图片。';impact='无法直接看到图片的用户，可能遗漏图片传达的信息。';fix='如果图片传递信息，补充简短的内容说明；如果只是装饰，明确标为装饰，让读屏软件略过。';
  }
  if(rule==='horizontal-overflow'){
   title='当前宽度下，页面内容超出了可视范围';evidence=`页面内容总宽度为 ${document.documentElement.scrollWidth} 像素，预览窗口只有 ${innerWidth} 像素，需要横向滚动才能看全。`;impact='用户可能漏看右侧内容，或需要来回拖动才能阅读和操作。';fix='找出超出页面的区域，缩小固定宽度或改成随屏幕变化的布局。切换手机预览，确认主要内容无需左右拖动即可看全。';
  }
  if(rule==='small-text'){
   title=`${quoted}文字偏小（${parseFloat(getComputedStyle(e).fontSize)} 像素）`;
   evidence=`${quoted}当前字号为 ${parseFloat(getComputedStyle(e).fontSize)} 像素，小于本演示用于提示复核的 12 像素。这是阅读体验建议，不是合格与否的判定。`;
   impact='在手机或较远的观看距离下，说明文字可能不容易看清。';
   fix=`适当放大${quoted}的字号，并检查文字是否拥挤、换行是否合理；不只把整个预览放大来替代页面修改。`;
  }
  if(rule==='zoom-restricted'){
   title='页面设置限制了用户放大内容';
   evidence='页面的显示设置声明了禁止用户缩放，或把最大放大倍数限制在初始大小。部分浏览器可能忽略这个限制，本次没有验证真机手势。';
   impact='需要放大文字的用户，在遵循这些设置的浏览器中可能无法按需要查看细节。';
   fix='移除禁止缩放及限制最大放大倍数的设置；用手机检查双指放大是否可用，放大后主要内容是否仍可阅读。';
  }
  if(rule==='keyboard-entry'){
   title=quoted+'可点击，但缺少键盘操作入口';
   evidence=`${quoted}使用了普通页面元素承接点击操作，但当前不在键盘切换的焦点顺序里，也没有原生按钮或链接的操作语义。未实际执行完整键盘流程。`;
   impact='只使用键盘的用户可能无法到达并触发这个入口。';
   fix=`把${quoted}改为原生按钮或有效链接；确需自定义时，补齐可聚焦、按回车或空格触发的行为，再用键盘走一遍。`;
  }
  if(rule==='input-autocomplete'){
   title=quoted+'未提供自动填写用途说明';
   evidence=`这是一个填写${e.type==='email'?'邮箱地址':'联系方式'}的输入框，但源码没有说明它适合自动填写哪类个人信息。`;
   impact='浏览器可能难以提供准确的自动填写，用户需要重复输入。';
   fix='为该输入框声明与用途一致的自动填写类型，并检查浏览器能否给出合适的填写建议。';
  }
  findings.push({title,dimension,severity,evidence,impact,fix,technical,selector:selector(e),rect:{x:r.x+scrollX,y:r.y+scrollY,w:r.width,h:r.height},origin:'DOM 规则',targetLabel:label,rule});
 };
 document.querySelectorAll('input:not([type=hidden]),textarea,select').forEach(e=>{if(visible(e)&&!name(e))add(e,`“${labelOf(e)}”输入控件缺少程序化标签`,'交互','high','控件没有关联 label、aria-label 或 aria-labelledby；placeholder 不替代名称。','为控件添加可见 label，通过 for 与 id 关联；辅助信息另用 aria-describedby。','accessible-name')});
 document.querySelectorAll('button,a[href],input[type=submit]').forEach(e=>{if(!visible(e))return;const r=e.getBoundingClientRect();if(!name(e))add(e,'操作入口缺少可访问名称','交互','high','按钮或链接没有可供辅助技术识别的名称。','提供说明目的的文字，或为图标按钮设置 aria-label。','accessible-name');if(e.tagName!=='A'&&!e.disabled&&(r.width<44||r.height<44))add(e,`“${labelOf(e)}”按钮的点击区域偏小`,'交互','medium',`可见尺寸 ${Math.round(r.width)} × ${Math.round(r.height)} px，低于本演示采用的触屏优化参考尺寸 44 × 44 px。这是点击区域优化建议，不代表已验证误触或判定可访问性不合格。`,'增大可点击区域，建议触屏场景达到 44 × 44 px；复核相邻目标的间距。','target-size');if(e.tagName==='A'&&/^(#|javascript:|\s*$)/i.test(e.getAttribute('href')||''))add(e,`“${labelOf(e)}”链接使用占位地址`,'交互','medium',`链接文字为“${textOf(e)}”，href=${JSON.stringify(e.getAttribute('href'))}。这是静态源码的占位地址；未证明实际功能失效。`,'为链接设置有效目标；若执行页面内动作，改用 button 并提供相应行为。','placeholder-link')});
 document.querySelectorAll('img').forEach(e=>{if(visible(e)&&!e.hasAttribute('alt'))add(e,'图片缺少替代文本声明','非交互','medium','img 未设置 alt，无法判断其语义或装饰属性。','信息图片写清内容与作用；纯装饰图片设置 alt=""。','image-alt')});
 let contrastCount=0;document.querySelectorAll('p,span,a,label,h1,h2,h3,button,div,li,small,dt,dd,time,blockquote').forEach(e=>{if(contrastCount>=15||!visible(e)||!/[\p{L}\p{N}]/u.test(e.textContent)||Array.from(e.children).some(c=>c.tagName!=='BR'))return;const s=getComputedStyle(e),fg=color(s.color);let node=e,bg;while(node){const ns=getComputedStyle(node);if(ns.backgroundImage!=='none')return;const c=color(ns.backgroundColor);if(c&&(c.length<4||c[3]===1)){bg=c;break}if(c&&c[3]>0&&c[3]<1)return;node=node.parentElement}bg=bg||[255,255,255];if(!fg||(fg.length>3&&fg[3]!==1)||s.opacity!=='1')return;const ratio=(Math.max(lum(fg),lum(bg))+.05)/(Math.min(lum(fg),lum(bg))+.05),large=parseFloat(s.fontSize)>=24||(parseFloat(s.fontSize)>=18.66&&parseInt(s.fontWeight)>=700),target=large?3:4.5;if(ratio<target){contrastCount++;add(e,`“${labelOf(e).slice(0,24)}”文字对比偏低`,'非交互','medium',`文字“${e.textContent.trim().slice(0,45)}”的计算对比度 ${ratio.toFixed(2)}:1；本规则阈值 ${target}:1（实色背景）。`,'加深文字或调整背景色，并在实际背景下重新测量。避免仅通过字号或加粗掩盖可读性问题。','text-contrast')}});
 let smallCount=0;document.querySelectorAll('p,span,a,label,div,li,small,dt,dd,time').forEach(e=>{
  if(smallCount>=8||!visible(e)||Array.from(e.children).some(c=>c.tagName!=='BR'))return;
  const text=textOf(e),size=parseFloat(getComputedStyle(e).fontSize);
  if(text.length>=2&&size>0&&size<12){smallCount++;add(e,`“${labelOf(e)}”文字偏小`,'非交互','medium',`计算字号 ${size}px；本演示的阅读体验复核参考为 12px，不作合规判定。`,'放大字号并复查换行和可读性。','small-text')}
 });
 const viewport=document.querySelector('meta[name="viewport"]')?.content||'';
 const maxScale=viewport.match(/maximum-scale\s*=\s*([\d.]+)/i);
 if(/user-scalable\s*=\s*(no|0)\b/i.test(viewport)||(maxScale&&Number(maxScale[1])<=1))add(document.body,'页面限制放大','非交互','medium',`viewport 设置：${viewport}`,'允许用户缩放，不限制最大放大倍数。','zoom-restricted');
 let customCount=0;document.querySelectorAll('[onclick],[role="button"],[role="link"]').forEach(e=>{
  if(customCount>=6||!visible(e)||e.matches('button,a[href],input,select,textarea,summary'))return;
  if(e.tabIndex<0){customCount++;add(e,'自定义点击入口不能通过键盘到达','交互','medium',`元素 ${e.tagName.toLowerCase()}，tabIndex=${e.tabIndex}，存在点击处理或操作角色。`,'改用原生按钮或补充可聚焦与键盘事件。','keyboard-entry')}
 });
 document.querySelectorAll('input[type="email"],input[type="tel"]').forEach(e=>{if(visible(e)&&!e.hasAttribute('autocomplete'))add(e,'输入框没有自动填写提示','交互','medium',`type=${e.type}，未设置 autocomplete。`,'声明适当的自动填写用途。','input-autocomplete')});
 if(document.documentElement.scrollWidth>innerWidth+2)add(document.body,'当前视口存在横向溢出','非交互','medium',`页面宽度 ${document.documentElement.scrollWidth} px，视口 ${innerWidth} px。`,'检查固定宽度与最小宽度；为主要布局添加响应式断点，并复查移动端阅读顺序。','horizontal-overflow');
 send('results',{issues:findings,height:Math.max(740,document.documentElement.scrollHeight),viewport:innerWidth});}
 let activeElement=null,previousOutline='',previousOffset='',badge=null,activeRequest=null,regionBox=null,regionOffset=null;
 function clearLocator(){if(regionBox)regionBox.remove();regionBox=null;regionOffset=null;if(activeElement){activeElement.style.outline=previousOutline;activeElement.style.outlineOffset=previousOffset}activeElement=null;if(badge)badge.remove();badge=null}
 function locate(data){clearLocator();activeRequest=data;let found;try{found=document.querySelectorAll(data.selector)}catch{found=[]}
  if(found.length!==1||!visible(found[0])){send('location',{requestId:data.requestId,found:false,reason:found.length>1?'选择器匹配多个元素':'当前页面找不到可见的对应元素'});return}
  const e=found[0];e.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});activeElement=e;previousOutline=e.style.outline;previousOffset=e.style.outlineOffset;
  e.style.setProperty('outline','2px solid #d95a31','important');e.style.setProperty('outline-offset','2px','important');
  const r=e.getBoundingClientRect();badge=document.createElement('div');badge.dataset.criticLocator='true';badge.textContent=`#${String(data.requestId+1).padStart(2,'0')} · ${labelOf(e).slice(0,32)}`;
  Object.assign(badge.style,{position:'fixed',left:Math.max(0,r.left)+'px',top:Math.max(0,r.top-25)+'px',background:'#c94f2a',color:'#fff',padding:'4px 7px',borderRadius:'4px',font:'12px/16px Arial,sans-serif',pointerEvents:'none',zIndex:'2147483647',maxWidth:'280px',whiteSpace:'nowrap',overflow:'hidden',textOverflow:'ellipsis'});document.documentElement.append(badge);
  send('location',{requestId:data.requestId,found:true,targetLabel:labelOf(e),rect:{x:r.x+scrollX,y:r.y+scrollY,w:r.width,h:r.height}})
 }
 function captureRegion(data){
  const rect=data.rect;let e=document.elementFromPoint(rect.x+rect.w/2,rect.y+rect.h/2)||document.body;const pointedLabel=labelOf(e);
  while(e.parentElement&&e!==document.body){const r=e.getBoundingClientRect();if(r.left<=rect.x&&r.top<=rect.y&&r.right>=rect.x+rect.w&&r.bottom>=rect.y+rect.h)break;e=e.parentElement}
  const r=e.getBoundingClientRect();send('region-captured',{requestId:data.requestId,annotation:{mode:'html',coordinateSpace:'iframe-viewport-px',anchorSelector:selector(e),targetLabel:'框选区域 · '+pointedLabel.slice(0,36),anchorText:labelOf(e),offset:{x:rect.x-r.x,y:rect.y-r.y,w:rect.w,h:rect.h},viewport:{width:innerWidth,height:innerHeight}}});
 }
 function locateRegion(data){
  clearLocator();activeRequest=data;const a=data.annotation;
  if(a.viewport?.width!==innerWidth){send('location',{requestId:data.requestId,found:false,reason:'当前预览宽度与画框时不同，请切回原宽度或重新标注'});return}
  let e;try{const found=document.querySelectorAll(a.anchorSelector);if(found.length===1)e=found[0]}catch{}
  if(!e||!visible(e)||labelOf(e)!==a.anchorText){send('location',{requestId:data.requestId,found:false,reason:'标注时的页面内容已变化，请回到原页面状态或重新标注'});return}
  e.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});activeElement=e;previousOutline=e.style.outline;previousOffset=e.style.outlineOffset;regionOffset=a.offset;
  const ar=e.getBoundingClientRect(),r={x:ar.x+a.offset.x,y:ar.y+a.offset.y,w:a.offset.w,h:a.offset.h};
  regionBox=document.createElement('div');regionBox.dataset.criticRegion='true';Object.assign(regionBox.style,{position:'fixed',left:r.x+'px',top:r.y+'px',width:r.w+'px',height:r.h+'px',boxSizing:'border-box',border:'2px solid #c94f2a',background:'#e98d3b12',pointerEvents:'none',zIndex:'2147483646'});document.documentElement.append(regionBox);
  badge=document.createElement('div');badge.dataset.criticLocator='true';badge.textContent=`#${String(data.requestId+1).padStart(2,'0')} · 人工区域标注`;Object.assign(badge.style,{position:'fixed',left:Math.max(0,r.x)+'px',top:Math.max(0,r.y-25)+'px',background:'#c94f2a',color:'white',padding:'4px 7px',borderRadius:'4px',font:'12px/16px Arial,sans-serif',zIndex:'2147483647',pointerEvents:'none'});document.documentElement.append(badge);
  send('location',{requestId:data.requestId,found:true,targetLabel:a.targetLabel||'人工框选区域',rect:{x:r.x+scrollX,y:r.y+scrollY,w:r.w,h:r.h}})
 }
 function mapRegions(data){
  const items=[];
  for(const target of (data.targets||[]).slice(0,100)){
   const a=target.annotation;let found;
   if(a?.mode==='html'&&a.viewport?.width!==innerWidth)continue;
   try{found=document.querySelectorAll(a?.mode==='html'?a.anchorSelector:target.selector)}catch{continue}
   if(found.length!==1||!visible(found[0]))continue;
   const e=found[0],r=e.getBoundingClientRect();
   if(a?.mode==='html'&&labelOf(e)!==a.anchorText)continue;
   const offset=a?.mode==='html'?a.offset:null;
   items.push({index:target.index,rect:{x:r.x+scrollX+(offset?.x||0),y:r.y+scrollY+(offset?.y||0),width:offset?.w??r.width,height:offset?.h??r.height}});
  }
  send('map-regions-result',{requestId:data.requestId,items,height:Math.max(740,document.documentElement.scrollHeight,document.body.scrollHeight)});
 }
 function mapAnchors(data){
  const anchors=[];
  for(const target of data.targets||[]){
   const r=target.region;
   scrollTo(0,Math.max(0,r.y+r.height/2-innerHeight/2));
   const x=r.x+r.width/2-scrollX,y=r.y+r.height/2-scrollY;
   let e=document.elementFromPoint(x,y);
   if(!e||e===document.body||e===document.documentElement||!visible(e))continue;
   const control=e.closest('button,a,input,select,textarea,[role="button"]');
   if(control)e=control;
   const box=e.getBoundingClientRect();
   if(box.width<1||box.height<1)continue;
   anchors.push({index:target.index,selector:selector(e),anchorText:labelOf(e),region:r,
    box:{x:box.x+scrollX,y:box.y+scrollY,width:box.width,height:box.height}});
  }
  send('map-anchors-result',{requestId:data.requestId,anchors});
 }
 function placeAnchors(data){
  const items=[];
  for(const a of data.anchors||[]){
   let nodes;try{nodes=document.querySelectorAll(a.selector)}catch{continue}
   if(nodes.length!==1||!visible(nodes[0])||labelOf(nodes[0])!==a.anchorText)continue;
   const box=nodes[0].getBoundingClientRect(),sx=box.width/a.box.width,sy=box.height/a.box.height;
   if(sx<.4||sx>4||sy<.4||sy>4)continue;
   const r=a.region;
   items.push({index:a.index,rect:{x:box.x+scrollX+(r.x-a.box.x)*sx,y:box.y+scrollY+(r.y-a.box.y)*sy,width:r.width*sx,height:r.height*sy}});
  }
  send('place-anchors-result',{requestId:data.requestId,items});
 }
 addEventListener('resize',()=>{if(activeRequest){if(activeRequest.type==='locate-region')locateRegion(activeRequest);else locate(activeRequest)}});

 addEventListener('scroll',()=>{if(activeElement&&badge){let r=activeElement.getBoundingClientRect();if(regionBox&&regionOffset){r={left:r.left+regionOffset.x,top:r.top+regionOffset.y};regionBox.style.left=r.left+'px';regionBox.style.top=r.top+'px'}badge.style.left=Math.max(0,r.left)+'px';badge.style.top=Math.max(0,r.top-25)+'px'}},true);
 addEventListener('message',event=>{if(event.source!==parent||event.data?.critic!==token)return;
  if(event.data.type==='scan'){clearLocator();activeRequest=null;try{scan()}catch(e){send('error',{message:e.message})}}
  if(event.data.type==='clear-location'){clearLocator();activeRequest=null}
  if(event.data.type==='locate')locate(event.data);
  if(event.data.type==='capture-region')captureRegion(event.data);
  if(event.data.type==='locate-region')locateRegion(event.data)
  if(event.data.type==='map-regions')mapRegions(event.data)
  if(event.data.type==='map-anchors')mapAnchors(event.data)
  if(event.data.type==='place-anchors')placeAnchors(event.data)
 });send('ready',{});
}
function mount(html,runScripts=false){previewRunsScripts=runScripts;currentHtml=html;ready=false;nonce=crypto.randomUUID();const doc=new DOMParser().parseFromString(html,'text/html');doc.querySelectorAll((runScripts?'':'script,')+'iframe,object,embed,base,meta[http-equiv="refresh"],link[rel="preload"],link[rel="prefetch"]').forEach(n=>n.remove());if(runScripts)doc.querySelectorAll('script[src]').forEach(n=>n.remove());doc.querySelectorAll('*').forEach(e=>Array.from(e.attributes).forEach(a=>{if((!runScripts&&/^on/i.test(a.name))||(/^(href|src)$/i.test(a.name)&&/^javascript:/i.test(a.value)))e.removeAttribute(a.name)}));const policy=doc.createElement('meta');policy.httpEquiv='Content-Security-Policy';policy.content="default-src 'none'; style-src 'unsafe-inline' https:; img-src data: blob: https:; font-src data: https:; script-src 'unsafe-inline'; connect-src 'none'; form-action 'none'";doc.head.prepend(policy);if(runScripts){const storage=doc.createElement('script');storage.textContent="(()=>{for(const key of ['localStorage','sessionStorage']){try{window[key].getItem('__critic_probe')}catch{const values=new Map();Object.defineProperty(window,key,{value:{getItem:k=>values.get(String(k))??null,setItem:(k,v)=>values.set(String(k),String(v)),removeItem:k=>values.delete(String(k)),clear:()=>values.clear(),key:n=>Array.from(values.keys())[n]??null,get length(){return values.size}}})}}})();";doc.head.insertBefore(storage,policy.nextSibling)}const script=doc.createElement('script');script.textContent='('+inspector.toString()+')('+JSON.stringify(nonce)+')';doc.body.append(script);$('preview').srcdoc='<!doctype html>'+doc.documentElement.outerHTML;$('preview').style.height='740px';clearFindings();}
function clearFindings(){setDrawing(false);pendingRegion=null;clearLocation();issues=[];selected=-1;scanned=false;$('pinLayer').innerHTML='';render()}
function fitPreview(){
 const area=document.querySelector('.preview-scroll');
 const w=mode==='html'?Number($('viewport').value):Math.min($('screen').naturalWidth||900,900);
 previewScale=Math.min(1,Math.max(.1,(area.clientWidth-40)/w));
 $('canvas').style.width=w+'px';
 $('canvas').style.transform=`scale(${previewScale})`;
 $('previewStage').style.width=(w*previewScale)+'px';
 $('previewStage').style.height=($('canvas').offsetHeight*previewScale)+'px';
}
new ResizeObserver(fitPreview).observe(document.querySelector('.preview-scroll'));
new ResizeObserver(fitPreview).observe($('canvas'));
function updateMeta(){window.renderHumanComparison?.();fitPreview();$('caseName').textContent=currentName;$('source').textContent=source;$('method').textContent=mode==='html'?'规则检查':'截图标注';$('run').textContent=mode==='html'?'运行规则检查 ↗':'新增标注 ＋';$('upload').textContent=mode==='html'?'↑ 上传 HTML':'↑ 上传截图';$('previewHint').textContent=mode==='html'?'点击问题卡片，自动定位对应元素':'点击截图选择位置，并填写问题证据与修改建议';$('viewport').hidden=mode!=='html';$('viewportLabel').textContent=mode==='html'?`桌面 · ${$('viewport').value} px`:'原图比例';}
const exampleCases={"nuanyu-glm": {"title": "暖语 · AI 倾诉伴侣", "file": "341_I0049_glm-5.2-thinking_thinking.html", "subtitle": "341 · GLM 5.2 Thinking", "runScripts": true}, "zhiyu-gpt": {"title": "知语 · AI 倾诉伴侣", "file": "338_I0049_gpt-5.6-sol.html", "subtitle": "338 · GPT 5.6 Sol", "runScripts": true}, "poetry-kimi": {"title": "诗词闯关", "file": "328_I0047_kimi-k3.html", "subtitle": "328 · Kimi K3", "runScripts": true}, "poetry-glm": {"title": "诗韵闯关", "file": "327_I0047_glm-5.2-thinking_thinking.html", "subtitle": "327 · GLM 5.2 Thinking", "runScripts": true}, "notebook": {"title": "错题本工具", "file": "notebook.html", "subtitle": "项目已有 HTML 样例", "runScripts": false}};

exampleCases["human-course"]={"title": "大学选课 · 交付对照", "file": "M4_S1-D1_gpt-6.1-sol.html", "subtitle": "交付复核 · 搜索筛选、课程卡片、详情和选课清单", "runScripts": true};

exampleCases["human-takeout"]={"title": "附近外卖 · 交付对照", "file": "M1_S1-D1_claude-opus-5.5.html", "subtitle": "交付复核 · 商家卡片、筛选、详情和收藏状态", "runScripts": true};

async function loadCase(key){
 window.resetModelReview?.();const epoch=++caseEpoch;mode='html';imageReady=false;runtimeIssues=[];ready=false;clearFindings();$('run').disabled=true;$('filter').value='all';refreshDimensionOptions();$('dimensionFilter').value='all';
 $('htmlMode').classList.add('active');$('imageMode').classList.remove('active');$('preview').hidden=false;$('screen').hidden=true;$('imageEmpty').hidden=true;$('canvas').hidden=false;
 document.querySelectorAll('.case').forEach(e=>e.classList.toggle('selected',e.dataset.case===key));
 if(key==='shop'){currentName='生活选物商店';source='构造案例 · 用于演示规则命中';mount(demo)}
 else{const c=exampleCases[key];if(!c){$('run').disabled=false;return toast('未找到案例')}
  currentName=c.title;source=c.subtitle+' · '+c.file;updateMeta();
  try{const r=await fetch('assets/'+c.file);if(!r.ok)throw Error('读取失败');const html=await r.text();if(epoch!==caseEpoch)return;mount(html,c.runScripts);await window.prepareHumanComparison?.(key,epoch)}
  catch(e){if(epoch!==caseEpoch)return;toast('案例读取失败，请重新选择或上传 HTML');mount('<p>案例未能读取，请重新选择或上传 HTML。</p>')}
 }
 updateMeta();
}
function render(){
 renderTaxonomy();window.renderReview?.();
 window.renderIssueMap?.();
 const visible=issues.map((item,index)=>({item,index})).filter(({item})=>matchesFilters(item));
 const shown=visible.map(v=>v.item),open=shown.filter(i=>!i.resolved);
 $('total').textContent=shown.length;
 $('total').title=`当前筛选 ${shown.length} 条；本次全部 ${issues.length} 条`;
 $('openCount').textContent=scanned?open.length:'—';
 $('highCount').textContent=scanned?open.filter(i=>i.impactSeverity==='严重').length:'—';
 $('countNote').textContent=scanned?`已处理 ${shown.length-open.length} 条`:'尚未评审';
 const scope=$('filter').value==='all'?'全部 Critic（不分交互／非交互）':$('filter').value;
 const dimension=$('dimensionFilter').value==='all'?'':` · ${$('dimensionFilter').selectedOptions[0].textContent}`;
 $('filterSummary').textContent=`${scope}${dimension}：当前显示 ${shown.length} 条 / 全部 ${issues.length} 条`;
 window.renderRoleWorkspace?.();
 $('findings').innerHTML=visible.length?visible.map(({item:i,index:n})=>`<article class="finding critic-form ${n===selected?'active':''}" data-index="${n}" tabindex="0" role="button" aria-label="${esc(i.title)}"><h3 class="critic-heading"><span>${String(n+1).padStart(2,'0')}</span>${severityBadge(i)}${esc(i.title)}</h3>${n===selected?`<div class="critic-comment"><p><b>具体观察：</b>${esc(i.evidence||'尚未填写')}</p><p><b>对任务的影响：</b>${esc(i.impact||'尚未填写')}</p><p><b>改善建议：</b>${esc(i.fix||'尚未填写')}</p></div>`:''}</article>`).join(''):`<div class="empty"><h3>${scanned?'当前范围未发现问题':'准备好检查界面了'}</h3></div>`}

function highlight(rect){$('pinLayer').innerHTML='';if(!rect)return;const marker=document.createElement('div');marker.className='marker';Object.assign(marker.style,{left:rect.x+'px',top:rect.y+'px',width:rect.w+'px',height:rect.h+'px'});marker.innerHTML=`<span>问题 ${selected+1}</span>`;$('pinLayer').append(marker);const area=document.querySelector('.preview-scroll');area.scrollTo({top:Math.max(0,rect.y*previewScale-100),left:Math.max(0,rect.x*previewScale-100),behavior:'smooth'})}
function clearLocation(){
 $('pinLayer').innerHTML='';$('locationSummary').textContent='尚未选择问题';
 if(ready)$('preview').contentWindow.postMessage({critic:nonce,type:'clear-location'},'*')
}
function selectIssue(n){const evidenceShown=window.showLiveIssue?.(issues[n]);clearLocation();selected=n;render();const i=issues[n];
 $('locationSummary').textContent=`当前问题 #${String(n+1).padStart(2,'0')} · ${i.targetLabel||i.title}`;
 if(evidenceShown)return;
 if(i.annotation?.mode==='html')$('preview').contentWindow.postMessage({critic:nonce,type:'locate-region',annotation:i.annotation,requestId:selected},'*');
 else if(i.origin==='人工截图标注'||i.annotation?.mode==='image')highlight(i.rect);
 else if(i.selector&&mode==='html')$('preview').contentWindow.postMessage({critic:nonce,type:'locate',selector:i.selector,requestId:selected},'*');
 else if(i.region)$('locationSummary').textContent+=' · 已显示模型框选范围';
 else $('locationSummary').textContent+=i.modelReviewId&&window.liveExport?.()?' · 已展示操作证据，尚无精确框选':' · 未提供可验证的位置'
}
addEventListener('message',e=>{if(e.source!==$('preview').contentWindow||e.data?.critic!==nonce)return;if(e.data.type==='ready'){ready=true;$('run').disabled=false}if(e.data.type==='results'){clearTimeout(scanTimer);$('run').disabled=false;$('preview').style.height=Math.min(30000,e.data.height)+'px';issues=[...e.data.issues,...runtimeIssues,...issues.filter(i=>i.annotation||i.modelReviewId||i.origin==='人工复核评论')].map(i=>classifyIssue({...i,resolved:(i.annotation||i.modelReviewId||i.origin==='人工复核评论')?i.resolved:false}));scanned=true;selected=issues.length?0:-1;render();if(selected>=0)selectIssue(0);toast(`检查完成：${issues.length} 项待复核发现`)}if(e.data.type==='location'&&e.data.requestId===selected){
 $('pinLayer').innerHTML='';
 if(e.data.found){const i=issues[selected];i.targetLabel=e.data.targetLabel;$('locationSummary').textContent=`已定位 #${String(selected+1).padStart(2,'0')} · ${e.data.targetLabel}`;const area=document.querySelector('.preview-scroll');area.scrollTo({top:Math.max(0,e.data.rect.y*previewScale-100),left:0,behavior:'instant'});render()}
 else $('locationSummary').textContent=`无法定位 #${String(selected+1).padStart(2,'0')}：${e.data.reason}`;
 };if(e.data.type==='error'){clearTimeout(scanTimer);$('run').disabled=false;toast('检查失败：'+e.data.message)}});
$('run').onclick=()=>{if(mode!=='html')return;if(!ready)return toast('页面尚未准备完成，请稍后再试');$('run').disabled=true;$('preview').contentWindow.postMessage({critic:nonce,type:'scan'},'*');scanTimer=setTimeout(()=>{$('run').disabled=false;toast('检查超时，请重新载入页面再试')},15000)};
$('findings').onclick=e=>{const region=e.target.closest('[data-critic-region]');if(region){const n=Number(region.dataset.criticRegion);selectIssue(n);return}const severity=e.target.closest('[data-critic-severity]');if(severity){const n=Number(severity.dataset.criticId),before=JSON.parse(JSON.stringify(issues[n]));issues[n]={...issues[n],impactSeverity:severity.dataset.criticSeverity,humanReviewed:true};window.addAudit?.('issue',issues[n].id,before,issues[n]);render();return}if(e.target.closest('details'))return;const review=e.target.closest('[data-review-issue]');if(review){editL3(+review.dataset.reviewIssue);return}const resolve=e.target.closest('[data-resolve]');if(resolve){const n=+resolve.dataset.resolve;issues[n].resolved=!issues[n].resolved;render();return}const card=e.target.closest('[data-index]');if(card)selectIssue(+card.dataset.index)};$('findings').onkeydown=e=>{if(e.target.matches('[data-index]')&&(e.key==='Enter'||e.key===' ')){e.preventDefault();selectIssue(+e.target.dataset.index)}};
$('filter').onchange=()=>{refreshDimensionOptions();$('dimensionFilter').value='all';selectFilteredFirst()};$('dimensionFilter').onchange=selectFilteredFirst;
$('showAll').onclick=()=>{$('filter').value='all';refreshDimensionOptions();$('dimensionFilter').value='all';selectFilteredFirst()};
$('taxonomyOverview').onclick=e=>{const chip=e.target.closest('[data-dimension]');if(!chip)return;const d=resolveL2(chip.dataset.dimension);$('filter').value=d.category;refreshDimensionOptions();$('dimensionFilter').value=d.id;selectFilteredFirst()};
document.querySelectorAll('[data-case]').forEach(b=>b.onclick=()=>loadCase(b.dataset.case));
$('htmlMode').onclick=()=>{if(mode==='html')return;loadCase('shop')};$('imageMode').onclick=null;
$('upload').onclick=()=>$(mode==='html'?'htmlFile':'imageFile').click();$('htmlFile').onchange=async e=>{const f=e.target.files[0];if(!f)return;if(f.size>5*1024*1024)return toast('HTML 请控制在 5 MB 以内');window.resetModelReview?.();++caseEpoch;runtimeIssues=[];currentName=f.name;source='上传 HTML · 脚本已隔离，检查静态结构';document.querySelectorAll('.case').forEach(e=>e.classList.remove('selected'));mount(await f.text());updateMeta();e.target.value=''};
$('imageFile').onchange=null;
$('viewport').onchange=()=>{setDrawing(false);fitPreview();$('canvas').style.width=$('viewport').value+'px';$('viewportLabel').textContent=`${$('viewport').value==='390'?'移动端':'桌面'} · ${$('viewport').value} px`;if(scanned){const kept=issues.filter(i=>i.modelReviewId||i.origin==='人工复核评论');clearFindings();issues=kept;scanned=kept.length>0;render();toast('视口已变更，模型初稿保留；请重新检查规则')}else $('pinLayer').innerHTML=''};
function setDrawing(){drawing=false;dragStart=null;pendingRegion=null;$('drawingLayer').hidden=true;$('draftBox').hidden=true;}
function modal(title,html){$('modalTitle').textContent=title;$('modalBody').innerHTML=html;$('modal').showModal()}$('closeModal').onclick=()=>$('modal').close();
$('runtime').onclick=()=>$('runtimeFile').click();$('runtimeFile').onchange=async e=>{try{const f=e.target.files[0];if(!f)return;if(f.size>1024*1024)throw Error('文件应小于 1 MB');const data=JSON.parse(await f.text());if(!Array.isArray(data.checks)||data.checks.length>500)throw Error('需提供 checks 数组，最多 500 项');if(!data.checks.every(c=>c&&typeof c.name==='string'&&typeof c.passed==='boolean'&&(c.passed||(typeof c.actual==='string'&&typeof c.expected==='string'&&typeof c.suggestion==='string'&&c.actual.trim()&&c.expected.trim()&&c.suggestion.trim()))))throw Error('每项需 name、布尔 passed；失败项还需 actual、expected、suggestion 文本');if(window.reviewState)reviewState.runtimeEvidence=JSON.parse(JSON.stringify(data));runtimeIssues=data.checks.filter(c=>!c.passed).map(c=>classifyIssue({title:c.name,dimension:resolveL2(c.dimensionId||c.dimension)?.id||(/反馈|提示|结果/.test(c.name)?'D3':'D2'),severity:'high',evidence:`实际：${c.actual}；预期：${c.expected}`,fix:c.suggestion,selector:typeof c.selector==='string'?c.selector:'',origin:'导入运行态证据',rule:'runtime-failure'}));issues=[...issues.filter(i=>i.origin!=='导入运行态证据'),...runtimeIssues];scanned=true;selected=issues.length?0:-1;render();if(selected>=0)selectIssue(0);toast(`已读取 ${data.checks.length} 项检查，${runtimeIssues.length} 项失败（导入证据，非本页执行）`)}catch(err){toast('运行态文件错误：'+err.message)}finally{e.target.value=''}};
function report(){return {schema:'critic-demo/0.1',input:{name:currentName,source,type:mode,viewport:mode==='html'?Number($('viewport').value):null},createdAt:new Date().toISOString(),method:[...new Set(issues.map(i=>i.origin))].join(' / ')||'DOM规则检查（无发现）',taxonomyVersion:l2RubricVersion,categories:dims,dimensions:l2Dimensions,modelReview:window.reviewReport?.()||null,liveReview:window.liveExport?.()||null,issues,limitations:[previewRunsScripts?'内置原页面可操作；规则检查未自动验证交互成功或完整任务流程':'上传页面的原脚本不执行，不能判定交互成功或完整任务流程','规则未覆盖所有交互与非交互问题；无问题不代表无缺陷','运行态结果来自导入文件，未在本工具重新执行','本原型未完成专家一致性与端到端验收']}}
function download(name,data,type){const u=URL.createObjectURL(new Blob([data],{type}));const a=document.createElement('a');a.href=u;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(u),1000)}
function canExport(){if(!scanned&&!window.reviewState?.draft){toast('请先检查页面、接入模型或添加问题，再导出报告');return false}return true}
$('exportJson').onclick=()=>{if(canExport())download('critic-report.json',JSON.stringify(report(),null,2),'application/json')};$('exportMd').onclick=()=>{if(!canExport())return;const r=report();download('critic-report.md',`# Critic 评审报告\n\n输入：${r.input.name}\n\n来源：${r.input.source}\n\n时间：${r.createdAt}\n\n方法：${r.method}\n\n总发现：${issues.length}；待处理：${issues.filter(i=>!i.resolved).length}\n\n`+(window.reviewMarkdown?.()||'')+issues.map((i,n)=>`## ${n+1}. ${i.title}\n\n- 类型：${i.category}\n- 维度：${i.dimension}\n- 本条 Critic 评分：${Number.isInteger(i.score)?i.score+' 分':'待评估'}\n- 本条评分理由：${i.scoreRationale||'待评估'}\n- 严重度：${i.impactSeverity||'待评估'}${i.impactSeverity&&window.impactDescriptions?' · '+impactDescriptions[i.impactSeverity]:''}\n- 严重度理由：${i.severityRationale||'待评估'}\n- 来源：${i.origin}\n- 状态：${i.resolved?'已标记处理，待复查':'待复核'}\n- 位置：${i.selector||'未提供'}\n${i.annotation?`- 框选：x=${Math.round(i.rect.x)}, y=${Math.round(i.rect.y)}, w=${Math.round(i.rect.w)}, h=${Math.round(i.rect.h)}（${i.annotation.mode==='image'?'截图显示坐标':'预览坐标'}）\n`:''}\n**看到了什么**：${i.evidence}\n\n**可能影响**：${i.impact||'需结合使用场景复核'}\n\n**建议怎么改**：${i.fix}\n\n**技术依据**：${i.technical||'未单独提供'}\n`).join('\n')+'\n## 范围限制\n\n'+r.limitations.map(t=>'- '+t).join('\n'),'text/markdown')};
$('guide').onclick=()=>modal('Critic Demo · 操作说明',`<div class="guide-content"><h3>01 / 检查一个页面</h3><p>选择左侧案例，点击「运行规则检查」。右侧问题卡片展示维度、证据和建议；点击卡片，在左侧定位元素。切换移动端后重新检查，可复核布局溢出。</p><h3>02 / 使用自己的输入</h3><p>上传单文件 HTML（≤ 5 MB）；样式和图片可引用 HTTPS 资源。上传 HTML 的原脚本、内嵌框架和事件处理会被移除。新增四个内置案例保留原页面脚本，在隔离区域中运行；数据只保存在本次预览内存中。操作后点击「运行规则检查」更新结果，规则检查不会自动验证完整交互流程。</p><p>评审完成后，顶部总览会自动显示问题范围。点击编号框或问题卡片，查看对应的 Critic 与实际画面。</p><h3>03 / 补充运行态证据</h3><p>导入测试流程输出的 JSON，展示失败项与预期结果。此处不实际执行测试。<a href="assets/runtime-example.json" download>下载运行态格式示例</a>。</p><h3>04 / 复核和导出</h3><p>可先按交互或非交互筛选，再按 S1–S5、D1–D5 二级维度筛选，标记已处理，再导出 Markdown 或 JSON 接入后续工作流。刷新页面会清除本次上传与评审记录，请及时导出。</p><h3>维度说明</h3><p>S1–S5 为非交互，D1–D5 为交互，名称与定义采用你提供的十维表。当前字号、文字对比度归 S3；布局溢出和缩放设置归 S4；字段名称归 S2；点击区域归 S3，键盘入口归 D1，操作执行归 D2。规则并未验证十个维度的全部情况，某维度为 0 不代表该维度已经通过完整检查。</p><h3>来源与范围</h3><p>按项目计划的 Critic v0.1 要求展示「问题定位 + 修改建议」，包含操作说明和用例。错题本取自项目已有 HTML 文件；商店为构造案例。新增四个案例取自你提供的原始 HTML。所有案例均不宣称已通过专家基准集验收。</p><p>规则检查不能验证完整的用户任务与使用体验，也未接入模型语义评审。没有测量 Spearman、专家一致性或 50 用例成功率。</p></div>`);
refreshDimensionOptions();loadCase('shop');

