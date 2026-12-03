"""Offline tests for the tool-driven Critic.

A scripted model stands in for the provider, so these run without network or a
browser. They pin the behaviours the harness exists for: evidence is fetched on
demand, pixels are sent once, findings accumulate one at a time, and a score that
was never looked at is refused.
"""
import base64
import io
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from critic_harness import (
    CriticHarness, CriticTurn, FinalReport, Finding, ToolCall, run_critic_harness,
)


def png_bytes(size, colour):
    buffer = io.BytesIO()
    Image.new('RGB', size, colour).save(buffer, 'PNG')
    return buffer.getvalue()


def data_url(payload):
    return 'data:image/png;base64,' + base64.b64encode(payload).decode('ascii')


def build_evidence():
    """A pack large enough to exercise every dimension rule in the contract."""
    desktop = data_url(png_bytes((1440, 900), (240, 240, 240)))
    mobile = data_url(png_bytes((390, 844), (245, 245, 245)))
    runtime = data_url(png_bytes((1440, 900), (250, 250, 250)))
    state = {'state': {'id': 'T01_S01', 'url': 'http://local/', 'title': '课程选课',
                       'text': '课程列表与筛选条件', 'errors': [],
                       'controls': [{'id': 'j1', 'tag': 'input', 'label': '搜索'}]},
             'task': {'id': 'T01', 'goal': '搜索并加入清单'},
             'verification': {'status': 'PASS', 'reason': '搜索生效'}}
    return [
        {'id': 'requirement', 'kind': 'requirement', 'content': '需求：按课程名搜索，至少 2 字生效。'},
        {'id': 'html', 'kind': 'html',
         'content': '<style>.course-title{color:#253239;cursor:pointer}</style>\n'
                    '<script>document.addEventListener("click", openDetail)</script>'},
        {'id': 'screenshot-desktop', 'kind': 'screenshot', 'view': 'desktop',
         'dataUrl': desktop, 'imageWidth': 1440, 'imageHeight': 900},
        {'id': 'screenshot-mobile', 'kind': 'screenshot', 'view': 'mobile',
         'dataUrl': mobile, 'imageWidth': 390, 'imageHeight': 844},
        {'id': 'runtime-1', 'kind': 'runtime', 'source': 'judge-browser',
         'content': json.dumps(state, ensure_ascii=False),
         'imageFile': '001.png', 'hasImage': True,
         'dataUrl': runtime, 'imageWidth': 1440, 'imageHeight': 900},
        {'id': 'runtime-2', 'kind': 'runtime', 'source': 'judge-browser',
         'content': json.dumps(state, ensure_ascii=False),
         'imageFile': '002.png', 'hasImage': True,
         'dataUrl': runtime, 'imageWidth': 1440, 'imageHeight': 900},
    ]


JUDGE = {'scores': [{'dimensionId': 'D1', 'score': 3, 'rationale': '详情入口缺少可点击线索'}],
         'summary': '整体可用', 'coverage': []}

PAYLOAD = {'schemaVersion': 'critic-review/1.0', 'inputId': 'test-case', 'type': 'html'}


class ScriptedAsk:
    """Returns queued CriticTurn objects and records what each stage received."""

    def __init__(self, turns):
        self.turns = list(turns)
        self.stages = []
        self.contents = []

    def __call__(self, schema, instructions, content, stage='critic_harness'):
        self.stages.append((schema.__name__, stage))
        self.contents.append(content)
        if not self.turns:
            raise AssertionError('脚本没有更多回合了，说明循环次数超出预期')
        return self.turns.pop(0)


def turn(*pairs, thought='核对'):
    return CriticTurn(thought=thought,
                      calls=[ToolCall(tool=t, args=a) for t, a in pairs])


def score(**over):
    row = {'dimensionId': 'S2', 'score': 4, 'rationale': '依据截图核对无误',
           'evidenceIds': ['runtime-1']}
    row.update(over)
    return row


