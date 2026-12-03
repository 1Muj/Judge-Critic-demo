"""Fast review orchestrator.

    A  deterministic evidence   (no LLM)     code facts + render probe + fixed screenshots
    B  checklist + routing      (1 text call) every item tagged code | render | interact
    C  routed verification      (parallel)
         C1 code     text-only call;  UNSURE+escalate items -> small render call (cascade)
         C2 render   one image call with the fixed screenshots
         C3 interact DOM-first harness per task, tasks run concurrently
    D  scoring + critique       (1 text call) ten dimensions + L3 issues from verdicts
"""
from __future__ import annotations

import json
import shutil
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from judge_engine.browser import chromium, local_site, observe, watch_errors
from judge_engine.models import image_part, judge_temperature, txt
from judge_engine.schemas import RUBRIC, Task
from review_contract import SCORE_TEXT, TAXONOMY, RUBRIC_VERSION

from . import evidence as ev
from .interact import DomFirstHarness
from .llm import bounded_ask, client as _llm_client
from .schemas import Checklist, FinalReview, Verdicts

RUBRIC_JSON = json.dumps({"dimensions": [{k: d[k] for k in ("name", "fullName", "description")} for d in TAXONOMY],
                          "scores": SCORE_TEXT}, ensure_ascii=False)

ROUTING_GUIDE = """【路由规则：选能可靠判定该项的最便宜证据】
- code：源码与DOM测量即可确定的：需求功能/内容是否存在、文案与数值是否准确、字号/颜色值/对比度/点击区尺寸、
  移动端是否横向溢出、事件是否绑定、状态是否持久化、动画时长与缓动参数。（内容功能需求、元素语义多数走这里）
- render：只能靠看静态画面判断的：对齐、间距、分组、信息层级、视觉重心、配色协调、风格与场景契合、
  图标含义是否一眼可辨、移动端布局观感。（元素样式、页面布局、配色风格多数走这里）
- interact：必须真实操作后才能确定的：操作能否完成、操作后反馈是否清楚、跨页面/视图的信息接续。
  （操作中执行、操作后反馈、跨页面接续走这里；操作前线索通常 code+render 即可）
- 动画效果：优先 code（时长/缓动/是否有过渡）；有加载帧时可走 render。
interact 最贵：只放真正需要操作的项，合并成不超过3个task，每个task的expected对应它覆盖的检查项。"""


class Timer:
    def __init__(self):
        self.t0 = time.monotonic()
        self.marks = {}
        self.lock = threading.Lock()

    def span(self, name):
        timer = self

        class _S:
            def __enter__(s):
                s.start = time.monotonic()

            def __exit__(s, *exc):
                with timer.lock:
                    timer.marks[name] = {"start": round(s.start - timer.t0, 1),
                                         "seconds": round(time.monotonic() - s.start, 1)}
        return _S()


