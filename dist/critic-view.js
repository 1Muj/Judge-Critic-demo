/* Critic 复核视图：左侧界面证据（可同时显示多个问题框），右侧 Critic 列表 + 详情 / 人工复核。
   取代原来的“问题总览 + 页面预览 + 评审发现”三块；旧元素保留在 DOM 里但隐藏，
   以免其它脚本（框选测量、导出、评分）找不到节点。 */
(() => {
  const view = $('criticView');
  const shell = document.createElement('section');
  shell.className = 'cv';
  shell.innerHTML = `
    <div class="cv-head"><div><h2 id="cvTitle">Critic 复核</h2><p id="cvSub"></p></div><div class="cv-head-tools" id="cvHeadTools"></div></div>
    <div class="cv-grid">
      <section class="cv-card cv-evidence">
        <div class="cv-card-head"><div><h3>界面证据</h3><p id="cvLocate">当前定位：未选择</p></div>
          <button type="button" class="cv-fold" id="cvFold" aria-expanded="true" title="收起右侧 Critic，让界面证据占满宽度"><span>收起 Critic</span><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg></button></div>
        <div class="cv-ev-bar">
          <div class="nr-seg cv-seg" id="cvSeg" role="tablist" aria-label="切换截图">
            <button type="button" role="tab" data-view="issue" id="cvSegIssue"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5h16v11H4zM9 20h6"/><path d="M8 10l2.5 2.5L16 8"/></svg><span>操作截图</span></button>
            <button type="button" role="tab" data-view="screenshot-desktop"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="12" rx="1.5"/><path d="M8 20h8M12 16v4"/></svg>桌面端</button>
            <button type="button" role="tab" data-view="screenshot-mobile"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="7" y="3" width="10" height="18" rx="2"/><path d="M11 18h2"/></svg>移动端</button>
          </div>
          <div class="cv-ev-actions">
            <button type="button" id="cvTry" class="cv-tool cv-try" aria-pressed="false" title="打开真实页面，可点击、输入、滚动，核对问题是否存在"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 4l10 8-4.5 1.2L16 19l-2.2 1-2.5-5.6L8 17z"/></svg><span>试用页面</span></button>
            <button type="button" id="cvZoom" class="cv-tool" title="全屏查看，可缩放与拖动"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2M11 8v6M8 11h6"/></svg>放大查看</button>
            <button type="button" id="cvOpenRaw" class="cv-tool" title="在新标签页打开原始截图"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4h6v6M20 4l-8 8M10 5H5v14h14v-5"/></svg>新窗口打开</button>
          </div>
        </div>
        <div class="cv-board" id="cvBoard"><div class="cv-stage" id="cvStage"><img id="cvImage" alt="界面证据截图"><div class="cv-overlay" id="cvOverlay"></div></div>
          <div class="cv-live" id="cvLive" hidden><div class="cv-live-wrap" id="cvLiveWrap"><iframe id="cvLiveFrame" title="原始页面" sandbox="allow-scripts" tabindex="-1"></iframe></div></div>
          <div class="cv-try-box" id="cvTryBox" hidden>
            <div class="cv-try-bar"><span class="cv-try-dot"></span><span id="cvTryNote">可直接操作页面，核对问题后再复核</span>
              <div class="cv-try-acts"><button type="button" class="cv-mini" data-try="desktop">桌面</button><button type="button" class="cv-mini" data-try="mobile">手机</button><button type="button" class="cv-mini" data-try="reload" title="恢复到初始状态">重新载入</button><button type="button" class="cv-mini cv-try-full" data-try="full" title="铺满屏幕、按真实尺寸操作">全屏试用</button></div></div>
            <div class="cv-try-frame" id="cvTryFrameWrap"><iframe id="cvTryFrame" title="可操作的原始页面" sandbox="allow-scripts allow-forms allow-modals allow-popups"></iframe></div>
          </div>
          <div class="cv-empty" id="cvEmpty">评审完成后，这里会显示界面截图和问题框。</div></div>
        <div class="cv-frames" id="cvFrames" role="tablist" aria-label="切换证据截图"></div>
        <div class="cv-evidence-foot"><span id="cvFrameNote"></span><span id="cvShownNote"></span></div>
      </section>
      <button type="button" class="cv-side-rail" id="cvRail" hidden title="展开 Critic 列表与详情">
        <span class="cv-rail-icon"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 7l-5 5 5 5"/></svg></span>
        <span class="cv-rail-text">展开</span>
      </button>
      <div class="cv-side">
        <section class="cv-card cv-list-card">
          <div class="cv-card-head cv-list-head"><h3>Critic 列表 <span class="pill" id="cvCount">0</span><span class="cv-sev-summary" id="cvSevSummary"></span></h3>
            <div class="cv-list-tools"><button type="button" id="cvAll" class="cv-mini">全选</button><button type="button" id="cvNone" class="cv-mini">清空</button></div></div>
          <div class="cv-list" id="cvList" role="listbox" aria-multiselectable="true" aria-label="Critic 列表"></div>
          <p class="cv-list-hint">按严重度排列 · 点击条目在左图显示问题框，可多选 · <span class="cv-review-dot"></span>待复核 <span class="cv-review-dot done"></span>已复核</p>
        </section>
        <section class="cv-card cv-detail" id="cvDetail"></section>
      </div>
    </div>`;
  view.insertBefore(shell, view.querySelector('#issueMap') || view.firstChild);
  // 导出按钮挪到新标题右侧
  const exportMenu = view.querySelector('.role-view-heading .export-menu');
  if (exportMenu) $('cvHeadTools').append(exportMenu);
  view.querySelector('.role-view-heading')?.classList.add('cv-legacy');
  for (const id of ['issueMap', 'workbench']) $(id)?.classList.add('cv-legacy');

  const picked = new Set();      // 被选中、在图上画框的问题
  let current = -1;              // 右下角正在查看的问题
  let reviewing = false;         // 是否展开人工复核表单
  let frameKey = null;           // 当前底图对应的证据 id
  let signature = '';

  const job = () => (typeof liveState !== 'undefined' && liveState.epoch === caseEpoch ? liveState.job : null);
  let resultNumber = null;
  const num = n => resultNumber ? resultNumber(n) : String(n + 1).padStart(2, '0');
  const dimClass = id => /^S[1-5]$/.test(id || '') ? 'dim-noninteractive' : /^D[1-5]$/.test(id || '') ? 'dim-interactive' : '';
  const dimName = id => {const d = resolveL2(id); return d ? `${d.id} ${d.name}` : id || '';};
  const sevClass = s => s === '严重' ? 'sev-high' : s === '中等' ? 'sev-mid' : s === '轻微' ? 'sev-low' : 'sev-none';

  // ---- 底图与问题框 -------------------------------------------------------
  function imageFor(evidenceId) {
    const j = job();
    if (!evidenceId) return null;
    if (/^runtime-\d+$/.test(evidenceId)) {
      const step = Number(evidenceId.split('-')[1]);
      return j?.actions?.find(a => a.step === step)?.image || null;
    }
    if (evidenceId === 'screenshot-desktop') return j?.screenshots?.desktop || reviewState.screenshots.desktop?.dataUrl || null;
    if (evidenceId === 'screenshot-mobile') return j?.screenshots?.mobile || reviewState.screenshots.mobile?.dataUrl || null;
    return null;
  }
  function frameOf(i) {
    if (i?.region && imageFor(i.region.evidenceId)) return i.region.evidenceId;
    const id = i?.evidenceIds?.find(x => imageFor(x));
    return id || null;
  }
  function defaultFrame() {
    if (imageFor('screenshot-desktop')) return 'screenshot-desktop';
    for (const i of issues) {const f = frameOf(i); if (f) return f;}
    return null;
  }
  function frameLabel(id) {
    if (!id) return '';
    if (id === 'screenshot-desktop') return '桌面截图';
    if (id === 'screenshot-mobile') return '手机截图';
    return `操作后截图 · 第 ${id.split('-')[1]} 步`;
  }
  function setFrame(id) {
    const src = imageFor(id);
    frameKey = src ? id : null;
    const img = $('cvImage');
    $('cvStage').hidden = !src;
    // 适应宽度时不放大超过原始像素，避免手机截图被拉伸发糊
    if (src && img.getAttribute('src') !== src) {
      img.onload = () => {$('cvStage').style.maxWidth = img.naturalWidth + 'px'; drawBoxes();};
      img.src = src;
    }
    // 没有评审截图时，直接显示原始页面
    const html = !src && $('preview').srcdoc ? $('preview').srcdoc : '';
    $('cvLive').hidden = !html;
    $('cvEmpty').hidden = !!src || !!html;
    if (html && $('cvLiveFrame').srcdoc !== html) {liveHeight = 900; $('cvLiveFrame').srcdoc = html;}
    if (!html) $('cvLiveFrame').removeAttribute('srcdoc');
    $('cvFrameNote').textContent = src ? frameLabel(id) : html ? '原始页面 · 尚未评审，评审完成后会显示截图和问题框' : '';
    fitLive();
    drawBoxes();
    syncBar();
  }
  // ---- 试用页面：在证据区直接操作真实页面 --------------------------------
  let trying = false, tryWidth = 1280, foldBeforeTry = null;
  function trySrc() {
    const j = job();
    if (j?.id && !j.recorded) return {src: `/api/runs/${j.id}/site/`};
    const html = typeof currentHtml === 'string' && currentHtml.trim() ? currentHtml : $('preview').srcdoc;
    return html ? {srcdoc: html} : null;
  }
  function fitTry() {
    if (!trying) return;
    const wrap = $('cvTryFrameWrap'), f = $('cvTryFrame');
    const full = $('cvTryBox').classList.contains('full');
    const avail = full ? Math.max(320, window.innerWidth - 64) : Math.max(240, $('cvBoard').clientWidth - 24);
    // 全屏时高度跟着窗口走，页面在里面自己滚动；普通时保留设备比例
    const H = full ? Math.max(480, window.innerHeight - 120) : (tryWidth === 390 ? 844 : 900);
    const scale = Math.min(1, avail / tryWidth);
    f.style.width = tryWidth + 'px'; f.style.height = H + 'px'; f.style.transform = `scale(${scale})`;
    wrap.style.width = tryWidth * scale + 'px'; wrap.style.height = H * scale + 'px';
    $('cvTryNote').textContent = `可直接点击、输入、滚动 · ${tryWidth === 390 ? '手机' : '桌面'}宽度${scale < 1 ? ` · 已缩放至 ${Math.round(scale * 100)}%` : ''}`;
    for (const b of $('cvTryBox').querySelectorAll('[data-try]')) b.classList.toggle('on', b.dataset.try === (tryWidth === 390 ? 'mobile' : 'desktop'));
  }
  function loadTry(force) {
    const src = trySrc(), f = $('cvTryFrame');
    if (!src) return false;
    if (src.src) {
      f.removeAttribute('srcdoc');
      if (force || f.dataset.src !== src.src) {f.dataset.src = src.src; f.src = src.src + '?t=' + Date.now();}
    } else if (force || f.srcdoc !== src.srcdoc) {f.removeAttribute('src'); delete f.dataset.src; f.srcdoc = src.srcdoc;}
    return true;
  }
  function setTrying(on) {
    if (on && !loadTry(false)) return toast('没有可试用的页面');
    trying = on;
    if (!on && $('cvTryBox').classList.contains('full')) setFull(false);
    if (on) {foldBeforeTry = shell.classList.contains('cv-folded'); if (!foldBeforeTry) setFolded(true, false);}
    else if (foldBeforeTry === false) {setFolded(false, false);}
    if (!on) foldBeforeTry = null;
    // 跟随当前问题所在截图的宽度：手机截图上的问题，默认用手机宽度试
    if (on) tryWidth = frameKey === 'screenshot-mobile' ? 390 : tryWidth;
    $('cvTryBox').hidden = !on;
    $('cvStage').classList.toggle('cv-hide', on);
    $('cvLive').classList.toggle('cv-hide', on);
    $('cvEmpty').classList.toggle('cv-hide', on);
    $('cvFrames').classList.toggle('cv-hide', on);
    $('cvBoard').classList.toggle('trying', on);
    $('cvTry').classList.toggle('on', on);
    $('cvTry').setAttribute('aria-pressed', String(on));
    $('cvTry').querySelector('span').textContent = on ? '返回截图' : '试用页面';
    for (const id of ['cvZoom', 'cvOpenRaw']) $(id).classList.toggle('cv-hide', on);
    $('cvSeg').classList.toggle('cv-hide', on);
    $('cvFrameNote').textContent = on ? '真实页面 · 操作不会影响评审结果，重新载入可恢复初始状态' : (frameKey ? frameLabel(frameKey) : $('cvFrameNote').textContent);
    $('cvShownNote').classList.toggle('cv-hide', on);
    if (on) {fitTry(); requestAnimationFrame(fitTry);} else drawBoxes();
  }
  // 全屏试用：同一个 iframe 铺满窗口，操作进度不会丢
  function setFull(on) {
    const box = $('cvTryBox');
    box.classList.toggle('full', on);
    document.body.classList.toggle('cv-try-fullscreen', on);
    box.querySelector('[data-try="full"]').textContent = on ? '退出全屏' : '全屏试用';
    fitTry();
  }
  addEventListener('keydown', e => {if (e.key === 'Escape' && $('cvTryBox').classList.contains('full')) setFull(false);});
  addEventListener('resize', () => {if (trying) fitTry();});
  // 收起 / 展开右侧 Critic：收起后界面证据占满宽度，方便看清截图或试用页面
  function setFolded(on, remember = true) {
    shell.classList.toggle('cv-folded', on);
    $('cvRail').hidden = !on;
    $('cvFold').setAttribute('aria-expanded', String(!on));
    if ($('cvRailCount')) $('cvRailCount').textContent = issues.length ? String(issues.length) : '';
    if ($('cvRailCount')) $('cvRailCount').title = issues.length ? `共 ${issues.length} 条 Critic` : '';
    const sev = {'严重': 'high', '中等': 'mid', '轻微': 'low'};
    if ($('cvRailSev')) $('cvRailSev').innerHTML = Object.keys(sev).map(k => {
      const n = issues.filter(i => i.impactSeverity === k).length;
      return n ? `<i class="${sev[k]}" title="${k} ${n} 条">${n}</i>` : '';
    }).join('');
    if (remember) {try {localStorage.setItem('critic-cv-folded', on ? '1' : '0');} catch {}}
    // 布局变了，截图上的框和试用页面都要重新算尺寸
    requestAnimationFrame(() => {drawBoxes(); fitLive(); fitTry();});
  }
  $('cvFold').onclick = () => setFolded(true);
  $('cvRail').onclick = () => {setFolded(false); if (trying) foldBeforeTry = null;};
  try {if (localStorage.getItem('critic-cv-folded') === '1') setFolded(true);} catch {}
  $('cvTry').onclick = () => setTrying(!trying);
  $('cvTryBox').addEventListener('click', e => {
    const b = e.target.closest('[data-try]'); if (!b) return;
    if (b.dataset.try === 'reload') {loadTry(true); return;}
    if (b.dataset.try === 'full') {setFull(!$('cvTryBox').classList.contains('full')); return;}
    tryWidth = b.dataset.try === 'mobile' ? 390 : 1280; fitTry();
  });
  window.criticTrying = () => trying;

  // ---- 证据工具栏 ---------------------------------------------------------
  let actual = false;        // 原图 1:1
  let lastStepFrame = null;  // 最近一次查看的操作截图，切到桌面/手机后仍可一键切回
  const isStep = f => !!f && f !== 'screenshot-desktop' && f !== 'screenshot-mobile';
  function issueFrame() {
    const f = current >= 0 ? frameOf(issues[current]) : null;
    if (isStep(f)) return (lastStepFrame = f);
    if (isStep(frameKey)) return (lastStepFrame = frameKey);
    return lastStepFrame && imageFor(lastStepFrame) ? lastStepFrame : null;
  }
  function syncBar() {
    const live = !frameKey && !$('cvLive').hidden;
    const issueF = issueFrame();
    const seg = $('cvSeg');
    const iss = $('cvSegIssue');
    iss.hidden = live || !issueF;
    if (issueF) iss.querySelector('span').textContent = '操作截图 · 第 ' + issueF.split('-')[1] + ' 步';
    for (const b of seg.querySelectorAll('[data-view]')) {
      const v = b.dataset.view;
      const on = live ? (v === 'screenshot-mobile' ? liveWidth === 390 : v === 'screenshot-desktop' && liveWidth !== 390)
                      : (v === 'issue' ? !!issueF && frameKey === issueF : frameKey === v);
      b.classList.toggle('on', on);
      b.setAttribute('aria-selected', String(on));
      b.disabled = !live && v !== 'issue' && !imageFor(v);
      b.title = b.disabled ? '本次评审没有这张截图' : '';
    }
    $('cvZoom').disabled = !frameKey && !live;
    $('cvOpenRaw').disabled = !frameKey && !live;
    $('cvBoard').classList.toggle('actual', actual && !!frameKey);
  }
  // 原页面的实际高度：由页面内的检查脚本回报（与左侧预览同一机制）
  let liveHeight = 900;
  let liveWidth = 1280;      // 未评审时预览原页面：桌面 1280 / 移动 390
  addEventListener('message', e => {
    if (e.source !== $('cvLiveFrame').contentWindow || e.data?.critic !== nonce) return;
    if (e.data.type === 'ready') $('cvLiveFrame').contentWindow.postMessage({critic: nonce, type: 'scan'}, '*');
    if (e.data.type === 'results' && e.data.height) {liveHeight = Math.min(2400, Math.max(500, e.data.height)); fitLive();}
  });
  function fitLive() {
    if ($('cvLive').hidden) return;
    const W = liveWidth, H = liveHeight;
    const scale = Math.min(1, Math.max(200, $('cvBoard').clientWidth - 24) / W);
    const f = $('cvLiveFrame'), wrap = $('cvLiveWrap');
    f.style.width = W + 'px'; f.style.height = H + 'px'; f.style.transform = `scale(${scale})`;
    wrap.style.width = W * scale + 'px'; wrap.style.height = H * scale + 'px';
  }
  function drawBoxes() {
    const overlay = $('cvOverlay');
    overlay.replaceChildren();
    const img = $('cvImage');
    if (!frameKey || !img.naturalWidth) {$('cvShownNote').textContent = ''; return;}
    let shown = 0, elsewhere = 0;
    [...picked].sort((a, b) => a - b).forEach(n => {
      const i = issues[n], r = i?.region;
      if (!i) return;
      if (!r || r.evidenceId !== frameKey) {if (r) elsewhere++; return;}
      const w = r.imageWidth || img.naturalWidth, h = r.imageHeight || img.naturalHeight;
      const box = document.createElement('button');
      box.type = 'button';
      box.className = `cv-box ${sevClass(i.impactSeverity)}${n === current ? ' current' : ''}`;
      box.dataset.issue = n;
      box.title = `${num(n)} ${i.title}`;
      box.setAttribute('aria-label', `问题 ${num(n)}：${i.title}`);
      Object.assign(box.style, {left: 100 * r.x / w + '%', top: 100 * r.y / h + '%', width: 100 * r.width / w + '%', height: 100 * r.height / h + '%'});
      box.innerHTML = `<span>${num(n)}</span>`;
      overlay.append(box);
      shown++;
    });
    const noRegion = [...picked].filter(n => issues[n] && !issues[n].region).length;
    const parts = [];
    if (picked.size) parts.push(`显示 ${shown} 个问题框`);
    if (elsewhere) parts.push(`${elsewhere} 条在其他截图上`);
    if (noRegion) parts.push(`${noRegion} 条无框选`);
    $('cvShownNote').textContent = parts.join(' · ');
    renderFrames();
  }
  // 选中的问题分布在不同截图时，给出切换按钮，每张截图上同时显示属于它的所有框
  function pickedFrames() {
    const counts = new Map();
    for (const n of picked) {
      const f = issues[n]?.region && imageFor(issues[n].region.evidenceId) ? issues[n].region.evidenceId : null;
      if (f) counts.set(f, (counts.get(f) || 0) + 1);
    }
    return counts;
  }
  function renderFrames() {
    const counts = pickedFrames();
    if (frameKey && !counts.has(frameKey)) counts.set(frameKey, 0);
    const bar = $('cvFrames');
    if (counts.size < 2) {bar.hidden = true; bar.replaceChildren(); return;}
    bar.hidden = false;
    const order = id => id === 'screenshot-desktop' ? -2 : id === 'screenshot-mobile' ? -1 : Number(id.split('-')[1]);
    bar.innerHTML = [...counts].sort((a, b) => order(a[0]) - order(b[0])).map(([id, c]) =>
      `<button type="button" role="tab" aria-selected="${id === frameKey}" class="${id === frameKey ? 'on' : ''}" data-frame="${id}">${esc(frameLabel(id).replace('操作后截图 · ', ''))}<b>${c}</b></button>`).join('');
  }
  function busiestFrame() {
    const counts = [...pickedFrames()].sort((a, b) => b[1] - a[1]);
    return counts.length ? counts[0][0] : null;
  }

  // ---- 列表 ---------------------------------------------------------------
  // 通俗的维度名（与结果页卡片一致）
  const PLAIN = {S1: '内容功能', S2: '元素语义', S3: '元素样式', S4: '页面布局', S5: '配色风格',
    D1: '操作线索', D2: '操作执行', D3: '操作反馈', D4: '跨页接续', D5: '动画效果'};
  const SEV_RANK = {'严重': 0, '中等': 1, '轻微': 2};
  // 只改显示顺序：严重 → 中等 → 轻微，同级保持原编号；issues 本身不动
  function displayOrder() {
    return issues.map((_, n) => n).sort((a, b) =>
      (SEV_RANK[issues[a].impactSeverity] ?? 3) - (SEV_RANK[issues[b].impactSeverity] ?? 3) || a - b);
  }
  function where(i) {
    const id = i.region?.evidenceId || (i.evidenceIds || []).find(x => imageFor(x));
    const shot = id ? (id === 'screenshot-desktop' ? '桌面' : id === 'screenshot-mobile' ? '手机' : '第' + id.split('-')[1] + '步') : '';
    const area = (i.region?.label || '').replace(/[（(].*?[)）]/g, '').trim();
    return {shot, area};
  }
  function renderList() {
    $('cvCount').textContent = issues.length;
    const counts = {'严重': 0, '中等': 0, '轻微': 0};
    issues.forEach(i => {if (i.impactSeverity in counts) counts[i.impactSeverity]++;});
    $('cvSevSummary').innerHTML = issues.length ? [['严重', 'high'], ['中等', 'mid'], ['轻微', 'low']]
      .filter(([k]) => counts[k]).map(([k, c]) => `<span class="cv-sum-${c}">${k} ${counts[k]}</span>`).join('') : '';
    $('cvList').innerHTML = issues.length ? displayOrder().map(n => {
      const i = issues[n], sev = i.impactSeverity || '未定';
      const loc = where(i), impact = (i.impact || '').replace(/\s+/g, ' ').trim();
      const reviewed = !!i.humanReviewed;
      return `
      <div class="cv-item${picked.has(n) ? ' picked' : ''}${n === current ? ' current' : ''}" role="option" aria-selected="${picked.has(n)}" tabindex="0" data-item="${n}">
        <span class="cv-check" aria-hidden="true"></span>
        <span class="cv-sev ${sevClass(i.impactSeverity)}">${esc(sev)}</span>
        <div class="cv-item-main">
          <div class="cv-item-line1"><span class="cv-num">${num(n)}</span><span class="cv-item-title">${esc(i.title)}</span><span class="cv-dim ${dimClass(i.dimensionId)}">${esc(PLAIN[i.dimensionId] ? `${i.dimensionId} ${PLAIN[i.dimensionId]}` : i.dimensionId || '')}</span></div>
          ${loc.shot || loc.area ? `<div class="cv-item-loc">${loc.shot ? `<span class="cv-shot">${esc(loc.shot)}</span>` : ''}${loc.area ? `<span class="cv-area">${esc(loc.area)}</span>` : ''}</div>` : ''}
          ${impact ? `<div class="cv-item-line2"><span class="cv-impact"><b>影响</b>${esc(impact)}</span></div>` : ''}
        </div>
        <span class="cv-review-dot${reviewed ? ' done' : ''}" title="${reviewed ? '已人工复核' : '待复核'}" aria-label="${reviewed ? '已复核' : '待复核'}"></span>
      </div>`;
    }).join('') : `<div class="cv-list-empty">${scanned ? '本次没有 Critic 问题' : '尚无 Critic 建议'}</div>`;
  }

  // ---- 右下详情 / 复核 ------------------------------------------------------
  function detailView(i, n) {
    return `<div class="cv-detail-head"><div><h3>${num(n)} ${esc(i.title)}</h3>
        <div class="cv-chips"><span class="cv-chip ${dimClass(i.dimensionId)}">${esc(dimName(i.dimensionId))}</span>${i.impactSeverity ? `<span class="cv-chip ${sevClass(i.impactSeverity)}">${esc(i.impactSeverity)}</span>` : ''}${Number.isInteger(i.score) ? `<span class="cv-chip">本条 ${i.score} 分</span>` : ''}</div></div></div>
      <dl class="cv-fields">
        <dt>观察到的现象</dt><dd>${esc(i.evidence || '尚未填写')}</dd>
        <dt>对用户任务的影响</dt><dd>${esc(i.impact || '尚未填写')}</dd>
        <dt>改善建议</dt><dd>${esc(i.fix || '尚未填写')}</dd>
      </dl>
      <div class="cv-detail-foot"><span></span>
        <button type="button" class="cv-primary" id="cvStartReview">人工复核</button></div>`;
  }
  function reviewForm(i, n) {
    const original = i.modelReviewId ? reviewState.draft?.issues?.find(x => x.id === i.id) : null;
    const sevBtns = Object.keys(impactDescriptions).map(k => `<label class="rf-opt rf-sev rf-sev-${k === '严重' ? 'high' : k === '中等' ? 'mid' : 'low'}" title="${esc(impactDescriptions[k])}"><input type="radio" name="impactSeverity" value="${k}" required><span>${k}</span></label>`).join('');
    const field = (name, label, ph, rows = 2, req = true) =>
      `<label class="rf-field"><span class="rf-label">${label}</span><textarea name="${name}" rows="${rows}" ${req ? 'required' : ''} placeholder="${ph}"></textarea></label>`;
    return `<form id="cvForm" class="rf" novalidate>
      <div class="rf-head">
        <div><h3>复核 Critic ${num(n)}</h3><span class="cv-chip ${dimClass(i.dimensionId)}">${esc(dimName(i.dimensionId))}</span></div>
        ${original ? '<button type="button" class="cv-link" id="cvShowOriginal">对照模型原文 ▸</button>' : ''}
      </div>
      ${original ? `<div id="cvOriginal" class="rf-original" hidden>
        <p class="rf-original-title">${esc(original.title)}</p>
        <dl><dt>现象</dt><dd>${esc(original.evidence)}</dd><dt>影响</dt><dd>${esc(original.impact)}</dd><dt>建议</dt><dd>${esc(original.fix)}</dd>
        <dt>判断</dt><dd>${Number.isInteger(original.score) ? original.score + ' 分 · ' : ''}${esc(original.impactSeverity || '')}</dd></dl></div>` : ''}

      <section class="rf-group">
        <label class="rf-field"><span class="rf-label">问题标题</span><input name="title" required maxlength="200" placeholder="一句话说清问题"></label>
        ${field('evidence', '观察到的现象', '在哪里、看到了什么')}
        ${field('impact', '对用户任务的影响', '用户会遇到什么困难')}
        ${field('fix', '修改建议', '可直接执行的修改方式')}
        <div class="rf-choice rf-sev-row"><span class="rf-label">严重度</span><div class="rf-opts" role="radiogroup" aria-label="严重度">${sevBtns}</div><small class="rf-help" id="rfSevHelp"></small></div>
      </section>

      <div class="rf-foot"><span></span>
        <div class="cv-btns"><button type="button" class="cv-ghost" id="cvCancelReview">取消</button><button type="submit" class="cv-primary">保存复核</button></div></div>
    </form>`;
  }
  function renderDetail() {
    const box = $('cvDetail');
    const i = issues[current];
    if (!i) {
      reviewing = false;
      box.innerHTML = `<div class="cv-detail-empty"><h3>Critic 详情</h3><p>${issues.length ? '在上方列表中选择一条 Critic，查看具体问题与建议。' : (scanned ? '本次评审没有发现问题。' : '评审完成后，这里显示每条 Critic 的具体内容。')}</p></div>`;
      return;
    }
    box.innerHTML = reviewing ? reviewForm(i, current) : detailView(i, current);
    if (!reviewing) {$('cvStartReview').onclick = () => {reviewing = true; renderDetail();}; return;}
    const f = $('cvForm');
    for (const k of ['title', 'evidence', 'impact', 'fix']) f.elements[k].value = i[k] ?? '';
    const pick = (name, v) => {const r = f.querySelector(`input[name="${name}"][value="${v}"]`); if (r) r.checked = true;};
    if (i.impactSeverity) pick('impactSeverity', i.impactSeverity);
    // 文本框随内容自动长高，不再截断
    const grow = t => {t.style.height = 'auto'; t.style.height = t.scrollHeight + 2 + 'px';};
    f.querySelectorAll('textarea').forEach(t => {grow(t); t.addEventListener('input', () => grow(t));});
    requestAnimationFrame(() => f.querySelectorAll('textarea').forEach(grow));
    // 选项下方显示含义
    const help = () => {
      const v = f.querySelector('input[name="impactSeverity"]:checked')?.value;
      $('rfSevHelp').textContent = v ? `${v}：${impactDescriptions[v]}` : '请选择';
    };
    f.addEventListener('change', help); help();
    $('cvCancelReview').onclick = () => {reviewing = false; renderDetail();};
    if ($('cvShowOriginal')) $('cvShowOriginal').onclick = () => {const o = $('cvOriginal'); o.hidden = !o.hidden; $('cvShowOriginal').textContent = o.hidden ? '对照模型原文 ▸' : '收起模型原文 ▾';};
    f.onsubmit = e => {
      e.preventDefault();
      const data = Object.fromEntries(new FormData(f));
      const missing = [['title', '问题标题'], ['evidence', '观察到的现象'], ['impact', '对用户任务的影响'], ['fix', '修改建议']]
        .find(([k]) => !String(data[k] || '').trim());
      if (missing) {toast('请填写' + missing[1]); f.elements[missing[0]].focus(); return;}
      if (!data.impactSeverity) return toast('请选择严重度');
      const previous = issues[current];
      // 表单不再编辑评分与理由：沿用原值；严重度被人工改动时，理由注明来自人工复核
      const severityRationale = data.impactSeverity === previous.impactSeverity
        ? previous.severityRationale
        : `人工复核改为「${data.impactSeverity}」：${impactDescriptions[data.impactSeverity]}`;
      const next = classifyIssue({...previous, ...data, severityRationale, reviewComment: true, humanReviewed: true});
      addAudit('issue', next.id, previous, next);
      issues[current] = next;
      reviewing = false;
      toast('已保存本条 Critic 的复核');
      render();
    };
  }

  // ---- 整体刷新 -------------------------------------------------------------
  function sync() {
    // 输入或问题集合变化时，重置选择
    const sig = JSON.stringify([caseEpoch, job()?.id, issues.map(i => i.id || i.title), !!$('preview').srcdoc && $('preview').srcdoc.length]);
    if (sig !== signature) {
      signature = sig;
      picked.clear(); reviewing = false; lastStepFrame = null;
      // 换了评审对象：关掉试用并清空旧页面，避免看到上一个页面
      if (typeof trying !== 'undefined' && trying) setTrying(false);
      const tf = $('cvTryFrame'); if (tf) {tf.removeAttribute('src'); tf.removeAttribute('srcdoc'); delete tf.dataset.src;}
      current = issues.length ? 0 : -1;
      if (current >= 0) picked.add(0);
      setFrame(current >= 0 ? (frameOf(issues[0]) || defaultFrame()) : defaultFrame());
    }
    if (current >= issues.length) current = issues.length - 1;
    const name = typeof currentName !== 'undefined' ? currentName : '';
    $('cvTitle').textContent = name ? `${name} · Critic 复核` : 'Critic 复核';
    const file = window.currentFileName?.() || '';
    $('cvSub').textContent = [file, `共 ${issues.length} 条 Critic`].filter(Boolean).join(' · ');
    $('cvLocate').textContent = current >= 0 ? `当前定位：Critic ${num(current)}` : frameKey ? '当前定位：未选择' : '当前显示：原始页面';
    renderList(); drawBoxes(); syncBar();
    if (!reviewing || !$('cvForm')) renderDetail();
  }
  window.renderCriticView = sync;
  // 供“评审结果”总览页复用：同一套底图与选中逻辑
  window.criticEvidence = {imageFor, frameOf, frameLabel};
  const evidencePanel = shell.querySelector('.cv-evidence');
  const evidenceHome = evidencePanel.parentNode;
  const detailPanel = $('cvDetail'), detailHome = detailPanel.parentNode;
  window.mountResultCritic = (evidenceSlot, reviewSlot, numberForIssue) => {
    resultNumber = evidenceSlot && reviewSlot ? numberForIssue : null;
    if (evidenceSlot && reviewSlot) {
      if (evidencePanel.parentNode !== evidenceSlot) evidenceSlot.append(evidencePanel);
      if (detailPanel.parentNode !== reviewSlot) reviewSlot.append(detailPanel);
    } else if (evidencePanel.parentNode !== evidenceHome) {
      if (trying) setTrying(false);
      evidenceHome.prepend(evidencePanel);
      detailHome.append(detailPanel);
    }
  };
  window.focusCriticIssue = (n, {review = false, screenshot = false} = {}) => {
    sync();
    if (!issues[n]) return;
    if (screenshot && trying) setTrying(false);
    picked.clear(); picked.add(n); current = n; selected = n;
    reviewing = review;
    setFrame(frameOf(issues[n]) || defaultFrame());
    if (review) renderDetail();
    sync();
    const row = $('cvList').querySelector(`[data-item="${n}"]`);
    if (row) $('cvList').scrollTop = row.offsetTop - $('cvList').offsetTop - 4;
    revealCurrent();
  };
  const baseRender = window.render || render;
  window.render = render = function () {baseRender.apply(this, arguments); sync();};

  // 让当前问题框滚入证据区可见范围（手机长截图时尤其需要）
  function revealCurrent() {
    const run = () => {
      const box = $('cvOverlay').querySelector('.cv-box.current'), board = $('cvBoard');
      if (!box) return;
      const top = box.getBoundingClientRect().top - board.getBoundingClientRect().top + board.scrollTop;
      if (top < board.scrollTop || top + box.offsetHeight > board.scrollTop + board.clientHeight) board.scrollTop = Math.max(0, top - 60);
    };
    if ($('cvImage').complete) requestAnimationFrame(run); else $('cvImage').addEventListener('load', () => requestAnimationFrame(run), {once: true});
  }
  function focusIssue(n, toggle) {
    if (!issues[n]) return;
    if (toggle && picked.has(n) && n === current) {
      picked.delete(n);
      const rest = [...picked];
      current = rest.length ? rest[rest.length - 1] : -1;
    } else {
      picked.add(n); current = n;
    }
    reviewing = false;
    selected = current;
    const f = current >= 0 ? frameOf(issues[current]) : null;
    if (f && f !== frameKey) setFrame(f);
    sync();
    revealCurrent();
  }
  // 兼容旧入口：评分面板“查看该维度问题”等仍调用 selectIssue
  const baseSelect = selectIssue;
  window.selectIssue = selectIssue = n => {focusIssue(n, false); try {baseSelect(n);} catch {}};

  $('cvList').addEventListener('click', e => {const row = e.target.closest('[data-item]'); if (row) focusIssue(Number(row.dataset.item), true);});
  $('cvList').addEventListener('keydown', e => {
    const row = e.target.closest('[data-item]'); if (!row) return;
    if (e.key === 'Enter' || e.key === ' ') {e.preventDefault(); focusIssue(Number(row.dataset.item), true);}
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {e.preventDefault(); (e.key === 'ArrowDown' ? row.nextElementSibling : row.previousElementSibling)?.focus();}
  });
  $('cvOverlay').addEventListener('click', e => {
    const b = e.target.closest('[data-issue]'); if (!b) return;
    current = Number(b.dataset.issue); reviewing = false; selected = current; sync();
    $('cvList').querySelector(`[data-item="${current}"]`)?.scrollIntoView({block: 'nearest'});
  });
  $('cvAll').onclick = () => {
    issues.forEach((_, n) => picked.add(n));
    if (current < 0 && issues.length) current = 0;
    const f = busiestFrame(); if (f && f !== frameKey) setFrame(f);
    sync();
  };
  $('cvFrames').addEventListener('click', e => {
    const b = e.target.closest('[data-frame]'); if (!b) return;
    setFrame(b.dataset.frame);
    const onFrame = [...picked].filter(n => issues[n]?.region?.evidenceId === frameKey);
    if (onFrame.length && !onFrame.includes(current)) {current = onFrame[0]; selected = current; reviewing = false;}
    sync();
  });
  $('cvNone').onclick = () => {picked.clear(); sync();};
  $('cvSeg').addEventListener('click', e => {
    const b = e.target.closest('[data-view]'); if (!b || b.disabled) return;
    const v = b.dataset.view;
    if (!frameKey && !$('cvLive').hidden) {          // 尚未评审：切换原页面宽度
      liveWidth = v === 'screenshot-mobile' ? 390 : 1280; fitLive(); syncBar(); return;
    }
    const target = v === 'issue' ? issueFrame() : v;
    if (!target || !imageFor(target)) return toast('本次评审没有这张截图');
    setFrame(target);
    const onFrame = [...picked].filter(n => issues[n]?.region?.evidenceId === frameKey);
    if (onFrame.length && !onFrame.includes(current)) {current = onFrame[0]; selected = current; reviewing = false;}
    sync();
  });
  // 新窗口打开原始截图（data URL 不能直接作为顶层页面打开，先转成 blob）
  $('cvOpenRaw').onclick = async () => {
    if (!frameKey) {
      const html = currentHtml || $('cvLiveFrame').srcdoc; if (!html) return;
      const url = URL.createObjectURL(new Blob([html], {type: 'text/html'}));
      window.open(url, '_blank', 'noopener'); setTimeout(() => URL.revokeObjectURL(url), 60000); return;
    }
    const src = imageFor(frameKey);
    try {
      const blob = await (await fetch(src)).blob();
      const url = URL.createObjectURL(blob);
      window.open(url, '_blank', 'noopener'); setTimeout(() => URL.revokeObjectURL(url), 120000);
    } catch {toast('原图打开失败，请重试');}
  };
  $('cvZoom').onclick = () => {
    if (!frameKey) return $('cvOpenRaw').click();
    const img = $('cvImage');
    if (!img.naturalWidth) return toast('截图尚未加载完成');
    modal('界面证据 · ' + frameLabel(frameKey),
      `<div class="cv-zv-bar">
         <div class="cv-zv-group"><button type="button" class="cv-tool" data-z="out" title="缩小">−</button><span id="cvZvPct">100%</span><button type="button" class="cv-tool" data-z="in" title="放大">＋</button></div>
         <div class="cv-zv-group"><button type="button" class="cv-tool" data-z="fit">适应窗口</button><button type="button" class="cv-tool" data-z="one">原图 1:1</button></div>
         <span class="cv-zv-tip">Ctrl / ⌘ + 滚轮缩放 · 拖动平移 · 共 ${img.naturalWidth}×${img.naturalHeight}</span>
       </div>
       <div class="cv-zv-board" id="cvZvBoard"><div class="cv-stage cv-zv-stage" id="cvZoomStage"></div></div>`);
    const dlg = $('modal');
    dlg.classList.add('cv-zoom-modal');
    dlg.addEventListener('close', () => dlg.classList.remove('cv-zoom-modal'), {once: true});
    const stage = $('cvZoomStage'), board = $('cvZvBoard');
    const pic = img.cloneNode(); pic.removeAttribute('id');
    const boxes = $('cvOverlay').cloneNode(true); boxes.removeAttribute('id');
    stage.append(pic, boxes);
    const W = img.naturalWidth;
    let scale = 1;
    const fitScale = () => Math.min(1, (board.clientWidth - 24) / W);
    const apply = (next, cx, cy) => {
      const old = scale;
      scale = Math.max(0.1, Math.min(4, next));
      // 以鼠标位置（或视窗中心）为中心缩放，避免画面跳走
      const px = cx ?? board.clientWidth / 2, py = cy ?? board.clientHeight / 2;
      const ax = (board.scrollLeft + px) / old, ay = (board.scrollTop + py) / old;
      stage.style.width = W * scale + 'px';
      board.scrollLeft = ax * scale - px; board.scrollTop = ay * scale - py;
      $('cvZvPct').textContent = Math.round(scale * 100) + '%';
    };
    requestAnimationFrame(() => {apply(fitScale()); board.scrollTop = 0; board.scrollLeft = 0;});
    dlg.querySelector('.cv-zv-bar').addEventListener('click', e => {
      const z = e.target.closest('[data-z]')?.dataset.z; if (!z) return;
      if (z === 'in') apply(scale * 1.25);
      if (z === 'out') apply(scale / 1.25);
      if (z === 'fit') {apply(fitScale()); board.scrollTop = 0; board.scrollLeft = 0;}
      if (z === 'one') apply(1);
    });
    board.addEventListener('wheel', e => {
      if (!(e.ctrlKey || e.metaKey)) return;
      e.preventDefault();
      const r = board.getBoundingClientRect();
      apply(scale * (e.deltaY < 0 ? 1.12 : 1 / 1.12), e.clientX - r.left, e.clientY - r.top);
    }, {passive: false});
    let drag = null;
    board.addEventListener('pointerdown', e => {
      if (e.button !== 0) return;
      drag = {x: e.clientX, y: e.clientY, l: board.scrollLeft, t: board.scrollTop};
      board.setPointerCapture(e.pointerId); board.classList.add('dragging');
    });
    board.addEventListener('pointermove', e => {
      if (!drag) return;
      board.scrollLeft = drag.l - (e.clientX - drag.x); board.scrollTop = drag.t - (e.clientY - drag.y);
    });
    const end = () => {drag = null; board.classList.remove('dragging');};
    board.addEventListener('pointerup', end); board.addEventListener('pointercancel', end);
  };
  new ResizeObserver(() => {drawBoxes(); fitLive(); fitTry();}).observe($('cvBoard'));
  // 示例页面加载完成后，原页面预览随之更新
  let lastSrc = '';
  setInterval(() => {const s = $('preview').srcdoc || ''; if (s !== lastSrc) {lastSrc = s; if (!frameKey) sync();}}, 800);
  sync();
})();
