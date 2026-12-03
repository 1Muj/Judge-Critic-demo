"""The actual Judge report must carry its actual evidence into Critic."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent_workflow import JudgeAssessment, run_workflow
from judge_demo_adapter import bridge_report
from review_contract import build_evidence, validate_generated_review


class JudgeBridgeTests(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'judge'
        self.root.mkdir()
        for name in ('desktop-source.png', 'mobile-source.png', 'initial.png', 'after.png'):
            Image.new('RGB', (120, 80), 'white').save(self.root / name)
        self.payload = {'schemaVersion': 'critic-review/1.0', 'inputId': 'bridge-test',
                        'type': 'html', 'html': '<main>Test UI</main>', 'generationPrompt': '测试需求'}
        self.original = build_evidence(self.payload)
        from judge_engine.schemas import RUBRIC
        self.report = {
            'model': 'offline-test-fixture', 'mode': 'single', 'limitations': [],
            'l2': {'A': {'scores': [{'dimension': name, 'score': None, 'applicable': False,
                                    'reason': '离线测试结构，不是实际模型评价', 'evidence_ids': ['S1'],
                                    'confidence': 0} for name in RUBRIC], 'summary': '', 'limitations': []}},
            'evidence': {'A': {'extras': [
                {'id': 'FULL', 'kind': 'full_page_desktop', 'screenshot': 'desktop-source.png'},
                {'id': 'MOBILE', 'kind': 'mobile_layout', 'screenshot': 'mobile-source.png'}],
                'tasks': [{'task': {'goal': '验证按钮'},
                           'verification': {'status': 'UNVERIFIED', 'reason': '离线测试'},
                           'actions': [{'before_id': 'S0', 'after_id': 'S1', 'outcome': 'error',
                                        'error': 'test failure', 'action': {'kind': 'click', 'element_id': 'j0', 'reason': '测试按钮'}}],
                           'states': [{'id': 'S0', 'screenshot': 'initial.png', 'text': '初始', 'errors': []},
                                      {'id': 'S1', 'screenshot': 'after.png', 'text': '之后', 'errors': []}]}]}}
        }

    def test_maps_all_dimensions_and_retains_failed_action_as_failed(self):
        outcome = bridge_report(self.report, self.original, self.root, input_id='bridge-test')
        self.assertIsInstance(outcome, JudgeAssessment)
        self.assertEqual([s['dimensionId'] for s in outcome.result['scores']], [f'S{i}' for i in range(1, 6)] + [f'D{i}' for i in range(1, 6)])
        self.assertEqual(outcome.result['evidenceMapping']['S1'], 'runtime-2')
        self.assertIn('screenshot-desktop', {x['id'] for x in outcome.evidence})
        self.assertEqual(self.original, build_evidence(self.payload))
        manifest = json.loads((self.root / 'bridge-manifest.json').read_text())
        self.assertFalse(manifest['actions'][1]['success'])
        self.assertEqual(manifest['actions'][1]['before'], '001.png')
        self.assertFalse(outcome.result['coverage'][0]['verified'])

    def test_provided_requirement_requires_citation_instead_of_inferred_fallback(self):
        raw = {'schemaVersion': 'critic-review/1.0', 'scores': [
            {'dimensionId': dim, 'score': 4, 'rationale': '离线测试', 'evidenceIds': ['requirement']}
            for dim in [f'S{i}' for i in range(1, 6)] + [f'D{i}' for i in range(1, 6)]], 'issues': []}
        raw['scores'][0].update(score=4, evidenceIds=['html-source'],
                                assessmentBasis='inferred', assumptions=['已有原始需求，不能换成推断'])
        # Use the actual HTML evidence ID rather than an invalid-reference error.
        raw['scores'][0]['evidenceIds'] = [next(e['id'] for e in self.original if e['kind'] == 'html')]
        with self.assertRaisesRegex(ValueError, '已提供原始需求'):
            validate_generated_review(raw, self.original)
        raw['scores'][0].update(evidenceIds=['requirement'], assessmentBasis='provided')
        validate_generated_review(raw, self.original)

    def test_existing_runtime_ids_and_screenshot_identity_are_preserved(self):
        original = self.original + [{'id': 'runtime-6', 'kind': 'runtime', 'content': 'original'},
                                    {'id': 'screenshot-desktop', 'kind': 'screenshot', 'dataUrl': 'original-image'}]
        outcome = bridge_report(self.report, original, self.root, input_id='bridge-test')
        self.assertEqual(outcome.result['evidenceMapping']['S0'], 'runtime-7')
        self.assertEqual(next(x for x in outcome.evidence if x['id'] == 'screenshot-desktop')['dataUrl'], 'original-image')
        self.assertEqual(len(outcome.evidence), len({x['id'] for x in outcome.evidence}))

    def test_judge_report_cannot_read_outside_the_job_directory(self):
        report = deepcopy(self.report)
        report['evidence']['A']['extras'][0]['screenshot'] = '../outside.png'
        with self.assertRaisesRegex(ValueError, '本次任务目录'):
            bridge_report(report, self.original, self.root, input_id='bridge-test')

    def test_distinct_judge_layout_keeps_its_own_mapping(self):
        original = self.original + [{'id': 'screenshot-desktop', 'kind': 'screenshot', 'dataUrl': 'original-image'}]
        outcome = bridge_report(self.report, original, self.root, input_id='bridge-test')
        self.assertEqual(outcome.result['evidenceMapping']['FULL'], 'judge-screenshot-desktop')
        self.assertIn('judge-screenshot-desktop', {x['id'] for x in outcome.evidence})

    def test_late_cited_image_survives_runtime_image_cap(self):
        from PIL import Image
        report = deepcopy(self.report)
        tasks = report['evidence']['A']['tasks']
        for i in range(15):
            name = f'late-{i}.png'
            Image.new('RGB', (120, 80), (i * 10, 0, 0)).save(self.root / name)
            tasks.append({'task': {'goal': f'任务{i}'}, 'verification': {'status': 'PASS', 'reason': '测试'},
                          'actions': [], 'states': [{'id': f'L{i}', 'screenshot': name, 'text': '结果', 'errors': []}]})
        report['l2']['A']['image_evidence_ids'] = ['L14']
        outcome = bridge_report(report, self.original, self.root, input_id='bridge-test')
        mapped = outcome.result['evidenceMapping']['L14']
        self.assertTrue(next(e for e in outcome.evidence if e['id'] == mapped)['hasImage'])
        self.assertLessEqual(sum(e.get('hasImage', False) for e in outcome.evidence), 10)

    def test_real_adapter_evidence_reaches_critic_and_d10_must_still_be_scored(self):
        assessment = bridge_report(self.report, self.original, self.root, input_id='bridge-test')
        def critic(payload, evidence, judgment):
            self.assertEqual(evidence, assessment.evidence)
            self.assertEqual(judgment, assessment.result)
            raw = {'schemaVersion': 'critic-review/1.0', 'scores': [
                {'dimensionId': dim, 'score': 4, 'rationale': '离线测试', 'evidenceIds': ['requirement']}
                for dim in [f'S{i}' for i in range(1, 6)] + [f'D{i}' for i in range(1, 6)]], 'issues': []}
            raw['scores'][9].update(score=None, evidenceIds=[])
            with self.assertRaisesRegex(ValueError, '不允许null'):
                validate_generated_review(raw, evidence)
            raw['scores'][9].update(score=4, rationale='无连续帧，依据有限', evidenceIds=['runtime-2'])
            return validate_generated_review(raw, evidence)
        result = run_workflow(self.payload, self.original, judge=lambda *_: assessment, critic=critic,
                              run_dir=Path(self.temp.name) / 'workflow')
        self.assertIn('runtime-2', {x['id'] for x in result['evidenceCatalog']})
        self.assertTrue(all('dataUrl' not in x for x in result['evidenceCatalog']))


if __name__ == '__main__':
    unittest.main()
