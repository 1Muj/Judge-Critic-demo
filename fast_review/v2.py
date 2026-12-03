"""Paper-faithful fast review (v2).

ArtifactsBench (2507.04952)
  * Fig.14 classification: static (0) needs one screenshot per view and no interaction;
    dynamic (1-10) needs staged before/during/after screenshots.
  * Every judgment receives code AND screenshots (Table 5: dropping either hurts).
  * Ten-dimension checklist, fixed template; requirement-dependent items adapted.
  * Appendix A.1: fixed screenshots cannot cover long multi-step flows, so class >= 7
    or cross-view tasks still get a real browser agent (DOM-first, bounded).
DesignRepair (2411.01606)
  * III-B1 component extraction from code (LLM).
  * III-B2 Playwright property extraction into 7 groups as <outerHTML, value> text.
  * III-C2 divide and conquer: one small call per group, hard vs soft constraints.
  * III-C3 merge: dedupe and assemble.
Judge and Critic collapse into this single evidence -> group review -> merge path.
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

from .interact import DomFirstHarness
from .llm import bounded_ask, client
from .props import JS_PROPS
from .schemas2 import Classification, Components, FinalScores, GroupReview

DESKTOP = {"width": 1440, "height": 900}
MOBILE = {"width": 390, "height": 844}
DIM = {d["name"]: d for d in TAXONOMY}


# ----------------------------------------------------------------------------- rules

# Hard = do/don't, must hold; Soft = recommended (DesignRepair III-A, III-C2 prompts).
HARD = "以下是必须遵守的规则（硬约束）。这是强制要求：一旦发现不符合，必须报告。"
SOFT = "以下是一般性建议（软约束）。不是强制要求，只在影响明显时报告，不要为凑数挑剔。"

GROUPS = {
    # name: (dimensions, property groups, hard rules, soft rules, screenshots wanted)
    "需求与内容": (["内容功能需求", "元素语义"], ["Label", "Group"],
              ["原始需求列出的每项功能、内容字段都必须在页面或代码中存在且可用；缺失即报告",
               "文字、数值、单位、状态文案必须与其含义一致，不得自相矛盾（如同时显示互斥状态）",
               "需要图片的位置不得是无图的灰色占位块或破图（见Label.image_placeholders/broken_images）",
               "图标/按钮的含义必须可辨认；无文字无aria的控件（Label.unnamed_controls）需报告"],
              ["不应出现需求之外、干扰主任务的多余功能"], "static"),
    "文字与颜色": (["元素样式", "配色风格"], ["Text", "Color"],
              ["正文对比度≥4.5:1，大字≥3:1（Color.low_contrast 是实测值，可直接引用）",
               "正文字号不小于12px（Text.below_12px）"],
              ["字号层级清晰，不宜超过5–6级；正文行高约1.4–1.8倍",
               "主色不宜过多（约3种以内），状态色语义一致",
               "配色与产品场景调性契合；全部使用浏览器默认样式会显得未设计"], "static"),
    "布局与适配": (["页面布局", "元素样式"], ["Spacing", "Platform", "Group"],
              ["移动端不得出现横向溢出或内容被截断（Platform.horizontal_overflow/beyond_viewport/clipped_text）",
               "桌面与手机两端主要内容都必须完整可见、不重叠"],
              ["同级元素间距应一致（Spacing.irregular_sibling_gaps），间距宜遵循4/8px体系",
               "宽屏下内容宜有最大宽度，避免一行跨满1440px难以阅读",
               "分组与信息层级清楚，主任务入口在视觉上突出"], "static"),
    "可操作性": (["操作前线索", "操作中执行"], ["Clickable", "Label"],
             ["可点击元素必须看起来可点击；cursor:pointer但无语义角色的元素需检查（Clickable.pointer_without_role）",
              "移动端点击区域不小于44×44px（Clickable.under_44px，实测）",
              "可点击元素不得相互重叠遮挡（Clickable.overlapping）",
              "表单输入必须有可见标签或说明；必填项提交前应可辨认"],
             ["当前选中/激活状态应有明显区分", "禁用状态应可辨认并说明原因"], "static"),
    "交互流程": (["操作中执行", "操作后反馈", "跨页面接续"], [],
             ["主任务每一步操作必须产生正确结果（以实际操作记录与代码为准）",
              "操作后必须有清楚的反馈（状态变化、提示），不能只靠原生alert或无反馈",
              "跨视图时选择、数据、进度必须正确带入；同类入口的行为必须一致（如列表中每一项的详情按钮都应打开对应详情）",
              "代码中只对部分数据实现、其余为占位（固定alert、TODO、写死第一项）属于缺陷"],
             ["返回时宜保留之前的位置与选择"], "staged"),
    "动效": (["动画效果"], [],
           [], ["过渡时长宜在150–500ms，避免无过渡的突兀切换或过长阻塞",
                "动画应服务于状态变化引导，避免无意义的循环动画"], "staged"),
}


# ------------------------------------------------------------------------------ helpers

class Timer:
    def __init__(self):
        self.t0, self.marks, self.lock = time.monotonic(), {}, threading.Lock()

    def span(self, name):
        timer = self

        class S:
            def __enter__(s):
                s.t = time.monotonic()

            def __exit__(s, *a):
                with timer.lock:
                    timer.marks[name] = {"start": round(s.t - timer.t0, 1), "seconds": round(time.monotonic() - s.t, 1)}
        return S()


def cached(path: Path):
    """Resume support: a stage whose output file exists is not re-run."""
    if path.is_file():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


def save(path: Path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def html_digest(html, limit):
    from judge_engine.pipeline import _html_digest
    return _html_digest(html, limit)


def snippets_for(html, components, limit=9000):
    """Code given to a group: whole file if small, else the parts around its components."""
    if len(html) <= limit:
        return html
    out, used = [], 0
    for c in components:
        key = (c.get("selector") or "").lstrip("#.").split(".")[0].split(" ")[0]
        if not key:
            continue
        i = html.find(key)
        if i >= 0:
            frag = html[max(0, i - 300): i + 1500]
            out.append(f"…【{c['name']}】…\n{frag}")
            used += len(frag)
        if used > limit:
            break
    return "\n\n".join(out) if out else html_digest(html, limit)


# ---------------------------------------------------------------------------- evidence

def capture_static(browser, base_url, out, errors):
    """Desktop + mobile: one screenshot each, plus DesignRepair property groups."""
    shots, props = [], {}
    host = base_url.split("//", 1)[1]
    for label, vp in (("DESKTOP", DESKTOP), ("MOBILE", MOBILE)):
        ctx = browser.new_context(viewport=vp, device_scale_factor=1, locale="zh-CN", timezone_id="Asia/Shanghai",
                                  is_mobile=label == "MOBILE", has_touch=label == "MOBILE", service_workers="block")
        ctx.route("**/*", lambda r: r.continue_() if host in r.request.url else r.abort())
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append("JS: " + str(e)[:300]))
        try:
            page.goto(base_url + "/index.html", wait_until="domcontentloaded", timeout=12000)
            page.wait_for_timeout(700)
            props[label] = page.evaluate(JS_PROPS, label == "MOBILE")
            p = out / f"{label}.png"
            page.screenshot(path=str(p), animations="disabled")
            shots.append({"id": label, "path": str(p), "stage": "static"})
        except Exception as exc:
            errors.append(f"{label}: {exc}"[:300])
        finally:
            ctx.close()
    return shots, props


def staged_interaction(base_url, out, task_goal, html, prompt, errors, max_calls, max_turns):
    """ArtifactsBench before/during/after, driven by a bounded DOM-first agent.

    Only the first and last turns carry screenshots unless the agent asks (look)."""
    folder = out / "staged"
    folder.mkdir(parents=True, exist_ok=True)
    llm = client(out)
    states, actions = [], []
    host = base_url.split("//", 1)[1]
    with chromium() as browser:
        ctx = browser.new_context(viewport=DESKTOP, locale="zh-CN", timezone_id="Asia/Shanghai", service_workers="block")
        ctx.route("**/*", lambda r: r.continue_() if host in r.request.url else r.abort())
        ctx.set_default_timeout(4000)
        page = ctx.new_page()
        watch_errors(page, errors)
        page.goto(base_url + "/index.html", wait_until="domcontentloaded", timeout=12000)
        page.wait_for_timeout(450)
        states.append(observe(page, folder, "RUN_S00", errors))
        items = [{"id": "FLOW", "dimension": "操作中执行",
                  "check": "按顺序完成主任务全部步骤，逐步记录每一步实际结果；遇到某一步不正确时记录现象后继续尝试后续步骤"}]
        h = DomFirstHarness(llm, page, ctx, folder,
                            Task(id="RUN", goal=task_goal[:400], expected=["完成主任务全流程并记录每步结果"]),
                            prompt or "", html, errors, states, actions, items=items,
                            max_turns=max_turns, max_calls=max_calls, deadline_seconds=900)
        result = h.run()
        try:
            h.page.set_viewport_size(MOBILE)
            h.page.wait_for_timeout(300)
            mp = folder / "AFTER_MOBILE.png"
            h.page.screenshot(path=str(mp), animations="disabled")
            after_mobile = {"id": "AFTER_MOBILE", "path": str(mp), "stage": "after"}
        except Exception as exc:
            errors.append("after mobile: " + str(exc)[:200])
            after_mobile = None
        ctx.close()
    # before / during / after: first state, the state right after the middle action, last state
    picks = [states[0]]
    if len(states) > 2:
        picks.append(states[len(states) // 2])
    if len(states) > 1:
        picks.append(states[-1])
    shots = [{"id": s["id"], "path": s["screenshot"], "stage": stage}
             for s, stage in zip(picks, ("before", "during", "after")[: len(picks)] if len(picks) == 3
                                 else ("before", "after"))]
    if after_mobile:
        shots.append(after_mobile)
    trace = [{"step": a.get("step"), "kind": a.get("action", {}).get("kind"),
              "reason": a.get("action", {}).get("reason", "")[:80], "outcome": a.get("outcome"),
              "after": a.get("after_id"),
              "after_text": next((s.get("text", "")[:240] for s in states if s["id"] == a.get("after_id")), "")}
             for a in actions]
    return {"shots": shots, "trace": trace, "summary": result.get("summary", ""),
            "verdicts": h.verdicts, "stopped": result.get("stopped_reason"),
            "turns": result["turns"], "calls": result["calls_used"], "looks": h.looks,
            "errors": errors[-6:]}


# ------------------------------------------------------------------------------- calls

CLASSIFY = ("你是查询分类专家。按ArtifactsBench的标准判断这个页面的评审需要多少交互：\n"
            "0 = 静态：只需一张截图即可判断，无需动效或操作。\n"
            "1–3 = 轻度动态：基础动画/简单过渡。\n4–6 = 中度交互：点击按钮、调整参数、筛选、切换标签。\n"
            "7–10 = 高度交互：输入账号、多步表单、跨视图的多步任务、上传等。\n"
            "同时用一句话写出用户主任务的完整操作步骤main_task（按需求中的用户任务，如没有则按页面推断），"
            "cross_view=任务是否需要在多个页面/视图之间切换并带入信息。"
            "输出字段：interaction_class(整数)、reason、main_task、cross_view(布尔)。")

COMPONENTS = ("按DesignRepair的组件抽取：列出页面代码中主要的UI组件（导航、筛选栏、卡片列表、表单、弹窗、详情视图、对比表等），"
              "每项给name、selector(代码里能找到的id或class)、purpose。最多14项，宁可多不可漏。输出字段：components。")


def classify(llm, prompt, html):
    return bounded_ask(llm, Classification, CLASSIFY,
                       [txt("原始需求：\n" + (prompt or "（未提供）")[:4000] + "\n\nHTML：\n" + html_digest(html, 9000))],
                       stage="v2_classify", temperature=judge_temperature(), deadline=200)


def components(llm, html):
    return bounded_ask(llm, Components, COMPONENTS, [txt(html_digest(html, 14000))],
                       stage="v2_components", temperature=judge_temperature(), deadline=200)


def review_group(llm, name, spec, prompt, html, comps, props, shots, staged):
    dims, prop_groups, hard, soft, _ = spec
    rubric = [{k: DIM[d][k] for k in ("name", "fullName", "description")} for d in dims]
    instructions = (
        f"你是UI评审员，只负责“{name}”这一组，对应维度：{', '.join(dims)}。"
        "代码与截图都已提供，二者互相核对（ArtifactsBench：两者都需要）；DOM测量值是Playwright实测，可直接作为依据。"
        "代码只是可能、但运行中未观察到的问题不能当作已发生缺陷；操作记录与截图矛盾时以实际运行为准。\n"
        + HARD + "\n" + "\n".join(f"- {r}" for r in hard)
        + ("\n" + SOFT + "\n" + "\n".join(f"- {r}" for r in soft) if soft else "")
        + "\n维度定义：" + json.dumps(rubric, ensure_ascii=False)
        + "\n输出 findings（最多8条，每条：dimension(用上面的name)、constraint(hard/soft)、"
          "severity(轻微=不影响完成任务/中等=增加理解或操作成本/严重=阻碍完成任务)、element、observation(具体观察，引用实测值/代码位置/截图ID)、"
          "impact、suggestion、evidence(证据ID列表)）和 checked（已检查过、没有问题的规则，简短列出）。"
          "没有问题就返回空findings，不要凑数。"
    )
    facts = {g: {L: props.get(L, {}).get(g) for L in ("DESKTOP", "MOBILE")} for g in prop_groups}
    text = ("原始需求：\n" + (prompt or "（未提供，按页面用途推断）")[:4000]
            + "\n\n组件清单：" + json.dumps(comps, ensure_ascii=False)
            + ("\n\nDOM属性组实测（<outerHTML, 值>）：\n" + json.dumps(facts, ensure_ascii=False)[:9000] if facts else "")
            + ("\n\n可见文字（桌面）：\n" + props.get("DESKTOP", {}).get("visible_text", "")[:1500] if name == "需求与内容" else ""))
    if staged and name in ("交互流程", "动效", "可操作性", "需求与内容"):
        text += ("\n\n主任务实际操作记录（真实浏览器）：\n" + json.dumps(
            {"summary": staged["summary"], "steps": staged["trace"][-30:], "agent_verdicts": staged["verdicts"],
             "stopped": staged["stopped"]}, ensure_ascii=False)[:7000])
    if name == "动效":
        text += "\n\n运行中的动画：" + json.dumps(props.get("DESKTOP", {}).get("running_animations"), ensure_ascii=False)
    # ArtifactsBench gives the judge the whole answer; groups that judge behaviour or
    # requirement coverage get the full file (up to ~40k chars), others get snippets.
    limit = 40000 if name in ("交互流程", "需求与内容") else 8000
    text += "\n\n" + ("完整代码" if len(html) <= limit else "相关代码") + "：\n" + snippets_for(html, comps, limit)
    content = [txt(text)]
    for s in shots:
        content += [txt(f"截图 ID={s['id']}（{s['stage']}）"), image_part(s["path"], max_side=1280)]
    return bounded_ask(llm, GroupReview, instructions, content, stage="v2_group_" + name,
                       temperature=judge_temperature(), deadline=420)


def merge_and_score(llm, prompt, findings, checked, staged):
    numbered = [{"i": i, **f} for i, f in enumerate(findings)]
    instructions = (
        "你是最终合并员（DesignRepair III-C3 + ArtifactsBench 清单评分）。输入是各分组独立评审的发现。"
        "1) 去重：同一问题被多组报告时只保留一条（选描述最具体的），把要保留的序号放进 keep；"
        "证据不足、与其他发现矛盾或只是代码猜测的不要保留。"
        "2) 按十个维度打1–5分（标准：" + json.dumps(SCORE_TEXT, ensure_ascii=False) +
        "）。只依据保留的发现和已检查无问题的规则打分：有中等/严重硬约束问题的维度通常≤3；"
        "1–3分的维度必须至少有一条保留的同维度发现；没有问题=4；5分必须写highlight。"
        "scores每项：dimension(用中文name)、score、reason、evidence_ids、confidence(0–1)、highlight。"
        "维度：" + json.dumps(list(RUBRIC), ensure_ascii=False) + "。输出字段：scores、keep、summary。")
    content = [txt("原始需求摘要：\n" + (prompt or "（未提供）")[:1500]
                   + "\n\n各组发现：\n" + json.dumps(numbered, ensure_ascii=False)
                   + "\n\n各组已检查无问题的规则：\n" + json.dumps(checked, ensure_ascii=False)[:3000]
                   + ("\n\n主任务操作总结：" + staged["summary"][:800] if staged else ""))]
    # One validation retry fits inside the deadline; the deadline covers both attempts.
    return bounded_ask(llm, FinalScores, instructions, content, stage="v2_merge",
                       temperature=judge_temperature(), retries=1, deadline=600, attempts=2)


def enforce(final, findings):
    """Contract repair without another model call: low scores need a kept finding."""
    kept = [findings[i] for i in final["keep"] if 0 <= i < len(findings)]
    have = {f["dimension"] for f in kept}
    notes = []
    for s in final["scores"]:
        if s["score"] <= 3 and s["dimension"] not in have:
            extra = [f for f in findings if f["dimension"] == s["dimension"]]
            if extra:
                kept.append(max(extra, key=lambda f: ("轻微", "中等", "严重").index(f["severity"])))
                have.add(s["dimension"])
            else:
                notes.append(f"{s['dimension']} 原为{s['score']}分但无对应问题，已调为4分")
                s["score"] = 4
        if s["score"] == 5 and not (s.get("highlight") or "").strip():
            s["score"] = 4
            notes.append(f"{s['dimension']} 5分缺少亮点，已调为4分")
    return kept, notes


# --------------------------------------------------------------------------------- run

def run_v2(html: str, prompt: str, out: Path, assets_dir: Path | None = None) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    (out / "evidence").mkdir(exist_ok=True)
    site = out / "site"
    site.mkdir(exist_ok=True)
    (site / "index.html").write_text(html, encoding="utf-8")
    if assets_dir and assets_dir.is_dir():
        shutil.copytree(assets_dir, site / "assets", dirs_exist_ok=True)
    timer, errors, stats = Timer(), [], {}
    llm = client(out)
    with local_site(site) as base_url:
        # Stage 1 (parallel): render+measure (no LLM) | classify | components
        prior = cached(out / "evidence.json")
        if prior and (out / "evidence" / "DESKTOP.png").is_file():
            cls, comps, props = prior["classification"], prior["components"], prior["props"]
            static_shots = [{"id": L, "path": str(out / "evidence" / f"{L}.png"), "stage": "static"}
                            for L in ("DESKTOP", "MOBILE") if (out / "evidence" / f"{L}.png").is_file()]
            stats["resumed"] = ["evidence"]
        else:
          with timer.span("1_evidence_classify_components"), ThreadPoolExecutor(3) as pool:
              def measure():
                  with chromium() as b:
                      return capture_static(b, base_url, out / "evidence", errors)
              f_static = pool.submit(measure)
              f_cls = pool.submit(classify, client(out), prompt, html)
              f_comp = pool.submit(components, client(out), html)
              static_shots, props = f_static.result()
              cls = f_cls.result().model_dump()
              try:
                  comps = [c.model_dump() for c in f_comp.result().components]
              except Exception as exc:
                  errors.append("components: " + str(exc)[:200])
                  comps = []
        save(out / "evidence.json", {"classification": cls, "components": comps, "props": props})
        dynamic = cls["interaction_class"] > 0
        stats["classification"] = cls

        # Stage 2: staged screenshots for dynamic pages (ArtifactsBench before/during/after)
        staged = cached(out / "staged.json")
        if staged:
            stats.setdefault("resumed", []).append("staged")
        if dynamic and not staged:
            budget = (12, 5) if cls["interaction_class"] <= 3 else (24, 8) if cls["interaction_class"] <= 6 and not cls["cross_view"] else (36, 12)
            with timer.span("2_staged_interaction"):
                try:
                    staged = staged_interaction(base_url, out, cls["main_task"] or "完成页面主要任务", html, prompt,
                                                errors, *budget)
                except Exception as exc:
                    errors.append("staged: " + "".join(traceback.format_exception_only(exc))[:300])
            if staged:
                stats["interaction"] = {k: staged[k] for k in ("turns", "calls", "looks", "stopped")}
                save(out / "staged.json", {k: v for k, v in staged.items() if k != "shots"} | {"shots": staged["shots"]})

        # Stage 3: divide and conquer, one small call per group, all in parallel
        staged_shots = staged["shots"] if staged else []
        jobs = {}
        for name, spec in GROUPS.items():
            if spec[4] == "staged" and not dynamic:
                continue
            shots = static_shots if spec[4] == "static" else (staged_shots or static_shots)
            if spec[4] == "static" and staged_shots and name in ("可操作性", "需求与内容"):
                shots = static_shots + [s for s in staged_shots if s["stage"] == "after"][:1]
            jobs[name] = (spec, shots)
        stats["groups"] = {k: [s["id"] for s in v[1]] for k, v in jobs.items()}
        results = cached(out / "group-reviews.json") or {}
        findings, checked = [], {}
        for name, r in results.items():
            findings += [{**x, "group": name} for x in r["findings"]]
            checked[name] = r["checked"]
        todo = {k: v for k, v in jobs.items() if k not in results}
        if len(todo) < len(jobs):
            stats.setdefault("resumed", []).append("groups:" + ",".join(k for k in jobs if k in results))
        with timer.span("3_group_reviews"), ThreadPoolExecutor(max(1, len(todo))) as pool:
            futs = {name: pool.submit(review_group, client(out), name, spec, prompt, html, comps, props, shots, staged)
                    for name, (spec, shots) in todo.items()}
            for name, f in futs.items():
                try:
                    r = f.result().model_dump()
                    results[name] = r
                    for x in r["findings"]:
                        findings.append({**x, "group": name})
                    checked[name] = r["checked"]
                    save(out / "group-reviews.json", results)  # persist each group as it lands
                except Exception as exc:
                    errors.append(f"group {name}: " + "".join(traceback.format_exception_only(exc))[:300])
        save(out / "group-reviews.json", results)

        # Stage 4: merge + score (single text call)
        with timer.span("4_merge_score"):
            final = merge_and_score(llm, prompt, findings, checked, staged).model_dump()
        kept, notes = enforce(final, findings)
    report = {"version": "fast-review-v2", "rubricVersion": RUBRIC_VERSION,
              "scores": final["scores"], "issues": kept, "summary": final["summary"],
              "all_findings": findings, "contract_notes": notes, "stats": stats,
              "timings": timer.marks, "total_seconds": round(time.monotonic() - timer.t0, 1),
              "errors": errors[-20:]}
    ends = [json.loads(l) for l in (out / "model_calls.jsonl").read_text().splitlines() if '"end"' in l]
    report["model_calls"] = {"count": len(ends), "images": sum(e.get("image_count", 0) for e in ends),
                             "failed": [e["stage"] for e in ends if e["outcome"] != "success"]}
    save(out / "review-v2.json", report)
    (out / "report.md").write_text(markdown(report), encoding="utf-8")
    return report


def markdown(r):
    L = [f"# 评审报告（论文方案 v2）", "", f"总耗时 {r['total_seconds']:.0f} 秒；模型调用 {r['model_calls']['count']} 次，"
         f"图片 {r['model_calls']['images']} 张；分类 {r['stats']['classification']['interaction_class']}", "",
         "| 阶段 | 开始 | 用时(s) |", "|---|---|---|"]
    L += [f"| {k} | {v['start']} | {v['seconds']} |" for k, v in sorted(r["timings"].items(), key=lambda x: x[1]["start"])]
    L += ["", "## 十维评分", "", "| 维度 | 分 | 理由 |", "|---|---|---|"]
    L += [f"| {s['dimension']} | {s['score']} | {s['reason'][:110]} |" for s in r["scores"]]
    L += ["", "## 问题", ""]
    L += [f"- **[{i['dimension']}·{i['severity']}·{i['constraint']}] {i['element'][:40]}**：{i['observation']}"
          f"；影响：{i['impact']}；建议：{i['suggestion']}" for i in r["issues"]]
    if r["contract_notes"]:
        L += ["", "校正：" + "；".join(r["contract_notes"])]
    return "\n".join(L) + "\n"
