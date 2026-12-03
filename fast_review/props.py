"""DesignRepair render stream: Playwright extracts property groups as <outerHTML, property> pairs.

The paper (ICSE'25, Sec. III-B2) pre-renders the page and extracts DOM properties into
seven groups -- Group, Clickable, Spacing, Platform, Label, Text, Color -- and hands
them to the LLM as text, not as images. This module reproduces that extraction.
"""
from __future__ import annotations

JS_PROPS = r"""(mobile) => {
  const W = innerWidth, H = innerHeight;
  const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.display !== 'none' && s.visibility !== 'hidden' && +s.opacity > 0.05; };
  const sel = e => { let d = e.tagName.toLowerCase(); if (e.id) return d + '#' + e.id;
    if (e.classList.length) d += '.' + [...e.classList].slice(0, 2).join('.'); return d; };
  const html = e => e.outerHTML.replace(/\s+/g, ' ').slice(0, 170);
  const txt = e => (e.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 40);
  const rgb = c => { const m = (c || '').match(/[\d.]+/g); return m ? m.map(Number) : null; };
  const lum = ([r, g, b]) => { const f = v => { v /= 255; return v <= .03928 ? v / 12.92 : Math.pow((v + .055) / 1.055, 2.4); };
    return .2126 * f(r) + .7152 * f(g) + .0722 * f(b); };
  const bgOf = e => { for (let n = e; n; n = n.parentElement) { const s = getComputedStyle(n), c = rgb(s.backgroundColor);
      if (s.backgroundImage !== 'none') return null; if (c && (c.length < 4 || c[3] > 0.5)) return c; } return [255, 255, 255]; };
  const pinned = e => { for (let n = e; n && n !== document.body; n = n.parentElement) {
      const p = getComputedStyle(n).position; if (p === 'fixed' || p === 'sticky') return true; } return false; };
  const all = [...document.body.querySelectorAll('*')].filter(vis).slice(0, 2500);
  const inter = all.filter(e => e.matches('button,a[href],input,select,textarea,[role=button],[role=tab],[onclick],[tabindex]') ||
                                (getComputedStyle(e).cursor === 'pointer' && e.children.length <= 6));

  // ---- Text
  const textEls = all.filter(e => [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()));
  const sizeCount = {}; const small = [];
  for (const e of textEls) { const s = getComputedStyle(e), fs = Math.round(parseFloat(s.fontSize));
    sizeCount[fs] = (sizeCount[fs] || 0) + 1;
    if (fs < 12 && small.length < 8) small.push({selector: sel(e), text: txt(e), font_size: fs, outerHTML: html(e)}); }
  const lh = textEls.filter(e => e.matches('p,li,span,div') && (e.innerText || '').length > 40).slice(0, 30)
    .map(e => { const s = getComputedStyle(e); return +(parseFloat(s.lineHeight) / parseFloat(s.fontSize)).toFixed(2); })
    .filter(x => !isNaN(x));
  const Text = {font_size_levels: Object.entries(sizeCount).sort((a, b) => b[1] - a[1]).map(([k, v]) => [+k, v]).slice(0, 10),
    body_line_height_ratio: lh.length ? lh.sort()[Math.floor(lh.length / 2)] : null,
    families: [...new Set(textEls.slice(0, 300).map(e => getComputedStyle(e).fontFamily.split(',')[0].replace(/['"]/g, '').trim()))].slice(0, 5),
    below_12px: small, headings: [...document.querySelectorAll('h1,h2,h3,h4')].filter(vis).slice(0, 12)
      .map(h => ({tag: h.tagName, text: txt(h), font_size: parseFloat(getComputedStyle(h).fontSize)}))};

  // ---- Color
  const palette = {}, contrast = {}; let contrastTotal = 0;
  for (const e of textEls) { const s = getComputedStyle(e); palette[s.color] = (palette[s.color] || 0) + 1;
    const fg = rgb(s.color), bg = bgOf(e); if (!fg || !bg) continue;
    const a = lum(fg), b = lum(bg), ratio = (Math.max(a, b) + .05) / (Math.min(a, b) + .05), fs = parseFloat(s.fontSize);
    const large = fs >= 24 || (fs >= 18.66 && +s.fontWeight >= 700);
    if (ratio < (large ? 3 : 4.5)) { contrastTotal++; const k = sel(e) + '|' + ratio.toFixed(2);
      if (!contrast[k]) contrast[k] = {selector: sel(e), text: txt(e), ratio: +ratio.toFixed(2), required: large ? 3 : 4.5,
        color: s.color, background: 'rgb(' + bg.slice(0, 3).join(', ') + ')', font_size: fs, count: 0, outerHTML: html(e)};
      contrast[k].count++; } }
  const bgPalette = {}; for (const e of all.slice(0, 1500)) { const c = getComputedStyle(e).backgroundColor;
    if (c && c !== 'rgba(0, 0, 0, 0)') bgPalette[c] = (bgPalette[c] || 0) + 1; }
  const Color = {text_colors: Object.entries(palette).sort((a, b) => b[1] - a[1]).slice(0, 8),
    background_colors: Object.entries(bgPalette).sort((a, b) => b[1] - a[1]).slice(0, 10),
    low_contrast: Object.values(contrast).sort((a, b) => a.ratio - b.ratio).slice(0, 12), low_contrast_total: contrastTotal};

  // ---- Clickable
  const boxes = inter.slice(0, 200).map(e => [e, e.getBoundingClientRect()]);
  const tap = boxes.filter(([e, r]) => r.width < 44 || r.height < 44).slice(0, 15)
    .map(([e, r]) => ({selector: sel(e), text: txt(e), size: [Math.round(r.width), Math.round(r.height)], outerHTML: html(e)}));
  const overlaps = []; const free = boxes.filter(([e]) => !pinned(e));
  for (let i = 0; i < free.length && overlaps.length < 8; i++) for (let j = i + 1; j < free.length; j++) {
    const [a, ra] = free[i], [b, rb] = free[j]; if (a.contains(b) || b.contains(a)) continue;
    const w = Math.min(ra.right, rb.right) - Math.max(ra.left, rb.left), h = Math.min(ra.bottom, rb.bottom) - Math.max(ra.top, rb.top);
    if (w > 4 && h > 4 && w * h > 0.3 * Math.min(ra.width * ra.height, rb.width * rb.height))
      overlaps.push({a: sel(a) + ' ' + txt(a), b: sel(b) + ' ' + txt(b)}); }
  const pointerNoRole = inter.filter(e => !e.matches('button,a,input,select,textarea,[role]') && !e.closest('button,a,[role=button]')).slice(0, 8)
    .map(e => ({selector: sel(e), text: txt(e), outerHTML: html(e)}));
  // Native, unstyled controls: browser default buttons/inputs/checkboxes (appearance not reset,
  // default button face colour, default 2px inset borders). Signals "no designed control style".
  const formCtl = [...document.querySelectorAll('button,input,select,textarea')].filter(vis);
  const nativeLook = e => { const s = getComputedStyle(e);
    if (e.matches('input[type=checkbox],input[type=radio]')) return s.appearance !== 'none' && s.accentColor === 'auto';
    if (e.matches('button,input[type=button],input[type=submit]'))
      return s.appearance !== 'none' && /rgb\(2(39|40), 2(39|40), 2(39|40)\)|buttonface/i.test(s.backgroundColor);
    return s.appearance !== 'none' && (s.borderStyle === 'inset' || /rgb\(118, 118, 118\)|rgb\(133, 133, 133\)/.test(s.borderColor)); };
  const natives = formCtl.filter(nativeLook);
  const Style = {form_controls: formCtl.length, native_unstyled: natives.length,
    native_ratio: formCtl.length ? +(natives.length / formCtl.length).toFixed(2) : null,
    native_examples: natives.slice(0, 6).map(e => sel(e) + ' ' + (txt(e) || e.type || '')),
    distinct_button_styles: new Set([...document.querySelectorAll('button')].filter(vis).slice(0, 60).map(e => {
      const s = getComputedStyle(e); return [s.backgroundColor, s.borderRadius, s.fontSize, s.paddingTop].join('|'); })).size};
  const Clickable = {interactive_count: inter.length, under_44px: mobile ? tap : [], overlapping: overlaps,
    pointer_without_role: pointerNoRole,
    disabled_controls: inter.filter(e => e.disabled || e.getAttribute('aria-disabled') === 'true').slice(0, 8).map(e => sel(e) + ' ' + txt(e))};

  // ---- Label
  const unnamed = inter.filter(e => !(e.innerText || '').trim() && !e.getAttribute('aria-label') && !e.getAttribute('title') &&
      !e.getAttribute('placeholder') && !e.value && !e.querySelector('img[alt]') && !e.labels?.length)
    .slice(0, 10).map(e => ({selector: sel(e), outerHTML: html(e)}));
  const inputsNoLabel = [...document.querySelectorAll('input,select,textarea')].filter(vis)
    .filter(e => !(e.labels && e.labels.length) && !e.getAttribute('aria-label')).slice(0, 10)
    .map(e => ({selector: sel(e), placeholder: e.getAttribute('placeholder') || '', outerHTML: html(e)}));
  const imgs = [...document.images].filter(vis);
  const placeholders = all.filter(e => /img|image|photo|pic|cover|thumb|avatar|banner|poster/i.test((e.className || '') + ' ' + (e.id || '')) &&
      !e.querySelector('img,svg,video,canvas') && e.tagName !== 'IMG' && getComputedStyle(e).backgroundImage === 'none' &&
      e.getBoundingClientRect().width >= 40 && e.getBoundingClientRect().height >= 40)
    .slice(0, 8).map(e => ({selector: sel(e), size: [Math.round(e.getBoundingClientRect().width), Math.round(e.getBoundingClientRect().height)],
      background: getComputedStyle(e).backgroundColor, text: txt(e), outerHTML: html(e)}));
  const Label = {unnamed_controls: unnamed, inputs_without_label: inputsNoLabel,
    images_without_alt: imgs.filter(i => !i.alt).slice(0, 8).map(i => ({selector: sel(i), src: (i.getAttribute('src') || '').slice(0, 60)})),
    broken_images: imgs.filter(i => i.complete && i.naturalWidth === 0).slice(0, 8).map(i => ({selector: sel(i), src: (i.getAttribute('src') || '').slice(0, 60)})),
    image_placeholders: placeholders};

  // ---- Spacing: rhythm of gaps between siblings, content width use
  const gaps = {}; const irregular = [];
  for (const p of all.filter(e => e.children.length >= 3).slice(0, 300)) {
    const kids = [...p.children].filter(vis); if (kids.length < 3) continue;
    const rs = kids.map(k => k.getBoundingClientRect()); const vertical = rs.every((r, i) => i === 0 || r.top >= rs[i - 1].bottom - 1);
    if (!vertical) continue; const g = rs.slice(1).map((r, i) => Math.round(r.top - rs[i].bottom));
    g.forEach(x => { if (x >= 0 && x <= 96) gaps[x] = (gaps[x] || 0) + 1; });
    const span = Math.max(...g) - Math.min(...g);
    if (span > 12 && irregular.length < 6) irregular.push({container: sel(p), gaps: g.slice(0, 8)}); }
  let contentRight = 0, contentLeft = W;
  for (const e of textEls.slice(0, 400)) { const r = e.getBoundingClientRect(); contentLeft = Math.min(contentLeft, r.left); contentRight = Math.max(contentRight, r.right); }
  const Spacing = {gap_values: Object.entries(gaps).sort((a, b) => b[1] - a[1]).slice(0, 10).map(([k, v]) => [+k, v]),
    gaps_off_4px_grid_ratio: (() => { const t = Object.entries(gaps); const n = t.reduce((a, [, v]) => a + v, 0);
      return n ? +(t.filter(([k]) => k % 4).reduce((a, [, v]) => a + v, 0) / n).toFixed(2) : null; })(),
    irregular_sibling_gaps: irregular,
    text_extent: [Math.round(contentLeft), Math.round(contentRight)], text_extent_ratio: +((contentRight - contentLeft) / W).toFixed(2)};

  // ---- Group: landmarks and structure
  const Group = {landmarks: [...document.querySelectorAll('header,nav,main,aside,footer,section,form,[role=main],[role=navigation]')].filter(vis).slice(0, 15)
      .map(e => sel(e) + (e.querySelector('h1,h2,h3') ? ' / ' + txt(e.querySelector('h1,h2,h3')) : '')),
    page_height: document.documentElement.scrollHeight, screens: +(document.documentElement.scrollHeight / H).toFixed(1)};

  // ---- Platform
  const vp = document.querySelector('meta[name=viewport]');
  const Platform = {viewport: [W, H], viewport_meta: vp ? vp.content : null,
    horizontal_overflow: document.documentElement.scrollWidth > W + 1, scroll_width: document.documentElement.scrollWidth,
    beyond_viewport: all.filter(e => { const r = e.getBoundingClientRect(); return r.right > W + 2 && r.width < W * 3; }).slice(0, 6).map(sel),
    clipped_text: all.filter(e => { const s = getComputedStyle(e); return (s.overflow === 'hidden' || s.textOverflow === 'ellipsis') &&
      e.scrollWidth > e.clientWidth + 2 && (e.innerText || '').trim(); }).slice(0, 6).map(e => sel(e) + ' ' + txt(e))};

  const anims = (document.getAnimations ? document.getAnimations() : []).slice(0, 12).map(a => {
    const t = a.effect && a.effect.getTiming ? a.effect.getTiming() : {};
    return {name: a.animationName || a.transitionProperty || a.constructor.name, duration: t.duration, iterations: t.iterations}; });
  return {Group, Clickable, Spacing, Platform, Label, Text, Color, Style, running_animations: anims,
          visible_text: (document.body.innerText || '').replace(/\n{2,}/g, '\n').slice(0, 3000)};
}"""