def _save(path: Path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def _client(out: Path):
    return _llm_client(out)


def _facts_text(code, cap):
    probe = cap["probe"]
    return json.dumps({"code_stream": code, "render_probe": probe,
                       "load_motion_visible": cap["load_motion_visible"],
                       "screenshots": [{k: s[k] for k in s if k != "path"} for s in cap["screenshots"]]},
                      ensure_ascii=False)


def _html_excerpt(html, limit=14000):
    from judge_engine.pipeline import _html_digest
    return _html_digest(html, limit)


# ------------------------------------------------------------------------------ stages

def make_checklist(llm, prompt, code, cap, html):
    instructions = (
        "你是UI评审规划员。按ArtifactsBench的做法，为这个页面生成一份逐项可判定的检查清单，"
        "并按DesignRepair的双流思路为每项选择证据来源。十个维度每个至少1项、通常1–2项，总数12–22项；宁少而准。"
        "检查项要具体到本页面（写明对象），不能是泛泛的“布局是否合理”。"
        "没有原始需求时按页面可见用途推断核心任务，并在requirements中标注“推断”。\n"
        + ROUTING_GUIDE + "\n维度与评分标准：" + RUBRIC_JSON +
        "\n输出字段：app_summary, requirements[], items[{id:'C01'..,dimension(用name),check,route,why_route}],"
        " tasks[{id:'T1'..,goal,expected[],item_ids[]}]（只覆盖route=interact的项）。"
    )
    content = [txt("原始需求：\n" + (prompt or "（未提供，需推断）")[:5000]
                   + "\n\n确定性事实（源码流+渲染测量）：\n" + _facts_text(code, cap)[:12000]
                   + "\n\nHTML 摘要：\n" + _html_excerpt(html, 9000))]
    return bounded_ask(llm, Checklist, instructions, content, stage="fast_checklist",
                      temperature=judge_temperature(), deadline=420)


VERDICT_RULES = ("对每个检查项输出一条verdict：status=PASS/FAIL/UNSURE；observation写实际依据（引用测量值、代码位置或画面位置）；"
                 "FAIL必须给severity（轻微=不影响完成任务；中等=增加理解或操作成本；严重=阻碍完成任务）、element与suggestion；"
                 "evidence_ids引用本次提供的证据ID（CODE、DOM_DESKTOP、DOM_MOBILE或截图ID）。"
                 "只报告证据确实支持的问题，不为凑数制造问题。")


def verify_code(llm, items, prompt, code, cap, html):
    instructions = ("你是代码流核查员，只依据源码与DOM测量事实判定检查项，不看截图。" + VERDICT_RULES +
                    "若某项必须看画面才能判断，status=UNSURE且escalate=true，不要猜。")
    content = [txt("原始需求：\n" + (prompt or "（未提供）")[:4000]
                   + "\n\n检查项：\n" + json.dumps(items, ensure_ascii=False)
                   + "\n\n确定性事实（证据ID：CODE=code_stream，DOM_DESKTOP/DOM_MOBILE=render_probe）：\n"
                   + _facts_text(code, cap)[:14000]
                   + "\n\nHTML 源码（证据ID=CODE）：\n" + _html_excerpt(html, 16000))]
    return bounded_ask(llm, Verdicts, instructions, content, stage="fast_code",
                      temperature=judge_temperature()).verdicts


def verify_render(llm, items, prompt, code, cap, stage="fast_render", max_images=6, shots=None, note=""):
    shots = shots if shots is not None else cap["screenshots"]
    # Static layout first, then load frames; cap the total.
    order = [s for s in shots if s["kind"] != "load_frame"] + [s for s in shots if s["kind"] == "load_frame"]
    chosen = order[:max_images]
    instructions = ("你是渲染流核查员，依据截图并结合DOM测量事实判定检查项。" + VERDICT_RULES +
                    "画面无法判断的项给UNSURE。FRAME_*为加载后0/350/1200ms的连续帧（仅当有可见变化时提供）。" + note)
    content = [txt("原始需求：\n" + (prompt or "（未提供）")[:3000]
                   + "\n\n检查项：\n" + json.dumps(items, ensure_ascii=False)
                   + "\n\nDOM测量事实：\n" + json.dumps(cap["probe"], ensure_ascii=False)[:7000])]
    for s in chosen:
        content += [txt(f"截图证据 ID={s['id']}（{s['kind']}）"), image_part(s["path"], max_side=1440)]
    return bounded_ask(llm, Verdicts, instructions, content, stage=stage,
                      temperature=judge_temperature()).verdicts, [s["id"] for s in chosen]


def run_interact_task(base_url, out, task, items, prompt, html, timer):
    """One browser per thread: Playwright sync objects must not cross threads."""
    folder = out / "interact" / task["id"]
    folder.mkdir(parents=True, exist_ok=True)
    llm = _client(out)
    errors, states, actions = [], [], []
    with timer.span("interact_" + task["id"]), chromium() as browser:
        ctx = browser.new_context(viewport=ev.DESKTOP, locale="zh-CN", timezone_id="Asia/Shanghai",
                                  service_workers="block")
        host = base_url.split("//", 1)[1]
        ctx.route("**/*", lambda route: route.continue_() if host in route.request.url else route.abort())
        ctx.set_default_timeout(4000)
        page = ctx.new_page()
        watch_errors(page, errors)
        page.goto(base_url + "/index.html", wait_until="domcontentloaded", timeout=12000)
        page.wait_for_timeout(450)
        states.append(observe(page, folder, f"{task['id']}_S00", errors))
        harness = DomFirstHarness(
            llm, page, ctx, folder,
            Task(id=task["id"], goal=task["goal"], expected=task["expected"]),
            prompt or "", html, errors, states, actions,
            items=items, max_turns=10, max_calls=30, deadline_seconds=900)
        result = harness.run()
        end_shots = []
        try:  # populated end state, desktop + mobile, for the render re-check
            pg = harness.page
            last = states[-1]
            end_shots.append({"id": last["id"], "path": last["screenshot"], "kind": "after_interaction_desktop"})
            pg.set_viewport_size(ev.MOBILE)
            pg.wait_for_timeout(300)
            mp = folder / f"{task['id']}_END_MOBILE.png"
            pg.screenshot(path=str(mp), animations="disabled")
            end_shots.append({"id": f"{task['id']}_END_MOBILE", "path": str(mp), "kind": "after_interaction_mobile"})
        except Exception as exc:
            errors.append("end capture: " + str(exc)[:200])
        ctx.close()
    verdicts = harness.verdicts
    known = {i["id"] for i in items}
    got = {v.get("item_id") for v in verdicts if isinstance(v, dict)}
    for missing in known - got:
        verdicts.append({"item_id": missing, "status": "UNSURE",
                         "observation": "交互未完成该项判定：" + (result.get("stopped_reason") or "agent 未给出结论"),
                         "evidence_ids": [states[-1]["id"]]})
    return {"task": task, "verdicts": verdicts, "turns": result["turns"], "calls": result["calls_used"],
            "screenshots_sent": harness.looks, "actions": len(actions),
            "stopped_reason": result.get("stopped_reason"), "state_ids": [s["id"] for s in states],
            "end_shots": end_shots, "errors": errors[-5:]}


def final_review(llm, checklist, verdicts, prompt, code, cap):
    instructions = (
        "你是最终评分与评论员（合并原 L2 Judge 与 Critic 的职责）。依据检查清单的判定结果与确定性事实，"
        "给出十个维度的1–5分，并把FAIL项整理成具体评论issues（元素、观察、任务影响、改善建议、严重度）。"
        "不得引入判定结果和事实之外的新问题；UNSURE项不当作缺陷，可在limitations说明。"
        "分数标准：" + RUBRIC_JSON +
        "。1–3分必须有同维度issue；4分=没有问题；5分须写highlight。"
        "scores每项：dimension(用name),score,reason,evidence_ids,confidence(0–1),highlight。"
        "evidence_ids只能引用判定结果里出现过的证据ID。"
        "每条issue的dimension必须与它来源检查项的dimension相同，并在item_ids中写明来源检查项。"
    )
    content = [txt("原始需求：\n" + (prompt or "（未提供，按页面推断）")[:4000]
                   + "\n\n页面概述与推断需求：\n" + json.dumps({"app_summary": checklist["app_summary"],
                                                          "requirements": checklist["requirements"]}, ensure_ascii=False)
                   + "\n\n检查项与判定（route 表示证据来源）：\n" + json.dumps(verdicts, ensure_ascii=False)
                   + "\n\n关键测量事实：\n" + json.dumps({k: cap["probe"].get("MOBILE", {}).get(k) for k in
                                                     ("horizontal_overflow", "small_tap_targets", "low_contrast_total")},
                                                    ensure_ascii=False))]
    return bounded_ask(llm, FinalReview, instructions, content, stage="fast_final",
                      temperature=judge_temperature(), deadline=420)


# ------------------------------------------------------------------------------ main

def run_fast_review(html: str, prompt: str, out: Path, assets_dir: Path | None = None) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    site = out / "site"
    site.mkdir(exist_ok=True)
    (site / "index.html").write_text(html, encoding="utf-8")
    if assets_dir and assets_dir.is_dir():
        shutil.copytree(assets_dir, site / "assets", dirs_exist_ok=True)
    timer, errors = Timer(), []
    stats = {}
    with local_site(site) as base_url:
        # A. deterministic evidence
        with timer.span("A_evidence"):
            code = ev.code_facts(html)
            with chromium() as browser:
                cap = ev.capture(browser, base_url, out / "evidence", errors)
        _save(out / "evidence.json", {"code": code, "capture": cap, "errors": errors})

        llm = _client(out)
        # B. checklist + routing
        with timer.span("B_checklist"):
            checklist = make_checklist(llm, prompt, code, cap, html).model_dump()
        _save(out / "checklist.json", checklist)
        items = {i["id"]: i for i in checklist["items"]}
        by_route = {r: [i for i in checklist["items"] if i["route"] == r] for r in ("code", "render", "interact")}
        stats["routes"] = {r: len(v) for r, v in by_route.items()}

        # C. routed verification, in parallel
        results = {"code": [], "render": [], "interact": [], "escalated": []}

        def code_branch():
            if not by_route["code"]:
                return
            with timer.span("C1_code"):
                vs = [v.model_dump() for v in verify_code(_client(out), by_route["code"], prompt, code, cap, html)]
            results["code"] = vs
            esc = [items[v["item_id"]] for v in vs if v["status"] == "UNSURE" and v["escalate"] and v["item_id"] in items]
            if esc:  # cascade: only these items pay for pixels
                with timer.span("C1b_escalate_render"):
                    ev2, _ = verify_render(_client(out), esc, prompt, code, cap, stage="fast_escalate", max_images=3)
                results["escalated"] = [v.model_dump() for v in ev2]

        def render_branch():
            if not by_route["render"]:
                return
            with timer.span("C2_render"):
                vs, ids = verify_render(_client(out), by_route["render"], prompt, code, cap)
            results["render"] = [v.model_dump() for v in vs]
            stats["render_images"] = ids

        def interact_branch(task):
            its = [items[x] for x in task["item_ids"] if x in items]
            return run_interact_task(base_url, out, task, its, prompt, html, timer)

        with timer.span("C_parallel"), ThreadPoolExecutor(max_workers=2 + len(checklist["tasks"])) as pool:
            futures = [pool.submit(code_branch), pool.submit(render_branch)]
            ifutures = [pool.submit(interact_branch, t) for t in checklist["tasks"]]
            for name, f in zip(("code", "render"), futures):
                try:
                    f.result()
                except Exception as exc:  # one branch failing must not discard the others
                    errors.append(name + ": " + "".join(traceback.format_exception_only(exc))[:400])
            interact_runs = []
            for f in ifutures:
                try:
                    interact_runs.append(f.result())
                except Exception as exc:
                    errors.append("interact: " + "".join(traceback.format_exception_only(exc))[:400])
        results["interact"] = [v for r in interact_runs for v in r["verdicts"]]
        stats["interact"] = [{k: r[k] for k in ("turns", "calls", "screenshots_sent", "actions", "stopped_reason")}
                             | {"task": r["task"]["id"]} for r in interact_runs]

        # C4. Visual items still UNSURE get one more look at the populated end states.
        end_shots = [s for r in interact_runs for s in r.get("end_shots", [])]
        unsure = [items[v["item_id"]] for v in results["render"] + results["escalated"]
                  if v.get("status") == "UNSURE" and v.get("item_id") in items]
        if unsure and end_shots:
            try:
                with timer.span("C4_populated_render"):
                    shots = end_shots[:4] + [s for s in cap["screenshots"] if s["kind"] in ("desktop", "mobile")][:2]
                    vs, ids = verify_render(_client(out), unsure, prompt, code, cap, stage="fast_populated",
                                            shots=shots, note="T*_S*/T*_END_MOBILE 为真实操作后、页面已有数据时的截图。")
                results["populated"] = [v.model_dump() for v in vs]
                stats["populated_recheck"] = {"items": [i["id"] for i in unsure], "images": ids}
            except Exception as exc:
                errors.append("populated: " + "".join(traceback.format_exception_only(exc))[:400])

        # Merge: escalated verdicts replace the code-route UNSURE ones.
        merged = {}
        for route in ("code", "render", "interact"):
            for v in results[route]:
                if v.get("item_id") in items:
                    merged[v["item_id"]] = {**v, "route": route}
        for v in results["escalated"]:
            if v.get("item_id") in items:
                merged[v["item_id"]] = {**v, "route": "code→render"}
        for v in results.get("populated", []):
            if v.get("item_id") in items and v.get("status") != "UNSURE":
                merged[v["item_id"]] = {**v, "route": merged.get(v["item_id"], {}).get("route", "render") + "→populated"}
        verdicts = [{**items[k], **merged.get(k, {"status": "UNSURE", "observation": "未返回判定"})}
                    for k in items]
        _save(out / "verdicts.json", verdicts)

        # D. scoring + critique
        with timer.span("D_final"):
            final = final_review(llm, checklist, verdicts, prompt, code, cap).model_dump()
        drift = [f"{i['dimension']}←{[items[x]['dimension'] for x in i['item_ids'] if x in items]}"
                 for i in final["issues"]
                 if i["item_ids"] and i["dimension"] not in {items[x]["dimension"] for x in i["item_ids"] if x in items}]
        if drift:
            final["limitations"].append("以下评论的维度与来源检查项不一致，需人工复核：" + "；".join(drift))
    final["rubricVersion"] = RUBRIC_VERSION
    report = {"final": final, "stats": stats, "timings": timer.marks,
              "total_seconds": round(time.monotonic() - timer.t0, 1), "errors": errors[-20:]}
    _save(out / "fast-review.json", report)
    (out / "report.md").write_text(render_markdown(report, verdicts), encoding="utf-8")
    return report


def render_markdown(report, verdicts):
    f = report["final"]
    lines = [f"# 快速评审报告（双流 + 清单路由）", "", f"总耗时：{report['total_seconds']:.0f} 秒", "",
             "## 阶段耗时", "", "| 阶段 | 开始(s) | 用时(s) |", "|---|---|---|"]
    for k, v in sorted(report["timings"].items(), key=lambda x: x[1]["start"]):
        lines.append(f"| {k} | {v['start']} | {v['seconds']} |")
    lines += ["", "## 路由分布", "", json.dumps(report["stats"], ensure_ascii=False), "",
              "## 十维评分", "", "| 维度 | 分数 | 理由 |", "|---|---|---|"]
    for s in f["scores"]:
        lines.append(f"| {s['dimension']} | {s['score']} | {s['reason'][:120]} |")
    lines += ["", "## 问题", ""]
    for i in f["issues"]:
        lines.append(f"- **[{i['dimension']}·{i['severity']}] {i['element']}**：{i['observation']}；影响：{i['impact']}；建议：{i['suggestion']}")
    lines += ["", "## 检查项判定", "", "| ID | 维度 | 路由 | 结果 | 检查 |", "|---|---|---|---|---|"]
    for v in verdicts:
        lines.append(f"| {v['id']} | {v['dimension']} | {v.get('route', v['route'])} | {v['status']} | {v['check'][:60]} |")
    return "\n".join(lines) + "\n"
