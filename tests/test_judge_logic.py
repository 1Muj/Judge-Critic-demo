"""Offline regressions for rubric alignment, evidence gates and exploration limits."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pydantic import ValidationError
from review_contract import TAXONOMY, SCORE_TEXT, RUBRIC_VERSION
from judge_engine import pipeline as p
from judge_engine.browser import current_page, execute
from judge_engine.schemas import Action, L2Result, Plan, RUBRIC, Score, Task, Verification


def result_with(overrides=None):
    overrides = overrides or {}
    return L2Result(scores=[Score(dimension=name, reason='离线证据测试',
                                  **{'score': 4, **overrides.get(name, {})}) for name in RUBRIC])


def exploration(count=2, steps=2):
    tasks = []
    for n in range(count):
        tid = f'T{n+1:02d}'
        states = [{'id': f'{tid}_S{i:02d}', 'screenshot': f'{tid}_{i}.png',
                   'url': 'http://local/A', 'text': f'第{n}任务状态{i}', 'errors': []}
                  for i in range(steps+1)]
        actions = [{'before_id': states[i]['id'], 'after_id': states[i+1]['id'],
                    'outcome': 'ok', 'action': {'kind': 'click', 'reason': '验证反馈'}}
                   for i in range(steps)]
        tasks.append({'task': {'id': tid, 'goal': f'任务{n}', 'expected': ['可观察结果']},
                      'states': states, 'actions': actions,
                      'verification': {'status': 'UNVERIFIED', 'reason': '离线测试'}})
    return {'task_results': tasks, 'extras': [
        {'id': 'DESKTOP', 'kind': 'desktop_layout', 'screenshot': 'desktop.png'},
        {'id': 'MOBILE', 'kind': 'mobile_layout', 'screenshot': 'mobile.png'}]}


class RubricAndEvidenceTests(unittest.TestCase):
    def judge(self, ex, overrides):
        with patch.object(p, '_ask', return_value=result_with(overrides)) as ask, \
             patch.object(p, 'image_part', return_value={'type': 'image_url', 'image_url': {'url': 'offline'}}):
            output = p.l2_judge(None, '测试需求', ex)
        self.assertIn(json.dumps(SCORE_TEXT, ensure_ascii=False), ask.call_args.args[2])
        self.assertIn(json.dumps(TAXONOMY, ensure_ascii=False), ask.call_args.args[2])
        self.assertIn(RUBRIC_VERSION, ask.call_args.args[2])
        return {s['dimension']: s for s in output['scores']}, output

    def test_code_reference_does_not_count_as_runtime_evidence(self):
        overrides = {name: {'evidence_ids': ['html'], 'confidence': .9}
                     for name in ('元素语义', '操作中执行')}
        with patch.dict(os.environ, {'UI_REVIEW_EVIDENCE_PRIORITY': '1'}), \
             patch.object(p, '_ask', return_value=result_with(overrides)) as ask, \
             patch.object(p, 'image_part', return_value={'type': 'image_url'}):
            output = p.l2_judge(None, '测试需求', exploration(steps=0), '<button>查看</button>')
        scores = {s['dimension']: s for s in output['scores']}
        self.assertIn('无须点击', ask.call_args.args[2])
        self.assertEqual(scores['元素语义']['evidence_ids'], ['html'])
        self.assertEqual(scores['元素语义']['confidence'], .9)
        self.assertIn('没有引用实际执行操作后的结果', scores['操作中执行']['reason'])
        self.assertLessEqual(scores['操作中执行']['confidence'], .3)

    def test_rubric_is_critics_actual_definitions(self):
        self.assertEqual(RUBRIC, {d['name']: d['description'] for d in TAXONOMY})

    def test_null_optional_highlight_does_not_retry_but_cannot_justify_five(self):
        self.assertEqual(Score(dimension='元素样式', score=4, reason='测试', highlight=None).highlight, '')
        scores, output = self.judge(exploration(), {
            '元素样式': {'score': 5, 'highlight': None, 'evidence_ids': ['DESKTOP']}})
        self.assertEqual(scores['元素样式']['score'], 4)
        audit = [a for a in output['evidence_audit'] if a['dimension'] == '元素样式']
        self.assertEqual(audit[0]['original_score'], 5)
        self.assertEqual(audit[0]['final_score'], 4)
        self.assertIn('亮点', audit[0]['reason'])

    def test_invalid_dimension_sets_and_noninteger_scores_are_rejected(self):
        good = result_with().model_dump()
        for scores in (good['scores'][:-1], good['scores'][:-1] + [good['scores'][0]]):
            with self.assertRaises(ValidationError):
                L2Result(scores=scores)
        for score in (True, 4.0, '4', 0, 6):
            with self.assertRaises(ValidationError):
                Score(dimension='需求符合', score=score, reason='测试')
        with self.assertRaises(ValidationError):
            Score(dimension='测试', score=4, reason='  ')
        with self.assertRaises(ValidationError):
            Score(dimension='测试', reason='缺少分数')
        with self.assertRaises(ValidationError):
            Score(dimension='测试', score=None, reason='空分不再允许')
        with self.assertRaises(ValidationError):
            Score(dimension='测试', score=4, applicable=False, reason='不适用不再允许')
        with self.assertRaises(ValidationError):
            Task(id='T01', goal='测试', expected=[])

    def test_invalid_reference_keeps_the_score_but_lowers_confidence(self):
        name = next(iter(RUBRIC))
        scores, output = self.judge(exploration(), {name: {'score': 1, 'evidence_ids': ['invented']}})
        self.assertEqual(scores[name]['score'], 1)
        self.assertTrue(scores[name]['applicable'])
        self.assertLessEqual(scores[name]['confidence'], 0.3)
        self.assertIn('证据局限', scores[name]['reason'])
        audit = [a for a in output['evidence_audit'] if a['dimension'] == name]
        self.assertEqual(audit[0]['original_score'], 1)
        self.assertEqual(audit[0]['final_score'], 1)

    def test_visual_and_operation_gates_and_static_animation(self):
        scores, output = self.judge(exploration(count=8), {
            '元素样式': {'score': 4, 'evidence_ids': ['T01_S00']},
            '页面布局': {'score': 4, 'evidence_ids': ['DESKTOP']},
            '操作中执行': {'score': 4, 'evidence_ids': ['T01_S00']},
            '动画效果': {'score': 4, 'evidence_ids': ['T01_S02']},
        })
        audited = {a['dimension'] for a in output['evidence_audit']}
        for name in ('元素样式', '页面布局', '操作中执行', '动画效果'):
            self.assertEqual(scores[name]['score'], 4, name)
            self.assertLessEqual(scores[name]['confidence'], 0.3, name)
            self.assertIn(name, audited)

    def test_supported_scores_are_preserved_and_every_dimension_is_scored(self):
        scores, _ = self.judge(exploration(), {
            '页面布局': {'score': 4, 'evidence_ids': ['DESKTOP', 'MOBILE']},
            '操作后反馈': {'score': 5, 'evidence_ids': ['T01_S02'], 'highlight': '撤销结果可见'},
        })
        self.assertEqual(scores['页面布局']['score'], 4)
        self.assertEqual(scores['操作后反馈']['score'], 5)
        for name, item in scores.items():
            self.assertIsInstance(item['score'], int, name)
            self.assertTrue(item['applicable'], name)

    def test_failed_or_omitted_action_is_not_execution_evidence(self):
        ex = exploration()
        ex['task_results'][0]['actions'][-1]['outcome'] = 'error'
        scores, output = self.judge(ex, {'操作后反馈': {'score': 1, 'evidence_ids': ['T01_S02']}})
        self.assertEqual(scores['操作后反馈']['score'], 1)
        self.assertLessEqual(scores['操作后反馈']['confidence'], 0.3)
        self.assertIn('操作后反馈', {a['dimension'] for a in output['evidence_audit']})

    def test_five_requires_a_design_highlight(self):
        scores, _ = self.judge(exploration(), {'页面布局': {'score': 5, 'evidence_ids': ['DESKTOP', 'MOBILE']}})
        self.assertEqual(scores['页面布局']['score'], 4)

    def test_repeated_invalid_output_falls_back_instead_of_failing(self):
        from judge_engine.models import ModelOutputInvalid
        names = list(RUBRIC)
        rows = [{'dimension': n, 'applicable': True, 'score': 4, 'reason': '有效', 'evidence_ids': [],
                 'confidence': 0.8} for n in names]
        rows[0]['score'] = None
        del rows[1]['score']
        body = json.dumps({'scores': rows, 'summary': '概述'}, ensure_ascii=False)
        with patch.object(p, '_ask', side_effect=ModelOutputInvalid('空分', body)), \
             patch.object(p, 'image_part', return_value={'type': 'image_url', 'image_url': {'url': 'offline'}}):
            output = p.l2_judge(None, '测试需求', exploration())
        scores = {s['dimension']: s for s in output['scores']}
        self.assertEqual(len(scores), 10)
        for name, item in scores.items():
            self.assertIsInstance(item['score'], int, name)
        self.assertEqual(scores[names[0]]['score'], 3)
        self.assertEqual(scores[names[0]]['confidence'], 0)
        self.assertEqual(scores[names[1]]['score'], 3)
        self.assertEqual(scores[names[2]]['score'], 4)
        audited = {a['dimension'] for a in output['evidence_audit']}
        self.assertTrue({names[0], names[1]} <= audited)

    def test_unparseable_invalid_output_still_yields_ten_scores(self):
        from judge_engine.models import ModelOutputInvalid
        with patch.object(p, '_ask', side_effect=ModelOutputInvalid('坏输出', 'not json')), \
             patch.object(p, 'image_part', return_value={'type': 'image_url', 'image_url': {'url': 'offline'}}):
            output = p.l2_judge(None, '测试需求', exploration())
        self.assertEqual(len(output['scores']), 10)
        self.assertTrue(all(s['score'] == 3 and s['confidence'] == 0 for s in output['scores']))

    def test_summary_is_complete_json_and_retains_late_tasks_under_pressure(self):
        ex = exploration(count=8, steps=20)
        for task in ex['task_results']:
            for state in task['states']:
                state['text'] = '长文本' * 1000
        text = p._evidence_summary(ex, max_chars=26000)
        summary = json.loads(text)
        self.assertLessEqual(len(text), 26000)
        self.assertEqual(len(summary['tasks']), 8)
        self.assertEqual(summary['tasks'][-1]['states'][-1]['id'], 'T08_S20')
        self.assertTrue(any(t['omitted_actions'] > 0 for t in summary['tasks']))
        with self.assertRaisesRegex(ValueError, '未截断 JSON'):
            p._evidence_summary(ex, max_chars=50)

    def test_image_selection_reaches_late_tasks_and_deduplicates_bytes(self):
        ex = exploration(count=9)
        ids = [s['id'] for s in p.select_evidence(ex, limit=5)]
        self.assertIn('T09_S02', ids)
        ex['extras'] = []
        with tempfile.TemporaryDirectory() as tmp:
            for task in ex['task_results']:
                for state in task['states']:
                    state['screenshot'] = str(Path(tmp) / (state['id'] + '.png'))
                    Path(state['screenshot']).write_bytes(b'same initial' if state['id'].endswith('00') else state['id'].encode())
            chosen = p.select_evidence(ex, limit=30)
            self.assertEqual(sum(s['id'].endswith('00') for s in chosen), 1)


class ExplorationControlTests(unittest.TestCase):
    def test_plan_ids_are_unique_canonical_and_primary_first(self):
        plan = Plan(app_summary='测试', tasks=[
            Task(id='T02', goal='补充', expected=['结果']),
            Task(id='T02', goal='主要', priority='primary', expected=['结果']),
            Task(id='../bad', goal='第三项', expected=['结果'])])
        with patch.object(p, '_ask', return_value=plan):
            output = p.plan_ui(None, '需求')
        self.assertEqual([t.id for t in output.tasks], ['T01', 'T02', 'T03'])
        self.assertEqual(output.tasks[0].goal, '主要')

    def test_unreferenced_pass_and_fail_are_unverified(self):
        state = {'id': 'S0', 'url': 'local', 'text': '测试', 'errors': [], 'screenshot': 'offline.png'}
        for status in ('PASS', 'FAIL'):
            with patch.object(p, '_ask', return_value=Verification(status=status, reason='测试', evidence_ids=['fake'])), \
                 patch.object(p, 'image_part', return_value={}):
                output = p.verify_task(None, Task(id='T01', goal='测试', expected=['结果']), [state], [], [], 'test')
            self.assertEqual(output['status'], 'UNVERIFIED')

    def test_limits_stop_changing_states_and_skip_unexecuted_tasks(self):
        plan = Plan(app_summary='测试', tasks=[Task(id=f'T0{i}', goal='测试', expected=['结果']) for i in (1, 2, 3)])
        ctx = MagicMock()
        def observe(page, folder, eid, errors):
            return {'id': eid, 'url': 'local', 'text': eid, 'aria': '', 'controls': [],
                    'screenshot': str(folder / (eid + '.png')), 'errors': []}
        with tempfile.TemporaryDirectory() as tmp, \
             patch.dict(os.environ, {'UI_JUDGE_MAX_TASK_ACTIONS': '2', 'UI_JUDGE_MAX_UI_ACTIONS': '3',
                                     'UI_JUDGE_HARNESS': '0'}), \
             patch.object(p, 'context_for', return_value=ctx) as contexts, \
             patch.object(p, 'observe', side_effect=observe), patch.object(p, 'watch_errors'), \
             patch.object(p, 'decide_action', return_value=Action(kind='click')) as decide, \
             patch.object(p, 'execute', side_effect=lambda page, *_: page), \
             patch.object(p, 'verify_task') as verify:
            output = p.explore_one(None, 'http://local', 'A', '需求', plan, None, Path(tmp), lambda _: None)
        self.assertEqual(decide.call_count, 3)
        self.assertEqual(contexts.call_count, 2)
        verify.assert_not_called()
        self.assertEqual([len(t['actions']) for t in output['task_results']], [2, 1, 0])
        self.assertTrue(all(t['verification']['status'] == 'UNVERIFIED' for t in output['task_results']))

    def test_checkpoints_reject_old_versions_and_changed_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            checkpoint = p.RunCheckpoint(root, {'html_a': '<main>测试</main>'}, 'offline')
            with patch.dict(os.environ, {'UI_JUDGE_MAX_TASK_ACTIONS': '7'}):
                with self.assertRaisesRegex(RuntimeError, '配置'):
                    p.RunCheckpoint(root, {'html_a': '<main>测试</main>'}, 'offline')
            checkpoint.state['version'] = 4
            checkpoint._save()
            with self.assertRaisesRegex(RuntimeError, '版本不兼容'):
                p.RunCheckpoint(root, {'html_a': '<main>测试</main>'}, 'offline')

    def test_closed_popup_returns_to_open_main_page_before_wait(self):
        popup, main = MagicMock(), MagicMock()
        popup.is_closed.return_value = True
        main.is_closed.return_value = False
        ctx = MagicMock(pages=[main, popup])
        self.assertIs(current_page(ctx, popup), main)
        # A click can synchronously close its popup.
        popup.locator.return_value.count.return_value = 1
        self.assertIs(execute(popup, ctx, Action(kind='click', element_id='j0'), [{'id': 'j0'}]), main)
        popup.wait_for_timeout.assert_not_called()
        main.wait_for_timeout.assert_called_once_with(280)


if __name__ == '__main__':
    unittest.main()
