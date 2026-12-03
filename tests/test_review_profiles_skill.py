"""No model calls: explicit logic isolation and traceable skill references."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from review_profiles import logic_version, skill_name
from designer_skill import prepare_skill, skill_instructions, validate_skill_review
from judge_engine import pipeline
from agent_workflow import JudgeAssessment
import judge_demo_adapter


class VersionTests(unittest.TestCase):
    def test_explicit_versions_and_unknown_choices(self):
        self.assertEqual(logic_version(), 'v2')
        self.assertEqual(logic_version({}, {'logicVersion': 'v1'}), 'v1')
        self.assertEqual(logic_version({'logicVersion': 'v2'}, {'logicVersion': 'v1'}), 'v2')
        for fn, data in [(logic_version, {'logicVersion': 'v3'}), (skill_name, {'criticSkill': '../other'})]:
            with self.assertRaises(ValueError): fn(data)

    def test_checkpoint_cannot_mix_direct_and_shared_artifacts(self):
        request = {'prompt_a': '相同需求', 'html_a': '<main>same</main>'}
        a = pipeline._checkpoint_fingerprint({**request, 'logic_version': 'v1'}, 'offline')
        b = pipeline._checkpoint_fingerprint({**request, 'logic_version': 'v2'}, 'offline')
        self.assertNotEqual(a, b)

    def test_v1_has_no_visual_memory_while_v2_uses_it(self):
        for version in ('v1', 'v2'):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as temp:
                with patch.object(pipeline, 'QwenClient') as factory, \
                     patch.object(pipeline, 'plan_ui', side_effect=RuntimeError('stop before browser')):
                    with self.assertRaisesRegex(RuntimeError, 'stop before browser'):
                        pipeline.run_pipeline({'prompt_a': 'test', 'html_a': '<main/>', 'model': 'offline',
                                               'logic_version': version}, Path(temp), lambda _: None)
                memory = factory.call_args.kwargs['visual_context']
                self.assertEqual(memory is None, version == 'v1')
                self.assertEqual((Path(temp) / 'visual-context.json').exists(), version == 'v2')

    @patch.dict(os.environ, {'UI_JUDGE_MODEL': 'offline'})
    @patch.object(judge_demo_adapter, 'load_judge_config')
    def test_direct_adapter_does_not_add_shared_handoff(self, load):
        with tempfile.TemporaryDirectory() as temp, \
             patch.object(pipeline, 'run_pipeline', return_value={'model': 'offline'}) as run, \
             patch.object(judge_demo_adapter, 'bridge_report', return_value=JudgeAssessment({}, [])) as bridge, \
             patch('judge_engine.visual_context.VisualContext') as visual:
            judge_demo_adapter.judge({'type': 'html', 'html': '<main/>', 'inputId': 'test',
                                      'logicVersion': 'v1'}, [], run_dir=Path(temp))
            self.assertEqual(run.call_args.args[0]['logic_version'], 'v1')
            self.assertNotIn('visual_context', bridge.call_args.kwargs)
            visual.assert_not_called()


class SkillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = prepare_skill({'scores': [
            {'dimensionId': 'S4', 'rationale': '搜索位于长筛选面板下方，列表结果在首屏只露出少量。'},
            {'dimensionId': 'S3', 'rationale': '图标尺寸小，按钮间距紧，文字层级不清楚。'}]})

    def review(self):
        return {'issues': [], 'designerCritiques': [{'title': '筛选条件清楚', 'context': '浏览课程时',
            'obs': '课程类型和星期分组展示', 'critic': '分组名称明确，便于按条件筛选',
            'direction': '正向', 'category': '非交互', 'evidenceIds': ['screenshot-mobile'],
            'refIds': [], 'refUse': '当前界面观察'}]}

    def test_search_loads_full_quotes_and_preserves_counterevidence(self):
        self.assertTrue(self.bundle['records'])
        self.assertLessEqual(len(self.bundle['records']), 6)
        self.assertTrue(self.bundle['searchSummaries'])
        self.assertTrue(all(not r.get('needs_source_clarification') and r.get('source_quotes')
                            for r in self.bundle['records']))
        text = skill_instructions(self.bundle)
        for record in self.bundle['records']:
            self.assertIn(record['id'], text)
            if record.get('ui_audit'):
                self.assertIn(json.dumps(record['ui_audit'], ensure_ascii=False), text)
        self.assertNotIn('/Users/la/', text)

    def test_positive_observation_is_not_forced_into_negative_issue(self):
        raw = self.review()
        self.assertIs(validate_skill_review(raw, self.bundle, [{'id': 'screenshot-mobile'}]), raw)

    def test_rejects_unretrieved_ids_false_current_evidence_and_dual_category(self):
        for field, value in [('refIds', ['HWD-NOT-PROVIDED']), ('evidenceIds', ['historical-screen']),
                             ('category', '交互/非交互'), ('context', ''), ('direction', 'negative')]:
            raw = self.review(); raw['designerCritiques'][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_skill_review(raw, self.bundle, [{'id': 'screenshot-mobile'}])

    def test_negative_observation_must_link_actual_issue(self):
        raw = self.review(); raw['designerCritiques'][0]['direction'] = '负向'
        with self.assertRaisesRegex(ValueError, 'issueId'):
            validate_skill_review(raw, self.bundle, [{'id': 'screenshot-mobile'}])


if __name__ == '__main__':unittest.main()
