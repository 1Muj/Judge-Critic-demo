"""Request-level regressions: one image request, shared persisted role context."""
import base64
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image
import server
from agent_workflow import build_graph, JudgeAssessment, WorkflowUnavailable
from judge_demo_adapter import bridge_report
from judge_engine.models import QwenClient, image_part, JudgeServiceUnavailable, ModelOutputInvalid
from judge_engine.schemas import L1Result
from judge_engine.visual_context import VisualContext, VisualFacts, critic_evidence


def facts():
    return {'summary': '页面有保存按钮', 'layout': '顶部标题，下方表单', 'visible_text': ['保存'],
            'elements': [{'label': '保存', 'appearance': '浅灰文字，白底',
                          'region': {'x': .1, 'y': .2, 'width': .3, 'height': .1}}],
            'uncertainties': ['不能确认按钮点击后的行为']}


def uri(path):
    return 'data:image/png;base64,' + base64.b64encode(path.read_bytes()).decode()


class SharedVisualTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.image = self.root / 'image.png'
        Image.new('RGB', (1440, 900), 'white').save(self.image)
        self.context_path = self.root / 'visual-context.json'
        self.requests = []

    def client(self, context=None):
        def create(**kwargs):
            self.requests.append(deepcopy(kwargs))
            image_count = sum(p.get('type') == 'image_url' for m in kwargs['messages']
                              if isinstance(m['content'], list) for p in m['content'])
            result = {'winner': 'A', 'reason': '基于共享记录', 'confidence': 'medium'}
            if '顶层只有result和visuals' in kwargs['messages'][0]['content']:
                ids = [json.loads(p['text'].split('】', 1)[1])['visualId']
                       for p in kwargs['messages'][1]['content'] if p.get('text', '').startswith('【本次新截图】')]
                body = {'result': result, 'visuals': {v: facts() for v in ids}}
            else:
                body = facts() if image_count else result
            return Obj(choices=[Obj(message=Obj(content=json.dumps(body, ensure_ascii=False)))])
        return QwenClient(model='offline', client=Obj(chat=Obj(completions=Obj(create=create))),
                          visual_context=context, log_path=self.root / 'calls.jsonl')

    def context(self):
        return VisualContext(self.context_path, 'offline')

    @patch.dict(os.environ, {'UI_JUDGE_STREAM': 'false'})
    def test_same_pixels_only_sent_once_across_resize_paths_roles_and_restart(self):
        context = self.context()
        llm = self.client(context)
        llm.ask(L1Result, 'Action', [image_part(self.image, 1250)], stage='action')
        alias = self.root / 'alias.png'
        Image.open(self.image).save(alias, compress_level=0)
        # Different PNG encoding, path, image dimensions after thumbnail, and roles.
        llm.ask(L1Result, 'Verification', [image_part(alias, 1440), image_part(self.image)], stage='verify')
        reopened = self.context()
        resumed = self.client(reopened)
        resumed.ask(L1Result, 'Judge', [image_part(alias)], stage='l2_a')
        self.assertEqual(len(self.requests), 3)  # joint first read, then two text role calls
        self.assertEqual([sum(p.get('type') == 'image_url' for p in r['messages'][1]['content'])
                          for r in self.requests], [1, 0, 0])
        contexts = [json.loads(next(p['text'].split('\n', 1)[1] for p in r['messages'][1]['content']
                                   if p.get('text', '').startswith('【共享视觉证据'))) for r in self.requests[1:]]
        self.assertTrue(all(c == contexts[0] for c in contexts))
        self.assertEqual(contexts[0]['imageWidth'], 1440)
        self.assertEqual(reopened.metadata()['uniqueImages'], 1)
        logs = [json.loads(l) for l in (self.root / 'calls.jsonl').read_text().splitlines()]
        self.assertEqual(sum(l['image_count'] for l in logs if l['event'] == 'start'), 1)

    @patch.dict(os.environ, {'UI_JUDGE_STREAM': 'false'})
    def test_new_visual_state_is_read_once_and_not_confused_with_old(self):
        context = self.context()
        llm = self.client(context)
        llm.ask(L1Result, 'Judge', [image_part(self.image)])
        Image.new('RGB', (1440, 900), 'black').save(self.root / 'new.png')
        llm.ask(L1Result, 'Judge', [image_part(self.root / 'new.png')])
        self.assertEqual(context.metadata()['uniqueImages'], 2)

    @patch.dict(os.environ, {'UI_JUDGE_STREAM': 'false'})
    def test_two_new_images_and_duplicate_share_one_judge_call(self):
        context = self.context()
        llm = self.client(context)
        other = self.root / 'black.png'
        Image.new('RGB', (390, 844), 'black').save(other)
        result = llm.ask(L1Result, 'Compare', [image_part(self.image), image_part(other),
                                             image_part(self.image, 1000)], stage='l2')
        self.assertEqual(result.winner, 'A')
        self.assertEqual(len(self.requests), 1)
        parts = self.requests[0]['messages'][1]['content']
        self.assertEqual(sum(p['type'] == 'image_url' for p in parts), 2)
        self.assertFalse(any('_visual_' in k for p in parts for k in p))
        self.assertEqual(context.metadata()['jointReadImages'], 2)
        self.assertEqual(context.metadata()['firstReadCalls'], 1)

    @patch.dict(os.environ, {'UI_JUDGE_STREAM': 'false'})
    def test_bad_joint_response_repairs_without_resending_images(self):
        context = self.context()
        llm = self.client(context)
        create = llm.client.chat.completions.create
        def invalid_once(**kwargs):
            if not self.requests:
                self.requests.append(deepcopy(kwargs))
                return Obj(choices=[Obj(message=Obj(content='{"result":{"winner":"A"}}'))])
            return create(**kwargs)
        llm.client.chat.completions.create = invalid_once
        llm.ask(L1Result, 'Judge', [image_part(self.image)], stage='l2')
        self.assertEqual([sum(p['type'] == 'image_url' for p in r['messages'][1]['content'])
                          for r in self.requests], [1, 0])
        self.assertEqual(context.metadata()['textRepairedImages'], 1)
        persisted = json.loads(self.context_path.read_text())
        self.assertTrue(next(iter(persisted['entries'].values()))['rawVisualResponse'])

    def test_ambiguous_joint_network_failure_never_automatically_resends(self):
        context = self.context()
        calls = []
        def interrupted(*args, **kwargs):
            calls.append(kwargs)
            raise JudgeServiceUnavailable('connection interrupted')
        with self.assertRaises(JudgeServiceUnavailable):
            context.ask(L1Result, 'Judge', [image_part(self.image)], interrupted, retries=2, stage='l2')
        self.assertEqual(calls[0]['retries'], 0)
        with self.assertRaisesRegex(JudgeServiceUnavailable, '不自动重读'):
            self.context().ask(L1Result, 'Judge', [image_part(self.image)], interrupted, retries=2, stage='l2')
        self.assertEqual(len(calls), 1)

    def test_interrupted_or_invalid_vision_is_not_silently_resent_on_resume(self):
        context = self.context()
        calls = []
        def failed(*args, **kwargs):
            calls.append(kwargs)
            raise ValueError('malformed vision result')
        with self.assertRaisesRegex(JudgeServiceUnavailable, '未返回完整有效'):
            context.resolve(image_part(self.image), failed, stage='action')
        self.assertEqual(calls[0]['retries'], 0)
        with self.assertRaisesRegex(JudgeServiceUnavailable, '不自动重读'):
            self.context().resolve(image_part(self.image), failed, stage='verify')
        self.assertEqual(len(calls), 1)

    def test_model_changes_cannot_reuse_the_old_visual_context(self):
        self.context()
        with self.assertRaisesRegex(ValueError, '模型或标准已变化'):
            VisualContext(self.context_path, 'different-model')

    def test_incomplete_visual_response_is_repaired_using_text_not_pixels(self):
        context = self.context()
        calls = []
        def ask(schema, instructions, content, **kwargs):
            calls.append((content, kwargs))
            if len(calls) == 1:
                raise ModelOutputInvalid('missing fields', '{"summary":"白底灰色保存按钮"}')
            return VisualFacts.model_validate(facts())
        record = context.resolve(image_part(self.image), ask, stage='judge')
        self.assertEqual([p[0].get('type') for p, _ in calls], ['image_url', 'text'])
        self.assertEqual(calls[1][1]['stage'], 'vision-repair-text')
        self.assertIn('白底灰色保存按钮', calls[1][0][0]['text'])
        self.assertEqual(record['facts'], facts())
        self.assertEqual(context.metadata()['visualRequests'], 1)
        self.assertEqual(context.metadata()['textRepairedImages'], 1)

    def test_received_visual_text_survives_failed_repair_and_resumes_without_image(self):
        context = self.context()
        def fail(schema, instructions, content, **kwargs):
            if kwargs['stage'] == 'vision':
                raise ModelOutputInvalid('missing fields', '{"summary":"保存按钮"}')
            raise RuntimeError('repair interrupted')
        with self.assertRaisesRegex(JudgeServiceUnavailable, '文字整理未完成'):
            context.resolve(image_part(self.image), fail, stage='judge')
        calls = []
        def repair(schema, instructions, content, **kwargs):
            calls.append(content)
            return VisualFacts.model_validate(facts())
        self.context().resolve(image_part(self.image), repair, stage='judge')
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0]['type'], 'text')

    @patch.dict(os.environ, {'UI_JUDGE_STREAM': 'false'})
    def test_role_validation_retry_is_text_only(self):
        context = self.context()
        llm = self.client(context)
        # Prepare the one visual read, then simulate invalid role output.
        context.resolve(image_part(self.image), llm._ask_raw, stage='prepare')
        bad = True
        original_create = llm.client.chat.completions.create
        def create(**kwargs):
            nonlocal bad
            if bad:
                bad = False
                self.requests.append(deepcopy(kwargs))
                return Obj(choices=[Obj(message=Obj(content='{}'))])
            return original_create(**kwargs)
        llm.client.chat.completions.create = create
        llm.ask(L1Result, 'Judge', [image_part(self.image)], stage='l2_a')
        self.assertEqual([sum(p.get('type') == 'image_url' for p in r['messages'][1]['content'])
                          for r in self.requests], [1, 0, 0])

    @patch.dict(os.environ, {'UI_JUDGE_STREAM': 'false', 'CRITIC_MODEL': 'offline'})
    @patch('server.load_model_config')
    @patch('server.agent_settings', return_value={'criticModelSource': 'judge'})
    @patch('critic_qwen_adapter.call_judge_model_critic', return_value={'scores': [], 'issues': []})
    def test_critic_uses_identical_context_without_image_payload(self, call, settings, load):
        context = self.context()
        llm = self.client(context)
        record = context.resolve(image_part(self.image), llm._ask_raw, stage='l2_a')
        evidence = [{'id': 'screenshot-desktop', 'kind': 'screenshot', 'dataUrl': uri(self.image),
                     'visualContext': record}]
        judgment = {'sharedContext': context.metadata(), 'scores': []}
        result = server.call_model({'inputId': 'test'}, evidence, judge_result=judgment)
        instructions, content = call.call_args.args
        self.assertFalse(any(p['type'] == 'image_url' for p in content))
        self.assertNotIn('data:image', json.dumps(content))
        actual = json.loads(content[0]['text'])['evidence'][0]['visualContext']
        self.assertEqual(actual, record)
        self.assertIn('归一化', instructions)
        self.assertEqual(result['sharedContext']['criticImageCount'], 0)
        # Missing records must fail, never quietly attach raw images instead.
        del evidence[0]['visualContext']
        with self.assertRaisesRegex(ValueError, '共享视觉证据缺失'):
            server.call_model({'inputId': 'test'}, evidence, judge_result=judgment)
        self.assertEqual(call.call_count, 1)

    @patch.dict(os.environ, {'UI_JUDGE_STREAM': 'false'})
    def test_shared_records_cannot_be_used_for_other_pixels_or_context(self):
        context = self.context()
        llm = self.client(context)
        record = context.resolve(image_part(self.image), llm._ask_raw, stage='judge')
        item = {'id': 'screenshot-desktop', 'kind': 'screenshot', 'dataUrl': uri(self.image), 'visualContext': record}
        item['visualContext']['contextId'] = 'other'
        with self.assertRaisesRegex(ValueError, '不属于本轮'):
            critic_evidence([item], context.metadata())
        item['visualContext']['contextId'] = context.metadata()['contextId']
        Image.new('RGB', (1440, 900), 'black').save(self.root / 'other.png')
        item['dataUrl'] = uri(self.root / 'other.png')
        with self.assertRaisesRegex(ValueError, '原始截图不匹配'):
            critic_evidence([item], context.metadata())

    @patch.dict(os.environ, {'UI_JUDGE_STREAM': 'false'})
    def test_bridge_and_graph_deliver_one_visual_record_under_multiple_evidence_ids(self):
        from judge_engine.schemas import RUBRIC
        context = self.context()
        llm = self.client(context)
        llm.ask(L1Result, 'Judge', [image_part(self.image)], stage='l2_a')
        report = {'model': 'offline', 'mode': 'single', 'limitations': [],
                  'l2': {'A': {'scores': [{'dimension': name, 'score': None, 'applicable': True,
                                          'reason': '离线', 'confidence': 0, 'evidence_ids': []} for name in RUBRIC]}},
                  'evidence': {'A': {'extras': [
                      {'id': 'DESKTOP', 'kind': 'desktop_layout', 'screenshot': 'image.png'},
                      {'id': 'MOBILE', 'kind': 'mobile_layout', 'screenshot': 'image.png'}], 'tasks': []}}}
        assessment = bridge_report(report, [], self.root, input_id='test',
                                   visual_context=context, visual_client=llm)
        a, b = assessment.evidence
        self.assertEqual(a['visualContext'], b['visualContext'])
        graph = build_graph(lambda *_: assessment, lambda p, e, j: {'ok': True}, None)
        state = graph.invoke({'payload': {'inputId': 'test'}, 'evidence': []})
        self.assertEqual(state['shared_context'], assessment.result['sharedContext'])
        self.assertEqual(len(self.requests), 1)  # Judge judgment and first read in one call

    def test_out_of_bounds_or_incomplete_visual_facts_fail_validation(self):
        from pydantic import ValidationError
        invalid = facts()
        invalid['elements'][0]['region']['width'] = 1
        with self.assertRaises(ValidationError):
            VisualFacts.model_validate(invalid)
        invalid = facts()
        invalid['summary'] = ''
        with self.assertRaises(ValidationError):
            VisualFacts.model_validate(invalid)


if __name__ == '__main__':
    unittest.main()