class CriticHarnessTest(unittest.TestCase):
    def setUp(self):
        self.evidence = build_evidence()
        self.tmp = tempfile.TemporaryDirectory()
        self.evidence_dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def build(self, ask, **kwargs):
        return CriticHarness(ask, PAYLOAD, self.evidence, JUDGE, clock=lambda: 0.0, **kwargs)

    # ------------------------------------------------------------- helpers

    def touch_all(self):
        """Calls that read every piece of evidence a full review needs."""
        return [('read', {'id': 'requirement'}),
                ('look', {'id': 'screenshot-desktop'}),
                ('look', {'id': 'screenshot-mobile'}),
                ('look', {'id': 'runtime-1'}),
                ('look', {'id': 'runtime-2'})]

    def full_scores(self):
        return [
            {'dimensionId': 'S1', 'score': 4, 'rationale': '需求内容齐全',
             'evidenceIds': ['requirement'], 'assessmentBasis': 'provided'},
            {'dimensionId': 'S2', 'score': 4, 'rationale': '语义准确',
             'evidenceIds': ['runtime-1']},
            {'dimensionId': 'S3', 'score': 4, 'rationale': '样式统一',
             'evidenceIds': ['screenshot-desktop']},
            {'dimensionId': 'S4', 'score': 4, 'rationale': '双端布局合理',
             'evidenceIds': ['screenshot-desktop', 'screenshot-mobile']},
            {'dimensionId': 'S5', 'score': 4, 'rationale': '配色适宜',
             'evidenceIds': ['screenshot-desktop']},
            {'dimensionId': 'D1', 'score': 3, 'rationale': '详情入口缺线索',
             'evidenceIds': ['runtime-1']},
            {'dimensionId': 'D2', 'score': 4, 'rationale': '操作可完成',
             'evidenceIds': ['runtime-2']},
            {'dimensionId': 'D3', 'score': 4, 'rationale': '反馈明确',
             'evidenceIds': ['runtime-2']},
            {'dimensionId': 'D4', 'score': 4, 'rationale': '接续正确',
             'evidenceIds': ['runtime-2']},
            {'dimensionId': 'D5', 'score': 4, 'rationale': '无连续帧，依据静态截图与代码判断，依据有限',
             'evidenceIds': ['runtime-2']},
        ]

    def finding(self, **over):
        row = {'dimensionId': 'D1', 'title': '课程标题缺少可点击线索',
               'evidence': '标题是加粗纯文本，无链接色或图标',
               'impact': '用户不知道可以点开详情', 'fix': '加链接色或详情按钮',
               'impactSeverity': '中等', 'severityRationale': '增加理解成本',
               'score': 3, 'scoreRationale': '线索缺失但功能可用',
               'evidenceIds': ['runtime-1'],
               'region': {'evidenceId': 'runtime-1', 'x': 20, 'y': 30, 'width': 120,
                          'height': 18, 'imageWidth': 1440, 'imageHeight': 900,
                          'label': '课程标题'},
               'regionReason': ''}
        row.update(over)
        return row

    def happy_path(self):
        return [turn(*self.touch_all()),
                turn(('record', self.finding())),
                turn(('finish', {'scores': self.full_scores(), 'summary': '整体可用',
                                 'limitations': []}))]

    # --------------------------------------------------------------- tests

    def test_full_review_satisfies_the_contract(self):
        """The assembled result must pass the same validator the fixed path uses."""
        raw = run_critic_harness(ScriptedAsk(self.happy_path()), PAYLOAD, self.evidence, JUDGE)

        self.assertEqual(len(raw['scores']), 10)
        self.assertEqual(len(raw['issues']), 1)
        self.assertEqual(raw['issues'][0]['dimensionId'], 'D1')
        self.assertEqual(raw['issues'][0]['impactSeverity'], '中等')
        self.assertEqual(raw['issues'][0]['region']['evidenceId'], 'runtime-1')
        self.assertEqual(raw['scores'][9]['score'], 4)
        self.assertEqual(raw['schemaVersion'], 'critic-review/1.0')

    def test_pixels_are_transmitted_once(self):
        harness = self.build(ScriptedAsk([
            turn(('look', {'id': 'runtime-1'}), ('look', {'id': 'runtime-1'})),
            turn(('finish', {'scores': self.full_scores(), 'summary': '',
                             'limitations': []})),
        ]))
        result = harness._tool_look({'id': 'runtime-1'})
        self.assertTrue(result['image'])
        again = harness._tool_look({'id': 'runtime-1'})
        self.assertFalse(again['image'], '同一张图不应重复传输')
        self.assertIn('完全相同', again['note'])

    def test_index_lists_runtime_states_without_pixels(self):
        harness = self.build(ScriptedAsk([]))
        index = harness._tool_index({})
        ids = [row['id'] for row in index['evidence']]
        self.assertIn('runtime-1', ids)
        self.assertIn('screenshot-mobile', ids)
        blob = json.dumps(index, ensure_ascii=False)
        self.assertNotIn('base64', blob, '索引不能携带图片数据')
        self.assertLess(len(blob), 4000, '索引必须足够紧凑')

    def test_read_returns_state_text_and_controls(self):
        harness = self.build(ScriptedAsk([]))
        result = harness._tool_read({'id': 'runtime-1'})
        self.assertEqual(result['task']['id'], 'T01')
        self.assertIn('课程列表', result['text'])
        self.assertEqual(result['controls'][0]['id'], 'j1')
        self.assertEqual(result['verification']['status'], 'PASS')

    def test_read_requirement_returns_raw_text(self):
        harness = self.build(ScriptedAsk([]))
        result = harness._tool_read({'id': 'requirement'})
        self.assertIn('至少 2 字', result['content'])

    def test_code_search_returns_snippets(self):
        harness = self.build(ScriptedAsk([]))
        result = harness._tool_code({'query': 'addEventListener'})
        self.assertEqual(result['matches'], 1)
        self.assertIn('addEventListener', result['snippets'][0]['snippet'])
        self.assertEqual(result['snippets'][0]['line'], 2)

    def test_code_search_reports_misses(self):
        harness = self.build(ScriptedAsk([]))
        self.assertEqual(harness._tool_code({'query': 'nonexistent-thing'})['matches'], 0)

    def test_score_without_reading_evidence_is_refused(self):
        """A dimension cannot be scored from thin air."""
        scores = self.full_scores()
        ask = ScriptedAsk([
            turn(('finish', {'scores': scores, 'summary': '', 'limitations': []})),
        ])
        harness = self.build(ask)
        outcome = harness._dispatch(ToolCall(tool='finish', args={
            'scores': scores, 'summary': '', 'limitations': []}))
        self.assertIn('error', outcome)
        self.assertIn('没有读过', outcome['error'])

    def test_low_score_without_recorded_issue_is_refused(self):
        harness = self.build(ScriptedAsk([]))
        for call in self.touch_all():
            harness._dispatch(ToolCall(tool=call[0], args=call[1]))
        scores = self.full_scores()  # D1 = 3, but nothing recorded yet
        harness.ask = ScriptedAsk([
            turn(('finish', {'scores': scores, 'summary': '', 'limitations': []})),
            turn(('record', self.finding())),
            turn(('finish', {'scores': scores, 'summary': '', 'limitations': []}))])
        harness.run()
        self.assertEqual(len(harness.findings), 1, '被拒后应补记录再提交')
        self.assertIsNotNone(harness.report)

    def test_contract_violation_comes_back_as_tool_feedback(self):
        """A contract violation must be rejected inside the loop, not after it."""
        scores = self.full_scores()
        for row in scores:
            if row['dimensionId'] == 'S1':
                row['evidenceIds'] = ['runtime-1']   # 已提供原始需求却没引用 requirement
        harness = self.build(ScriptedAsk([]))
        for call in self.touch_all():
            harness._dispatch(ToolCall(tool=call[0], args=call[1]))
        harness._dispatch(ToolCall(tool='record', args=self.finding()))
        outcome = harness._dispatch(ToolCall(
            tool='finish', args={'scores': scores, 'summary': '', 'limitations': []}))
        self.assertIn('error', outcome)
        self.assertIn('S1', outcome['error'])
        self.assertIsNone(harness.report, '未通过校验时不能留下半成品')

    def test_finish_requires_exactly_ten_dimensions(self):
        nine = [s for s in self.full_scores() if s['dimensionId'] != 'D5']
        outcome = CriticHarness(ScriptedAsk([]), PAYLOAD, self.evidence, JUDGE)._dispatch(
            ToolCall(tool='finish', args={'scores': nine, 'summary': '', 'limitations': []}))
        self.assertIn('error', outcome)
        self.assertIn('D5', outcome['error'])

    def test_five_needs_a_highlight(self):
        scores = self.full_scores()
        for row in scores:
            if row['dimensionId'] == 'S2':
                row['score'] = 5
        harness = self.build(ScriptedAsk([]))
        for call in self.touch_all():
            harness._dispatch(ToolCall(tool=call[0], args=call[1]))
        harness._dispatch(ToolCall(tool='record', args=self.finding()))          # D1，满足低分要求
        outcome = harness._dispatch(ToolCall(
            tool='record', args=self.finding(dimensionId='S2', evidenceIds=['runtime-1'])))
        self.assertIn('recorded', outcome)
        outcome = harness._dispatch(ToolCall(
            tool='finish', args={'scores': scores, 'summary': '', 'limitations': []}))
        self.assertIn('error', outcome)
        self.assertIn('highlight', outcome['error'])

    def test_record_rejects_unknown_evidence(self):
        harness = self.build(ScriptedAsk([]))
        outcome = harness._dispatch(ToolCall(
            tool='record', args=self.finding(evidenceIds=['runtime-999'], region=None,
                                             regionReason='全局问题，无法定位')))
        self.assertIn('error', outcome)
        self.assertIn('runtime-999', outcome['error'])

    def test_record_rejects_region_outside_the_image(self):
        harness = self.build(ScriptedAsk([]))
        bad = self.finding(region={'evidenceId': 'runtime-1', 'x': 1400, 'y': 10,
                                   'width': 200, 'height': 20, 'imageWidth': 1440,
                                   'imageHeight': 900, 'label': '越界'})
        outcome = harness._dispatch(ToolCall(tool='record', args=bad))
        self.assertIn('error', outcome)

    def test_record_requires_a_reason_when_region_is_null(self):
        with self.assertRaises(Exception):
            Finding.model_validate(self.finding(region=None, regionReason=''))

    def test_pixels_never_leak_into_the_text_transcript(self):
        """Regression: base64 once ended up inside the JSON transcript, which both
        bloated the request and meant the model never received a real image."""
        ask = ScriptedAsk([
            turn(('look', {'id': 'runtime-1'})),
            turn(('finish', {'scores': [], 'summary': '', 'limitations': []})),
        ])
        harness = self.build(ask, max_turns=2)
        harness.run()

        # Check what the fake model actually received.
        for content in ask.contents:
            blob = json.dumps([p for p in content if p.get('type') == 'text'],
                              ensure_ascii=False)
            self.assertNotIn('base64', blob, '图片数据不能出现在文本里')
            self.assertNotIn('/9j/', blob, 'JPEG base64 不能出现在文本里')
        # And the image must have been attached as real image content.
        images = [p for content in ask.contents for p in content if p.get('type') == 'image_url']
        self.assertEqual(len(images), 1, '看过的截图应作为图片附件发给下一轮')
        self.assertTrue(images[0]['image_url']['url'].startswith('data:image/jpeg;base64,'))

    def test_flat_arguments_are_folded(self):
        parsed = CriticTurn.model_validate(
            {'thought': '看看', 'calls': [{'tool': 'look', 'id': 'runtime-1'}]})
        self.assertEqual(parsed.calls[0].args['id'], 'runtime-1')

    def test_unknown_tool_does_not_crash(self):
        outcome = CriticHarness(ScriptedAsk([]), PAYLOAD, self.evidence, JUDGE)._dispatch(
            ToolCall(tool='teleport', args={}))
        self.assertIn('未知工具', outcome['error'])
        self.assertIn('look', outcome['available'])

    def test_call_budget_stops_the_loop(self):
        ask = ScriptedAsk([
            turn(('index', {}), ('index', {}), ('index', {}), ('index', {}), ('index', {})),
            turn(('finish', {'scores': self.full_scores(), 'summary': '', 'limitations': []})),
        ])
        harness = self.build(ask, max_calls=3)
        harness.run()
        self.assertEqual(harness.calls_used, 3)
        self.assertIn('预算', harness.stop_reason)

    def test_skill_tool_returns_full_records(self):
        bundle = {'name': 'designer-ui-critic-v2', 'refIds': ['E075'],
                  'records': [{'id': 'E075', 'experience': '主路径之外的可点功能不要等偶然发现',
                               'applicability': {'condition': '功能存在但缺少发现线索'}}],
                  'limits': []}
        harness = self.build(ScriptedAsk([]), skill_bundle=bundle)
        listing = harness._tool_skill({})
        self.assertEqual(listing['available'], ['E075'])
        full = harness._tool_skill({'ids': ['E075']})
        self.assertIn('偶然发现', full['records'][0]['experience'])
        missing = harness._tool_skill({'ids': ['E999']})
        self.assertIn('error', missing['records'][0])

    def test_look_loads_from_disk_when_not_embedded(self):
        """Production keeps only a few inline; the rest are read from the run dir."""
        payload = png_bytes((1440, 900), (200, 210, 205))
        (self.evidence_dir / '001.png').write_bytes(payload)
        evidence = [dict(e) for e in self.evidence if e['id'] == 'runtime-1']
        evidence[0].pop('dataUrl')
        harness = CriticHarness(ScriptedAsk([]), PAYLOAD, evidence, JUDGE,
                                evidence_dir=self.evidence_dir)
        result = harness._tool_look({'id': 'runtime-1'})
        self.assertTrue(result.get('image'), '应能从证据目录读到截图')

    def test_result_is_empty_when_loop_never_finishes(self):
        ask = ScriptedAsk([turn(('index', {})) for _ in range(3)])
        harness = self.build(ask, max_turns=2)
        self.assertEqual(harness.run(), {})
        self.assertIn('轮次', harness.stop_reason)

    def test_unfinished_loop_falls_back_to_a_complete_scored_review(self):
        def broken_ask(*args, **kwargs):
            raise RuntimeError('模型调用失败')
        raw = run_critic_harness(broken_ask, PAYLOAD, self.evidence, JUDGE)
        self.assertEqual(len(raw['scores']), 10)
        for row in raw['scores']:
            self.assertIsInstance(row['score'], int, row['dimensionId'])
            self.assertIn('兜底', row['rationale'])
        self.assertTrue(any('未完成' in x for x in raw['limitations']))

    def test_budget_exhausted_loop_keeps_recorded_findings_in_fallback(self):
        ask = ScriptedAsk([turn(*self.touch_all()), turn(('record', self.finding())),
                           turn(('index', {}))])
        harness = self.build(ask, max_turns=3)
        raw = harness.run()
        self.assertEqual(raw, {})
        from critic_harness import _fallback_review
        review = _fallback_review(harness, self.evidence, JUDGE)
        self.assertEqual(len(review['scores']), 10)
        self.assertEqual(len(review['issues']), 1)

    def test_unfinished_loop_gets_a_forced_finish_before_judge_fallback(self):
        """Budget runs out after reading and recording; one more turn may only finish."""
        ask = ScriptedAsk([turn(*self.touch_all()), turn(('record', self.finding())),
                           turn(('index', {})),
                           turn(('finish', {'scores': self.full_scores(), 'summary': '收尾',
                                            'limitations': []}))])
        harness = CriticHarness(ask, PAYLOAD, self.evidence, JUDGE, clock=lambda: 0.0, max_turns=3)
        self.assertEqual(harness.run(), {})
        from critic_harness import _forced_finish
        raw = _forced_finish(harness)
        self.assertEqual(len(raw['scores']), 10)
        self.assertFalse(any('兜底' in s['rationale'] for s in raw['scores']))
        self.assertTrue(any('强制收尾' in x for x in raw['limitations']))

    def test_forced_finish_may_record_issues_before_finishing(self):
        """Out of budget before any record: the closing turn can still keep findings."""
        ask = ScriptedAsk([turn(*self.touch_all()), turn(('index', {})),
                           turn(('record', self.finding()),
                                ('finish', {'scores': self.full_scores(), 'summary': '收尾',
                                            'limitations': []}))])
        harness = CriticHarness(ask, PAYLOAD, self.evidence, JUDGE, clock=lambda: 0.0, max_turns=2)
        self.assertEqual(harness.run(), {})
        from critic_harness import _forced_finish
        raw = _forced_finish(harness)
        self.assertEqual(len(raw['issues']), 1)
        self.assertEqual(raw['scores'][5]['score'], 3)

    def test_deadline_abort_is_retried_not_treated_as_billing(self):
        from critic_harness import _fatal
        from judge_engine.models import JudgeServiceUnavailable, call_with_deadline
        import time
        try:
            call_with_deadline(lambda: time.sleep(1), 0.05, label='Critic t')
        except JudgeServiceUnavailable as exc:
            self.assertFalse(_fatal(exc))
        self.assertTrue(_fatal(Exception('模型账户欠费或余额不足')))

    def test_a_failed_turn_is_retried_instead_of_ending_the_loop(self):
        calls = {'n': 0}
        script = ScriptedAsk(self.happy_path())
        def flaky(*args, **kwargs):
            calls['n'] += 1
            if calls['n'] == 2:
                raise TimeoutError('turn deadline')
            return script(*args, **kwargs)
        raw = run_critic_harness(flaky, PAYLOAD, self.evidence, JUDGE)
        self.assertEqual(len(raw['issues']), 1)
        self.assertFalse(any('兜底' in s['rationale'] for s in raw['scores']))

    def test_null_scores_are_filled_from_judge_and_pass_the_contract(self):
        from review_contract import fill_missing_scores, validate_generated_review
        raw = {'schemaVersion': 'critic-review/1.0', 'issues': [],
               'scores': [{'dimensionId': dim, 'score': None, 'rationale': '待评估',
                           'evidenceIds': []} for dim in [f'S{i}' for i in range(1, 6)] + [f'D{i}' for i in range(1, 6)]]}
        judge = {'scores': [{'dimensionId': dim, 'score': 4, 'evidenceIds': ['runtime-1']}
                            for dim in [f'S{i}' for i in range(1, 6)] + [f'D{i}' for i in range(1, 6)]]}
        fixed = fill_missing_scores(raw, self.evidence, judge)
        validate_generated_review(fixed, self.evidence)
        self.assertTrue(all(isinstance(s['score'], int) for s in fixed['scores']))
        self.assertIn('兜底', fixed['scores'][9]['rationale'])
        self.assertTrue(any('兜底补分' in x for x in fixed['limitations']))


if __name__ == '__main__':
    unittest.main()
