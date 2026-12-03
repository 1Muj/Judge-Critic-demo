/* Disclosure state belongs to the workspace, never to the page under review. */
(() => {
  const storageKey = 'critic-workspace-panels-v1';
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(storageKey) || '{}') || {}; } catch {}
  if (typeof saved !== 'object' || Array.isArray(saved)) saved = {};

  function wrapOptionalPanel(id, title, wrapperId) {
    const panel = document.getElementById(id);
    const wrapper = document.createElement('details');
    wrapper.className = 'collapsible-panel';
    wrapper.id = wrapperId;
    const summary = document.createElement('summary');
    const heading = document.createElement('h2');
    heading.textContent = title;
    summary.append(heading);
    const meta = document.createElement('span');
    meta.className = 'panel-summary-meta';
    summary.append(meta);
    const content = document.createElement('div');
    content.className = 'collapsible-content';
    panel.before(wrapper);
    content.append(panel);
    wrapper.append(summary, content);
    const sync = () => {
      wrapper.hidden = panel.hidden;
      meta.textContent = id === 'agentPanel' ? document.getElementById('agentBadge').textContent : '';
    };
    new MutationObserver(sync).observe(panel, { attributes: true, attributeFilter: ['hidden'] });
    if (id === 'agentPanel') {
      new MutationObserver(sync).observe(document.getElementById('agentBadge'), { childList: true, subtree: true, characterData: true });
    }
    sync();
  }

  wrapOptionalPanel('humanComparison', '人工与模型对照', 'comparisonPanel');
  wrapOptionalPanel('agentPanel', '评审过程', 'processPanel');
  const panels = [...document.querySelectorAll('details.collapsible-panel')];
  for (const panel of panels) {
    panel.open = saved[panel.id] === true;
    panel.addEventListener('toggle', () => {
      saved[panel.id] = panel.open;
      try { localStorage.setItem(storageKey, JSON.stringify(saved)); } catch {}
      // Opening panels changes the available preview width in some layouts.
      window.dispatchEvent(new Event('resize'));
    });
  }

  window.revealWorkspaceSection = target => {
    for (let current = target; current; current = current.parentElement) {
      if (current.matches('details.collapsible-panel')) current.open = true;
    }
  };
  document.addEventListener('click', event => {
    const anchor = event.target.closest('a[href^="#"]');
    if (!anchor) return;
    const target = document.getElementById(anchor.getAttribute('href').slice(1));
    if (target) {
      window.revealWorkspaceSection(target);
      if (target.id === 'workbench') document.getElementById('showPageView').click();
    }
  });
  document.getElementById('collapseAllPanels').onclick = () => {
    for (const panel of panels) panel.open = false;
  };

  const updateInput = () => {
    document.getElementById('inputSummary').textContent = document.getElementById('caseName').textContent;
  };
  new MutationObserver(updateInput).observe(document.getElementById('caseName'), { childList: true, subtree: true, characterData: true });
  updateInput();
  const updateOverview = () => {
    const count = document.getElementById('openCount').textContent;
    const high = document.getElementById('highCount').textContent;
    document.getElementById('overviewSummary').textContent = count === '—' ? '尚未评审' : `待复核 ${count} · 严重 ${high}`;
  };
  for (const id of ['openCount', 'highCount']) {
    new MutationObserver(updateOverview).observe(document.getElementById(id), { childList: true, subtree: true, characterData: true });
  }
  updateOverview();
})();
