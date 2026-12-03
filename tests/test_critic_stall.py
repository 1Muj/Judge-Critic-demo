"""Critic completion: stalled streams are cut and closed; fallback keeps Judge's scores."""
import os
import time
import unittest
from types import SimpleNamespace as NS
from unittest import mock

from judge_engine.models import ModelOutputTruncated, QwenClient, StreamStalled


def chunk(text=None, finish=None, reasoning=None):
    return NS(choices=[NS(index=0, delta=NS(content=text, reasoning_content=reasoning), finish_reason=finish)])


class FakeStream:
    """Yields scripted (delay_seconds, chunk) pairs; records whether it was closed."""

    def __init__(self, script):
        self.script, self.closed = script, False

    def __iter__(self):
        for delay, item in self.script:
            time.sleep(delay)
            yield item

    def close(self):
        self.closed = True


class FakeSDK:
    def __init__(self, script):
        self.stream = FakeStream(script)
        self.chat = NS(completions=NS(create=lambda **kw: self.stream))
        self.max_retries = 0

    def close(self):
        pass


def client(script, first=None, idle=None, total=None):
    sdk = FakeSDK(script)
    c = QwenClient(model='m', client=sdk, streaming=True)
    c.stream_first_token_seconds, c.stream_idle_seconds, c.stream_total_seconds = first, idle, total
    return c, sdk.stream


MSG = [{'role': 'user', 'content': 'x'}]


class StreamGuardTest(unittest.TestCase):
    def test_normal_stream_returns_text(self):
        c, s = client([(0, chunk('{"a"')), (0, chunk(':1}')), (0, chunk(None, 'stop'))], 1, 1, 5)
        self.assertEqual(c._completion_text(MSG), '{"a":1}')
        self.assertTrue(s.closed)

    def test_keepalive_without_content_hits_first_token_limit(self):
        # Empty chunks keep the socket alive, so only a content-based check can catch it.
        c, s = client([(0.05, chunk(None))] * 40, first=0.3, idle=5, total=10)
        t = time.monotonic()
        with self.assertRaises(StreamStalled):
            c._completion_text(MSG)
        self.assertLess(time.monotonic() - t, 1.0)
        self.assertTrue(s.closed, 'stalled request must be closed, not abandoned')

    def test_content_then_silence_hits_idle_limit(self):
        c, s = client([(0, chunk('{"a":'))] + [(0.05, chunk(None))] * 40, first=5, idle=0.3, total=10)
        with self.assertRaises(StreamStalled):
            c._completion_text(MSG)
        self.assertTrue(s.closed)

    def test_slow_but_progressing_stream_is_not_cut(self):
        c, _ = client([(0.1, chunk('x'))] * 8 + [(0, chunk(None, 'stop'))], first=0.5, idle=0.5, total=5)
        self.assertEqual(c._completion_text(MSG), 'x' * 8)

    def test_long_thinking_counts_as_progress(self):
        # qwen3.8-max streams reasoning_content first; 0.8s of thinking with a 0.3s
        # first-output limit must not be treated as a stall.
        script = [(0.1, chunk(reasoning='想')) for _ in range(8)] + [(0, chunk('{"a":1}')), (0, chunk(None, 'stop'))]
        c, _ = client(script, first=0.3, idle=0.3, total=5)
        self.assertEqual(c._completion_text(MSG), '{"a":1}')

    def test_thinking_then_silence_is_cut(self):
        c, s = client([(0, chunk(reasoning='想'))] + [(0.05, chunk(None))] * 40, first=5, idle=0.3, total=10)
        with self.assertRaises(StreamStalled):
            c._completion_text(MSG)
        self.assertTrue(s.closed)

    def test_total_limit(self):
        c, s = client([(0.1, chunk('x'))] * 30, first=5, idle=5, total=0.5)
        with self.assertRaises(StreamStalled):
            c._completion_text(MSG)
        self.assertTrue(s.closed)

    def test_truncation_is_reported(self):
        c, _ = client([(0, chunk('{"a":')), (0, chunk(None, 'length'))], 1, 1, 5)
        with self.assertRaises(ModelOutputTruncated):
            c._completion_text(MSG)

    def test_unguarded_judge_stream_is_unchanged(self):
        # Judge never sets the guards: long silences and a 'length' finish behave as before.
        c, _ = client([(0.2, chunk(None))] * 3 + [(0, chunk('ok')), (0, chunk(None, 'length'))])
        self.assertEqual(c._completion_text(MSG), 'ok')

    def test_stall_is_logged_and_retryable(self):
        from critic_harness import _fatal
        from judge_engine.models import JudgeServiceUnavailable
        c, _ = client([(0.05, chunk(None))] * 40, first=0.2, idle=5, total=10)
        from pydantic import BaseModel

        class S(BaseModel):
            a: int
        with self.assertRaises(JudgeServiceUnavailable) as caught:
            c._ask_raw(S, 'i', [{'type': 'text', 'text': 'x'}], retries=0, stage='critic_harness_1')
        self.assertFalse(_fatal(caught.exception), 'a stall must be retried by the harness')


