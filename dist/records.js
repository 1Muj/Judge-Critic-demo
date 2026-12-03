/* 评审记录：独立页面，替代工作台里的折叠表格。数据来自 /api/runs。 */
(() => {
  const main = document.querySelector('main');
  const page = document.createElement('section');
  page.id = 'recordsPage';
  page.className = 'records-page';
  page.hidden = true;
  page.innerHTML = `
    <button type="button" class="rv-back records-back" id="recordsBack">← 返回</button>
    <div class="records-heading"><h1>评审记录</h1><p>查看评审进度，回看问题与建议</p></div>
    <div class="records-card">
      <div class="records-tools">
        <label class="records-search"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg><input id="recordsSearch" type="search" placeholder="搜索评审名称或文件名" autocomplete="off"></label>
        <label class="records-select"><select id="recordsState" aria-label="按状态筛选"><option value="">全部状态</option><option value="completed">已完成</option><option value="running">评审中</option><option value="failed">失败</option><option value="cancelled">已停止</option></select></label>
        <label class="records-select records-time"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/></svg><select id="recordsTime" aria-label="按时间筛选"><option value="">全部时间</option><option value="1">今天</option><option value="7">最近 7 天</option><option value="30">最近 30 天</option></select></label>
        <button type="button" id="recordsRefresh" class="records-refresh" aria-label="刷新列表" title="刷新列表"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 11a8 8 0 0 0-14.3-4.9L4 8"/><path d="M4 4v4h4"/><path d="M4 13a8 8 0 0 0 14.3 4.9L20 16"/><path d="M20 20v-4h-4"/></svg></button>
      </div>
      <div class="records-table-wrap">
        <table class="records-table">
          <thead><tr><th>评审名称</th><th>状态</th><th>Critic 问题数</th><th><button type="button" id="recordsSort" class="records-sort">创建时间 <span aria-hidden="true">↓</span></button></th><th>操作</th></tr></thead>
          <tbody id="recordsRows"><tr><td colspan="5" class="records-empty">正在读取…</td></tr></tbody>
        </table>
      </div>
      <div class="records-foot">
        <span id="recordsTotal">共 0 条记录</span>
        <div class="records-pager">
          <button type="button" id="recordsPrev" aria-label="上一页">‹</button>
          <span id="recordsPages"></span>
          <button type="button" id="recordsNext" aria-label="下一页">›</button>
          <label class="records-select records-size"><select id="recordsSize" aria-label="每页条数"><option value="10">每页 10 条</option><option value="20">每页 20 条</option><option value="50">每页 50 条</option></select></label>
        </div>
      </div>
      <p id="recordsNotice" class="records-notice" role="status"></p>
    </div>`;
  main.prepend(page);

  const state = {rows: [], page: 1, size: 10, desc: true, open: false};
  const fileIcon = '<svg class="records-file" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5"/><path d="M11 12l-2 2.5 2 2.5M14 12l2 2.5-2 2.5"/></svg>';
  const fileNames = () => {
    const map = {'生活选物商店': 'shop.html'};
    if (typeof exampleCases !== 'undefined') for (const c of Object.values(exampleCases)) map[c.title] = c.file;
    return map;
  };
  window.currentFileName = () => {
    const key = document.querySelector('.case.selected')?.dataset.case;
    if (key === 'shop') return 'shop.html';
    if (key && typeof exampleCases !== 'undefined' && exampleCases[key]) return exampleCases[key].file;
    if (/\.html?$/i.test(currentName)) return currentName;
    const run = typeof liveState !== 'undefined' ? liveState.job : null;
    const saved = state.rows.flatMap(g => g.items).find(r => r.id === run?.id)?.fileName;
    return (saved && saved !== 'index.html' ? saved : fileNames()[currentName]) || saved || '';
  };
  const fmt = iso => {
    const d = new Date(iso);
    if (isNaN(d)) return '—';
    const p = n => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  };
  function badge(r) {
    if (r.contextInvalid) return '<span class="rec-badge rec-failed"><i></i>结果无效</span>';
    if (r.state === 'completed') return '<span class="rec-badge rec-done"><i></i>已完成</span>';
    if (r.state === 'running' && r.queued) return '<span class="rec-badge rec-queued"><i></i>排队中</span>';
    if (r.state === 'running') return '<span class="rec-badge rec-running"><i></i>评审中</span>';
    if (r.state === 'cancelled') return '<span class="rec-badge rec-stopped"><i></i>已停止</span>';
    const reason = r.error ? historyErrorLabel(r.error).replace(/[；。].*$/, '') : '';
    return `<span class="rec-badge rec-failed"><i></i>失败${reason ? `<small>${esc(reason)}</small>` : ''}</span>`;
  }
  function action(r) {
    if (r.contextInvalid) return `<button type="button" data-history-open="${r.id}">查看详情</button>`;
    if (r.state === 'completed') return `<button type="button" data-history-open="${r.id}">查看结果</button>`;
    if (r.state === 'running') return `<button type="button" data-history-open="${r.id}">查看进度</button>`;
    if (r.canResume) return `<button type="button" data-history-resume="${r.id}">继续生成</button>`;
    return `<button type="button" data-history-open="${r.id}">查看详情</button>`;
  }
  function menu(r, group) {
    const items = [];
    if (r.state !== 'completed' || r.contextInvalid) items.push(`<button type="button" data-history-open="${r.id}">打开记录</button>`);
    if (r.canResume && !r.contextInvalid && r.state !== 'running') items.push(`<button type="button" data-history-resume="${r.id}">继续生成结果</button>`);
    if (r.state !== 'running' && r.hasInput && !r.contextInvalid) items.push(`<button type="button" data-history-restart="${r.id}">重新评审</button>`);
    if (group && group.items.length > 1) items.push(`<button type="button" data-history-previous="${group.key}">以往批次（${group.items.length}）</button>`);
    if (!items.length) return '<span class="rec-more-empty"></span>';
    return `<details class="rec-more"><summary aria-label="更多操作">•••</summary><div class="rec-menu">${items.join('')}</div></details>`;
  }
  function filtered() {
    const q = $('recordsSearch').value.trim().toLowerCase();
    const st = $('recordsState').value;
    const days = Number($('recordsTime').value);
    const now = Date.now();
    const startOfToday = new Date(); startOfToday.setHours(0, 0, 0, 0);
    let list = state.rows.filter(({current: r}) => {
      if (q && !(r.name.toLowerCase().includes(q) || (r.fileName || '').toLowerCase().includes(q))) return false;
      if (st && (st === 'failed' ? !(r.state === 'failed' || r.contextInvalid) : r.state !== st || r.contextInvalid)) return false;
      if (days) {
        const t = new Date(r.startedAt).getTime();
        if (days === 1 ? t < startOfToday.getTime() : now - t > days * 864e5) return false;
      }
      return true;
    });
    list = list.sort((a, b) => String(a.current.startedAt).localeCompare(String(b.current.startedAt)) * (state.desc ? -1 : 1));
    return list;
  }
  function render() {
    const list = filtered();
    const pages = Math.max(1, Math.ceil(list.length / state.size));
    state.page = Math.min(state.page, pages);
    const slice = list.slice((state.page - 1) * state.size, state.page * state.size);
    $('recordsRows').innerHTML = slice.map(g => {
      const r = g.current;
      const sev = r.severityCounts;
      const bar = sev && r.criticCount ? `<span class="rec-sevbar" aria-hidden="true">${[['严重', 'high'], ['中等', 'mid'], ['轻微', 'low']].map(([k, c]) => sev[k] ? `<i class="${c}" style="flex:${sev[k]}"></i>` : '').join('')}</span>
        <span class="rec-sevs">${[['严重', 'high'], ['中等', 'mid'], ['轻微', 'low']].map(([k, c]) => sev[k] ? `<span class="${c}" title="${k} ${sev[k]} 条">${k} ${sev[k]}</span>` : '').join('')}</span>` : '';
      const count = r.criticCount === null || r.criticCount === undefined ? '<span class="rec-dash">—</span>' : `<div class="rec-count-box"><b>${r.criticCount} 条</b>${bar}</div>`;
      return `<tr><td><div class="rec-name"><span class="rec-file-tile">${fileIcon}</span><div><strong>${esc(r.name)}</strong><small>${esc(r.fileName || 'index.html')}</small></div></div></td><td>${badge(r)}</td><td class="rec-count">${count}</td><td class="rec-time">${fmt(r.startedAt)}</td><td><div class="rec-actions">${action(r)}${menu(r, g)}</div></td></tr>`;
    }).join('') || `<tr><td colspan="5" class="records-empty">${state.rows.length ? '没有符合条件的记录' : '尚无评审记录。开始一次评审后，进度和结果会出现在这里。'}</td></tr>`;
    $('recordsTotal').textContent = `共 ${list.length} 条记录`;
    $('recordsPages').innerHTML = Array.from({length: pages}, (_, i) => i + 1)
      .filter(n => pages <= 7 || n === 1 || n === pages || Math.abs(n - state.page) <= 1)
      .map((n, i, arr) => (i && n - arr[i - 1] > 1 ? '<span class="rec-gap">…</span>' : '') + `<button type="button" data-page="${n}" class="${n === state.page ? 'active' : ''}">${n}</button>`).join('');
    $('recordsPrev').disabled = state.page <= 1;
    $('recordsNext').disabled = state.page >= pages;
    $('recordsSort').querySelector('span').textContent = state.desc ? '↓' : '↑';
  }
  async function load() {
    if (location.protocol === 'file:') {$('recordsNotice').textContent = '评审记录需要通过本地评审服务打开。'; state.rows = []; render(); return;}
    try {
      const d = await api('/api/runs');
      const names = fileNames();
      for (const r of d.runs) if (!r.fileName || r.fileName === 'index.html') r.fileName = names[r.name] || 'index.html';
      state.rows = groupHistoryRuns(d.runs);
      historyRunGroups = new Map(state.rows.map(g => [g.key, g]));
      $('recordsNotice').textContent = '';
      render();
    } catch (e) {$('recordsNotice').textContent = '评审记录读取失败：' + e.message;}
  }

  function show(open) {
    state.open = open;
    page.hidden = !open;
    for (const el of main.children) if (el !== page) el.classList.toggle('records-hidden', open);
    $('sidebarHistory')?.classList.toggle('active', open);
    if (open) {backLabel(); load(); window.scrollTo({top: 0});}
  }
  window.showRecordsPage = show;
  // 返回到打开记录页之前的页面（工作台或评审结果）
  $('recordsBack').onclick = () => {
    window.showRecordsPage(false);
    const m = document.querySelector('main').className;
    $('recordsBack').blur();
    window.scrollTo({top: 0});
    if (!/rv-/.test(m)) window.showReviewRole?.('critic');
  };
  const backLabel = () => {
    const m = document.querySelector('main').className;
    $('recordsBack').textContent = /rv-summary|rv-detail/.test(m) ? '← 返回评审结果' : '← 返回工作台';
  };

  // 打开某条记录后回到工作台
  const restore = restoreLiveRun;
  window.restoreLiveRun = restoreLiveRun = async id => {if (state.open) show(false); return restore(id);};

  page.addEventListener('click', e => {
    const more = e.target.closest('details.rec-more');
    page.querySelectorAll('details.rec-more[open]').forEach(d => {if (d !== more) d.open = false;});
    const pageBtn = e.target.closest('[data-page]');
    if (pageBtn) {state.page = Number(pageBtn.dataset.page); render(); return;}
    if (e.target.closest('[data-history-open],[data-history-resume],[data-history-restart],[data-history-previous]')) {
      if (more) more.open = false;
      historyClick(e);
    }
  });
  document.addEventListener('click', e => {if (!e.target.closest('details.rec-more')) page.querySelectorAll('details.rec-more[open]').forEach(d => d.open = false);});
  for (const id of ['recordsSearch']) $(id).addEventListener('input', () => {state.page = 1; render();});
  for (const id of ['recordsState', 'recordsTime']) $(id).addEventListener('change', () => {state.page = 1; render();});
  $('recordsSize').addEventListener('change', e => {state.size = Number(e.target.value); state.page = 1; render();});
  $('recordsSort').onclick = () => {state.desc = !state.desc; render();};
  $('recordsPrev').onclick = () => {state.page--; render();};
  $('recordsNext').onclick = () => {state.page++; render();};
  $('recordsRefresh').onclick = load;
  setInterval(() => {if (state.open && !document.hidden) load();}, 10000);

  // 所有“评审记录”入口都打开独立页面
  $('sidebarHistory').onclick = () => window.showRecordsPage(true);
  $('workspaceHistory').onclick = () => window.showRecordsPage(true);
  $('agentHistory').onclick = () => window.showRecordsPage(true);
  for (const el of document.querySelectorAll('.sidebar .case')) el.addEventListener('click', () => {if (state.open) show(false);}, true);
  // 旧的折叠表格不再显示在工作台里
  $('reviewHistory').closest('.workspace-archive')?.setAttribute('hidden', '');
})();
