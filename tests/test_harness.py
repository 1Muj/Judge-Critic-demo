"""Offline tests for the tool-driven harness.

These use a scripted model and stub browser primitives, so no network or Chromium
is involved. They pin the behaviours the harness exists for: batched calls land in
one round trip, evidence is fetched rather than pushed, and budgets stop the loop.
"""
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from judge_engine.harness import (
    HarnessTurn, NavigationHarness, ToolCall, harness_enabled,
)
from judge_engine.schemas import Task


def make_png(path: Path, colour=(200, 120, 90)):
    Image.new("RGB", (32, 24), colour).save(path)
    return path


class ScriptedLLM:
    """Returns queued turn objects and records what each stage asked for."""

    def __init__(self, turns):
        self.turns = list(turns)
        self.stages = []
        self.contents = []
        self.temperatures = []
        self.visual_context = None

    def _ask_raw(self, schema, instructions, content, retries=2, stage="unspecified",
                 temperature=None):
        self.stages.append((schema.__name__, stage))
        self.temperatures.append(temperature)
        self.contents.append(content)
        if not self.turns:
            raise AssertionError("脚本没有更多回合了，说明循环次数超出预期")
        return self.turns.pop(0)

    def ask(self, schema, instructions, content, retries=2, stage="unspecified", temperature=None):
        return self._ask_raw(schema, instructions, content, retries, stage, temperature)


class FakeVisualContext:
    """Stands in for the shared visual cache: never sends pixels twice."""

    def __init__(self, record):
        self.record = record
        self.resolved = 0

    def resolve(self, part, ask_raw, *, stage):
        self.resolved += 1
        return self.record


def turn(*calls, thought="计划"):
    return HarnessTurn(thought=thought, calls=[ToolCall(tool=t, args=a) for t, a in calls])


class HarnessTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.shot = make_png(self.root / "shot.png")
        self.task = Task(id="T01", goal="验证搜索与筛选",
                         priority="primary", expected=["搜索生效"])
        self.executed = []
        self.observed = 0

    def tearDown(self):
        self.tmp.cleanup()

    # ------------------------------------------------------------- fixtures

    def observe(self, page, folder, evidence_id, errors):
        self.observed += 1
        return {
            "id": evidence_id, "screenshot": str(self.shot), "url": "http://local/",
            "title": "页面", "text": f"正文 {evidence_id}", "aria": "aria",
            "controls": [{"id": "j0", "label": "搜索"}], "effects": [], "errors": [],
        }

    def execute(self, page, ctx, action, controls):
        self.executed.append(action.kind)
        return page

    def observe_stable(self, page, folder, evidence_id, errors):
        """Same visible content every time: a click that changes nothing."""
        snapshot = self.observe(page, folder, evidence_id, errors)
        snapshot.update(text="正文", aria="aria", url="http://local/",
                        controls=[{"id": "j0", "label": "搜索"}])
        return snapshot

    def build(self, llm, html="<style>.card{color:#137c70}</style>", observe_fn=None, **kwargs):
        observe = observe_fn or self.observe
        return NavigationHarness(
            llm, page=object(), ctx=object(), folder=self.root, task=self.task,
            prompt="需求", html_source=html, errors=[],
            states=[observe(None, self.root, "T01_S00", [])], actions=[],
            observe_fn=observe, execute_fn=self.execute,
            clock=lambda: 0.0, **kwargs,
        )

    # ---------------------------------------------------------------- cases

    def test_trace_records_metadata_without_changing_model_inputs(self):
        from unittest.mock import patch

        def run(enabled):
            llm = ScriptedLLM([
                turn(("dom", {"full": True}), ("read_code", {"query": "trace-private"})),
                turn(("click", {"element_id": "j0"}), ("finish", {"summary": "done"})),
            ])
            with patch.dict("os.environ", {"UI_JUDGE_TOOL_TRACE": enabled}):
                result = self.build(llm, html="<p>trace-private</p>").run()
            return llm.contents, result

        path = self.root / "judge-tool-trace.jsonl"
        original_inputs, original = run("0")
        self.assertFalse(path.exists())
        traced_inputs, traced = run("1")
        self.assertEqual(original_inputs, traced_inputs)
        self.assertEqual(original["actions"], traced["actions"])
        self.assertEqual(original["transcript"], traced["transcript"])
        text = path.read_text(encoding="utf-8")
        self.assertNotIn("trace-private", text)
        rows = [json.loads(line) for line in text.splitlines()]
        tools = [row for row in rows if row["event"] == "tool"]
        self.assertEqual([r["tool"] for r in tools], ["dom", "read_code", "click", "finish"])
        self.assertEqual([r["is_browser_action"] for r in tools], [False, False, True, False])
        self.assertTrue(all(r["result_chars"] > 0 for r in tools))
        self.assertTrue(rows[-1]["finished"])

    def test_batched_calls_run_in_one_turn(self):
        """Three calls in one response must cost one model round trip."""
        llm = ScriptedLLM([
            turn(("click", {"element_id": "j0"}), ("click", {"element_id": "j0"})),
            turn(("finish", {"summary": "完成"})),
        ])
        harness = self.build(llm)
        result = harness.run()

        self.assertEqual(len([s for s in llm.stages if s[0] == "HarnessTurn"]), 2)
        self.assertEqual(self.executed, ["click", "click"])
        self.assertEqual(result["turns"], 2)
        self.assertEqual(result["summary"], "完成")
        self.assertEqual(result["stopped_reason"], None)
        # Initial state + one new state per executed action.
        self.assertEqual(len(result["states"]), 3)
        self.assertEqual([a["outcome"] for a in result["actions"]], ["ok", "ok"])

    def test_short_code_preview_preserves_expand_path(self):
        from unittest.mock import patch

        html = ("x" * 500 + " needle " + "y" * 900 + "\n") * 6
        with patch.dict("os.environ", {"UI_JUDGE_SHORT_CODE": "1"}):
            harness = self.build(ScriptedLLM([]), html=html)
        short = harness._tool_read_code({"query": "needle", "limit": 6})
        expanded = harness._tool_read_code({"query": "needle", "limit": 6, "expand": True})
        self.assertTrue(short["preview"])
        self.assertEqual(len(short["snippets"]), 3)
        self.assertLessEqual(sum(len(s["snippet"]) for s in short["snippets"]), 1000)
        self.assertGreater(len(expanded["snippets"][0]["snippet"]), len(short["snippets"][0]["snippet"]))
        self.assertEqual(short["snippets"][0]["line"], expanded["snippets"][0]["line"])

    def test_read_code_returns_snippets_without_model_call(self):
        llm = ScriptedLLM([turn(("read_code", {"query": "#137c70"}),
                                ("finish", {"summary": "看过代码"}))])
        harness = self.build(llm, html="<a>前文</a>\n<style>.card{color:#137c70}</style>\n<b>后文</b>")
        result = harness.run()

        observation = result["transcript"][0]["calls"][0]["result"]
        self.assertEqual(observation["matches"], 1)
        self.assertIn("#137c70", observation["snippets"][0]["snippet"])
        self.assertEqual(observation["snippets"][0]["line"], 2)
        self.assertEqual(self.executed, [])

    def test_read_code_reports_missing_html(self):
        llm = ScriptedLLM([turn(("read_code", {"query": "x"}), ("finish", {"summary": ""}))])
        result = self.build(llm, html="").run()
        self.assertIn("error", result["transcript"][0]["calls"][0]["result"])

    def test_every_turn_carries_the_current_screenshot(self):
        """Roles must still see the screen, exactly as the fixed pipeline shows it."""
        llm = ScriptedLLM([turn(("dom", {}), ("finish", {"summary": "看过"}))])
        self.build(llm).run()

        parts = llm.contents[0]
        kinds = [p.get("type") for p in parts]
        self.assertIn("image_url", kinds)
        # No image-description schema is requested from the model any more.
        self.assertEqual({name for name, _ in llm.stages}, {"HarnessTurn"})

    def test_unchanged_page_is_not_transmitted_twice(self):
        """Identical pixels are referenced by note instead of being sent again."""
        llm = ScriptedLLM([turn(("dom", {}), ("click", {"element_id": "j0"})),
                           turn(("finish", {"summary": "x"}))])
        self.build(llm, observe_fn=self.observe_stable).run()

        def has_image(parts):
            return any(p.get("type") == "image_url" for p in parts)

        self.assertTrue(has_image(llm.contents[0]), "首轮应携带截图")
        self.assertFalse(has_image(llm.contents[1]), "同一张截图不应重复传输")
        self.assertIn("相同", json.dumps(llm.contents[1], ensure_ascii=False))

    def test_repeated_identical_action_stops(self):
        llm = ScriptedLLM([
            turn(("click", {"element_id": "j0"})),
            turn(("click", {"element_id": "j0"})),
            turn(("click", {"element_id": "j0"})),
            turn(("click", {"element_id": "j0"})),
        ])
        result = self.build(llm, observe_fn=self.observe_stable).run()
        self.assertIn("重复操作", result["stopped_reason"])
        self.assertLessEqual(len(self.executed), 2)

    def test_call_budget_stops_loop(self):
        llm = ScriptedLLM([turn(("dom", {}), ("dom", {}), ("dom", {})) for _ in range(5)])
        result = self.build(llm, max_calls=2).run()
        self.assertEqual(result["calls_used"], 2)
        self.assertIn("调用预算", result["stopped_reason"])

    def test_deadline_stops_loop(self):
        ticks = iter([0.0, 0.0, 999.0, 999.0])
        llm = ScriptedLLM([turn(("dom", {})) for _ in range(4)])
        harness = NavigationHarness(
            llm, page=object(), ctx=object(), folder=self.root, task=self.task,
            prompt="", html_source="", errors=[],
            states=[self.observe(None, self.root, "T01_S00", [])], actions=[],
            observe_fn=self.observe, execute_fn=self.execute,
            deadline_seconds=10, clock=lambda: next(ticks, 999.0),
        )
        result = harness.run()
        self.assertIn("时间预算", result["stopped_reason"])

    def test_unknown_tool_does_not_crash(self):
        llm = ScriptedLLM([turn(("teleport", {}), ("finish", {"summary": "x"}))])
        result = self.build(llm).run()
        observation = result["transcript"][0]["calls"][0]["result"]
        self.assertIn("未知工具", observation["error"])
        self.assertIn("teleport", observation["error"])
        self.assertIn("read_code", observation["available"])

    def test_action_uses_current_controls_and_reports_new_state(self):
        llm = ScriptedLLM([turn(("click", {"element_id": "j0", "reason": "打开搜索"})),
                           turn(("finish", {"summary": "x"}))])
        result = self.build(llm).run()
        step = result["actions"][0]
        self.assertEqual(step["action"]["element_id"], "j0")
        self.assertEqual(step["action"]["reason"], "打开搜索")
        self.assertEqual(step["before_id"], "T01_S00")
        self.assertEqual(step["after_id"], "T01_S01")
        observation = result["transcript"][0]["calls"][0]["result"]
        self.assertEqual(observation["state"], "T01_S01")

    def test_flat_tool_arguments_are_folded_into_args(self):
        """Models often put element_id/reason beside args; that must not abort a turn."""
        call = ToolCall.model_validate(
            {"tool": "select", "element_id": "j3", "reason": "切换排序",
             "args": {"value": "评分最高"}})
        self.assertEqual(call.args["element_id"], "j3")
        self.assertEqual(call.args["value"], "评分最高")

        # Validate the exact shape a model returns, not a pre-built ToolCall.
        parsed = HarnessTurn.model_validate({"thought": "调整排序", "calls": [
            {"tool": "select", "element_id": "j3", "reason": "切换排序",
             "args": {"value": "评分最高"}}]})
        self.assertEqual(parsed.calls[0].args["element_id"], "j3")

        harness = self.build(ScriptedLLM([
            parsed, turn(("finish", {"summary": "x"})),
        ]))
        result = harness.run()
        self.assertEqual(self.executed, ["select"])
        step = result["actions"][0]["action"]
        self.assertEqual(step["element_id"], "j3")
        self.assertEqual(step["reason"], "切换排序")

    def test_finish_must_be_last_call(self):
        with self.assertRaises(Exception):
            HarnessTurn(calls=[ToolCall(tool="finish", args={}), ToolCall(tool="dom", args={})])

    def test_harness_flag_reads_environment(self):
        import os
        previous = os.environ.get("UI_JUDGE_HARNESS")
        try:
            os.environ["UI_JUDGE_HARNESS"] = "1"
            self.assertTrue(harness_enabled())
            os.environ["UI_JUDGE_HARNESS"] = "0"
            self.assertFalse(harness_enabled())
        finally:
            if previous is None:
                os.environ.pop("UI_JUDGE_HARNESS", None)
            else:
                os.environ["UI_JUDGE_HARNESS"] = previous


if __name__ == "__main__":
    unittest.main()
