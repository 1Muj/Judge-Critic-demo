"""The shared-model option changes transport/configuration, not Critic's task."""
import os
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace as Obj
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server
from critic_qwen_adapter import CriticResponse, call_judge_model_critic
from judge_engine.models import JudgeServiceUnavailable, QwenClient
from agent_workflow import WorkflowUnavailable


class SharedModelTests(unittest.TestCase):
    @patch.dict(os.environ, {
        'CRITIC_MODEL': 'old-gpt', 'CRITIC_API_KEY': 'old-key',
        'CRITIC_BASE_URL': 'https://old.invalid/v1', 'CRITIC_API_STYLE': 'responses',
        'DASHSCOPE_API_KEY': 'offline-judge-key',
        'DASHSCOPE_BASE_URL': 'https://judge.invalid/v1', 'UI_JUDGE_MODEL': 'judge-model',
    }, clear=True)
    @patch('judge_demo_adapter.load_judge_config')
    @patch('server.agent_settings', return_value={'workflow': 'judge-critic', 'criticModelSource': 'judge'})
    def test_shared_configuration_replaces_inherited_gpt_values(self, settings, load):
        server.load_model_config()
        load.assert_called_once()
        self.assertEqual(os.environ['CRITIC_MODEL'], 'judge-model')
        self.assertEqual(os.environ['CRITIC_API_KEY'], os.environ['DASHSCOPE_API_KEY'])
        self.assertEqual(os.environ['CRITIC_BASE_URL'], os.environ['DASHSCOPE_BASE_URL'])
        self.assertEqual(os.environ['CRITIC_API_STYLE'], 'chat')

    @patch('server.load_model_config')
    @patch('server.agent_settings', return_value={'criticModelSource': 'judge'})
    @patch.dict(os.environ, {'UI_JUDGE_CRITIC_HARNESS': '0'})  # 本用例校验扁平调用路径
    @patch('critic_qwen_adapter.call_judge_model_critic', return_value={'sentinel': True})
    def test_routes_original_critic_prompt_images_and_judge_context(self, call, settings, load):
        evidence = [{'id': 'requirement', 'kind': 'requirement', 'content': '原始需求'},
                    {'id': 'screenshot-desktop', 'kind': 'screenshot', 'dataUrl': 'data:image/png;base64,AAAA'}]
        judgment = {'scores': [], 'summary': 'Judge参考'}
        result = server.call_model({'inputId': 'test-ui'}, evidence, judge_result=judgment)
        self.assertTrue(result['sentinel'])
        prompt, content = call.call_args.args
        self.assertTrue(prompt.startswith(server.PROMPT))
        self.assertIn('Judge参考', prompt)
        self.assertEqual(next(x for x in content if x['type'] == 'image_url')['image_url']['url'], evidence[1]['dataUrl'])
        self.assertNotIn('dataUrl', content[0]['text'])

    @patch.dict(os.environ, {'CRITIC_MODEL': 'judge-model'})
    @patch('critic_qwen_adapter.QwenClient')
    def test_preserves_critic_fields_and_closes_owned_client(self, factory):
        client = factory.return_value
        client.ask.return_value = CriticResponse(schemaVersion='critic-review/1.0', scores=[], issues=[], extraMetadata='retained')
        result = call_judge_model_critic('Critic instructions', [{'type': 'text', 'text': '证据'}])
        # The critic is a single bounded request: no streamed response to stall on.
        kwargs = factory.call_args.kwargs
        self.assertEqual(kwargs['model'], 'judge-model')
        self.assertEqual(kwargs['max_output_tokens'], 10000)
        self.assertFalse(kwargs['streaming'])
        self.assertGreater(kwargs['timeout_seconds'], 0)
        self.assertEqual(client.ask.call_args.kwargs['stage'], 'critic')
        self.assertEqual(result['extraMetadata'], 'retained')
        client.close.assert_called_once()

    @patch.dict(os.environ, {'CRITIC_MODEL': 'judge-model', 'UI_JUDGE_CRITIC_ATTEMPTS': '1'})
    @patch('critic_qwen_adapter.QwenClient')
    def test_failure_is_reported_as_critic_and_closes_client(self, factory):
        factory.return_value.ask.side_effect = JudgeServiceUnavailable('Judge 模型接口 HTTP 429')
        with self.assertRaisesRegex(WorkflowUnavailable, 'Critic 模型接口 HTTP 429'):
            call_judge_model_critic('任务', [])
        factory.return_value.close.assert_called_once()

    @patch.dict(os.environ, {'CRITIC_MODEL': 'judge-model', 'UI_JUDGE_CRITIC_ATTEMPTS': '3',
                             'UI_JUDGE_CRITIC_DEADLINE': '5'})
    @patch('critic_qwen_adapter.QwenClient')
    @patch('critic_qwen_adapter.time.sleep', lambda *_: None)
    def test_transient_failure_is_retried_then_reported(self, factory):
        """The provider has been seen to fail one size and serve another seconds later."""
        factory.return_value.ask.side_effect = JudgeServiceUnavailable('Critic 生成超过5秒仍无返回')
        with self.assertRaises(WorkflowUnavailable):
            call_judge_model_critic('任务', [])
        self.assertEqual(factory.return_value.ask.call_count, 3, '应重试到上限')
        self.assertEqual(factory.return_value.close.call_count, 3, '每次尝试都应关闭客户端')

    @patch.dict(os.environ, {'CRITIC_MODEL': 'judge-model', 'UI_JUDGE_CRITIC_ATTEMPTS': '3',
                             'UI_JUDGE_CRITIC_DEADLINE': '5'})
    @patch('critic_qwen_adapter.QwenClient')
    @patch('critic_qwen_adapter.time.sleep', lambda *_: None)
    def test_billing_rejection_is_not_retried(self, factory):
        factory.return_value.ask.side_effect = JudgeServiceUnavailable(
            '模型账户欠费或余额不足，调用阶段=critic')
        with self.assertRaises(WorkflowUnavailable):
            call_judge_model_critic('任务', [])
        self.assertEqual(factory.return_value.ask.call_count, 1, '欠费是永久性错误，不应重试')

    @patch.dict(os.environ, {'UI_JUDGE_STREAM': 'false'})
    def test_critic_token_budget_does_not_change_judge_defaults(self):
        create = MagicMock(return_value=Obj(choices=[Obj(message=Obj(content='{}'))]))
        sdk = Obj(chat=Obj(completions=Obj(create=create)))
        QwenClient(client=sdk, max_output_tokens=10000)._completion_text([])
        self.assertEqual(create.call_args.kwargs['max_tokens'], 10000)
        QwenClient(client=sdk)._completion_text([])
        self.assertNotIn('max_tokens', create.call_args.kwargs)


if __name__ == '__main__':
    unittest.main()
