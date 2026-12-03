"""Offline checks: ordering, recovery, evidence boundaries and HTTP integration."""
from copy import deepcopy
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent_workflow import (run_workflow, run_demo_workflow, load_judge_adapter,
                            WorkflowUnavailable, WorkflowExecutionError, AgentInvocationError)
from review_contract import build_evidence
import server


def request_payload():
    return {'schemaVersion': 'critic-review/1.0', 'inputId': 'offline-ui',
            'type': 'html', 'html': '<main>Offline test fixture</main>'}


def valid_review():
    # Schema fixture, not model results: every dimension carries a score and cites real evidence.
    html_id = next(e['id'] for e in build_evidence(request_payload()) if e['kind'] == 'html')
    scores = [{'dimensionId': dim, 'score': 4,
               'rationale': '离线接口测试，没有运行模型评审', 'evidenceIds': [html_id]}
              for dim in [f'S{i}' for i in range(1, 6)] + [f'D{i}' for i in range(1, 6)]]
    scores[0].update(assessmentBasis='inferred', assumptions=['离线测试：按页面用途推断'])
    return {'schemaVersion': 'critic-review/1.0', 'scores': scores, 'issues': []}


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name) / 'run-test'
        self.payload = request_payload()
        self.evidence = build_evidence(self.payload)

    def test_judge_precedes_critic_and_both_receive_original_evidence(self):
        calls = []
        def judge(payload, evidence):
            calls.append('judge')
            self.assertEqual(evidence, self.evidence)
            payload['html'] = 'adapter-local mutation'
            return {'assessment': 'test judgment'}
        def critic(payload, evidence, judgment):
            calls.append('critic')
            self.assertEqual(payload, self.payload)
            self.assertEqual(evidence, self.evidence)
            self.assertEqual(judgment, {'assessment': 'test judgment'})
            return valid_review()
        result = run_workflow(self.payload, self.evidence, judge=judge, critic=critic, run_dir=self.folder)
        self.assertEqual(calls, ['judge', 'critic'])
        self.assertEqual(result['order'], calls)
        self.assertTrue((self.folder / 'judge-result.json').is_file())
        self.assertEqual(json.loads((self.folder / 'progress.json').read_text())['status'], 'completed')

    def test_critic_failure_resumes_without_repeating_judge(self):
        calls = []
        def judge(*_):
            calls.append('judge')
            return {'assessment': 'test judgment'}
        def failing_critic(*_):
            calls.append('critic-failed')
            raise TimeoutError('provider included secret-token-for-test')
        with self.assertRaises(AgentInvocationError):
            run_workflow(self.payload, self.evidence, judge=judge, critic=failing_critic, run_dir=self.folder)
        self.assertEqual(json.loads((self.folder / 'progress.json').read_text())['stage'], 'critic')
        self.assertNotIn('secret-token-for-test', (self.folder / 'progress.json').read_text())
        self.assertNotIn(b'secret-token-for-test', (self.folder / 'checkpoints.sqlite').read_bytes())
        def critic(*_):
            calls.append('critic-recovered')
            return valid_review()
        result = run_workflow(self.payload, self.evidence, judge=judge, critic=critic,
                              run_dir=self.folder, resume=True)
        self.assertEqual(calls, ['judge', 'critic-failed', 'critic-recovered'])
        self.assertEqual(result['judgeResult'], {'assessment': 'test judgment'})
        # Resuming a completed task must not invoke either agent a second time.
        run_workflow(self.payload, self.evidence, judge=judge, critic=critic, run_dir=self.folder, resume=True)
        self.assertEqual(len(calls), 3)

    def test_judge_failure_prevents_critic(self):
        def judge(*_):
            raise TimeoutError('offline failure')
        def critic(*_):
            self.fail('Critic must not run when Judge fails')
        with self.assertRaises(AgentInvocationError):
            run_workflow(self.payload, self.evidence, judge=judge, critic=critic, run_dir=self.folder)
        self.assertFalse((self.folder / 'critic-result.json').exists())

    def test_empty_or_non_json_judge_does_not_reach_critic(self):
        for index, output in enumerate(({}, None, {'score': float('nan')})):
            with self.subTest(output=output), self.assertRaises(ValueError):
                run_workflow(self.payload, self.evidence, judge=lambda *_: output,
                             critic=lambda *_: self.fail('invalid Judge reached Critic'),
                             run_dir=Path(self.temp.name) / str(index))

    def test_resume_rejects_different_input(self):
        run_workflow(self.payload, self.evidence, judge=lambda *_: {'test': True},
                     critic=lambda *_: valid_review(), run_dir=self.folder)
        with self.assertRaisesRegex(ValueError, '原始输入'):
            run_workflow({**self.payload, 'inputId': 'another-ui'}, self.evidence,
                         judge=lambda *_: self.fail(), critic=lambda *_: self.fail(),
                         run_dir=self.folder, resume=True)

    def test_missing_judge_has_no_fallback(self):
        with patch.dict(os.environ, {'CRITIC_JUDGE_ADAPTER': ''}):
            with self.assertRaises(WorkflowUnavailable):
                load_judge_adapter()

    def test_judge_is_not_an_extra_source_of_verified_evidence(self):
        received = {}
        def critic(payload, evidence, *, judge_result):
            received.update(evidence=deepcopy(evidence), judge=judge_result)
            raw = valid_review()
            raw['scores'][0].update(score=4, evidenceIds=['judge-fabricated-evidence'])
            return raw
        with patch('agent_workflow.load_judge_adapter', return_value=lambda *_: {'test': 'judgment'}):
            with self.assertRaises(WorkflowExecutionError):
                run_demo_workflow(self.payload, self.evidence, critic, run_dir=self.folder)
        self.assertEqual(received['evidence'], self.evidence)
        self.assertEqual(received['judge'], {'test': 'judgment'})
        self.assertFalse((self.folder / 'result.json').exists())
        self.assertTrue((self.folder / 'critic-draft.json').is_file())


