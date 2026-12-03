"""Paper-informed evidence for the existing Judge -> Critic agents (opt-in).

UI_REVIEW_PAPER_MODE=1 turns this on; default off keeps current behaviour exactly.
The two agents keep their structure. Only what they receive changes:

* DesignRepair (ICSE'25, III-B2): Playwright renders the page and extracts property
  groups (Group/Clickable/Spacing/Platform/Label/Text/Color, plus Style) as text.
  The result is one evidence item shared by Judge L2 and the Critic.
* DesignRepair (III-C2): checks are split into hard constraints (must hold) and soft
  constraints (recommended). Calibrated on the project's human labels: annotators did
  not deduct for contrast ratios alone, so contrast is soft; placeholder/inconsistent
  entry points and clipped content are hard.
* ArtifactsBench (2507.04952, Table 4/5): code and screenshots are both kept; the
  measurement is added alongside them, never in place of them.

Engineering (not from the papers): Judge tasks already start from a fresh browser
context, so they are executed concurrently. Each task keeps its own agent loop.
"""
from __future__ import annotations

import json
import os
from pathlib import Path


def enabled() -> bool:
    return os.getenv("UI_REVIEW_PAPER_MODE", "").strip().lower() in ("1", "true", "yes", "on")


def workers() -> int:
    return max(1, int(os.getenv("UI_REVIEW_PAPER_WORKERS", "3")))


RULES = """【检查规则（DesignRepair 硬/软约束；已按本项目人工标注校准）】
硬约束（必须满足，发现即记录问题）：
- 原始需求列出的功能与内容字段必须存在且可用。
- 同类入口行为必须一致：列表/对比表中每一项的“详情”等按钮都应打开对应对象；只对第一项实现、其余为固定 alert、TODO 或写死数据的占位实现属于缺陷（可用代码检索 alert(、TODO、写死的ID 确认）。
  实测 same_label_entries / Entries 已逐个点击同名入口：inconsistent=同组中有的切换了页面、有的只弹框（占位）；
  placeholder=整组都是占位；no-object=列表中每项入口调用完全相同、不传所选对象（详情页无法对应所点项）。
  这些是实际点击结果，应核对并据此记录问题（通常属于 操作中执行 / 跨页面接续）。
- 跨视图必须带入所选对象、筛选与进度；不得出现互斥状态同时展示。
- 内容不得被截断、溢出视口或相互遮挡（见实测 Platform / Clickable.overlapping）。
- 需要图片处不得是无图占位块或破图（见实测 Label.image_placeholders / broken_images）。
软约束（建议，影响明显时才扣分，不单独作为低分理由）：
- 文字对比度：仅当正文明显难以辨认（约低于3:1）时作为问题；3–4.5:1 只在评论中提示，不单独压低元素样式分。
- 移动端点击区域 44×44、字号层级数量、间距是否成4/8倍数。
- 控件样式统一：实测 Style.native_ratio 较高（如≥0.5）表示大量浏览器默认控件，未形成统一控件风格，可作为元素样式/配色风格的问题依据。
- 品牌感与场景调性、过渡动效时长。"""

MEASURE_NOTE = ("证据 measure-dom 是 Playwright 在桌面(1440×900)和手机(390×844)两种视口对渲染后页面的实测属性"
                "（<元素, 数值>），可直接引用为客观依据；它补充而不替代截图与代码。")


def measure(base_url: str, page_path: str = "/A/index.html") -> dict:
    """Render once per viewport and extract property groups. No model call."""
    from fast_review.props import JS_PROPS
    from .browser import chromium
    out = {}
    host = base_url.split("//", 1)[1]
    with chromium() as browser:
        for label, vp in (("desktop", {"width": 1440, "height": 900}), ("mobile", {"width": 390, "height": 844})):
            ctx = browser.new_context(viewport=vp, device_scale_factor=1, locale="zh-CN", timezone_id="Asia/Shanghai",
                                      is_mobile=label == "mobile", has_touch=label == "mobile", service_workers="block")
            ctx.route("**/*", lambda r: r.continue_() if host in r.request.url else r.abort())
            try:
                page = ctx.new_page()
                page.goto(base_url + page_path, wait_until="domcontentloaded", timeout=12000)
                page.wait_for_timeout(600)
                data = page.evaluate(JS_PROPS, label == "mobile")
                data.pop("visible_text", None)  # page text already reaches the agents via DOM states
                if label == "desktop":
                    try:
                        from . import entry_check
                        data["Entries"] = entry_check.check(page)
                    except Exception as exc:  # optional evidence
                        data["Entries"] = {"error": str(exc)[:200]}
                out[label] = data
            except Exception as exc:  # measurement is optional evidence; never a UI defect
                out[label] = {"error": str(exc)[:300]}
            finally:
                ctx.close()
    return out


