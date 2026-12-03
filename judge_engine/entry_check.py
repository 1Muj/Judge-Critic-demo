"""Same-kind entry consistency (DesignRepair-style property check, no model call).

Finds groups of controls that share a label (e.g. every "查看详情" button) and checks
whether each one is really implemented:

  * static: the handler of each control. A handler that only alerts its own label,
    alerts "TODO/开发中", or is empty is a placeholder; identical handlers in a list of
    items that never pass which item was chosen are flagged as "no object passed".
  * runtime: each control is clicked on a freshly loaded page (hidden views are made
    reachable by forcing visibility only for the click), and the result is recorded:
    did a dialog appear (and its text), did the visible page change.

The verdict for each group compares members: some navigate while others only alert
is the "only the first one is implemented" pattern. Findings are facts for the agents
to verify, not final judgments.
"""
from __future__ import annotations

import re

JS_GROUPS = r"""() => {
  const sel = 'button,a[href],[role=button],[onclick],input[type=button],input[type=submit]';
  const norm = s => (s || '').replace(/\s+/g, ' ').replace(/[\u{1F300}-\u{1FAFF}\u2600-\u27BF\uFE0F]/gu, '').trim();
  const nodes = [...document.querySelectorAll(sel)];
  const groups = {};
  nodes.forEach((e, i) => {
    const label = norm(e.innerText || e.value || e.getAttribute('aria-label') || e.title).slice(0, 30);
    if (!label || label.length > 20) return;
    e.setAttribute('data-entry-idx', String(i));
    const view = e.closest('[id$=Page],[id$=page],[id$=View],[id$=view],section[id],[data-page],[data-view]');
    (groups[label] = groups[label] || []).push({
      idx: i, onclick: (e.getAttribute('onclick') || '').slice(0, 160),
      href: e.getAttribute('href') || '', view: view ? (view.id || view.getAttribute('data-page') || '') : '',
      hidden: !(e.offsetWidth || e.offsetHeight || e.getClientRects().length),
      context: norm((e.closest('tr,li,[class*=card],[class*=item]') || e.parentElement || {}).innerText || '').slice(0, 60),
    });
  });
  return Object.entries(groups).filter(([k, v]) => v.length >= 2).map(([label, members]) => ({label, members}));
}"""

JS_CLICK = r"""(idx) => {
  const e = document.querySelector('[data-entry-idx="' + idx + '"]');
  if (!e) return {missing: true};
  // Make the control reachable without changing which handler it runs.
  for (let n = e; n && n !== document.body; n = n.parentElement) {
    const s = getComputedStyle(n);
    if (s.display === 'none') n.style.setProperty('display', 'block', 'important');
    if (s.visibility === 'hidden') n.style.setProperty('visibility', 'visible', 'important');
  }
  return {missing: false};
}"""

JS_VISIBLE = r"""() => {
  const vis = [...document.querySelectorAll('body *')].filter(e => e.offsetWidth || e.offsetHeight);
  const ids = vis.filter(e => e.id).map(e => e.id).slice(0, 400).join(',');
  return {ids, text: (document.body.innerText || '').slice(0, 4000)};
}"""

PLACEHOLDER_WORDS = ("todo", "开发中", "敬请期待", "待实现", "coming soon", "功能暂未", "暂未开放", "placeholder")


def _sample(members, limit):
    """Keep every distinct (view, handler) variant first, so a placeholder in another
    view is never crowded out by many identical list items; then fill up in order."""
    if len(members) <= limit:
        return list(members)
    seen, picked = set(), []
    for m in members:
        key = (m["view"], m["onclick"])
        if key not in seen:
            seen.add(key)
            picked.append(m)
    for m in members:
        if len(picked) >= limit:
            break
        if m not in picked:
            picked.append(m)
    picked = picked[:max(limit, len(seen))]
    return sorted(picked, key=lambda m: m["idx"])


def _static_kind(member, label):
    js = member["onclick"].strip()
    if not js and not member["href"]:
        return "no-inline-handler"
    m = re.fullmatch(r"\s*alert\(\s*['\"](.*?)['\"]\s*\)\s*;?\s*", js)
    if m:
        text = m.group(1).strip()
        if text == label or any(w in text.lower() for w in PLACEHOLDER_WORDS):
            return "placeholder-alert"
        return "alert-only"
    if re.fullmatch(r"\s*(void\(0\)|return false|;)?\s*;?\s*", js) and member["href"] in ("", "#", "javascript:void(0)"):
        return "empty"
    return "handler"


