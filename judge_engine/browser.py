"""Browser execution, observation, capture, and isolated local page hosting.

IMPORTANT: Browser request filtering is NOT a security sandbox for hostile HTML.
Run untrusted submissions in a separate no-network Docker container/VM.
"""
from __future__ import annotations
import json
import os
import re
import threading
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

VIEWPORT = {"width": 1440, "height": 900}

class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass

@contextmanager
def local_site(root: Path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=str(root)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)

@contextmanager
def chromium():
    with sync_playwright() as p:
        kw = {"headless": True}
        if os.getenv("CHROMIUM_EXECUTABLE"):
            kw["executable_path"] = os.environ["CHROMIUM_EXECUTABLE"]
        browser = p.chromium.launch(**kw)
        try:
            yield browser
        finally:
            browser.close()


def context_for(browser, base_url: str, evidence_dir: Path, video=False, external=False):
    kwargs = {
        "viewport": VIEWPORT,
        "device_scale_factor": 1,
        "locale": "zh-CN",
        "timezone_id": "Asia/Shanghai",
        "service_workers": "block",
        "accept_downloads": False,
    }
    if video:
        video_dir = evidence_dir / "videos"
        video_dir.mkdir(parents=True, exist_ok=True)
        kwargs.update(record_video_dir=str(video_dir), record_video_size=VIEWPORT)
    ctx = browser.new_context(**kwargs)
    ctx.set_default_timeout(4000)
    if not external:
        allowed = urlsplit(base_url)
        def route_handler(route):
            url = urlsplit(route.request.url)
            if url.scheme in ("http", "https") and url.hostname == allowed.hostname and url.port == allowed.port:
                route.continue_()
            else:
                route.abort("blockedbyclient")
        ctx.route("**/*", route_handler)
    return ctx

# Stable IDs are scoped to ONE observation. Regenerate before every decision.
JS_CONTROLS = r'''() => {
  // A hidden previous view must never keep an ID reused by the current view.
  document.querySelectorAll('[data-ui-judge-id]').forEach(e => e.removeAttribute('data-ui-judge-id'));
  let found=[]; const sel = 'button,a[href],input,textarea,select,summary,[role="button"],[role="checkbox"],[role="switch"],[role="tab"],[role="link"],[role="menuitem"],[onclick],[tabindex]';
  let nodes = [...document.querySelectorAll(sel)];
  // Extra visual controls often use clickable div/span with pointer cursor.
  for(const el of document.querySelectorAll('div,span,li,label')) {
    if(nodes.length > 250) break;
    if(el.children.length > 7) continue;
    if(getComputedStyle(el).cursor === 'pointer') nodes.push(el);
  }
  const seen = new Set();
  for (const e of nodes) {
    if(seen.has(e)) continue; seen.add(e);
    const r=e.getBoundingClientRect(), s=getComputedStyle(e);
    if (r.width<3 || r.height<3 || s.display==='none' || s.visibility==='hidden' ||
        +s.opacity===0 || e.disabled || e.getAttribute('aria-hidden')==='true' ||
        r.bottom < 0 || r.right < 0 || r.top > innerHeight || r.left > innerWidth) continue;
    const id='j'+found.length; e.setAttribute('data-ui-judge-id',id);
    const label=e.getAttribute('aria-label') || e.getAttribute('title') || e.innerText || e.getAttribute('placeholder') || e.value || '';
    found.push({id,tag:e.tagName.toLowerCase(),role:e.getAttribute('role')||'',
      type:e.getAttribute('type')||'',label:String(label).replace(/\s+/g,' ').slice(0,110),
      value:String(e.value||'').slice(0,80), checked:!!e.checked,
      box:[Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)]});
    if(found.length>=85) break;
  }
  return found;
}'''


def current_page(ctx, page):
    pages = [p for p in ctx.pages if not p.is_closed()]
    if page.is_closed():
        if not pages:
            raise RuntimeError('操作后没有可用的浏览器页面')
        return pages[-1]
    return pages[-1] if len(pages) > 1 and pages[-1] is not page else page


def observe(page, folder: Path, evidence_id: str, error_log: list[str]) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    shot = folder / f"{evidence_id}.png"
    page.screenshot(path=str(shot), full_page=False, animations="allow", timeout=7000)
    try: controls = page.evaluate(JS_CONTROLS)
    except Exception: controls = []
    try: body = page.locator("body").inner_text(timeout=2500)[:6500]
    except Exception: body = ""
    try: aria = page.locator("body").aria_snapshot(timeout=2500)[:8500]
    except Exception: aria = ""
    try:
        effects = page.evaluate("""() => [...document.querySelectorAll('*')]
            .filter(e=>{let x=getComputedStyle(e);return x.animationDuration!=='0s'||x.transitionDuration!=='0s';})
            .slice(0,25).map(e=>({tag:e.tagName,animation:getComputedStyle(e).animationDuration,
                                   transition:getComputedStyle(e).transitionDuration}))""")
    except Exception: effects = []
    snapshot = {
        "id": evidence_id, "screenshot": str(shot), "url": page.url,
        "title": page.title() if not page.is_closed() else "", "text": body,
        "aria": aria, "controls": controls, "effects": effects, "errors": error_log[-15:],
    }
    # Avoid duplicating screenshot bytes in JSON.
    (folder / f"{evidence_id}.json").write_text(json.dumps(snapshot, ensure_ascii=False, indent=2),encoding="utf8")
    return snapshot


def execute(page, ctx, action, controls: list[dict]):
    kind = action.kind
    if kind == "finish": return page
    if kind in {"click", "fill", "select", "check", "uncheck", "hover"}:
        valid = {c["id"] for c in controls}
        if action.element_id not in valid:
            raise ValueError("Agent使用了当前页面不存在的元素ID")
        loc = page.locator(f'[data-ui-judge-id="{action.element_id}"]')
        if loc.count() != 1:
            raise ValueError('当前元素ID已失效或不唯一，需要重新观察页面')
        if kind == "click": loc.click(timeout=3500)
        elif kind == "fill": loc.fill(action.value[:300], timeout=3500)
        elif kind == "select":
            try: loc.select_option(label=action.value, timeout=3500)
            except Exception: loc.select_option(value=action.value, timeout=3500)
        elif kind == "check": loc.check(timeout=3500)
        elif kind == "uncheck": loc.uncheck(timeout=3500)
        elif kind == "hover": loc.hover(timeout=3500)
    elif kind == "scroll":
        page.mouse.wheel(0, min(1200,max(100,action.amount))*(1 if action.direction == "down" else -1))
    elif kind == "press":
        if action.value not in {"Enter", "Escape", "Tab", "Space", "ArrowDown", "ArrowUp"}:
            raise ValueError("不允许的键盘操作")
        page.keyboard.press(action.value)
    elif kind == "back": page.go_back(wait_until="domcontentloaded", timeout=4000)
    elif kind == "wait":
        seconds = action.amount if 0 < action.amount <= 10 else 0.6
        page.wait_for_timeout(seconds * 1000)
    else: raise ValueError("不支持的操作类型")
    page = current_page(ctx, page)
    page.wait_for_timeout(280)
    return page


def watch_errors(page, errors: list[str]):
    if getattr(page, "_judge_error_listeners_registered", False):
        return
    setattr(page, "_judge_error_listeners_registered", True)
    page.on("pageerror", lambda err: errors.append("JS: " + str(err)[:400]))
    page.on("console", lambda msg: errors.append("console: " + msg.text[:400]) if msg.type == "error" else None)
    page.on("requestfailed", lambda req: errors.append("request: " + req.url[:250]))