def compact(measurements: dict, limit: int = 9000) -> str:
    """Drop outerHTML first if needed, so the JSON is never cut mid-value."""
    text = json.dumps(measurements, ensure_ascii=False)
    if len(text) <= limit:
        return text

    def strip(o):
        if isinstance(o, dict):
            return {k: strip(v) for k, v in o.items() if k != "outerHTML"}
        if isinstance(o, list):
            return [strip(x) for x in o[:6]]
        return o
    return json.dumps(strip(measurements), ensure_ascii=False)


def task_seconds() -> float:
    return float(os.getenv("UI_REVIEW_PAPER_TASK_SECONDS", "900"))


def _task_worker(base_url, ui_name, prompt, plan_json, model, log_path, out_dir, external, html_source):
    """Child-process entry: the unchanged explore_one on a one-task plan.

    A process (not a thread) so that a browser or provider hang can be terminated."""
    from .browser import chromium
    from .models import QwenClient
    from .pipeline import explore_one
    from .schemas import Plan
    import traceback
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    try:
        client = QwenClient(model=model, log_path=log_path)
        try:
            with chromium() as browser:
                explore_one(browser, base_url, ui_name, prompt, Plan.model_validate(plan_json), client,
                            Path(out_dir), lambda _m: None, external, html_source)
        finally:
            client.close()
    except BaseException:
        (Path(out_dir) / "worker-error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        raise


def explore_parallel(base_url, ui_name, prompt, plan, llm, out: Path, progress, external, html_source,
                     _worker=None):
    """Run each planned task concurrently in its own process with a wall-clock deadline.

    Every task keeps the unchanged explore_one agent loop, budgets and verification; a
    task that exceeds the deadline is terminated and recorded as UNVERIFIED (not a UI defect)."""
    import multiprocessing as mp
    import time
    from .pipeline import save_json
    from .schemas import Plan

    ctx = mp.get_context("spawn")
    # A spawned child re-imports the parent's __main__ (e.g. scripts/run_case.py, which
    # would start a whole new review). Point it at this module instead; the worker needs
    # nothing from __main__. Environment (keys, model, Chrome path) is inherited.
    import sys as _sys
    _main = _sys.modules["__main__"]
    _saved = getattr(_main, "__file__", None), getattr(_main, "__spec__", None)
    _main.__file__, _main.__spec__ = __file__, None
    tasks = list(plan.tasks)
    n, limit = len(tasks), task_seconds()
    width = min(workers(), max(1, n))
    log_path = str(getattr(llm, "log_path", "") or "") or None
    queue = list(enumerate(tasks))
    running, results = {}, {}

    def launch(index, task):
        sub = Plan(app_summary=plan.app_summary, requirements=plan.requirements, tasks=[task])
        proc = ctx.Process(target=_worker or _task_worker, daemon=True, args=(
            base_url, ui_name, prompt, sub.model_dump(), llm.model, log_path,
            str(out / "parallel" / task.id), external, html_source))
        proc.start()
        running[index] = (proc, task, time.monotonic())
        progress(f"{ui_name} | 测试任务 {index + 1}/{n}：{task.goal[:35]}")

    def unverified(task, reason):
        return {"task_results": [{"task": task.model_dump(), "actions": [], "states": [], "errors": [reason],
                                  "verification": {"status": "UNVERIFIED", "reason": reason, "evidence_ids": []}}],
                "states": [], "extras": [], "actions": []}

    try:
        while queue or running:
            while queue and len(running) < width:
                launch(*queue.pop(0))
            time.sleep(1)
            for index, (proc, task, started) in list(running.items()):
                if proc.is_alive() and time.monotonic() - started < limit:
                    continue
                if proc.is_alive():
                    proc.terminate()
                    proc.join(5)
                    if proc.is_alive():
                        proc.kill()
                    results[index] = unverified(task, f"任务执行超过{limit:g}秒被终止（浏览器或模型接口挂起）；不视为UI缺陷。")
                else:
                    report = out / "parallel" / task.id / "exploration.json"
                    if proc.exitcode == 0 and report.is_file():
                        results[index] = json.loads(report.read_text(encoding="utf-8"))
                    else:
                        results[index] = unverified(task, f"任务子进程异常退出（exit={proc.exitcode}）；不视为UI缺陷。")
                del running[index]
                progress(f"{ui_name} · {task.id} · 完成 {len(results)}/{n}")

    finally:
        _main.__file__, _main.__spec__ = _saved
    ordered = [results[i] for i in range(n)]
    crashed = [r for r in ordered
               if "子进程异常退出" in (r["task_results"][0].get("verification") or {}).get("reason", "")]
    if n and len(crashed) == n:
        # Every worker failed to start: an environment problem, not the UI. Fall back to
        # the original serial exploration rather than continue with no evidence.
        from .browser import chromium
        from .pipeline import explore_one
        detail = (out / "parallel" / tasks[0].id / "worker-error.txt")
        progress("并行探索全部失败，改用原串行探索" + ("：" + detail.read_text(encoding="utf-8").strip().splitlines()[-1][:160]
                                              if detail.is_file() else ""))
        with chromium() as browser:
            return explore_one(browser, base_url, ui_name, prompt, plan, llm, out, progress, external,
                               html_source)
    summary = {"ui": ui_name, "prompt": prompt, "plan": plan.model_dump(),
               "task_results": [r for res in ordered for r in res["task_results"]],
               "states": [s for res in ordered for s in res["states"]],
               "extras": next((res["extras"] for res in ordered if res.get("extras")), []),
               "actions": [a for res in ordered for a in res["actions"]],
               "parallel_workers": width}
    out.mkdir(parents=True, exist_ok=True)
    save_json(out / "exploration.json", summary)
    return summary


def summary(measurements: dict, limit: int = 2500) -> str:
    """Critic-side digest: findings only, both viewports, no outerHTML.

    The Judge still receives the full measurement. The Critic needs the facts it can
    cite (what is wrong, where, by how much), not every passing value. Fields are
    ordered by how often reviews actually cited them in the paper-mode runs."""
    out = {}
    for view in ("desktop", "mobile"):
        m = measurements.get(view) or {}
        if "error" in m:
            out[view] = {"error": m["error"][:120]}
            continue
        g = lambda k: m.get(k) or {}
        color, style, click, plat, label, text, spacing = (g("Color"), g("Style"), g("Clickable"), g("Platform"),
                                                           g("Label"), g("Text"), g("Spacing"))
        row = {
            "native_controls": f"{style.get('native_unstyled', 0)}/{style.get('form_controls', 0)}"
                               f" (ratio {style.get('native_ratio')})" if style.get("form_controls") else None,
            "low_contrast": [f"{x['selector']} \"{x.get('text', '')[:14]}\" {x['ratio']}:1 ×{x.get('count', 1)}"
                             for x in (color.get("low_contrast") or [])[:5]] or None,
            "low_contrast_total": color.get("low_contrast_total") or None,
            "horizontal_overflow": plat.get("horizontal_overflow") or None,
            "beyond_viewport": (plat.get("beyond_viewport") or [])[:4] or None,
            "clipped_text": (plat.get("clipped_text") or [])[:4] or None,
            "under_44px": [f"{x['selector']} {x['size'][0]}×{x['size'][1]}" for x in (click.get("under_44px") or [])[:5]] or None,
            "overlapping": [f"{x['a']} ↔ {x['b']}" for x in (click.get("overlapping") or [])[:3]] or None,
            "image_placeholders": [x["selector"] for x in (label.get("image_placeholders") or [])[:4]] or None,
            "broken_images": [x["selector"] for x in (label.get("broken_images") or [])[:4]] or None,
            "unnamed_controls": [x["selector"] for x in (label.get("unnamed_controls") or [])[:4]] or None,
            "below_12px": [x["selector"] for x in (text.get("below_12px") or [])[:4]] or None,
            "font_size_levels": len(text.get("font_size_levels") or []) or None,
            "irregular_gaps": [f"{x['container']} {x['gaps'][:6]}" for x in (spacing.get("irregular_sibling_gaps") or [])[:2]] or None,
            "running_animations": len(m.get("running_animations") or []),
        }
        entries = m.get("Entries")
        if isinstance(entries, list) and entries:
            from .entry_check import summarize
            row["same_label_entries"] = summarize(entries, 900)
        out[view] = {k: v for k, v in row.items() if v is not None}
    text_out = json.dumps(out, ensure_ascii=False)
    while len(text_out) > limit:  # shrink lists, never cut a JSON value
        trimmed = False
        for view in out.values():
            for k, v in view.items():
                if k != "same_label_entries" and isinstance(v, list) and len(v) > 1:
                    view[k] = v[:-1]
                    trimmed = True
        text_out = json.dumps(out, ensure_ascii=False)
        if not trimmed:
            break
    return text_out
