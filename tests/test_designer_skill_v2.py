"""Offline tests for the designer-ui-critic v2 retrieval adapter.

The adapter only shortlists and checks output shape; these tests pin that boundary
so a later change cannot quietly turn candidate selection into a verdict.
"""
import json
import unittest

from designer_skill_v2 import (
    DIMENSION_CODES, prepare_skill, skill_instructions, validate_skill_review,
)


def judge_with(scores):
    return {'scores': [{'dimensionId': d, 'score': s, 'rationale': r} for d, s, r in scores]}


class PrepareSkillTest(unittest.TestCase):
    def test_returns_bounded_candidates_from_the_package(self):
        bundle = prepare_skill(judge_with([('S4', 3, '移动端筛选面板排在搜索框之前，首屏看不到课程列表')]))
        self.assertEqual(bundle['name'], 'designer-ui-critic-v2')
        self.assertLessEqual(len(bundle['records']), 10)
        self.assertEqual(len(bundle['refIds']), len(bundle['records']))
        self.assertTrue(bundle['records'], '应至少检索到一条候选')

    def test_max_refs_is_respected(self):
        bundle = prepare_skill(judge_with([('S4', 3, '筛选面板排在搜索框之前，布局层级不合理')]), max_refs=3)
        self.assertLessEqual(len(bundle['records']), 3)

    def test_flagged_dimension_outranks_unflagged(self):
        """A dimension scored below 4 must pull its own experiences to the front."""
        bundle = prepare_skill(judge_with([('D1', 3, '课程名称作为详情入口缺少可点击线索')]))
        codes = [r['l2_code'] for r in bundle['records']]
        self.assertIn('I-L2-1', codes[:3], f'交互线索经验应靠前，实际顺序={codes}')
        self.assertEqual(bundle['flaggedDimensions'], ['D1'])

    def test_records_carry_applicability_and_limits(self):
        bundle = prepare_skill(judge_with([('S3', 3, '搜索框出现两个清除图标，样式不统一')]))
        for record in bundle['records']:
            self.assertIn('applicability', record)
            self.assertIn('experience', record)
        self.assertTrue(bundle['limits'])
        joined = ' '.join(bundle['limits'])
        self.assertIn('不是当前页面证据', joined)

    def test_no_observations_still_yields_a_safe_bundle(self):
        bundle = prepare_skill({})
        self.assertIsInstance(bundle['refIds'], list)
        self.assertEqual(bundle['flaggedDimensions'], [])

    def test_dimension_codes_cover_all_ten(self):
        self.assertEqual(set(DIMENSION_CODES), set([f'S{i}' for i in range(1, 6)] + [f'D{i}' for i in range(1, 6)]))
        self.assertEqual(len(set(DIMENSION_CODES.values())), 10)


class InstructionsTest(unittest.TestCase):
    def test_prompt_carries_rules_records_and_output_contract(self):
        bundle = prepare_skill(judge_with([('S4', 3, '移动端布局层级不合理')]))
        text = skill_instructions(bundle)
        self.assertIn('designer-ui-critic v2', text)
        self.assertIn('表达规则全文', text)
        self.assertIn('designerCritiques', text)
        # The demo's own rubric must win over the skill's codes.
        self.assertIn('S1–S5、D1–D5', text)
        self.assertIn('不要使用 N-L2-*/I-L2-* 作为维度字段', text)
        for ref in bundle['refIds']:
            self.assertIn(ref, text)


class ValidationTest(unittest.TestCase):
    def setUp(self):
        self.bundle = prepare_skill(judge_with([('S4', 3, '移动端布局层级不合理')]))
        self.evidence = [{'id': 'screenshot-mobile'}, {'id': 'runtime-3'}]
        self.ref = self.bundle['refIds'][0]

    def item(self, **overrides):
        base = {'title': '移动端筛选占满首屏', 'context': '首屏查看课程',
                'obs': '筛选面板整块排在搜索框之前', 'critic': '课程列表被压到视口以下',
                'direction': '负向', 'category': '非交互',
                'evidenceIds': ['screenshot-mobile'], 'refIds': [self.ref],
                'refUse': '同区域元素承担同类作用却有无理由的位置差异', 'issueId': 'issue-1'}
        base.update(overrides)
        return base

    def review(self, item):
        return {'issues': [{'id': 'issue-1'}], 'designerCritiques': [item]}

    def test_accepts_a_well_formed_review(self):
        validate_skill_review(self.review(self.item()), self.bundle, self.evidence)

    def test_rejects_missing_array(self):
        with self.assertRaises(ValueError):
            validate_skill_review({'issues': []}, self.bundle, self.evidence)

    def test_rejects_reference_outside_the_shortlist(self):
        with self.assertRaises(ValueError):
            validate_skill_review(self.review(self.item(refIds=['E999'])), self.bundle, self.evidence)

    def test_rejects_unknown_evidence(self):
        with self.assertRaises(ValueError):
            validate_skill_review(self.review(self.item(evidenceIds=['runtime-999'])),
                                  self.bundle, self.evidence)

    def test_rejects_negative_without_issue_link(self):
        with self.assertRaises(ValueError):
            validate_skill_review(self.review(self.item(issueId='issue-404')),
                                  self.bundle, self.evidence)

    def test_rejects_bad_direction_or_category(self):
        with self.assertRaises(ValueError):
            validate_skill_review(self.review(self.item(direction='有点问题')), self.bundle, self.evidence)
        with self.assertRaises(ValueError):
            validate_skill_review(self.review(self.item(category='视觉')), self.bundle, self.evidence)

    def test_positive_item_needs_no_issue(self):
        review = {'issues': [], 'designerCritiques': [
            self.item(direction='正向', issueId=None, title='筛选分组清晰')]}
        validate_skill_review(review, self.bundle, self.evidence)


if __name__ == '__main__':
    unittest.main()
