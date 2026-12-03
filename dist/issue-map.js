/* One stable overview canvas. Source-state boxes are registered through DOM
   anchors for navigation; original evidence and Critic output remain intact. */
(() => {
  const panel=document.createElement('section');panel.id='issueMap';panel.className='issue-map';
  panel.setAttribute('aria-labelledby','issueMapTitle');
  panel.innerHTML='<div class="issue-map-head"><h2 id="issueMapTitle">问题总览 <span id="issueMapCount" class="pill">0</span></h2><button id="issueMapExpand" class="issue-map-zoom" type="button" aria-pressed="false">放大查看</button></div><div id="issueMapBoard" class="issue-map-board"><div id="issueMapStage" class="issue-map-stage"><div id="issueMapOverlay" class="issue-map-overlay"></div></div></div><p id="issueMapStatus" role="status"></p><div id="issueMapProbes" aria-hidden="true"></div>';
  $('inputSection').after(panel);
  const stage=$('issueMapStage'),overlay=$('issueMapOverlay'),probes=$('issueMapProbes');
  let signature='',generation=0,width=1440,height=900,reference=null,referenceReady=false;
  let referenceImage=null,referenceImageReady=false,probeJobs=[],anchors=[],rects=new Map();
  function job(){return typeof liveState!=='undefined'&&liveState.epoch===caseEpoch?liveState.job:null;}
  function bounds(rect){return rect&&[rect.x,rect.y,rect.width,rect.height].every(Number.isFinite)&&rect.x>=0&&rect.y>=0&&rect.width>0&&rect.height>0&&rect.x+rect.width<=width+2&&rect.y+rect.height<=height+2;}
  function fit(){
    const maxHeight=panel.classList.contains('expanded')?1100:360;
    const scale=Math.min(1,Math.max(1,$('issueMapBoard').clientWidth-36)/width,maxHeight/height);
    stage.style.width=width*scale+'px';stage.style.height=height*scale+'px';
    if(reference&&!referenceImage){reference.style.width=width+'px';reference.style.height=height+'px';reference.style.transform=`scale(${scale})`;}
  }
  let drawEvidenceId='screenshot-desktop';
  function runtimeFrameFor(){
    if(issues.some(i=>i.region?.evidenceId==='screenshot-desktop'))return null;
    const counts=new Map();
    for(const i of issues){
      const id=i.region?.evidenceId;
      if(!id||!/^runtime-\d+$/.test(id))continue;
      counts.set(id,(counts.get(id)||0)+1);
    }
    if(!counts.size)return null;
    const best=[...counts].sort((a,b)=>b[1]-a[1])[0][0];
    const step=Number(best.split('-')[1]);
    const action=job()?.actions?.find(a=>a.step===step);
    const src=action?.image;
    const region=issues.find(i=>i.region?.evidenceId===best)?.region;
    return src?{evidenceId:best,src,region}:null;
  }
  function selection(){overlay.querySelectorAll('[data-map-issue]').forEach(b=>{const on=Number(b.dataset.mapIssue)===selected;b.classList.toggle('active',on);b.setAttribute('aria-pressed',String(on));});}
  function paint(){
    overlay.replaceChildren();
    [...rects].sort((a,b)=>b[1].width*b[1].height-a[1].width*a[1].height).forEach(([index,r],order)=>{
      if(!issues[index]||!bounds(r))return;
      const b=document.createElement('button');b.type='button';b.className='issue-map-box';b.dataset.mapIssue=index;
      b.title=`${index+1}. ${issues[index].title}`;b.setAttribute('aria-label',`问题 ${index+1}：${issues[index].title}`);
      Object.assign(b.style,{left:100*r.x/width+'%',top:100*r.y/height+'%',width:100*r.width/width+'%',height:100*r.height/height+'%',zIndex:String(100+order)});
      const label=document.createElement('span');label.textContent=index+1;b.append(label);overlay.append(b);
    });
    $('issueMapCount').textContent=issues.length;
    const located=overlay.children.length;
    const frameNote=drawEvidenceId&&drawEvidenceId!=='screenshot-desktop'?`当前底图为操作后的状态截图 ${drawEvidenceId}，框只对应这一状态。`:'';
    $('issueMapStatus').textContent=!issues.length?(scanned?'当前没有评审问题':'评审完成后，这里会自动标出问题'):located===issues.length?('点击图中的问题框，查看对应评论。'+frameNote):`已定位 ${located} / ${issues.length} 个问题；其余问题需在其他截图状态下查看。${frameNote}`;
    selection();fit();
  }
  function sendPlacement(){
    if(!referenceReady||!anchors.length)return;
    reference.contentWindow.postMessage({critic:nonce,type:'place-anchors',requestId:generation,anchors},'*');
  }
  function directBoxes(){
    if(referenceImage&&!referenceImageReady)return;
    issues.forEach((issue,index)=>{
      const r=issue.region;
      if(!r||r.evidenceId!==drawEvidenceId)return;
      if(r.imageWidth===width&&r.imageHeight===height)rects.set(index,{x:r.x,y:r.y,width:r.width,height:r.height});
    });
    paint();
  }
  function referenceLoaded(){
    referenceReady=true;
    const targets=issues.map((i,index)=>({index,selector:i.selector,annotation:i.annotation})).filter(t=>!issues[t.index].region);
    reference.contentWindow.postMessage({critic:nonce,type:'map-regions',requestId:generation,targets},'*');
    sendPlacement();
  }
  function build(){
    generation++;const epoch=generation;rects=new Map();anchors=[];probeJobs=[];referenceReady=false;referenceImageReady=false;
    reference?.remove();referenceImage?.remove();probes.replaceChildren();reference=null;referenceImage=null;
    const runtimeFrame=runtimeFrameFor();
    const desktopSrc=job()?.screenshots?.desktop||reviewState.screenshots.desktop?.dataUrl;
    const src=runtimeFrame?runtimeFrame.src:desktopSrc;
    const desktopRegion=issues.find(i=>i.region?.evidenceId==='screenshot-desktop')?.region;
    const anchorRegion=desktopRegion||runtimeFrame?.region;
    width=src?(anchorRegion?.imageWidth||1440):Number($('viewport').value);
    height=src?(anchorRegion?.imageHeight||900):740;
    drawEvidenceId=runtimeFrame?runtimeFrame.evidenceId:'screenshot-desktop';
    if(src){
      referenceImage=document.createElement('img');referenceImage.alt='完整 UI 与全部问题框';referenceImage.src=src;
      referenceImage.onload=()=>{if(generation!==epoch)return;referenceImageReady=true;width=referenceImage.naturalWidth;height=referenceImage.naturalHeight;directBoxes();sendPlacement();};
      referenceImage.onerror=()=>{if(generation===epoch)$('issueMapStatus').textContent='页面图片暂不可用，请确认本地服务已连接';};stage.prepend(referenceImage);
    }
    if(mode==='html'&&$('preview').srcdoc){
      reference=document.createElement('iframe');reference.title='完整 UI 页面';reference.sandbox='allow-scripts';reference.tabIndex=-1;
      reference.style.width=width+'px';reference.style.height=Math.min(height,900)+'px';
      // Connect each frame once; moving a loaded iframe destroys its document in WebKit.
      (src?probes:stage).prepend(reference);reference.onload=()=>{if(generation===epoch)referenceLoaded();};reference.srcdoc=$('preview').srcdoc;
      const groups=new Map();
      issues.forEach((issue,index)=>{
        const r=issue.region;if(!r||r.evidenceId==='screenshot-desktop')return;
        const key=r.imageWidth+'x'+r.imageHeight;
        if(!groups.has(key))groups.set(key,{width:r.imageWidth,height:r.imageHeight,targets:[]});
        groups.get(key).targets.push({index,region:r});
      });
      for(const spec of groups.values()){
        const element=document.createElement('iframe');element.sandbox='allow-scripts';element.tabIndex=-1;element.title='问题位置测量';
        element.style.width=spec.width+'px';element.style.height=Math.min(spec.height,spec.width<600?844:900)+'px';
        const entry={element,spec};probeJobs.push(entry);probes.append(element);
        element.onload=()=>{if(generation!==epoch)return;element.contentWindow.postMessage({critic:nonce,type:'map-anchors',requestId:generation,targets:spec.targets},'*');};
        element.srcdoc=$('preview').srcdoc;
      }
    }
    directBoxes();
  }
  window.renderIssueMap=()=>{
    const next=JSON.stringify([caseEpoch,nonce,mode,$('viewport').value,job()?.id,issues.map(i=>[i.id,i.title,i.region,i.selector,i.annotation])]);
    if(signature===next){selection();return;}
    signature=next;build();
  };
  addEventListener('message',event=>{
    const d=event.data;if(d?.critic!==nonce||d.requestId!==generation)return;
    if(event.source===reference?.contentWindow){
      if(d.type==='map-regions-result'){
        if(!referenceImage){height=Math.min(30000,Math.max(740,d.height));}
        for(const item of d.items)if(bounds(item.rect))rects.set(item.index,item.rect);
        paint();
      }
      if(d.type==='place-anchors-result'){
        for(const item of d.items)if(bounds(item.rect))rects.set(item.index,item.rect);
        paint();
      }
    }else if(d.type==='map-anchors-result'&&probeJobs.some(p=>event.source===p.element.contentWindow)){
      const incoming=new Set(d.anchors.map(a=>a.index));anchors=anchors.filter(a=>!incoming.has(a.index)).concat(d.anchors);sendPlacement();
    }
  });
  overlay.addEventListener('click',event=>{
    const b=event.target.closest('[data-map-issue]');if(!b)return;const index=Number(b.dataset.mapIssue);if(!issues[index])return;
    $('filter').value='all';refreshDimensionOptions();$('dimensionFilter').value='all';selectIssue(index);
    const list=$('findings'),card=list.querySelector(`[data-index="${index}"]`);
    $('workbench').scrollIntoView({block:'start',behavior:'smooth'});
    if(card)list.scrollTo({top:list.scrollTop+card.getBoundingClientRect().top-list.getBoundingClientRect().top-12,behavior:'smooth'});
    card?.focus({preventScroll:true});
  });
  $('issueMapExpand').onclick=()=>{const on=panel.classList.toggle('expanded');$('issueMapExpand').textContent=on?'适合总览':'放大查看';$('issueMapExpand').setAttribute('aria-pressed',String(on));fit();};
  $('viewport').addEventListener('change',()=>window.renderIssueMap());new ResizeObserver(fit).observe($('issueMapBoard'));
  window.renderIssueMap();
})();
