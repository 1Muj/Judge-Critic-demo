"""Stage A: deterministic evidence, no model calls.

Two streams, following DesignRepair (ICSE'25):
  * code stream   -- static facts read from the HTML/CSS/JS source;
  * render stream -- Playwright renders the page once and measures it (computed
                     styles, contrast, overflow, tap targets, overlaps, animations).
Screenshots are captured programmatically at fixed viewports and at fixed times
after load, following ArtifactsBench, instead of being chosen by an agent.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

DESKTOP = {"width": 1440, "height": 900}
MOBILE = {"width": 390, "height": 844}

# --------------------------------------------------------------------------- code stream

def code_facts(html: str) -> dict:
    lower = html.lower()
    styles = "\n".join(re.findall(r"<style[^>]*>(.*?)</style>", html, re.S | re.I))
    scripts = "\n".join(re.findall(r"<script[^>]*>(.*?)</script>", html, re.S | re.I))

    def top(pattern, text, n=12, flags=re.I):
        return [k for k, _ in Counter(m.strip() for m in re.findall(pattern, text, flags)).most_common(n)]

    transitions = top(r"transition\s*:\s*([^;}{]+)", styles + scripts)
    animations = top(r"animation\s*:\s*([^;}{]+)", styles + scripts)
    durations = sorted({d for d in re.findall(r"(\d*\.?\d+m?s)\b", " ".join(transitions + animations))})
    events = Counter(re.findall(r"addEventListener\(\s*['\"](\w+)", scripts))
    inline = Counter(re.findall(r"\son(click|change|input|submit|keydown|keyup|mouseover|mouseenter)\s*=", lower))
    for k, v in inline.items():
        events[k] += v
    colors = top(r"(#[0-9a-f]{3,8}\b|rgba?\([^)]*\)|hsla?\([^)]*\))", styles, 16)
    return {
        "html_chars": len(html), "css_chars": len(styles), "js_chars": len(scripts),
        "element_counts": {t: lower.count("<" + t) for t in
                           ("section", "nav", "header", "footer", "form", "button", "input", "select",
                            "textarea", "img", "svg", "dialog", "table", "ul", "a ")},
        "headings": [re.sub(r"<[^>]+>", "", h).strip()[:60]
                     for h in re.findall(r"<h[1-3][^>]*>(.*?)</h[1-3]>", html, re.S | re.I)][:20],
        "event_bindings": dict(events.most_common(12)),
        "view_switching": {
            "display_none_toggles": len(re.findall(r"\.style\.display\s*=", scripts)),
            "class_toggles": top(r"classList\.(?:add|remove|toggle)\(\s*['\"]([\w-]+)", scripts, 10),
            "hash_or_history": bool(re.search(r"location\.hash|pushState|hashchange", scripts)),
            "data_view_attrs": len(re.findall(r"data-(?:page|view|tab|screen|step)\s*=", lower)),
        },
        "state_persistence": sorted({m for m in re.findall(r"(localStorage|sessionStorage|indexedDB)", scripts)}),
        "feedback_patterns": {k: len(re.findall(p, html, re.I)) for k, p in {
            "alert/confirm": r"\b(?:alert|confirm)\s*\(", "toast": r"toast", "modal/dialog": r"modal|<dialog",
            "aria-live": r"aria-live", "disabled_state": r"\.disabled\s*=|disabled\b", "loading": r"loading|spinner"}.items()},
        "form_validation": {k: len(re.findall(p, lower)) for k, p in {
            "required": r"\brequired\b", "pattern": r"\bpattern=", "setCustomValidity": r"setcustomvalidity",
            "error_text": r"error|错误|请输入|不能为空"}.items()},
        "css": {
            "transitions": transitions, "animations": animations, "durations": durations,
            "keyframes": top(r"@keyframes\s+([\w-]+)", styles),
            "media_queries": top(r"@media([^{]+)", styles, 8),
            "css_variables": len(set(re.findall(r"--[\w-]+\s*:", styles))),
            "color_literals_top": colors,
            "font_families": top(r"font-family\s*:\s*([^;}{]+)", styles, 6),
        },
        "external_urls": top(r"(?:src|href)=['\"](https?://[^'\"]+)", html, 8),
    }


# ------------------------------------------------------------------------- render stream

JS_PROBE = r"""(mobile) => {
  const W = innerWidth, H = innerHeight;
  const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.display !== 'none' && s.visibility !== 'hidden' && +s.opacity > 0.05; };
  const desc = e => { let d = e.tagName.toLowerCase(); if (e.id) d += '#' + e.id;
    else if (e.classList.length) d += '.' + [...e.classList].slice(0, 2).join('.');
    const t = (e.innerText || e.getAttribute('aria-label') || e.getAttribute('alt') || '').replace(/\s+/g, ' ').trim();
    return t ? d + ' "' + t.slice(0, 40) + '"' : d; };
  const rgb = c => { const m = (c || '').match(/[\d.]+/g); return m ? m.map(Number) : null; };
  const lum = ([r, g, b]) => { const f = v => { v /= 255; return v <= .03928 ? v / 12.92 : Math.pow((v + .055) / 1.055, 2.4); };
    return .2126 * f(r) + .7152 * f(g) + .0722 * f(b); };
  const bgOf = e => { for (let n = e; n; n = n.parentElement) { const c = rgb(getComputedStyle(n).backgroundColor);
      if (c && (c.length < 4 || c[3] > 0.5)) return c; if (getComputedStyle(n).backgroundImage !== 'none') return null; }
    return [255, 255, 255]; };
  const texts = [];
  for (const e of document.body.querySelectorAll('*')) {
    if (!vis(e)) continue;
    const own = [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim().length > 0);
    if (own) texts.push(e);
    if (texts.length > 600) break;
  }
  const sizes = {}, fams = {}, colors = {}, lowContrast = [], lcSeen = {};
  for (const e of texts) {
    const s = getComputedStyle(e), fs = parseFloat(s.fontSize);
    sizes[Math.round(fs)] = (sizes[Math.round(fs)] || 0) + 1;
    const fam = s.fontFamily.split(',')[0].replace(/['"]/g, '').trim(); fams[fam] = (fams[fam] || 0) + 1;
    colors[s.color] = (colors[s.color] || 0) + 1;
    const fg = rgb(s.color), bg = bgOf(e);
    if (fg && bg) { const a = lum(fg), b = lum(bg), ratio = (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
      const large = fs >= 24 || (fs >= 18.66 && +s.fontWeight >= 700);
      if (ratio < (large ? 3 : 4.5)) { const k = desc(e) + '|' + ratio.toFixed(2);
        if (lcSeen[k]) lcSeen[k].count++; else { lcSeen[k] = {el: desc(e), ratio: +ratio.toFixed(2), fontSize: fs, count: 1}; lowContrast.push(lcSeen[k]); } } }
  }
  const sortObj = (o, n) => Object.entries(o).sort((a, b) => b[1] - a[1]).slice(0, n);
  const inter = [...document.querySelectorAll('button,a[href],input,select,textarea,[role=button],[onclick],[tabindex]')].filter(vis);
  const small = mobile ? inter.map(e => [e, e.getBoundingClientRect()]).filter(([e, r]) => r.width < 44 || r.height < 44)
      .slice(0, 15).map(([e, r]) => ({el: desc(e), size: [Math.round(r.width), Math.round(r.height)]})) : [];
  const unnamed = inter.filter(e => !(e.innerText || '').trim() && !e.getAttribute('aria-label') && !e.getAttribute('title')
      && !e.getAttribute('placeholder') && !e.value && !e.querySelector('img[alt]')).slice(0, 10).map(desc);
  const overlaps = [];
  const pinned = e => { for (let n = e; n && n !== document.body; n = n.parentElement) { const p = getComputedStyle(n).position; if (p === 'fixed' || p === 'sticky') return true; } return false; };
  const rects = inter.slice(0, 150).filter(e => !pinned(e)).map(e => [e, e.getBoundingClientRect()]);
  for (let i = 0; i < rects.length && overlaps.length < 10; i++) for (let j = i + 1; j < rects.length; j++) {
    const [a, ra] = rects[i], [b, rb] = rects[j]; if (a.contains(b) || b.contains(a)) continue;
    const w = Math.min(ra.right, rb.right) - Math.max(ra.left, rb.left), h = Math.min(ra.bottom, rb.bottom) - Math.max(ra.top, rb.top);
    if (w > 4 && h > 4 && w * h > 0.3 * Math.min(ra.width * ra.height, rb.width * rb.height)) overlaps.push([desc(a), desc(b)]); }
  const clipped = [], offscreen = [];
  for (const e of document.body.querySelectorAll('*')) {
    if (!vis(e)) continue; const s = getComputedStyle(e), r = e.getBoundingClientRect();
    if ((s.overflow === 'hidden' || s.textOverflow === 'ellipsis' || s.overflowX === 'hidden') && e.scrollWidth > e.clientWidth + 2 && (e.innerText || '').trim())
      clipped.length < 10 && clipped.push(desc(e));
    if (r.right > W + 2 && r.width < W * 3) offscreen.length < 10 && offscreen.push({el: desc(e), right: Math.round(r.right)});
  }
  const anims = (document.getAnimations ? document.getAnimations() : []).slice(0, 15).map(a => {
    const t = a.effect && a.effect.getTiming ? a.effect.getTiming() : {};
    return {name: a.animationName || a.transitionProperty || a.constructor.name, duration: t.duration, iterations: t.iterations,
            easing: t.easing, target: a.effect && a.effect.target ? desc(a.effect.target) : ''}; });
  return {
    viewport: [W, H], page_height: document.documentElement.scrollHeight,
    horizontal_overflow: document.documentElement.scrollWidth > W + 1, scroll_width: document.documentElement.scrollWidth,
    font_sizes: sortObj(sizes, 10), font_families: sortObj(fams, 5), text_colors: sortObj(colors, 8),
    low_contrast: lowContrast.sort((a, b) => a.ratio - b.ratio).slice(0, 12), low_contrast_total: lowContrast.reduce((a, x) => a + x.count, 0),
    small_tap_targets: small, unnamed_controls: unnamed, overlapping_controls: overlaps,
    clipped_text: clipped, beyond_viewport: offscreen,
    images_without_alt: [...document.images].filter(i => vis(i) && !i.alt).slice(0, 8).map(desc),
    broken_images: [...document.images].filter(i => vis(i) && i.complete && i.naturalWidth === 0).slice(0, 8).map(desc),
    headings: [...document.querySelectorAll('h1,h2,h3')].filter(vis).slice(0, 15).map(h => h.tagName + ' ' + h.innerText.trim().slice(0, 40)),
    interactive_count: inter.length, running_animations: anims,
  };
}"""


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def capture(browser, base_url: str, out: Path, errors: list[str]) -> dict:
    """Render once per viewport; return screenshot catalogue and DOM probe facts."""
    out.mkdir(parents=True, exist_ok=True)
    shots, probes = [], {}
    for label, viewport, max_shots in (("DESKTOP", DESKTOP, 3), ("MOBILE", MOBILE, 2)):
        ctx = browser.new_context(viewport=viewport, device_scale_factor=1, locale="zh-CN",
                                  timezone_id="Asia/Shanghai", is_mobile=label == "MOBILE",
                                  has_touch=label == "MOBILE", service_workers="block")
        host = base_url.split("//", 1)[1]
        ctx.route("**/*", lambda route: route.continue_() if host in route.request.url else route.abort())
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append("JS: " + str(e)[:300]))
        page.on("console", lambda m: errors.append("console: " + m.text[:300]) if m.type == "error" else None)
        try:
            page.goto(base_url + "/index.html", wait_until="domcontentloaded", timeout=12000)
            if label == "DESKTOP":
                # ArtifactsBench-style temporal frames right after load.
                for i, delay in enumerate((0, 350, 1200)):
                    if delay:
                        page.wait_for_timeout(delay - (0, 0, 350)[i])
                    p = out / f"FRAME_{i}.png"
                    page.screenshot(path=str(p), animations="allow")
                    shots.append({"id": f"FRAME_{i}", "path": str(p), "kind": "load_frame", "t_ms": delay})
            else:
                page.wait_for_timeout(600)
            probes[label] = page.evaluate(JS_PROBE, label == "MOBILE")
            height = probes[label]["page_height"]
            positions = [0] + [y for y in (viewport["height"] * k for k in range(1, max_shots)) if y < height - 120]
            for i, y in enumerate(positions[:max_shots]):
                page.evaluate("y => window.scrollTo(0, y)", y)
                page.wait_for_timeout(200)
                p = out / f"{label}_{i + 1}.png"
                page.screenshot(path=str(p), animations="disabled")
                shots.append({"id": f"{label}_{i + 1}", "path": str(p), "kind": label.lower(), "scroll_y": y})
        except Exception as exc:  # recorded, never turned into a UI defect
            errors.append(f"{label} capture: {exc}"[:400])
        finally:
            ctx.close()
    # Keep only load frames that actually differ: identical frames mean no visible load motion.
    frames = [s for s in shots if s["kind"] == "load_frame"]
    distinct = {_digest(Path(f["path"])) for f in frames}
    load_motion = len(distinct) > 1
    if not load_motion:
        shots = [s for s in shots if s["kind"] != "load_frame"]
    return {"screenshots": shots, "probe": probes, "load_motion_visible": load_motion}