def check(page, max_groups: int = 12, max_members: int = 6) -> list[dict]:
    """Run on a loaded page. Each member is clicked on a reloaded page."""
    url = page.url
    groups = []
    for g in page.evaluate(JS_GROUPS):
        # Judge each view separately: a list's 8 detail buttons and a compare table's 3
        # are different groups, and mixing them hides both patterns.
        by_view = {}
        for m in g["members"]:
            by_view.setdefault(m["view"], []).append(m)
        for view, ms in by_view.items():
            if len(ms) >= 2:
                groups.append({"label": g["label"], "view": view, "members": ms})
    groups = groups[:max_groups]
    results = []
    for g in groups:
        label = g["label"]
        members = _sample(g["members"], max_members)
        for m in members:
            m["static"] = _static_kind(m, label)
        for m in members:
            dialogs = []
            handler = lambda d: (dialogs.append(d.message), d.dismiss())
            page.on("dialog", handler)
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=12000)
                page.wait_for_timeout(250)
                page.evaluate(JS_GROUPS)  # re-tag indexes on the fresh DOM
                if page.evaluate(JS_CLICK, m["idx"]).get("missing"):
                    m["runtime"] = "not-found"
                    continue
                before = page.evaluate(JS_VISIBLE)
                page.locator(f'[data-entry-idx="{m["idx"]}"]').click(timeout=3000, force=True)
                page.wait_for_timeout(350)
                after = page.evaluate(JS_VISIBLE)
                changed = before != after
                if dialogs and not changed:
                    m["runtime"] = "dialog-only"
                elif changed:
                    m["runtime"] = "view-changed"
                else:
                    m["runtime"] = "no-visible-change"
                m["dialog"] = dialogs[0][:60] if dialogs else ""
                m["after_text_head"] = after["text"][:80] if changed else ""
            except Exception as exc:  # measurement only; never a UI defect by itself
                m["runtime"] = "click-error"
                m["error"] = str(exc)[:120]
            finally:
                page.remove_listener("dialog", handler)
        results.append(_verdict(label, members, total=len(g["members"]), view=g["view"]))
    page.goto(url, wait_until="domcontentloaded", timeout=12000)
    return [r for r in results if r["finding"]]


def _verdict(label, members, total=None, view=""):
    works = [m for m in members if m.get("runtime") == "view-changed"]
    placeholder = [m for m in members if m["static"] in ("placeholder-alert", "empty")
                   or (m.get("runtime") == "dialog-only" and (m.get("dialog", "").strip() == label
                       or any(w in m.get("dialog", "").lower() for w in PLACEHOLDER_WORDS)))]
    handlers = {m["onclick"] for m in members if m["static"] == "handler"}
    same_target = (len(members) >= 3 and len(handlers) == 1 and not re.search(r"\(\s*[^)'\"\s]", next(iter(handlers)))
                   and len({m["context"] for m in members}) == len(members))
    finding = []
    if works and placeholder:
        finding.append("inconsistent: 同名入口中部分可用、部分为占位")
    elif placeholder:
        finding.append("placeholder: 同名入口为占位实现")
    if same_target:
        finding.append("no-object: 列表中每项入口调用完全相同且不传递所选对象")
    return {
        "label": label,
        "view": view,
        "count": total or len(members),
        "checked": len(members),
        "finding": finding,
        "members": [{"n": i + 1, "view": m["view"], "context": m["context"][:40], "onclick": m["onclick"][:80],
                     "static": m["static"], "runtime": m.get("runtime"), "dialog": m.get("dialog", "")}
                    for i, m in enumerate(members)],
    }


def summarize(results: list[dict], limit: int = 1500) -> list[str]:
    """One line per finding, for the Critic-side summary."""
    out = []
    for r in results:
        detail = "；".join(f"#{m['n']}({m['view'] or '-'}) {m['runtime']}"
                          + (f" alert「{m['dialog']}」" if m['dialog'] else "") for m in r["members"])
        out.append(f"「{r['label']}」@{r['view'] or '-'} ×{r['count']}（点了{r['checked']}个）："
                   f"{'/'.join(f.split(':')[0] for f in r['finding'])} — {detail}")
    text, kept = 0, []
    for line in out:
        if text + len(line) > limit:
            break
        kept.append(line)
        text += len(line)
    return kept