class AdapterConfigTest(unittest.TestCase):
    def test_critic_asker_streams_with_guards(self):
        env = {'CRITIC_MODEL': 'm', 'DASHSCOPE_API_KEY': 'k', 'DASHSCOPE_BASE_URL': 'http://127.0.0.1:9'}
        with mock.patch.dict(os.environ, env):
            os.environ.pop('UI_JUDGE_CRITIC_STREAM', None)
            import critic_qwen_adapter
            with mock.patch.object(critic_qwen_adapter, 'QwenClient', wraps=QwenClient) as made:
                ask, close = critic_qwen_adapter.critic_turn_asker()
                close()
        kwargs = made.call_args.kwargs
        self.assertTrue(kwargs['streaming'])
        self.assertEqual(kwargs['timeout_seconds'], 180.0)

    def test_stream_can_be_switched_off(self):
        env = {'CRITIC_MODEL': 'm', 'DASHSCOPE_API_KEY': 'k', 'DASHSCOPE_BASE_URL': 'http://127.0.0.1:9',
               'UI_JUDGE_CRITIC_STREAM': '0'}
        with mock.patch.dict(os.environ, env):
            import critic_qwen_adapter
            with mock.patch.object(critic_qwen_adapter, 'QwenClient', wraps=QwenClient) as made:
                _, close = critic_qwen_adapter.critic_turn_asker()
                close()
        self.assertFalse(made.call_args.kwargs['streaming'])
        self.assertEqual(made.call_args.kwargs['timeout_seconds'], 900.0)


class FallbackKeepsJudgeScoresTest(unittest.TestCase):
    def test_low_judge_scores_survive_with_labelled_issues(self):
        from critic_harness import CriticHarness, _fallback_review
        from review_contract import validate_generated_review
        evidence = [{'id': 'requirement', 'kind': 'requirement', 'content': 'r'},
                    {'id': 'html', 'kind': 'html', 'content': '<p>x</p>'},
                    {'id': 'runtime-1', 'kind': 'runtime', 'content': '{}'}]
        dims = ['S1', 'S2', 'S3', 'S4', 'S5', 'D1', 'D2', 'D3', 'D4', 'D5']
        judge_scores = dict(zip(dims, [1, 2, 2, 3, 3, 3, 1, 2, 1, 3]))
        judge = {'scores': [{'dimensionId': d, 'score': v, 'rationale': f'{d} 的 Judge 理由',
                             'evidenceIds': ['runtime-1']} for d, v in judge_scores.items()]}
        harness = CriticHarness(lambda *a, **k: None, {'inputId': 'x'}, evidence, judge)
        harness.stop_reason = '决策调用未完成：JudgeServiceUnavailable'
        raw = _fallback_review(harness, evidence, judge)
        validate_generated_review(raw, evidence)
        self.assertEqual({s['dimensionId']: s['score'] for s in raw['scores']}, judge_scores)
        carried = [i for i in raw['issues'] if i['id'].startswith('issue-judge-')]
        self.assertEqual(len(carried), 10)
        self.assertTrue(all('取自 Judge' in i['title'] for i in carried))
        self.assertIn('D4 的 Judge 理由', next(i for i in carried if i['dimensionId'] == 'D4')['evidence'])
        self.assertTrue(any('未经 Critic 核对' in x for x in raw['limitations']))

    def test_dimension_with_a_recorded_finding_is_not_duplicated(self):
        from critic_harness import CriticHarness, Finding, _fallback_review
        evidence = [{'id': 'requirement', 'kind': 'requirement', 'content': 'r'},
                    {'id': 'runtime-1', 'kind': 'runtime', 'content': '{}'}]
        judge = {'scores': [{'dimensionId': d, 'score': 2 if d == 'D2' else 4, 'rationale': 'j',
                             'evidenceIds': ['runtime-1']} for d in
                            ['S1', 'S2', 'S3', 'S4', 'S5', 'D1', 'D2', 'D3', 'D4', 'D5']]}
        harness = CriticHarness(lambda *a, **k: None, {'inputId': 'x'}, evidence, judge)
        harness.findings.append(Finding.model_validate({
            'dimensionId': 'D2', 'title': '筛选无效', 'evidence': '点击后列表不变', 'impact': '无法筛选',
            'fix': '绑定事件', 'impactSeverity': '严重', 'severityRationale': '阻碍任务', 'score': 1,
            'scoreRationale': '核心功能失效', 'evidenceIds': ['runtime-1'], 'region': None,
            'regionReason': '跨状态问题'}))
        raw = _fallback_review(harness, evidence, judge)
        self.assertEqual([i['id'] for i in raw['issues']], ['issue-1'])
        self.assertEqual(next(s for s in raw['scores'] if s['dimensionId'] == 'D2')['score'], 2)


