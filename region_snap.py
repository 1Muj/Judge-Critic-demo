"""Snap model-estimated issue boxes onto real page elements.

The Critic estimates region coordinates by eye from a downscaled screenshot, so
boxes drift (one M37-1 box was 54px left and 24px low of the date chip it named).
Here the page is re-rendered at the screenshot's viewport, visible elements are
measured, and each box is replaced by the union of the elements that best match
it by overlap plus the words in its label/title. A box only moves when a good
match exists; otherwise the original is kept and nothing is invented.
"""
from __future__ import annotations

import os
import re

JS = r'''() => {
 const out=[];
 for (const el of document.querySelectorAll('body *')) {
  const cs=getComputedStyle(el);
  if(cs.visibility==='hidden'||cs.display==='none'||+cs.opacity===0) continue;
  const r=el.getBoundingClientRect();
  if(r.width<4||r.height<4) continue;
  const own=[...el.childNodes].filter(n=>n.nodeType===3).map(n=>n.textContent.trim()).join(' ').trim();
  const bg=cs.backgroundColor, boxy=(bg!=='rgba(0, 0, 0, 0)'&&bg!=='transparent')||parseFloat(cs.borderTopWidth)>0||parseFloat(cs.borderRadius)>0;
  const tag=el.tagName.toLowerCase();
  const ctl=['img','svg','button','input','select','textarea','a','label'].includes(tag);
  if(!own&&!boxy&&!ctl) continue;
  const cls=(el.className&&el.className.baseVal!==undefined?el.className.baseVal:el.className||'').toString();
  out.push({tag, cls:cls.slice(0,80), text:(el.innerText||own||el.getAttribute('aria-label')||el.getAttribute('placeholder')||'').replace(/\s+/g,' ').trim().slice(0,80),
            x:r.left+scrollX, y:r.top+scrollY, w:r.width, h:r.height});
 }
 return out;}'''


def measure(html_path, width, height, executable=None):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=executable or os.getenv('CHROMIUM_EXECUTABLE') or None)
        try:
            page = browser.new_page(viewport={'width': int(width), 'height': int(height)})
            page.goto('file://' + os.path.abspath(html_path))
            page.wait_for_timeout(700)
            return page.evaluate(JS)
        finally:
            browser.close()


def _terms(text):
    """Chinese bigrams plus latin words, minus words that describe the problem, not the object."""
    text = re.sub(r'(折行|挤压|破坏|过小|过浅|不对齐|错位|溢出|裁切|遮挡|缺失|不足|过长|过宽|样式|问题|导致|大量|右侧|左侧)', ' ', text or '')
    words = set(w.lower() for w in re.findall(r'[A-Za-z]{2,}', text))
    han = re.sub(r'[^\u4e00-\u9fff]', '', text)
    return words | {han[i:i + 2] for i in range(len(han) - 1)}


# 常见对象词 → 页面里可能出现的类名或文本特征
ALIASES = {
    '日期': ('date', 'day', 'time', 'tchip', 'cal', r'\d{4}-\d{1,2}-\d{1,2}', '星期'),
    '用户': ('user', 'uchip', 'avatar', 'profile', 'account', '用户'),
    '头像': ('avatar', 'uchip'), '搜索': ('search', '搜索'), '按钮': ('btn', 'button'),
    '表头': ('thead', 'th', 'head'), '导航': ('nav', '导航'), '标签': ('chip', 'tag', 'badge'),
    '页脚': ('footer', 'foot'), '数量': ('qty', 'count', 'num', '数量'), '价格': ('price', '¥', '价'),
}


def _parts(label):
    """'顶栏日期/用户 chip' -> ['顶栏日期', '用户 chip']: each named object should be covered."""
    return [p.strip() for p in re.split(r'[/、,，与和及]', label or '') if p.strip()]


def _alias_hit(part, el):
    hay = (el['text'] + ' ' + el['cls'] + ' ' + el['tag']).lower()
    hits = 0
    for word, signs in ALIASES.items():
        if word in part and any(re.search(sig, hay) for sig in signs):
            hits += 1
    return hits


def _overlap(a, b):
    ix = max(0, min(a['x'] + a['w'], b['x'] + b['w']) - max(a['x'], b['x']))
    iy = max(0, min(a['y'] + a['h'], b['y'] + b['h']) - max(a['y'], b['y']))
    inter = ix * iy
    return inter / max(1.0, min(a['w'] * a['h'], b['w'] * b['h'])), inter / max(1.0, a['w'] * a['h'] + b['w'] * b['h'] - inter)


