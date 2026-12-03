"""Network recovery must never expose partial JSON as a Judge result."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent_workflow import build_graph
from judge_engine.models import QwenClient, JudgeServiceUnavailable, _create_client
from judge_engine.schemas import L1Result
from review_contract import build_evidence


class APIConnectionError(Exception):
    pass


def chunk(text, index=0):
    return Obj(choices=[Obj(index=index, delta=Obj(content=text))])


class Stream:
    def __init__(self, items):
        self.items = items
        self.closed = False

    def __iter__(self):
        for item in self.items:
            if isinstance(item, Exception):
                raise item
            yield item

    def close(self):
        self.closed = True


class TransportTests(unittest.TestCase):
    @patch.dict('os.environ', {'UI_JUDGE_STREAM': 'true'})
    def test_fragmented_stream_is_validated_only_after_completion(self):
        body = json.dumps({'winner': 'A', 'reason': '来自实际证据', 'confidence': 'medium'})
        stream = Stream([Obj(choices=[]), chunk(None), chunk(body[:18]),
                         chunk('ignored other choice', 1), chunk(body[18:])])
        with patch.object(Obj(), 'create', create=True, return_value=stream) as create:
            client = Obj(chat=Obj(completions=Obj(create=create)))
            result = QwenClient(client=client).ask(L1Result, '比较', [])
        self.assertEqual(result.winner, 'A')
        self.assertTrue(stream.closed)
        self.assertTrue(create.call_args.kwargs['stream'])
        self.assertEqual(create.call_args.kwargs['response_format'], {'type': 'json_object'})

    @patch.dict('os.environ', {'UI_JUDGE_STREAM': 'true'})
    @patch('judge_engine.models.time.sleep')
    def test_interrupted_stream_is_discarded_before_retry(self, sleep):
        interrupted = Stream([chunk('{"winner":"B"'), APIConnectionError('disconnected')])
        complete = Stream([chunk('{"winner":"A","reason":"实际证据","confidence":"medium"}')])
        with patch.object(Obj(), 'create', create=True, side_effect=[interrupted, complete]) as create:
            client = Obj(chat=Obj(completions=Obj(create=create)))
            result = QwenClient(client=client).ask(L1Result, '比较', [])
        self.assertEqual(result.winner, 'A')
        self.assertEqual(create.call_count, 2)
        self.assertTrue(interrupted.closed and complete.closed)

    @patch.dict('os.environ', {'UI_JUDGE_STREAM': 'true'})
    @patch('judge_engine.models.time.sleep')
    def test_connection_retries_are_bounded(self, sleep):
        with patch.object(Obj(), 'create', create=True, side_effect=APIConnectionError('disconnected')) as create:
            client = Obj(chat=Obj(completions=Obj(create=create)))
            with self.assertRaisesRegex(JudgeServiceUnavailable, '连续失败 3 次'):
                QwenClient(client=client).ask(L1Result, '比较', [], retries=2)
        self.assertEqual(create.call_count, 3)

    @patch.dict('os.environ', {'UI_JUDGE_STREAM': 'true', 'UI_JUDGE_NETWORK': 'auto',
                              'DASHSCOPE_API_KEY': 'offline-test-key', 'DASHSCOPE_BASE_URL': 'https://example.invalid/v1'})
    @patch('judge_engine.models.time.sleep')
    def test_connection_failure_switches_to_configured_system_proxy(self, sleep):
        direct = MagicMock()
        direct.max_retries = 0
        direct.chat.completions.create.side_effect = APIConnectionError('disconnected')
        proxy = MagicMock()
        proxy.max_retries = 0
        proxy.chat.completions.create.return_value = Stream([chunk('{"winner":"A","reason":"实际证据","confidence":"medium"}')])
        with patch('judge_engine.models.urllib.request.getproxies', return_value={'https': 'http://127.0.0.1:7897'}), \
             patch('judge_engine.models._create_client', side_effect=[direct, proxy]) as create:
            llm = QwenClient()
            result = llm.ask(L1Result, '比较', [])
            self.assertEqual(result.winner, 'A')
            self.assertIsNone(create.call_args_list[0].args[-1])
            self.assertEqual(create.call_args_list[1].args[-1], 'http://127.0.0.1:7897')
            direct.close.assert_called_once()
            llm.close()
            proxy.close.assert_called_once()

    def test_transport_keeps_tls_verification_and_disables_nested_retries(self):
        import ssl
        import httpx
        with patch('httpx.Client') as http, patch('openai.OpenAI') as sdk:
            _create_client('offline-key', 'https://example.invalid/v1', httpx.Timeout(10), None)
            context = http.call_args.kwargs['verify']
            self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
            self.assertTrue(context.check_hostname)
            self.assertEqual(sdk.call_args.kwargs['max_retries'], 0)

    @patch.dict('os.environ', {'UI_JUDGE_STREAM': 'true'})
    @patch('judge_engine.models.time.sleep')
    def test_rate_limit_can_recover_with_bounded_retry(self, sleep):
        error = Exception('rate limited')
        error.status_code = 429
        error.response = Obj(headers={'retry-after': '2'})
        stream = Stream([chunk('{"winner":"A","reason":"实际证据","confidence":"medium"}')])
        with patch.object(Obj(), 'create', create=True, side_effect=[error, stream]) as create:
            client = Obj(chat=Obj(completions=Obj(create=create)))
            self.assertEqual(QwenClient(client=client).ask(L1Result, '比较', []).winner, 'A')
            self.assertEqual(create.call_count, 2)
            sleep.assert_called_once_with(2)

    @patch.dict('os.environ', {'UI_JUDGE_STREAM': 'true'})
    def test_bad_credentials_stop_without_repeated_requests(self):
        error = Exception('unauthorized')
        error.status_code = 401
        with patch.object(Obj(), 'create', create=True, side_effect=error) as create:
            client = Obj(chat=Obj(completions=Obj(create=create)))
            with self.assertRaisesRegex(JudgeServiceUnavailable, 'HTTP 401'):
                QwenClient(client=client).ask(L1Result, '比较', [])
            self.assertEqual(create.call_count, 1)

    def test_empty_studio_input_fails_before_calling_models(self):
        def forbidden(*args):
            self.fail('Empty Studio input must not call a model')
        graph = build_graph(forbidden, forbidden, None, evidence_builder=build_evidence)
        with self.assertRaisesRegex(ValueError, 'Payload'):
            graph.invoke({})

    @patch.dict('os.environ', {'UI_JUDGE_STREAM': 'true', 'UI_JUDGE_CALL_DEADLINE': '0.3', 'UI_JUDGE_HEAVY_DEADLINE': '0.3'})
    def test_hung_call_is_abandoned_and_retried(self):
        import threading
        release = threading.Event()
        body = json.dumps({'winner': 'A', 'reason': '实际证据', 'confidence': 'medium'})
        calls = {'n': 0}
        def create(**kwargs):
            calls['n'] += 1
            if calls['n'] == 1:
                release.wait(5)   # 第一次请求挂住，超过截止时间
            return Stream([chunk(body)])
        client = Obj(chat=Obj(completions=Obj(create=create)))
        llm = QwenClient(client=client)
        with patch.object(QwenClient, '_reconnect', lambda self: None):
            result = llm.ask(L1Result, '比较', [])
        release.set()
        self.assertEqual(result.winner, 'A')
        self.assertEqual(calls['n'], 2)

    @patch.dict('os.environ', {'UI_JUDGE_STREAM': 'true'})
    def test_null_score_is_sent_back_for_retry_and_then_accepted(self):
        from judge_engine.schemas import Score
        empty = json.dumps({'dimension': '元素样式', 'applicable': True, 'score': None,
                            'reason': '证据不足', 'evidence_ids': [], 'confidence': 0.2})
        filled = json.dumps({'dimension': '元素样式', 'applicable': True, 'score': 3,
                             'reason': '依据现有证据判断，依据有限', 'evidence_ids': [], 'confidence': 0.3})
        streams = [Stream([chunk(empty)]), Stream([chunk(filled)])]
        with patch.object(Obj(), 'create', create=True, side_effect=streams) as create:
            client = Obj(chat=Obj(completions=Obj(create=create)))
            result = QwenClient(client=client).ask(Score, '评分', [])
        self.assertEqual(result.score, 3)
        self.assertEqual(create.call_count, 2)

    @patch.dict('os.environ', {'UI_JUDGE_STREAM': 'true'})
    def test_persistent_null_score_fails_instead_of_being_accepted(self):
        from judge_engine.models import ModelOutputInvalid
        from judge_engine.schemas import Score
        empty = json.dumps({'dimension': '元素样式', 'applicable': True, 'score': None,
                            'reason': '证据不足', 'evidence_ids': [], 'confidence': 0.2})
        streams = [Stream([chunk(empty)]) for _ in range(3)]
        with patch.object(Obj(), 'create', create=True, side_effect=streams) as create:
            client = Obj(chat=Obj(completions=Obj(create=create)))
            with self.assertRaises(ModelOutputInvalid):
                QwenClient(client=client).ask(Score, '评分', [], retries=2)
        self.assertEqual(create.call_count, 3)


if __name__ == '__main__':
    unittest.main()
