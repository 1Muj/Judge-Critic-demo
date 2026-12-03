/* 新建评审：独立页面。左侧上传与预览，右侧评审配置，点“开始评审”直接发起 Judge → Critic。 */
(() => {
  const main = document.querySelector('main');
  const page = document.createElement('section');
  page.id = 'newReviewPage';
  page.className = 'nr-page';
  page.hidden = true;
  const ico = (path, cls = 'nr-ico') => `<svg class="${cls}" viewBox="0 0 24 24" aria-hidden="true">${path}</svg>`;
  page.innerHTML = `
    <div class="records-heading"><h1>新建评审</h1><p>上传页面，确认预览，再开始评审</p></div>
    <div class="nr-grid">
      <section class="nr-card nr-left">
        <div class="nr-left-head"><h2>评审页面</h2>
          <button type="button" class="nr-upload" id="nrUpload">${ico('<path d="M12 16V4M7 9l5-5 5 5"/><path d="M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4"/>')}上传 HTML</button>
          <input type="file" id="nrFile" accept=".html,.htm" hidden></div>
        <div class="nr-file" id="nrFileRow">
          ${ico('<path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5"/>')}
          <span id="nrFileName" class="nr-file-name">未选择页面</span>
          <span id="nrFileState" class="nr-file-state" hidden>${ico('<circle cx="12" cy="12" r="9"/><path d="M8.5 12.2l2.4 2.4 4.6-4.8"/>', 'nr-ok')}已加载</span>
          <button type="button" id="nrRemove" class="nr-remove" hidden>移除</button>
        </div>
        <p class="nr-hint">支持 .html 文件，也可拖拽到预览区</p>
        <div class="nr-preview-head">
          <div class="nr-preview-tabs"><span class="nr-preview-label">页面预览</span>
            <div class="nr-seg" role="tablist" aria-label="预览尺寸">
              <button type="button" role="tab" data-vp="desktop" class="on" aria-selected="true">${ico('<rect x="3" y="4" width="18" height="12" rx="1.5"/><path d="M8 20h8M12 16v4"/>')}桌面端</button>
              <button type="button" role="tab" data-vp="mobile" aria-selected="false">${ico('<rect x="7" y="3" width="10" height="18" rx="2"/><path d="M11 18h2"/>')}移动端</button>
            </div></div>
          <button type="button" class="nr-open" id="nrOpen">${ico('<path d="M14 4h6v6M20 4l-8 8M10 5H5v14h14v-5"/>')}新窗口打开</button>
        </div>
        <div class="nr-preview" id="nrDrop">
          <div class="nr-frame-wrap" id="nrFrameWrap"><iframe id="nrFrame" title="评审页面预览" sandbox="allow-scripts" tabindex="-1"></iframe></div>
          <div class="nr-empty" id="nrEmpty">${ico('<path d="M12 16V4M7 9l5-5 5 5"/><path d="M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4"/>')}<p>上传 HTML，或把文件拖到这里</p><small>也可以在左侧选择示例页面</small></div>
          <div class="nr-drag" id="nrDrag">松开以加载 HTML</div>
        </div>
      </section>
      <section class="nr-card nr-right">
        <h2>评审配置</h2><p class="nr-sub">选择模型并开始自动评审</p>
        <label class="nr-field">评审名称<input id="nrName" maxlength="150" placeholder="例如：生活选物商店 · 首次评审"></label>
        <label class="nr-field">评审模型<span class="nr-select"><select id="nrModel"><option>默认模型（使用全局配置）</option></select></span><small id="nrModelNote">使用接口配置中的模型</small></label>
        <details class="nr-extra"><summary>${ico('<path d="M20 12.5l-7.8 7.8a5 5 0 0 1-7.1-7.1l8.5-8.5a3.3 3.3 0 0 1 4.7 4.7l-8.5 8.5a1.7 1.7 0 0 1-2.4-2.4l7.8-7.8"/>', 'nr-clip')}<span><b>补充材料（选填）</b><small>操作记录、已有评审结果</small></span><i class="nr-chev"></i></summary>
          <div class="nr-extra-body">
            <label class="nr-field">人工操作记录<textarea id="nrNotes" rows="3" placeholder="填写操作步骤和实际结果"></textarea></label>
            <div class="nr-extra-btns"><button type="button" id="nrImportDraft">导入已有评审结果（JSON）</button><button type="button" id="nrImportRuntime">导入运行态证据（JSON）</button></div>
          </div></details>
        <p class="nr-conn" id="nrConn"><i></i><span>正在检查评审服务…</span></p>
        <button type="button" class="nr-start" id="nrStart">开始评审 <span aria-hidden="true">→</span></button>
      </section>
    </div>`;
  main.prepend(page);

  const st = {fileName: '', vp: 'desktop', html: '', userEditedName: false};
  let lastSrc = null;

  // ---- 预览 --------------------------------------------------------------
  function syncPreview() {
    const has = typeof currentHtml === 'string' && currentHtml.trim() && $('preview').srcdoc;
    $('nrEmpty').hidden = !!has;
    $('nrFrameWrap').hidden = !has;
    $('nrFileState').hidden = !has;
    $('nrRemove').hidden = !has;
    $('nrFileRow').classList.toggle('loaded', !!has);
    st.fileName = window.currentFileName?.() || (has ? 'index.html' : '');
    $('nrFileName').textContent = has ? st.fileName || currentName : '未选择页面';
    if (has && $('preview').srcdoc !== lastSrc) {lastSrc = $('preview').srcdoc; $('nrFrame').srcdoc = lastSrc;}
    if (!has) {lastSrc = null; $('nrFrame').removeAttribute('srcdoc');}
    if (!st.userEditedName) $('nrName').value = has ? `${currentName.replace(/\.html?$/i, '')} · 首次评审` : '';
    fitFrame();
  }
  function fitFrame() {
    const wrap = $('nrFrameWrap'), frame = $('nrFrame'), box = $('nrDrop');
    const w = st.vp === 'mobile' ? 390 : 1280, h = st.vp === 'mobile' ? 844 : 860;
    const avail = Math.max(200, box.clientWidth - 28);
    const scale = Math.min(1, avail / w, st.vp === 'mobile' ? 560 / h : 1);
    frame.style.width = w + 'px'; frame.style.height = h + 'px';
    frame.style.transform = `scale(${scale})`;
    wrap.style.width = w * scale + 'px'; wrap.style.height = h * scale + 'px';
  }
  page.querySelector('.nr-seg').addEventListener('click', e => {
    const b = e.target.closest('[data-vp]'); if (!b) return;
    st.vp = b.dataset.vp;
    page.querySelectorAll('.nr-seg button').forEach(x => {const on = x === b; x.classList.toggle('on', on); x.setAttribute('aria-selected', String(on));});
    fitFrame();
  });
  new ResizeObserver(fitFrame).observe($('nrDrop'));
  $('nrOpen').onclick = () => {
    if (!currentHtml) return toast('请先上传或选择页面');
    const url = URL.createObjectURL(new Blob([currentHtml], {type: 'text/html'}));
    window.open(url, '_blank', 'noopener');
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  };

  // ---- 上传 / 拖拽 / 移除 ---------------------------------------------------
  async function loadFile(f) {
    if (!f) return;
    if (!/\.html?$/i.test(f.name)) return toast('请上传 .html 文件');
    if (f.size > 5 * 1024 * 1024) return toast('HTML 请控制在 5 MB 以内');
    const html = await f.text();
    window.resetModelReview?.(); ++caseEpoch; runtimeIssues = [];
    currentName = f.name; source = '上传 HTML';
    document.querySelectorAll('.case').forEach(e => e.classList.remove('selected'));
    mount(html, true); updateMeta();
    st.userEditedName = false; syncPreview();
    toast('已加载 ' + f.name);
  }
  $('nrUpload').onclick = () => $('nrFile').click();
  $('nrFile').onchange = e => {loadFile(e.target.files[0]); e.target.value = '';};
  const drop = $('nrDrop');
  drop.addEventListener('dragover', e => {e.preventDefault(); drop.classList.add('dragging');});
  drop.addEventListener('dragleave', e => {if (!drop.contains(e.relatedTarget)) drop.classList.remove('dragging');});
  drop.addEventListener('drop', e => {e.preventDefault(); drop.classList.remove('dragging'); loadFile(e.dataTransfer.files[0]);});
  $('nrEmpty').onclick = () => $('nrFile').click();
  $('nrRemove').onclick = () => {
    window.resetModelReview?.(); ++caseEpoch; runtimeIssues = [];
    currentName = '未选择页面'; source = '';
    document.querySelectorAll('.case').forEach(e => e.classList.remove('selected'));
    mount('', false); currentHtml = ''; updateMeta();
    st.userEditedName = false; syncPreview();
  };
  $('nrName').addEventListener('input', () => {st.userEditedName = true;});

  // ---- 补充材料 -----------------------------------------------------------
  $('nrImportDraft').onclick = () => $('importModelDraft').click();
  $('nrImportRuntime').onclick = () => $('runtime').click();

  // ---- 服务状态 -----------------------------------------------------------
  function syncConn() {
    const ok = typeof liveState !== 'undefined' && liveState.configured;
    const known = typeof liveState !== 'undefined' && liveState.workflow !== null;
    $('nrConn').classList.toggle('ok', ok);
    $('nrConn').classList.toggle('bad', known && !ok);
    $('nrConn').querySelector('span').textContent = ok ? '评审服务已连接' : (known ? ($('agentConnection').textContent || '评审服务未连接') : '正在检查评审服务…');
    if (ok && liveState.criticModel) $('nrModel').options[0].textContent = `默认模型（${liveState.criticModel}）`;
    $('nrStart').disabled = !ok || liveState.job?.state === 'running';
  }

  // ---- 开始评审 -----------------------------------------------------------
  $('nrStart').onclick = async () => {
    if (!currentHtml || !currentHtml.trim()) return toast('请先上传或选择要评审的页面');
    if (!liveState.configured) return toast('评审服务未连接');
    if (liveState.job?.state === 'running') return toast('已有评审在运行，请先停止或等待完成');
    const name = $('nrName').value.trim() || currentName;
    $('generationPrompt').value = '';
    $('operationNotes').value = $('nrNotes').value.trim();
    $('nrStart').disabled = true;
    try {
      const j = await api('/api/runs', {inputId: reviewState.inputId, html: currentHtml, name, fileName: st.fileName,
        requirement: '', task: ''});
      clearTimeout(liveState.poll);
      liveState.job = j; liveState.epoch = caseEpoch; liveState.applied = null; liveState.follow = true;
      try {sessionStorage.setItem('critic-active-run', j.id);} catch {}
      show(false);
      renderLive(); rememberRun(j.id); refreshHistory(); window.showReviewRole?.('judge'); pollLive();
      window.scrollTo({top: 0, behavior: 'smooth'});
      toast('评审已开始');
    } catch (e) {toast(e.message); syncConn();}
  };

  // ---- 页面切换 -----------------------------------------------------------
  function show(open) {
    page.hidden = !open;
    if (open) window.showRecordsPage?.(false);
    for (const el of main.children) if (el !== page && el.id !== 'recordsPage') el.classList.toggle('nr-hidden', open);
    $('sidebarNew').classList.toggle('active', open);
    if (open) {syncPreview(); syncConn(); window.scrollTo({top: 0});}
  }
  window.showNewReviewPage = show;
  $('sidebarNew').onclick = () => show(true);
  // 评审记录页打开时关闭新建页
  const showRecords = window.showRecordsPage;
  if (showRecords) window.showRecordsPage = open => {if (open) show(false); showRecords(open);};
  for (const id of ['sidebarHistory', 'workspaceHistory', 'agentHistory']) {
    const el = $(id), handler = el.onclick;
    el.onclick = e => {show(false); window.showRecordsPage?.(true);};
  }
  // 在新建页上点示例页面：加载示例并留在新建页
  for (const el of document.querySelectorAll('.sidebar .case')) el.addEventListener('click', () => {
    if (page.hidden) return;
    st.userEditedName = false;
    setTimeout(syncPreview, 50); setTimeout(syncPreview, 600);
  });
  // 预览随示例加载完成而更新
  const baseUpdate = updateMeta;
  window.updateMeta = updateMeta = function () {baseUpdate.apply(this, arguments); if (!page.hidden) syncPreview();};
  setInterval(() => {if (!page.hidden) {syncConn(); if ($('preview').srcdoc !== lastSrc) syncPreview();}}, 1500);

  // 工作台里不再显示“评审对象”块；顶部改成新建评审入口
  $('inputSection').classList.add('nr-legacy');
})();