def snap(region, issue, elements, *, pad=4):
    """Return (new_region, info). new_region is None when no trustworthy match exists."""
    iw, ih = region['imageWidth'], region['imageHeight']
    box = {'x': region['x'], 'y': region['y'], 'w': region['width'], 'h': region['height']}
    wanted = _terms(' '.join(str(issue.get(k) or '') for k in ('title',)) + ' ' + str(region.get('label') or ''))
    grow = {'x': box['x'] - box['w'] * .5, 'y': box['y'] - box['h'] * .5, 'w': box['w'] * 2, 'h': box['h'] * 2}
    scored = []
    for el in elements:
        if el['y'] > ih * 1.05 or el['x'] > iw or el['w'] * el['h'] > iw * ih * .35:
            continue
        near, _ = _overlap(el, grow)
        if near <= 0:
            continue
        cover, iou = _overlap(el, box)
        hay = _terms(el['text'] + ' ' + el['cls'])
        text_hit = len(wanted & hay) + sum(_alias_hit(p, el) for p in _parts(str(region.get('label') or issue.get('title') or '')))
        score = text_hit * 1.2 + cover * 1.0 + iou * 1.5
        if text_hit == 0 and cover < .35:
            continue
        scored.append((score, text_hit, el))
    if not scored:
        return None, {'reason': 'no-match'}
    # 外层容器（顶栏、整张卡片）会因为文字多而得分高；里面有同样命中的小元素时，用小的
    adjusted = []
    for score, hit, el in scored:
        inner = [o for _, h2, o in scored if o is not el and h2 and _contains(el, o)]
        adjusted.append((score * (0.35 if inner else 1.0), hit, el))
    scored = adjusted
    scored.sort(key=lambda s: -s[0])
    best = scored[0]
    if best[1] == 0 and best[0] < .9:
        return None, {'reason': 'weak-match', 'score': round(best[0], 2)}
    # 标签里列了几个对象（“日期/用户 chip”），就给每个对象各找一个最贴近的元素
    chosen = [best[2]]
    for part in _parts(str(region.get('label') or '')):
        cand = [(sc, el) for sc, hit, el in scored if _alias_hit(part, el)]
        if cand:
            el = max(cand, key=lambda c: c[0])[1]
            if not any(_contains(c, el) for c in chosen):
                chosen = [c for c in chosen if not _contains(el, c)] + [el]
    for score, hit, el in scored[1:6]:
        if hit and score >= best[0] * .45 and not any(_contains(c, el) for c in chosen):
            near = abs((el['y'] + el['h'] / 2) - (best[2]['y'] + best[2]['h'] / 2)) < max(60, best[2]['h'] * 2)
            if near:
                chosen = [c for c in chosen if not _contains(el, c)] + [el]
    x0 = max(0, min(c['x'] for c in chosen) - pad)
    y0 = max(0, min(c['y'] for c in chosen) - pad)
    x1 = min(iw, max(c['x'] + c['w'] for c in chosen) + pad)
    y1 = min(ih, max(c['y'] + c['h'] for c in chosen) + pad)
    if x1 - x0 < 6 or y1 - y0 < 6:
        return None, {'reason': 'degenerate'}
    new = dict(region, x=round(x0), y=round(y0), width=round(x1 - x0), height=round(y1 - y0))
    return new, {'reason': 'snapped', 'elements': [f"{c['tag']}.{c['cls'][:20]} {c['text'][:20]}" for c in chosen],
                 'score': round(best[0], 2)}


def _contains(outer, inner):
    return (outer['x'] <= inner['x'] + 1 and outer['y'] <= inner['y'] + 1 and
            outer['x'] + outer['w'] >= inner['x'] + inner['w'] - 1 and
            outer['y'] + outer['h'] >= inner['y'] + inner['h'] - 1)


def snap_review(review, html_path, *, viewport_for):
    """Snap every issue region whose screenshot is a plain page render.

    viewport_for(evidenceId) -> (width, height) or None when the screenshot shows
    an interactive state that a fresh render cannot reproduce (runtime frames).
    """
    cache, report = {}, []
    for issue in review.get('issues') or []:
        region = issue.get('region')
        if not region:
            continue
        vp = viewport_for(region.get('evidenceId'))
        if not vp:
            report.append((issue.get('id'), 'skip-state'))
            continue
        if vp not in cache:
            cache[vp] = measure(html_path, *vp)
        new, info = snap(region, issue, cache[vp])
        if new:
            issue.setdefault('regionOriginal', region)
            issue['region'] = new
            issue['regionSnapped'] = True
        report.append((issue.get('id'), info))
    return report


def snap_saved_review(review, html_path, evidence=None):
    """Convenience wrapper for the save points: only the static desktop/mobile
    screenshots can be re-rendered, runtime frames show interaction states."""
    sizes = {'screenshot-desktop': (1440, 900), 'screenshot-mobile': (390, 844)}
    for e in evidence or []:
        if e.get('id') in sizes and e.get('imageWidth') and e.get('imageHeight'):
            sizes[e['id']] = (int(e['imageWidth']), int(e['imageHeight']))
    try:
        return snap_review(review, html_path, viewport_for=lambda eid: sizes.get(eid))
    except Exception as exc:  # 校正只是锦上添花，任何失败都保留模型原框
        return [('error', type(exc).__name__ + ': ' + str(exc)[:120])]
