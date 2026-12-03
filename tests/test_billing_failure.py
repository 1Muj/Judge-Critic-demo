"""Billing rejections must be recognised, never retried, never blamed on the UI."""
import unittest
from unittest.mock import patch

from judge_engine.models import _billing_failure


class FakeError(Exception):
    pass


def details(status, message=''):
    return {'http_status': status, 'message': message, 'exception_category': 'api'}


class BillingFailureTest(unittest.TestCase):
    def test_dashscope_arrearage_is_billing(self):
        """Aliyun answers an account in arrears with HTTP 400 and code Arrearage."""
        exc = FakeError("Error code: 400 - {'type': 'Arrearage', 'code': 'Arrearage'}")
        self.assertTrue(_billing_failure(exc, details(400, "{'code': 'Arrearage'}")))

    def test_overdue_payment_wording(self):
        exc = FakeError('Access denied, overdue payment detected')
        self.assertTrue(_billing_failure(exc, details(400, 'overdue payment')))

    def test_insufficient_quota_on_402(self):
        exc = FakeError('Error code: 402 - insufficient balance')
        self.assertTrue(_billing_failure(exc, details(402, 'insufficient balance')))

    def test_ordinary_bad_request_is_not_billing(self):
        exc = FakeError('Error code: 400 - invalid image format')
        self.assertFalse(_billing_failure(exc, details(400, 'invalid image format')))

    def test_server_error_is_not_billing(self):
        exc = FakeError('Error code: 500 - internal error')
        self.assertFalse(_billing_failure(exc, details(500, 'internal error')))

    def test_rate_limit_without_billing_wording_is_not_billing(self):
        exc = FakeError('Error code: 429 - rate limit exceeded')
        self.assertFalse(_billing_failure(exc, details(429, 'rate limit exceeded')))

    def test_missing_status_still_detects_arrearage(self):
        exc = FakeError('{"code": "Arrearage"}')
        self.assertTrue(_billing_failure(exc, details(None, 'Arrearage')))

    def test_billing_error_is_not_retried(self):
        """A quota rejection is permanent: retrying it just burns the timeout budget."""
        from pydantic import BaseModel
        from judge_engine.models import QwenClient, JudgeServiceUnavailable

        class Answer(BaseModel):
            ok: int = 1

        class Client:
            max_retries = 0
            def __init__(self):
                self.calls = 0
                self.chat = self
                self.completions = self
            def create(self, **kwargs):
                self.calls += 1
                raise FakeError("Error code: 400 - {'code': 'Arrearage'}")
            def close(self):
                pass

        fake = Client()
        client = QwenClient(model='m', client=fake)
        with self.assertRaises(JudgeServiceUnavailable) as caught:
            client.ask(Answer, 'instructions', [{'type': 'text', 'text': 'x'}], retries=2)
        self.assertIn('欠费', str(caught.exception))
        self.assertEqual(fake.calls, 1, '欠费不应重试')


if __name__ == '__main__':
    unittest.main()


class TruncationTest(unittest.TestCase):
    """A response cut off at the token ceiling must fail once, with the cause."""

    def test_finish_reason_length_raises_actionable_error(self):
        from types import SimpleNamespace
        from judge_engine.models import QwenClient, JudgeServiceUnavailable, ModelOutputTruncated

        class Completions:
            def __init__(self):
                self.calls = 0
            def create(self, **kwargs):
                self.calls += 1
                return SimpleNamespace(choices=[SimpleNamespace(
                    message=SimpleNamespace(content='{"scores": [1,2'),
                    finish_reason='length')])

        completions = Completions()
        client = QwenClient(model='m', client=SimpleNamespace(
            chat=SimpleNamespace(completions=completions), max_retries=0, close=lambda: None))
        with self.assertRaises(ModelOutputTruncated) as caught:
            client._completion_text([{'role': 'user', 'content': 'x'}])
        self.assertIn('max_tokens', str(caught.exception))
        self.assertEqual(completions.calls, 1)

    def test_truncation_not_retried_by_ask(self):
        from types import SimpleNamespace
        from pydantic import BaseModel
        from judge_engine.models import QwenClient, JudgeServiceUnavailable

        class Answer(BaseModel):
            ok: int = 1

        class Completions:
            def __init__(self):
                self.calls = 0
            def create(self, **kwargs):
                self.calls += 1
                return SimpleNamespace(choices=[SimpleNamespace(
                    message=SimpleNamespace(content='{"ok": 1'),
                    finish_reason='length')])

        completions = Completions()
        client = QwenClient(model='m', client=SimpleNamespace(
            chat=SimpleNamespace(completions=completions), max_retries=0, close=lambda: None))
        with self.assertRaises(JudgeServiceUnavailable) as caught:
            client.ask(Answer, 'instructions', [{'type': 'text', 'text': 'x'}], retries=2)
        self.assertIn('截断', str(caught.exception))
        self.assertEqual(completions.calls, 1, '截断不应重试')


class DeadlineTest(unittest.TestCase):
    """A provider that never answers must not stall the job indefinitely."""

    def test_hanging_call_is_aborted(self):
        import time
        from judge_engine.models import call_with_deadline, JudgeServiceUnavailable

        def never_returns():
            time.sleep(30)

        started = time.time()
        with self.assertRaises(JudgeServiceUnavailable) as caught:
            call_with_deadline(never_returns, 0.2, label='Critic 生成')
        self.assertLess(time.time() - started, 5, '应在时限内返回，不能等线程结束')
        self.assertIn('0.2秒', str(caught.exception))
        self.assertIn('中止', str(caught.exception))

    def test_normal_result_passes_through(self):
        from judge_engine.models import call_with_deadline
        self.assertEqual(call_with_deadline(lambda: 42, 5), 42)

    def test_inner_error_is_reraised(self):
        from judge_engine.models import call_with_deadline
        def boom():
            raise ValueError('inner')
        with self.assertRaises(ValueError):
            call_with_deadline(boom, 5)
