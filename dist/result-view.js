/* 评审结果总览：已完成的 Judge → Critic 评审打开后先看到这一页。
   由此进入“评分依据”（Judge 雷达图）或“Critic 复核”，两者都带“返回评审结果”。 */
(() => {
  const main = document.querySelector('main');
  const results = $('resultsSection');
  const ico = p => `<svg class="rv-ico" viewBox="0 0 24 24" aria-hidden="true">${p}</svg>`;
  const SHORT = {S1: '内容功能', S2: '元素语义', S3: '元素样式', S4: '页面布局', S5: '配色风格',
    D1: '操作线索', D2: '操作执行', D3: '结果反馈', D4: '跨页接续', D5: '动画效果'};

  // ---- 总览页骨架 ----------------------------------------------------------
  const page = document.createElement('section');
  page.id = 'resultPage';
  page.className = 'rv';
  page.innerHTML = `
    <button type="button" class="rv-back" data-rv-back="records">← 返回评审记录</button>
    <div class="rv-head">
      <div><h1><span id="rvTitle"></span><span class="rv-badge rv-badge-done" id="rvStateBadge">已完成</span></h1><p id="rvSub"></p></div>
      <button type="button" class="rv-stop" id="rvStop" hidden><span aria-hidden="true"></span>停止评审</button>
      <div class="rv-export" id="rvExportWrap">
        <button type="button" id="rvExport">${ico('<path d="M12 4v11M7 10l5 5 5-5"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/>')}导出报告</button>
        <button type="button" id="rvExportMore" aria-label="更多导出格式" aria-haspopup="true" aria-expanded="false"><i class="rv-chev"></i></button>
        <div class="rv-export-menu" id="rvExportMenu" hidden>
          <button type="button" data-export="md">Markdown 报告</button>
          <button type="button" data-export="json">JSON 完整记录</button>
          <button type="button" data-export="judge">Judge 操作记录</button>
        </div>
      </div>
    </div>
    <div class="rv-progress"><span class="rv-progress-label">执行进度</span>
      <div class="rv-stage" id="rvStageJudge"><span class="rv-step">01</span><b>Judge 评估</b><span class="rv-done" data-s="done">已完成</span><span class="rv-bar"><i></i></span></div>
      <span class="rv-sep"></span>
      <div class="rv-stage" id="rvStageCritic"><span class="rv-step">02</span><b>Critic 建议</b><span class="rv-done" data-s="done">已完成</span><span class="rv-bar"><i></i></span></div>
    </div>
    <div class="rv-tabs" role="tablist" aria-label="评审结果">
      <button type="button" id="rvJudgeTab" role="tab" aria-controls="rvJudgeSec" aria-selected="true">Judge</button>
      <button type="button" id="rvCriticTab" role="tab" aria-controls="rvCriticSec" aria-selected="false" tabindex="-1">Critic</button>
    </div>
    <section class="rv-sec" id="rvJudgeSec" role="tabpanel" aria-labelledby="rvJudgeTab">
      <span id="rvJudgeBadge" hidden></span><span id="rvJudgeMeta" hidden></span>
      <div class="rv-sec-wait" id="rvJudgeWait" hidden><i></i><div><b id="rvJudgeWaitTitle">Judge 正在评估</b><p id="rvJudgeWaitText"></p></div></div>
      <div class="rv-sec-body rv-judge" id="rvJudgeBody">
        <div class="rv-radars" id="rvRadars"></div>
      </div>
    </section>
    <section class="rv-sec" id="rvCriticSec" role="tabpanel" aria-labelledby="rvCriticTab" hidden>
      <header class="rv-sec-head"><h2>Critic 建议</h2><span class="rv-badge rv-badge-soft" id="rvCriticBadge">已完成</span><span class="rv-sec-meta" id="rvCriticMeta"></span></header>
      <div class="rv-sec-body rv-critic">
        <div id="rvEvidenceSlot" class="rv-evidence-slot"></div>
        <div id="rvReviewSlot" class="rv-review-slot"></div>
        <div class="rv-locate" id="rvLiveLocate"><h3>问题定位</h3>
          <div class="rv-shot" id="rvShot"><div class="rv-stage-img"><img id="rvImg" alt="问题定位截图"><div class="rv-marks" id="rvMarks"></div></div><p class="rv-shot-empty" id="rvShotEmpty">暂无可用的界面截图</p></div>
          <p class="rv-shot-note" id="rvShotNote"></p></div>
        <div class="rv-issues"><div class="rv-cards" id="rvCards"></div>
          <div class="rv-more" id="rvMore" hidden><i></i>正在生成更多建议…</div></div>
      </div>
    </section>`;
  main.insertBefore(page, results);

  // 详情页（评分依据 / Critic 复核）顶部的返回栏
  const back = document.createElement('div');
  back.id = 'rvDetailHead';
  back.className = 'rv-detail-head';
  back.innerHTML = `<button type="button" class="rv-back" data-rv-back="summary">← 返回评审结果</button>
    <div class="rv-judge-title"><h1 id="rvJudgeTitle"></h1><p id="rvJudgeSub"></p></div>`;
  results.prepend(back);

  // ---- 状态 ----------------------------------------------------------------
  let mode = 'work', lastKey = '', active = -1, tab = 'Judge', cardSignature = '';
  const dimensionRank = new Map(l2Dimensions.map((d, index) => [d.id, index]));
  const evidenceSlot = $('rvEvidenceSlot'), reviewSlot = $('rvReviewSlot');
  function selectTab(next, focus = false) {
    tab = next;
    for (const name of ['Judge', 'Critic']) {
      const button = $('rv'+name+'Tab'), on = name === tab;
      button.setAttribute('aria-selected', String(on));
      button.tabIndex = on ? 0 : -1;
      $('rv'+name+'Sec').hidden = !on;
      if (on && focus) button.focus();
    }
    window.dispatchEvent(new Event('resize'));
  }
  for (const name of ['Judge', 'Critic']) $('rv'+name+'Tab').onclick = () => selectTab(name);
  page.querySelector('.rv-tabs').onkeydown = e => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) return;
    e.preventDefault();
    selectTab(e.key === 'Home' ? 'Judge' : e.key === 'End' ? 'Critic' : tab === 'Judge' ? 'Critic' : 'Judge', true);
  };
  const job = () => (typeof liveState !== 'undefined' && liveState.epoch === caseEpoch ? liveState.job : null);
  let displayNumbers = new Map();
  const num = n => String(displayNumbers.get(n) ?? n + 1).padStart(2, '0');
  const dimClass = id => /^S[1-5]$/.test(id || '') ? 'dim-noninteractive' : /^D[1-5]$/.test(id || '') ? 'dim-interactive' : '';
  const sevCls = s => s === '严重' ? 'high' : s === '中等' ? 'mid' : 'low';
  const fileName = () => window.currentFileName?.() || 'index.html';

  function setMode(next) {
    mode = next;
    main.classList.toggle('rv-summary', mode === 'summary');
    main.classList.toggle('rv-detail', mode === 'judge' || mode === 'critic');
    main.classList.toggle('rv-detail-judge', mode === 'judge');
    main.classList.toggle('rv-detail-critic', mode === 'critic');
    if (mode !== 'work') $('sidebarHistory')?.classList.add('active');
    else if ($('recordsPage')?.hidden !== false) $('sidebarHistory')?.classList.remove('active');
    if (mode === 'judge') {window.showReviewRole?.('judge'); renderJudgeHead();}
    if (mode === 'critic') {window.showReviewRole?.('critic'); window.renderCriticView?.();}
    if (mode === 'summary') renderSummary();
    else window.mountResultCritic?.();
    window.dispatchEvent(new Event('resize'));
  }
  window.setResultMode = setMode;

  function autoMode() {
    const j = job();
    const done = !!j && j.workflow === 'judge-critic' && !j.contextInvalid && !j.recorded &&
      (j.state === 'completed' || j.state === 'running');
    const key = `${caseEpoch}|${j?.id || ''}`;
    const newRun = key !== lastKey;
    if (newRun) {
      active = -1;
      cardSignature = '';
      selectTab('Judge');
    }
    lastKey = key;
    if (mode !== (done ? 'summary' : 'work')) setMode(done ? 'summary' : 'work');
    if (done && newRun) window.scrollTo({top: 0});
  }

  // ---- 渲染 ----------------------------------------------------------------
  function taskState(item) {
    const r = String(item.result || '');
    if (/^PASS/i.test(r)) return 'pass';
    if (/^(FAIL|BLOCKED)/i.test(r)) return 'fail';
    return 'unk';
  }
  function renderSummary() {
    const j = job();
    if (!j) return;
    $('rvTitle').textContent = `${currentName} · 评审结果`;
    const judgeModel = j.judgeResult?.model;
    const criticModel = j.review?.model || j.model;
    const modelLabel = judgeModel && criticModel && judgeModel !== criticModel
      ? `Judge：${judgeModel} · Critic：${criticModel}`
      : criticModel || judgeModel || '模型未记录';
    $('rvSub').textContent = `${fileName()} · ${modelLabel}`;
    // Judge：十维雷达图（与评分依据页同一张图）
    const scores = j.judgeResult?.scores || [];
    const sig = JSON.stringify(scores.map(s => [s.dimensionId, s.score]));
    if ($('rvRadars').dataset.sig !== sig) {
      $('rvRadars').dataset.sig = sig;
      $('rvRadars').innerHTML = window.judgeRadarCharts ? window.judgeRadarCharts(scores) : '';
    }
    // 状态
    const running = j.state === 'running';
    renderState(j, running);
    const ready = !running && reviewState.draft?.reviewId === j.id;
    const firstMount = ready && !evidenceSlot.childElementCount;
    $('rvLiveLocate').hidden = ready;
    const list = cards();
    // Sort display entries without changing the indexes used by evidence and review actions.
    const rank = i => dimensionRank.get(i.dimensionId) ?? dimensionRank.size;
    const ordered = list.map((i, n) => ({i, n})).sort((a, b) => rank(a.i) - rank(b.i) || a.n - b.n);
    displayNumbers = new Map(ordered.map(({n}, position) => [n, position + 1]));
    if (ready) window.mountResultCritic?.(evidenceSlot, reviewSlot, num);
    else window.mountResultCritic?.();
    const pending = list.some(i => !i.humanReviewed);
    $('rvCriticMeta').textContent = running && !j.judgeResult ? 'Judge 完成后开始生成建议' : running ? `已生成 ${list.length} 条，持续更新`
      : !ready ? '建议尚未载入' : list.length ? `共 ${list.length} 条问题 · ${pending ? '待复核' : '已复核'}` : '本次没有发现问题';
    $('rvMore').hidden = !running || !j.judgeResult;
    if (firstMount || !list[active]) {
      active = ordered[0]?.n ?? -1;
      if (ready && active >= 0) window.focusCriticIssue?.(active);
    }
    const sigCards = JSON.stringify([j.id, ready, running, active, list]);
    if (cardSignature !== sigCards) {
      cardSignature = sigCards;
      $('rvCards').innerHTML = ordered.length ? ordered.map(({i, n}) => `
        <article class="rv-card${n === active ? ' on' : ''}" data-card="${n}">
          <div class="rv-card-head"><span class="rv-num">${num(n)}</span><h4><button type="button" class="rv-card-title" data-evidence="${n}">${esc(i.title)}</button></h4>
            <span class="rv-chip ${dimClass(i.dimensionId)}">${esc(SHORT[i.dimensionId] ? `${i.dimensionId} ${SHORT[i.dimensionId]}` : i.dimensionId || '')}</span>${i.impactSeverity ? `<span class="rv-chip rv-sev-${sevCls(i.impactSeverity)}">${esc(i.impactSeverity)}</span>` : ''}</div>
          <dl class="rv-card-fields"><dt>观察到的现象</dt><dd>${esc(i.evidence || '未提供')}</dd><dt>对用户任务的影响</dt><dd>${esc(i.impact || '未提供')}</dd><dt>改善建议</dt><dd>${esc(i.fix || '未提供')}</dd></dl>
          <div class="rv-card-actions"><button type="button" class="rv-link" data-evidence="${n}">查看证据 ↑</button>${ready ? `<button type="button" class="cv-primary" data-human-review="${n}">${i.humanReviewed ? '重新复核' : '人工复核'}</button>` : ''}</div>
        </article>`).join('') : `<div class="rv-cards-empty">${running ? (j.judgeResult ? '正在生成建议' : '等待 Judge 完成') : ready ? '本次没有发现问题' : '建议尚未载入'}</div>`;
    }
    if (!ready) renderShot();
  }
  function pickFrame() {
    const ev = window.criticEvidence;
    if (!ev) return null;
    const counts = new Map();
    const list = cards();
    for (const i of list) {const r = i.region; if (r && ev.imageFor(r.evidenceId)) counts.set(r.evidenceId, (counts.get(r.evidenceId) || 0) + 1);}
    const cur = list[active]?.region?.evidenceId;
    if (cur && counts.has(cur)) return cur;
    if (counts.has('screenshot-desktop')) return 'screenshot-desktop';
    const best = [...counts].sort((a, b) => b[1] - a[1])[0];
    return best ? best[0] : (ev.imageFor('screenshot-desktop') ? 'screenshot-desktop' : null);
  }
  let frame = null;
  function renderShot() {
    const ev = window.criticEvidence;
    frame = pickFrame();
    const src = frame && ev ? ev.imageFor(frame) : null;
    const img = $('rvImg');
    $('rvShotEmpty').hidden = !!src;
    img.parentElement.hidden = !src;
    if (src && img.getAttribute('src') !== src) {img.onload = drawMarks; img.src = src;}
    drawMarks();
  }
  function drawMarks() {
    const marks = $('rvMarks'), img = $('rvImg');
    marks.replaceChildren();
    if (!frame || !img.naturalWidth) {$('rvShotNote').textContent = ''; return;}
    let shown = 0;
    const list = cards();
    list.forEach((i, n) => {
      const r = i.region;
      if (!r || r.evidenceId !== frame) return;
      const w = r.imageWidth || img.naturalWidth, h = r.imageHeight || img.naturalHeight;
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'rv-mark' + (n === active ? ' on' : ''); b.dataset.mark = n;
      b.title = `${num(n)} ${i.title}`; b.setAttribute('aria-label', `问题 ${num(n)}：${i.title}`);
      Object.assign(b.style, {left: 100 * r.x / w + '%', top: 100 * r.y / h + '%', width: 100 * r.width / w + '%', height: 100 * r.height / h + '%'});
       b.innerHTML = `<span>${num(n)}</span>`;
      marks.append(b); shown++;
    });
    const rest = list.length - shown;
    $('rvShotNote').textContent = `${ev().frameLabel(frame)}${rest > 0 ? ` · 另有 ${rest} 条在其他截图或无框选，可在 Critic 复核中查看` : ''}`;
  }
  const ev = () => window.criticEvidence;
  function setActive(n, scroll) {
    if (!cards()[n]) return;
    const before = frame;
    active = n;
    $('rvCards').querySelectorAll('.rv-card').forEach(c => c.classList.toggle('on', Number(c.dataset.card) === n));
    if (pickFrame() !== before) renderShot(); else $('rvMarks').querySelectorAll('.rv-mark').forEach(m => m.classList.toggle('on', Number(m.dataset.mark) === n));
    if (scroll) $('rvCards').querySelector(`[data-card="${n}"]`)?.scrollIntoView({block: 'nearest', behavior: 'smooth'});
  }
  function cards() {
    const j = job();
    if (j?.state === 'running') return (j.criticProgress?.findings || []).map(f => ({...f, humanReviewed: false}));
    return issues;
  }
  function stage(id, state, percent, text) {
    const el = $(id), s = el.querySelector('.rv-done');
    s.dataset.s = state; s.textContent = text;
    el.querySelector('.rv-bar i').style.width = Math.max(state === 'running' ? 4 : 0, Math.min(100, Math.round(percent || 0))) + '%';
    el.querySelector('.rv-bar').dataset.s = state;
  }
  function renderState(j, running) {
    const judging = running && !j.judgeResult;
    $('rvJudgeWait').hidden = !judging;
    $('rvJudgeBody').classList.toggle('rv-wait-hide', judging);
    $('rvJudgeWaitTitle').textContent = j.queued ? '排队中' : 'Judge 正在评估';
    $('rvJudgeWaitText').textContent = j.queued ? '前面的案例跑完后会自动开始。'
      : j.judgeProgress?.detail ? `当前：${j.judgeProgress.detail}。完成后这里会显示十维评分。` : '正在规划任务、操作页面并评分。';
    const jb = $('rvJudgeBadge');
    jb.textContent = judging ? '评估中' : '已完成';
    jb.className = 'rv-badge ' + (judging ? 'rv-badge-run-soft' : 'rv-badge-soft');
    $('rvJudgeMeta').textContent = judging ? `已完成 ${Math.round(j.judgeProgress?.percent || 0)}%` : '';
    $('rvCriticSec').classList.toggle('rv-waiting', judging);
    const b = $('rvStateBadge');
    b.textContent = j.queued ? '排队中' : running ? '评审中' : '已完成';
    b.className = 'rv-badge ' + (j.queued ? 'rv-badge-wait' : running ? 'rv-badge-run' : 'rv-badge-done');
    // 批量脚本跑的案例由脚本控制，页面上不能停止
    $('rvStop').hidden = !running || !!j.batch;
    $('rvExportWrap').hidden = running;
    if (judging && j.queued) stage('rvStageJudge', 'waiting', 0, '排队中');
    else if (judging) stage('rvStageJudge', 'running', j.judgeProgress?.percent, '评估中');
    else stage('rvStageJudge', 'done', 100, '已完成');
    if (judging) stage('rvStageCritic', 'waiting', 0, '等待中');
    else if (running && j.queued) stage('rvStageCritic', 'waiting', 0, '排队中');
    else if (running) stage('rvStageCritic', 'running', j.criticProgress?.percent, '生成中');
    else stage('rvStageCritic', 'done', 100, '已完成');
    const cb = $('rvCriticBadge');
    cb.textContent = judging ? '等待中' : running ? '生成中' : '已完成';
    cb.className = 'rv-badge ' + (judging ? 'rv-badge-wait' : running ? 'rv-badge-run-soft' : 'rv-badge-soft');
    if (judging) $('rvCriticMeta').textContent = 'Judge 完成后开始生成建议';
  }
  function showLiveEvidence(n) {
    const f = cards()[n];
    if (!f) return;
    const id = f.region?.evidenceId || (f.evidenceIds || []).find(x => window.criticEvidence?.imageFor(x));
    const src = id && window.criticEvidence?.imageFor(id);
    if (!src) return toast('这条建议暂时没有可查看的截图证据');
    modal(`${num(n)} ${f.title}`, `<div class="cv-zoom"><div class="cv-stage" id="rvLiveStage"><img alt="证据截图"><div class="cv-overlay"></div></div></div><p class="action-shot-note">${esc(window.criticEvidence.frameLabel(id))} · 评审仍在进行，完成后可在 Critic 复核中逐条处理。</p>`);
    $('modal').classList.add('cv-zoom-modal');
    $('modal').addEventListener('close', () => $('modal').classList.remove('cv-zoom-modal'), {once: true});
    const stageEl = $('rvLiveStage'), img = stageEl.querySelector('img');
    img.onload = () => {
      const r = f.region; if (!r || r.evidenceId !== id) return;
      const w = r.imageWidth || img.naturalWidth, h = r.imageHeight || img.naturalHeight;
      const box = document.createElement('div'); box.className = 'cv-box sev-mid current';
      Object.assign(box.style, {left: 100 * r.x / w + '%', top: 100 * r.y / h + '%', width: 100 * r.width / w + '%', height: 100 * r.height / h + '%'});
      box.innerHTML = `<span>${num(n)}</span>`; stageEl.querySelector('.cv-overlay').append(box);
    };
    img.src = src;
  }
  $('rvStop').onclick = () => {
    modal('停止评审', '<div class="guide-content"><p>停止后，已完成的 Judge 评估和已生成的 Critic 建议都会保留，之后可在评审记录里继续生成结果。</p><div class="gs-actions"><button type="button" class="gs-cancel" id="rvStopCancel">继续评审</button><button type="button" class="gs-save" id="rvStopConfirm">停止评审</button></div></div>');
    $('rvStopCancel').onclick = () => $('modal').close();
    $('rvStopConfirm').onclick = () => {$('modal').close(); $('agentStop').click();};
  };
  function renderJudgeHead() {
    $('rvJudgeTitle').textContent = `${currentName} · Judge 评估`;
    $('rvJudgeSub').textContent = `${fileName()} · 十维评分依据`;
  }

  // ---- 交互 ----------------------------------------------------------------
  function jumpToEvidence(n, review = false) {
    if (!cards()[n]) return;
    selectTab('Critic');
    setActive(n, false);
    const target = evidenceSlot.childElementCount ? evidenceSlot : $('rvLiveLocate');
    if (target === evidenceSlot) window.focusCriticIssue?.(n, {review, screenshot: true});
    target.scrollIntoView({block: 'start', behavior: 'smooth'});
  }
  $('rvCards').addEventListener('click', e => {
    const review = e.target.closest('[data-human-review]');
    if (review) return jumpToEvidence(Number(review.dataset.humanReview), true);
    const card = e.target.closest('[data-card]');
    if (card && (e.target.closest('[data-evidence]') || !window.getSelection()?.toString())) {
      jumpToEvidence(Number(card.dataset.card));
    }
  });
  $('rvMarks').addEventListener('click', e => {
    const mark = e.target.closest('[data-mark]');
    if (mark) setActive(Number(mark.dataset.mark), true);
  });
  document.addEventListener('click', e => {
    const b = e.target.closest('[data-rv-back]'); if (!b) return;
    if (b.dataset.rvBack === 'records') window.showRecordsPage?.(true);
    else {setMode('summary'); window.scrollTo({top: 0});}
  });
  // 导出
  const menu = $('rvExportMenu');
  $('rvExport').onclick = () => $('exportMd').click();
  $('rvExportMore').onclick = e => {e.stopPropagation(); menu.hidden = !menu.hidden; $('rvExportMore').setAttribute('aria-expanded', String(!menu.hidden));};
  menu.addEventListener('click', e => {
    const b = e.target.closest('[data-export]'); if (!b) return;
    menu.hidden = true;
    ({md: () => $('exportMd').click(), json: () => $('exportJson').click(), judge: () => $('agentExport').click()})[b.dataset.export]();
  });
  document.addEventListener('click', e => {if (!e.target.closest('.rv-export')) {menu.hidden = true; $('rvExportMore').setAttribute('aria-expanded', 'false');}});
  new ResizeObserver(drawMarks).observe($('rvShot'));

  // ---- 跟随数据刷新 ---------------------------------------------------------
  const baseRender = window.render;
  window.render = render = function () {baseRender.apply(this, arguments); autoMode(); if (mode === 'summary') renderSummary();};
  const baseLive = window.renderLive;
  window.renderLive = renderLive = function () {baseLive.apply(this, arguments); autoMode(); if (mode === 'summary') renderSummary();};
  // 离开结果页：选择示例 / 新建评审
  for (const el of document.querySelectorAll('.sidebar .case, #sidebarNew')) el.addEventListener('click', () => {if (mode !== 'work') {lastKey = ''; setMode('work');}});
  const revealRestored = window.revealRestoredReview;
  window.revealRestoredReview = () => {
    if (mode === 'summary') window.scrollTo({top: 0});
    else revealRestored?.();
  };
  autoMode();
})();
