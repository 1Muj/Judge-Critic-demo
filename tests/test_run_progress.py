"""Progress reported to the live page must be monotonic and never break a run."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent_workflow import judge_progress


class JudgeProgressTests(unittest.TestCase):
    def test_percent_follows_task_messages_and_never_goes_back(self):
        tracker, seen = {}, []
        for message in ['规划 UI A 测试任务', '开始探索 UI A', 'A | 测试任务 1/4：x',
                        'A · T01 · harness 3 轮 / 6 次工具调用', 'A | 测试任务 2/4：y',
                        'A · T02 · step 2：click', 'A · T02 · harness 2 轮',
                        'A | 测试任务 4/4：z', 'A · T04 · harness 5 轮',
                        'L2 独立评价 UI A', '评测完成']:
            seen.append(judge_progress(message, tracker))
        values = [p for p, _ in seen]
        self.assertEqual(values, sorted(values))
        self.assertEqual(seen[3], (26.0, '测试任务 1/4 已完成'))
        self.assertEqual(seen[8][0], 80.0)
        self.assertEqual(seen[-1], (98, '整理评估结果'))

    def test_unknown_message_keeps_previous_value(self):
        tracker = {}
        judge_progress('A | 测试任务 2/5：x', tracker)
        self.assertEqual(judge_progress('其他提示', tracker), (22.4, '测试任务 2/5'))


class CriticProgressTests(unittest.TestCase):
    def test_harness_reports_turns_and_failures_are_swallowed(self):
        from critic_harness import CriticHarness
        reports = []
        h = CriticHarness(lambda *a, **k: None, {}, [], {}, max_turns=4, max_calls=20,
                          progress=reports.append)
        h.transcript = [{}, {}]
        h._report_progress()
        self.assertEqual(reports[-1]['turn'], 2)
        self.assertFalse(reports[-1]['finished'])
        self.assertLess(reports[-1]['percent'], 100)
        broken = CriticHarness(lambda *a, **k: None, {}, [], {}, progress=lambda d: 1 / 0)
        broken._report_progress()  # must not raise


if __name__ == '__main__':
    unittest.main()