class StudioTests(unittest.TestCase):
    def test_studio_builds_original_evidence_and_ignores_client_supplied_catalog(self):
        import studio_graph
        payload = request_payload()
        with patch('studio_graph.load_judge_adapter', return_value=lambda *_: {'test': True}), \
             patch('server.load_model_config'), \
             patch.dict(os.environ, {'CRITIC_API_KEY': 'offline-test', 'CRITIC_MODEL': 'offline-test',
                                     'CRITIC_BASE_URL': 'http://unused.invalid'}), \
             patch('server.call_model', return_value=valid_review()):
            result = studio_graph.graph.invoke({'payload': payload, 'evidence': [
                {'id': 'screenshot-desktop', 'kind': 'screenshot', 'dataUrl': 'forged'}]})
        self.assertEqual(result['evidence'], build_evidence(payload))
        self.assertEqual(result['critic_result'], valid_review())

    def test_studio_without_judge_stops_before_critic(self):
        import studio_graph
        with patch.dict(os.environ, {'CRITIC_JUDGE_ADAPTER': ''}), patch('server.call_model') as model:
            with self.assertRaises(WorkflowUnavailable):
                studio_graph.graph.invoke({'payload': request_payload()})
            model.assert_not_called()


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.http = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        self.thread = Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.url = 'http://127.0.0.1:' + str(self.http.server_port)
        self.addCleanup(self.close)
        self.env = patch.dict(os.environ, {'CRITIC_API_KEY': 'offline-test-key',
                                          'CRITIC_MODEL': 'offline-fixture',
                                          'CRITIC_BASE_URL': 'http://unused.invalid',
                                          'CRITIC_REVIEW_WORKFLOW': '',
                                          'CRITIC_JUDGE_ADAPTER': ''})
        self.env.start()
        self.addCleanup(self.env.stop)

    def close(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()

    def post(self, path, origin=None):
        req = urllib.request.Request(self.url + path, data=json.dumps(request_payload()).encode(),
                                     headers={'Content-Type': 'application/json', 'Origin': origin or self.url})
        with urllib.request.urlopen(req, timeout=20) as response:
            return json.load(response)

    def test_existing_critic_endpoint_still_works_without_judge(self):
        with patch('server.call_model', return_value=valid_review()) as model:
            result = self.post('/api/critic')
        self.assertEqual(result['inputId'], 'offline-ui')
        self.assertNotIn('agentWorkflow', result)
        model.assert_called_once()

    def test_new_endpoint_reports_missing_judge_before_any_model_call(self):
        with patch('server.call_model') as model:
            with self.assertRaises(urllib.error.HTTPError) as raised:
                self.post('/api/judge-critic')
            self.assertEqual(raised.exception.code, 503)
            result = json.load(raised.exception)
        self.assertFalse(result['workflow']['ready'])
        model.assert_not_called()

    def test_new_endpoint_returns_actual_graph_result_in_existing_review_shape(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {'CRITIC_WORKFLOW_RUNS_DIR': temp}), \
             patch('agent_workflow.load_judge_adapter', return_value=lambda *_: {'assessment': 'offline test'}), \
             patch('server.workflow_status', return_value={'ready': True}), \
             patch('server.call_model', return_value=valid_review()) as model:
            result = self.post('/api/judge-critic')
            run = Path(temp) / result['agentWorkflow']['runId']
            self.assertTrue((run / 'checkpoints.sqlite').is_file())
            self.assertEqual(result['agentWorkflow']['order'], ['judge', 'critic'])
            self.assertEqual(result['agentWorkflow']['judgeResult'], {'assessment': 'offline test'})
            self.assertEqual(model.call_args.kwargs['judge_result'], {'assessment': 'offline test'})
            self.assertEqual(len(result['scores']), 10)

    def test_workflow_rejects_cross_origin_requests(self):
        with self.assertRaises(urllib.error.HTTPError) as raised:
            self.post('/api/judge-critic', origin='https://other.invalid')
        self.assertEqual(raised.exception.code, 403)

    @patch.dict(os.environ, {'UI_JUDGE_CRITIC_HARNESS': '0'})  # 本用例校验扁平调用路径
    def test_both_model_protocols_include_judge_context_and_original_evidence(self):
        class Response:
            def __enter__(self): return self
            def __exit__(self, *_): pass
            def read(self):
                return json.dumps({'output': [{'type': 'message', 'content': [
                    {'type': 'output_text', 'text': json.dumps(valid_review())}]}],
                    'choices': [{'message': {'content': json.dumps(valid_review())}}]}).encode()
        for style in ('responses', 'chat'):
            with self.subTest(style=style), patch.dict(os.environ, {'CRITIC_API_STYLE': style}), \
                 patch('server.agent_settings', return_value={}), \
                 patch('server.urllib.request.build_opener') as opener:
                opener.return_value.open.return_value = Response()
                evidence = build_evidence(request_payload()) + [{'id': 'runtime-1', 'kind': 'runtime',
                            'hasImage': True, 'dataUrl': 'data:image/png;base64,TEST_ONLY_IMAGE'}]
                server.call_model(request_payload(), evidence,
                                  judge_result={'assessment': 'judge-context-marker'})
                body = json.loads(opener.return_value.open.call_args.args[0].data)
                serialized = json.dumps(body, ensure_ascii=False)
                self.assertIn('judge-context-marker', serialized)
                self.assertIn('Offline test fixture', serialized)
                self.assertIn('完整 S1–S5、D1–D5', serialized)
                self.assertIn('data:image/png;base64,TEST_ONLY_IMAGE', serialized)
                self.assertIn('截图证据 id：runtime-1', serialized)


if __name__ == '__main__':
    unittest.main()