if __name__ == '__main__':
    unittest.main()


class TranscriptCompactionTest(unittest.TestCase):
    def test_default_keeps_all_turns_in_full(self):
        import json as _json
        import critic_harness
        self.assertEqual(critic_harness.FULL_TURNS, critic_harness.TRANSCRIPT_TURNS)
        h = critic_harness.CriticHarness(lambda *a, **k: None, {'inputId': 'x'},
                                         [{'id': 'requirement', 'kind': 'requirement', 'content': 'r'}], {'scores': []})
        big = {'text': '页面文字' * 400}
        for n in range(1, 6):
            h.transcript.append({'turn': n, 'thought': 't', 'calls': [{'tool': 'read', 'args': {}, 'result': big}]})
        turns = _json.loads(h._turn_content()[-1]['text'])['recentTurns']
        self.assertTrue(all(t['calls'][0]['result'] == big for t in turns))

    def test_older_turns_are_compacted_recent_kept(self):
        import json as _json
        from unittest import mock as _mock
        import critic_harness
        _patch = _mock.patch.object(critic_harness, 'FULL_TURNS', 2)
        _patch.start(); self.addCleanup(_patch.stop)
        from critic_harness import CriticHarness
        FULL_TURNS = 2
        evidence = [{'id': 'requirement', 'kind': 'requirement', 'content': 'r'}]
        h = CriticHarness(lambda *a, **k: None, {'inputId': 'x'}, evidence, {'scores': []})
        big = {'id': 'runtime-1', 'text': '页面文字' * 400}
        for n in range(1, 6):
            h.transcript.append({'turn': n, 'thought': f't{n}',
                                 'calls': [{'tool': 'read', 'args': {'id': f'runtime-{n}'}, 'result': big}]})
        state = _json.loads(h._turn_content()[-1]['text'])
        turns = state['recentTurns']
        self.assertEqual([t['turn'] for t in turns], [1, 2, 3, 4, 5])
        full, old = turns[-FULL_TURNS:], turns[:-FULL_TURNS]
        self.assertTrue(all(t['calls'][0]['result'] == big for t in full))
        for t in old:
            r = t['calls'][0]['result']
            self.assertIsInstance(r, str)
            self.assertIn('已省略', r)
            self.assertLess(len(r), 320)
            self.assertEqual(t['calls'][0]['args'], {'id': f"runtime-{t['turn']}"})  # what was read stays visible
        self.assertLess(len(_json.dumps(turns, ensure_ascii=False)), 2 * len(_json.dumps(big, ensure_ascii=False)) + 2000)


class ExcessCallsTest(unittest.TestCase):
    def _turn(self, tools):
        from critic_harness import CriticTurn
        return CriticTurn.model_validate({'thought': 't', 'calls': [{'tool': t, 'id': f'runtime-{i}'} for i, t in enumerate(tools)]})

    def test_more_than_six_calls_are_trimmed_not_rejected(self):
        turn = self._turn(['read'] * 9)
        self.assertEqual(len(turn.calls), 6)
        self.assertEqual([c.args['id'] for c in turn.calls], [f'runtime-{i}' for i in range(6)])

    def test_finish_beyond_the_limit_is_kept_last(self):
        turn = self._turn(['read'] * 8 + ['finish'])
        self.assertEqual(len(turn.calls), 6)
        self.assertEqual(turn.calls[-1].tool, 'finish')
        self.assertEqual([c.tool for c in turn.calls[:-1]], ['read'] * 5)

    def test_up_to_six_calls_are_unchanged(self):
        turn = self._turn(['read', 'look', 'code', 'record', 'read', 'finish'])
        self.assertEqual([c.tool for c in turn.calls], ['read', 'look', 'code', 'record', 'read', 'finish'])

    def test_finish_in_the_middle_is_still_rejected_within_limit(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            self._turn(['read', 'finish', 'read'])
