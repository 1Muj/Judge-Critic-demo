/* Separate assessment from advice. Existing records keep their original source. */
(() => {
  const heading = document.querySelector('.heading');
  const oldNav = heading.querySelector('.workflow-nav');
  oldNav.hidden = true;
  heading.querySelector('h1').innerHTML = 'UI 评审工作台<span id="runBadge" class="run-badge" hidden>评审中</span>';
  const actions = document.createElement('div');
  actions.className = 'workspace-actions';
  actions.innerHTML = '<button type="button" id="workspaceHistory">评审记录</button><button type="button" id="workspaceSettings">评审设置</button>';
  actions.append($('agentStart'));
  heading.append(actions);
  $('inputTitle').textContent = '评审对象';
  $('reviewTitle').textContent = '评审设置';
  $('reviewSection').open = false;
  $('workspaceSettings').onclick = () => {
    $('reviewSection').open = !$('reviewSection').open;
    if ($('reviewSection').open) $('reviewSection').scrollIntoView({block:'nearest', behavior:'smooth'});
  };
  $('workspaceHistory').onclick = () => $('agentHistory').click();
  $('guide').onclick = () => modal('如何使用评审工作台', '<div class="guide-content"><h3>1. 选择评审对象</h3><p>在示例菜单中选择页面，或展开“评审对象”上传 HTML。在“评审设置”补充页面需求与希望验证的任务。</p><h3>2. 开始 Judge → Critic 评审</h3><p>Judge 先探索页面、验证任务并给出十维判断。Critic 再根据这些判断和证据整理具体问题与改善建议。</p><h3>3. 分别查看两个阶段</h3><p>“Judge 评估”展示任务验证情况、维度评分及依据。“Critic 建议”展示问题总览图；点击图中的范围，下方左侧显示对应画面，右侧展开具体建议。</p><h3>4. 回看与导出</h3><p>通过“评审记录”打开已有结果。Critic 页面可导出报告；Judge 的详细操作记录可单独导出。旧版记录没有 Judge 阶段时会明确提示。</p></div>');
  // Keep navigation IDs for old links; the two role views are the primary navigation.
  document.querySelector('.results-heading').hidden = true;
  $('overviewPanel').hidden = true;
  const results = $('resultsSection');
  results.removeAttribute('aria-labelledby');
  results.setAttribute('aria-label','Judge 与 Critic 结果');
  const navigation = document.createElement('div');
  navigation.className = 'role-navigation';
  const stage = (id, view, step, name, status, selected) => `<button id="${id}Tab" type="button" role="tab" aria-controls="${view}" aria-selected="${selected}" tabindex="${selected ? 0 : -1}"><span class="role-step">${step}</span><strong>${name}</strong><span id="${id}TabStatus" class="role-state" data-state="idle">${status}</span><span class="role-bar" role="progressbar" aria-label="${name}进度" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0"><i id="${id}Bar"></i></span><small id="${id}TabDetail" class="role-detail"></small></button>`;
  navigation.innerHTML = '<div class="run-progress"><span class="run-progress-label">执行进度</span><div class="role-tabs" role="tablist" aria-label="评审结果阶段">'
    + stage('judge', 'judgeView', '01', 'Judge 评估', '未开始', false)
    + '<span class="role-divider" aria-hidden="true"></span>'
    + stage('critic', 'criticView', '02', 'Critic 建议', '未开始', true)
    + '</div><button type="button" id="progressStop" class="progress-stop" hidden><span aria-hidden="true"></span>停止评审</button></div>';
  results.prepend(navigation);
  const judge = document.createElement('section');
  judge.id = 'judgeView'; judge.className = 'role-view'; judge.hidden = true;
  judge.setAttribute('role','tabpanel'); judge.setAttribute('aria-labelledby','judgeTab');
  judge.innerHTML = '<div class="role-view-heading"><div><h2>Judge 评估结果</h2></div></div><section id="judgeStage" aria-live="polite"></section>';
  const critic = document.createElement('section');
  critic.id = 'criticView'; critic.className = 'role-view';
  critic.setAttribute('role','tabpanel'); critic.setAttribute('aria-labelledby','criticTab');
  critic.innerHTML = '<div class="role-view-heading"><div><h2>Critic 设计建议</h2></div><span class="role-label critic-label">Critic</span></div><p id="criticVersionNotice" class="role-version-notice" hidden></p>';
  results.append(judge, critic);
  // Judge is visible in its own view; detailed execution logs remain optional.
  judge.append($('processPanel'));
  critic.append($('issueMap'), $('workbench'), $('scorePanel'), $('comparisonPanel'), document.querySelector('.taxonomy-panel'));
  $('scorePanel').querySelector('summary h2').textContent = 'Critic 十维评分与复核';
  $('scorePanel').open = false;
  $('processPanel').querySelector('summary h2').textContent = '任务验证与操作证据';
  const archive = document.createElement('section');
  archive.className = 'workspace-archive'; results.append(archive);
  archive.append($('reviewHistory'));
  $('reviewHistory').open = false;
  // Export belongs to the Critic report, rather than an unlabeled mixed report.
  critic.querySelector('.role-view-heading').append(document.querySelector('.export-menu'));
  document.querySelector('.findings-panel .panel-head strong').firstChild.textContent = 'Critic 建议 ';
  $('filterSummary').setAttribute('aria-live','polite');
  document.querySelector('footer').innerHTML = '<span>UI 评审工作台</span><span>Judge 评估 → Critic 建议</span>';

  // On narrow windows, case selection is a compact menu rather than a wall of buttons.
  const sidebar = document.querySelector('.sidebar');
  const caseMenu = document.createElement('details'); caseMenu.className = 'case-menu';
  caseMenu.innerHTML = '<summary>选择示例页面 <span aria-hidden="true">⌄</span></summary><div class="case-menu-content"></div>';
  for (const el of [...sidebar.querySelectorAll('.aside-caption, .case')]) caseMenu.lastElementChild.append(el);
  sidebar.insertBefore(caseMenu, sidebar.querySelector('.sidebar-foot'));
  // 示例页面默认只露出前 4 个，其余收进“查看全部示例”，可展开 / 收起
  const caseBox = caseMenu.querySelector('.case-menu-content');
  const allCases = [...caseBox.querySelectorAll('.case')];
  const extraCaps = [...caseBox.querySelectorAll('.aside-caption')].slice(1);
  allCases.slice(4).forEach(el => el.classList.add('case-extra'));
  extraCaps.forEach(el => el.classList.add('case-extra'));
  const toggle = document.createElement('button');
  toggle.type = 'button'; toggle.className = 'case-toggle'; toggle.setAttribute('aria-expanded', 'false');
  caseBox.append(toggle);
  const setCases = open => {
    caseBox.classList.toggle('cases-open', open);
    toggle.setAttribute('aria-expanded', String(open));
    toggle.innerHTML = open ? '收起示例 <span aria-hidden="true">↑</span>' : `查看全部示例 <span aria-hidden="true">→</span><small>${allCases.length}</small>`;
    try {localStorage.setItem('critic-cases-open', open ? '1' : '0');} catch {}
  };
  let casesOpen = false; try {casesOpen = localStorage.getItem('critic-cases-open') === '1';} catch {}
  setCases(casesOpen);
  toggle.onclick = () => setCases(!caseBox.classList.contains('cases-open'));
  // Sidebar entries reuse the existing workspace actions.
  $('sidebarHistory').onclick = () => $('agentHistory').click();
  $('sidebarNew').onclick = () => {
    $('inputSection').open = true;
    window.revealWorkspaceSection?.($('inputSection'));
    $('inputSection').scrollIntoView({block:'start', behavior:'smooth'});
    $('upload').click();
  };

  const narrow = matchMedia('(max-width:800px)');
  caseMenu.open = !narrow.matches;
  narrow.addEventListener('change', () => {caseMenu.open = !narrow.matches;});
  caseMenu.addEventListener('click', e => {if (narrow.matches && e.target.closest('.case')) caseMenu.open = false;});

  let role = 'critic', judgeSignature = '';
  function activate(next, focus = false) {
    role = next === 'judge' ? 'judge' : 'critic';
    for (const name of ['judge','critic']) {
      const on = name === role, button = $(name+'Tab');
      $(name+'View').hidden = !on; button.setAttribute('aria-selected',String(on)); button.tabIndex = on ? 0 : -1;
      if (on && focus) button.focus({preventScroll:true});
    }
    window.dispatchEvent(new Event('resize'));
  }
  for (const name of ['judge','critic']) $(name+'Tab').onclick = () => activate(name);
  $('progressStop').onclick = () => {
    modal('停止评审', '<div class="guide-content"><p>停止后，已完成的 Judge 检查点、操作和截图都会保留，之后可在评审记录里继续生成结果。</p><div class="gs-actions"><button type="button" class="gs-cancel" id="stopCancel">继续评审</button><button type="button" class="gs-save" id="stopConfirm">停止评审</button></div></div>');
    $('stopCancel').onclick = () => $('modal').close();
    $('stopConfirm').onclick = () => {$('modal').close(); $('agentStop').click();};
  };
  navigation.addEventListener('keydown', e => {
    if (!['ArrowLeft','ArrowRight','Home','End'].includes(e.key)) return;
    e.preventDefault(); activate(e.key==='Home'?'judge':e.key==='End'?'critic':role==='judge'?'critic':'judge', true);
  });
  const reveal = window.revealWorkspaceSection;
  window.revealWorkspaceSection = target => {
    if (target?.closest('#judgeView')) activate('judge');
    if (target?.closest('#criticView')) activate('critic');
    reveal?.(target);
  };
  window.showReviewRole = activate;
  window.revealRestoredReview = () => {
    activate(activeJob()?.workflow === 'judge-critic' ? 'judge' : 'critic');
    $('reviewHistory').open = false;
    $(role+'View').scrollIntoView({block:'start',behavior:'smooth'});
  };
  function activeJob() {return typeof liveState !== 'undefined' && liveState.epoch === caseEpoch ? liveState.job : null;}
  function radarPoint(cx, cy, radius, index, count) {
    const angle = (-Math.PI / 2) + (index * 2 * Math.PI / count);
    return [cx + radius * Math.cos(angle), cy + radius * Math.sin(angle)];
  }
  function judgeRadar(category, scores) {
    const dims = l2Dimensions.filter(d => d.category === category), n = dims.length;
    const W = 480, H = 332, cx = 240, cy = 158, R = 98, labelR = 126;
    const values = dims.map(d => {
      const found = scores.find(x => x.dimensionId === d.id);
      return found && found.score != null ? found.score : null;
    });
    const rated = values.filter(v => v != null).length;
    const ring = (radius, cls) => `<polygon class="${cls}" points="${dims.map((_, i) => radarPoint(cx, cy, radius, i, n).map(v => v.toFixed(1)).join(',')).join(' ')}"/>`;
    const grids = [1,2,3,4,5].map(k => ring(R * k / 5, k === 5 ? 'radar-ring radar-ring-outer' : 'radar-ring')).join('');
    const axes = dims.map((d, i) => {
      const [x, y] = radarPoint(cx, cy, R, i, n);
      return `<line class="radar-axis${values[i] == null ? ' radar-axis-pending' : ''}" x1="${cx}" y1="${cy}" x2="${x.toFixed(1)}" y2="${y.toFixed(1)}"/>`;
    }).join('');
    // 刻度只标在正上方那根轴上，避免与维度文字打架
    const scale = [1,2,3,4].map(k => {
      const [x, y] = radarPoint(cx, cy, R * k / 5, 0, n);
      return `<text class="radar-scale" x="${(x + 5).toFixed(1)}" y="${(y + 9).toFixed(1)}">${k}</text>`;
    }).join('');
    // 待评估的维度收到中心，而不是直接连过去——否则那条跨过去的边会被读成"分数很低"。
    const points = values.map((v, i) => v == null
      ? [cx, cy]
      : radarPoint(cx, cy, R * v / 5, i, n));
    const area = points.length >= 3
      ? `<polygon class="radar-area" points="${points.map(pt => pt.map(v => v.toFixed(1)).join(',')).join(' ')}"/>`
      : '';
    const scored = dims.map((d, i) => ({ i, v: values[i] })).filter(x => x.v != null);
    const dots = scored.map(x => {
      const [dx, dy] = radarPoint(cx, cy, R * x.v / 5, x.i, n);
      return `<circle class="radar-dot" cx="${dx.toFixed(1)}" cy="${dy.toFixed(1)}" r="3.4"/>`;
    }).join('');
    const labels = dims.map((d, i) => {
      const pending = values[i] == null;
      const [lx, ly] = radarPoint(cx, cy, labelR, i, n);
      const anchor = lx < cx - 14 ? 'end' : (lx > cx + 14 ? 'start' : 'middle');
      const valueY = (ly + 17).toFixed(1);
      const valueText = pending ? '待评估' : values[i] + ' 分';
      const valueCls = pending ? 'radar-value radar-value-pending' : 'radar-value';
      return `<text class="radar-label" x="${lx.toFixed(1)}" y="${(ly + 3).toFixed(1)}" text-anchor="${anchor}">${d.id} ${esc(d.name)}</text>`
           + `<text class="${valueCls}" x="${lx.toFixed(1)}" y="${valueY}" text-anchor="${anchor}">${valueText}</text>`;
    }).join('');
    return `<figure class="judge-radar ${category === '非交互' ? 'noninteractive' : 'interactive'}"><figcaption>${category}维度<span>${rated}/${n} 已评估</span></figcaption>`
         + `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${category}维度评分雷达图">`
         + grids + axes + scale + area + dots + labels + '</svg></figure>';
  }
  function judgeCharts(scores) {
    return `<section class="judge-dimensions"><div class="judge-radars">${judgeRadar('非交互', scores)}${judgeRadar('交互', scores)}</div></section>`;
  }
  function renderJudge(j) {
    const assessment = j?.workflow === 'judge-critic' ? j.judgeResult : null;
    const signature = JSON.stringify([j?.id, j?.state, j?.error, assessment]);
    if (signature === judgeSignature) return;
    judgeSignature = signature;
    const panel = $('judgeStage');
    const open = new Set([...panel.querySelectorAll('details[open]')].map(x=>x.dataset.dimension));
    if (!assessment) {
      const running = j?.workflow === 'judge-critic' && ['running','pending'].includes(j.state);
      const failed = j?.workflow === 'judge-critic' && ['failed','cancelled'].includes(j.state);
      const title = running ? 'Judge 正在评估' : failed ? 'Judge 尚未形成完整评估' : j ? '此记录未包含 Judge 评估' : '等待 Judge 评估';
      const message = running ? '正在探索页面并验证任务。评估完成后，各维度结果会显示在这里。' : failed ? (j.error || '本次评审未完成，可在下方查看已保存的过程。') : j ? '这是旧版评审记录，可切换到 Critic 查看已保存的建议。' : '选择页面后，点击“开始 Judge → Critic 评审”。';
      panel.innerHTML = `<div class="role-empty"><span class="role-empty-icon" aria-hidden="true">J</span><h3>${esc(title)}</h3><p>${esc(message)}</p>${j && !failed && !running?'<button type="button" id="openSavedCritic">查看 Critic 建议 →</button>':''}</div>`;
      if ($('openSavedCritic')) $('openSavedCritic').onclick=()=>activate('critic');
      return;
    }
    const scores = assessment.scores || [];
    panel.innerHTML = judgeCharts(scores);
  }
  window.renderJudgeWorkspace = j => {renderJudge(j); updateStatus(j);};
  window.judgeRadarCharts = judgeCharts;
  const stateText = {idle:'未开始', waiting:'等待中', running:'进行中', done:'已完成', failed:'未完成', legacy:'旧版记录'};
  function setStage(id, state, percent, detail, label) {
    const status = $(id+'TabStatus'), bar = $(id+'Bar');
    status.dataset.state = state;
    status.textContent = label || stateText[state];
    const value = Math.max(0, Math.min(100, Math.round(percent || 0)));
    bar.style.width = value + '%';
    bar.parentElement.setAttribute('aria-valuenow', String(value));
    bar.parentElement.dataset.state = state;
    $(id+'TabDetail').textContent = detail || '';
  }
  function updateStatus(j) {
    const combined = j?.workflow === 'judge-critic';
    const running = !!j && ['running','pending'].includes(j.state) && !j.recorded;
    const stopped = !!j && ['failed','cancelled'].includes(j.state);
    const count = issues.length;
    const currentReport = reviewState.draft?.reviewId === j?.id;
    const unfinished = combined && j.state !== 'completed' && !currentReport;
    // Judge
    if (!j) setStage('judge', 'idle', 0, '任务验证与维度判断');
    else if (!combined) setStage('judge', 'legacy', 0, '此记录没有 Judge 阶段');
    else if (j.judgeResult) setStage('judge', 'done', 100, j.judgeProgress?.detail || '评估完成');
    else if (running) setStage('judge', 'running', j.judgeProgress?.percent, j.judgeProgress?.detail || '准备中', '评估中');
    else setStage('judge', 'failed', j.judgeProgress?.percent, j.state === 'cancelled' ? '已停止' : '本次未完成');
    // Critic
    const cp = j?.criticProgress;
    if (combined && unfinished) {
      if (running && j.judgeResult) setStage('critic', 'running', cp?.percent, cp?.detail || '正在核对证据', '生成中');
      else if (running) setStage('critic', 'waiting', 0, '等待 Judge 完成', '等待中');
      else setStage('critic', 'failed', cp?.percent, j.state === 'cancelled' ? '已停止' : '本次未完成');
    } else if (scanned || (combined && j.state === 'completed')) setStage('critic', 'done', 100, `${count} 条建议`);
    else setStage('critic', 'idle', 0, '问题定位与改善建议');
    $('progressStop').hidden = !running;
    $('runBadge').hidden = !running;
    $('criticVersionNotice').hidden = !unfinished;
    $('criticVersionNotice').textContent = count ? '本次 Critic 尚未完成。下方保留的是上一版结果。' : '本次尚未生成 Critic 建议，请先查看 Judge 的评估进度。';
    $('processPanel').querySelector('summary h2').textContent = combined ? '任务验证与操作证据' : '旧版操作记录（非 Judge）';
    $('agentCoverage').hidden = !!(combined && j.judgeResult);
    // Optional process disclosure must not leak a result from the previous input.
    $('processPanel').hidden = !j;
  }
  window.renderRoleWorkspace = () => {const j=activeJob(); renderJudge(j); updateStatus(j);};
  window.renderRoleWorkspace();
  if (location.hash === '#workbench') {activate('critic'); requestAnimationFrame(()=>$('workbench').scrollIntoView({block:'start'}));}
})();
