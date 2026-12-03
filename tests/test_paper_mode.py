"""Paper mode: opt-in evidence additions that must not change the agents' structure."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from judge_engine import paper_mode


class SwitchTest(unittest.TestCase):
    def test_off_by_default(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('UI_REVIEW_PAPER_MODE', None)
            self.assertFalse(paper_mode.enabled())

    def test_on(self):
        with mock.patch.dict(os.environ, {'UI_REVIEW_PAPER_MODE': '1'}):
            self.assertTrue(paper_mode.enabled())


class CompactTest(unittest.TestCase):
    def test_small_kept_verbatim(self):
        data = {'desktop': {'Color': {'low_contrast': [{'outerHTML': '<b>x</b>', 'ratio': 2.1}]}}}
        self.assertEqual(json.loads(paper_mode.compact(data)), data)

    def test_large_drops_outerhtml_and_stays_valid_json(self):
        big = {'desktop': {'Label': {'x': [{'outerHTML': 'h' * 4000, 'selector': f's{i}'} for i in range(20)]}}}
        out = json.loads(paper_mode.compact(big, limit=2000))
        self.assertNotIn('outerHTML', json.dumps(out))
        self.assertEqual(out['desktop']['Label']['x'][0]['selector'], 's0')


class L2PromptTest(unittest.TestCase):
    def test_extras_reach_l2_prompt_and_default_is_unchanged(self):
        from judge_engine import pipeline
        from judge_engine.schemas import RUBRIC, L2Result

        seen = []

        class LLM:
            def ask(self, schema, instructions, content, stage=None, temperature=None):
                seen.append((instructions, content[0]['text']))
                return L2Result(scores=[{'dimension': d, 'score': 4, 'reason': 'r', 'evidence_ids': ['T01_S00']}
                                        for d in RUBRIC])

        with tempfile.TemporaryDirectory() as d:
            from PIL import Image
            shot = Path(d) / 's.png'
            Image.new('RGB', (10, 10)).save(shot)
            ex = {'task_results': [{'task': {'id': 'T01', 'goal': 'g', 'expected': ['e']}, 'actions': [],
                                    'verification': {'status': 'PASS', 'reason': 'ok', 'evidence_ids': []},
                                    'states': [{'id': 'T01_S00', 'screenshot': str(shot), 'url': 'u', 'text': 't', 'errors': []}]}],
                  'extras': [], 'states': []}
            pipeline.l2_judge(LLM(), 'p', ex, '<html></html>')
            pipeline.l2_judge(LLM(), 'p', ex, '<html></html>', extra_instructions='RULES-X', extra_evidence='MEASURE-Y')
        (ins0, txt0), (ins1, txt1) = seen
        self.assertNotIn('RULES-X', ins0)
        self.assertNotIn('MEASURE-Y', txt0)
        self.assertTrue(ins1.endswith('RULES-X'))
        self.assertIn('MEASURE-Y', txt1)
        self.assertEqual(ins1[:-len('RULES-X')], ins0)  # only appended, nothing else changed


class CriticToolTest(unittest.TestCase):
    def test_read_and_index_measurement(self):
        from critic_harness import CriticHarness
        evidence = [{'id': 'requirement', 'kind': 'requirement', 'content': 'r'},
                    {'id': 'measure-dom', 'kind': 'measurement', 'content': '{"desktop":{}}'}]
        h = CriticHarness(lambda *a, **k: None, {'inputId': 'x'}, evidence, {})
        got = h._tool_read({'id': 'measure-dom'})
        self.assertEqual(got['type'], 'measurement')
        self.assertEqual(got['content'], '{"desktop":{}}')
        self.assertIn('measure-dom', h.touched)  # counts as evidence actually read
        rows = {r['id']: r for r in h._index_rows()}
        self.assertEqual(rows['measure-dom']['type'], 'dom-measurement')

    def test_measurement_is_a_valid_reference(self):
        from review_contract import validate_review
        evidence = [{'id': 'requirement', 'kind': 'requirement', 'content': 'r'},
                    {'id': 'measure-dom', 'kind': 'measurement', 'content': '{}'}]
        dims = ['S1', 'S2', 'S3', 'S4', 'S5', 'D1', 'D2', 'D3', 'D4', 'D5']
        raw = {'schemaVersion': 'critic-review/1.0',
               'scores': [{'dimensionId': d, 'score': None, 'rationale': '待评估', 'evidenceIds': []} for d in dims],
               'issues': [{'id': 'i1', 'dimensionId': 'S3', 'title': 't', 'evidence': 'e', 'impact': 'i', 'fix': 'f',
                           'severityRationale': 's', 'impactSeverity': '轻微', 'evidenceIds': ['measure-dom']}]}
        validate_review(raw, evidence)


class BridgeTest(unittest.TestCase):
    def test_bridge_adds_measurement_only_when_file_exists(self):
        import judge_demo_adapter as adapter
        src = Path(adapter.__file__).read_text(encoding='utf-8')
        self.assertIn("root / 'measurements.json'", src)
        self.assertIn("'kind': 'measurement'", src)


class ServerPromptTest(unittest.TestCase):
    def test_rules_only_with_measurement(self):
        src = (Path(__file__).resolve().parent.parent / 'server.py').read_text(encoding='utf-8')
        self.assertIn("e.get('kind') == 'measurement'", src)


if __name__ == '__main__':
    unittest.main()


# ---- parallel exploration (spawned processes; workers must be module-level) ----

def _ok_worker(base_url, ui_name, prompt, plan_json, model, log_path, out_dir, external, html_source):
    import time as _t
    tid = plan_json['tasks'][0]['id']
    _t.sleep(0.3)
    st = {'id': f'{tid}_S00', 'screenshot': f'{out_dir}/x.png'}
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    (Path(out_dir) / 'exploration.json').write_text(json.dumps({
        'task_results': [{'task': plan_json['tasks'][0], 'states': [st], 'actions': [], 'verification': {'status': 'PASS'}}],
        'states': [st], 'extras': [{'id': f'{tid}_DESKTOP'}], 'actions': [{'task_id': tid}]}))


def _hang_worker(base_url, ui_name, prompt, plan_json, model, log_path, out_dir, external, html_source):
    import time as _t
    if plan_json['tasks'][0]['id'] == 'T02':
        _t.sleep(600)
    _ok_worker(base_url, ui_name, prompt, plan_json, model, log_path, out_dir, external, html_source)


def _crash_worker(*args):
    raise SystemExit(3)


def _mixed_worker(*args):
    if args[3]['tasks'][0]['id'] == 'T02':
        raise SystemExit(3)
    _ok_worker(*args)


class ParallelExploreTest(unittest.TestCase):
    def _plan(self, n):
        from judge_engine.schemas import Plan, Task
        return Plan(app_summary='a', tasks=[Task(id=f'T0{i}', goal=f'g{i}', expected=['e']) for i in range(1, n + 1)])

    def _run(self, worker, n=4, seconds='60'):
        llm = mock.Mock(model='m', log_path=None)
        msgs = []
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {'UI_REVIEW_PAPER_TASK_SECONDS': seconds}):
            s = paper_mode.explore_parallel('http://127.0.0.1:1', 'A', 'p', self._plan(n), llm, Path(d),
                                            msgs.append, False, '', _worker=worker)
            if not s.get('serial'):  # the serial-fallback stub writes nothing
                self.assertTrue((Path(d) / 'exploration.json').is_file())
        return s, msgs

    def test_order_and_merge(self):
        s, msgs = self._run(_ok_worker)
        self.assertEqual([r['task']['id'] for r in s['task_results']], ['T01', 'T02', 'T03', 'T04'])
        self.assertEqual(s['extras'], [{'id': 'T01_DESKTOP'}])
        self.assertEqual(len([m for m in msgs if '测试任务' in m]), 4)

    def test_hung_task_is_terminated_and_unverified(self):
        import time
        t0 = time.monotonic()
        s, _ = self._run(_hang_worker, n=3, seconds='4')
        self.assertLess(time.monotonic() - t0, 30)
        status = {r['task']['id']: r['verification']['status'] for r in s['task_results']}
        self.assertEqual(status, {'T01': 'PASS', 'T02': 'UNVERIFIED', 'T03': 'PASS'})
        self.assertIn('不视为UI缺陷', s['task_results'][1]['verification']['reason'])

    def test_one_crashed_task_is_unverified(self):
        def mixed(*args):
            return (_crash_worker if args[3]['tasks'][0]['id'] == 'T02' else _ok_worker)(*args)
        s, _ = self._run(_mixed_worker, n=3)
        status = {r['task']['id']: r['verification']['status'] for r in s['task_results']}
        self.assertEqual(status, {'T01': 'PASS', 'T02': 'UNVERIFIED', 'T03': 'PASS'})

    def test_all_crashed_falls_back_to_serial(self):
        from judge_engine import pipeline
        calls = []

        def serial(browser, base, ui, prompt, plan, llm, out, progress, external, html_source):
            calls.append([t.id for t in plan.tasks])
            return {'task_results': [], 'states': [], 'extras': [], 'actions': [], 'serial': True}

        class NoBrowser:
            def __enter__(self): return None
            def __exit__(self, *a): return False
        with mock.patch.object(pipeline, 'explore_one', serial), \
             mock.patch('judge_engine.browser.chromium', lambda: NoBrowser()):
            s, msgs = self._run(_crash_worker, n=2)
        self.assertTrue(s.get('serial'))
        self.assertEqual(calls, [['T01', 'T02']])
        self.assertTrue(any('改用原串行探索' in m for m in msgs))


class ScriptMainTest(unittest.TestCase):
    """Spawned workers must not re-run the calling script (run_case.py is a script)."""

    def test_called_from_a_script(self):
        import subprocess, sys
        root = Path(__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory() as d:
            marker = Path(d) / 'script-ran-again'
            script = Path(d) / 'caller.py'
            script.write_text(f'''
import sys, json
from pathlib import Path
from unittest import mock
sys.path.insert(0, {str(root)!r}); sys.path.insert(0, {str(root / 'tests')!r})
m = Path({str(marker)!r})
if m.exists(): m.write_text('twice')     # a child re-executed this script
m.write_text('once')
from judge_engine import paper_mode
from judge_engine.schemas import Plan, Task
from test_paper_mode import _ok_worker
plan = Plan(app_summary='a', tasks=[Task(id='T01', goal='g', expected=['e']), Task(id='T02', goal='g', expected=['e'])])
s = paper_mode.explore_parallel('http://127.0.0.1:1', 'A', 'p', plan, mock.Mock(model='m', log_path=None),
                                Path({d!r}) / 'out', lambda _m: None, False, '', _worker=_ok_worker)
print(json.dumps([r['verification']['status'] for r in s['task_results']]))
''')
            out = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=120)
            self.assertEqual(out.returncode, 0, out.stderr[-1500:])
            self.assertEqual(json.loads(out.stdout.strip().splitlines()[-1]), ['PASS', 'PASS'])
            self.assertEqual(marker.read_text(), 'once')


class SummaryTest(unittest.TestCase):
    M = {'desktop': {
        'Color': {'low_contrast': [{'selector': f'div.c{i}', 'text': '已签收', 'ratio': 2.27, 'count': 8,
                                    'outerHTML': '<div>' + 'x' * 500} for i in range(12)], 'low_contrast_total': 62},
        'Style': {'form_controls': 15, 'native_unstyled': 9, 'native_ratio': 0.6},
        'Clickable': {'under_44px': [{'selector': 'button', 'size': [59, 35], 'outerHTML': 'y' * 400}],
                      'overlapping': []},
        'Platform': {'horizontal_overflow': False, 'beyond_viewport': ['div.nav-item'], 'clipped_text': []},
        'Label': {'image_placeholders': [{'selector': 'div.cover'}]}, 'Text': {}, 'Spacing': {},
        'running_animations': []},
        'mobile': {'error': 'boom'}}

    def test_keeps_cited_findings_and_drops_html(self):
        s = paper_mode.summary(self.M)
        d = json.loads(s)
        self.assertNotIn('outerHTML', s)
        self.assertEqual(d['desktop']['native_controls'], '9/15 (ratio 0.6)')
        self.assertIn('2.27:1', d['desktop']['low_contrast'][0])
        self.assertEqual(d['desktop']['beyond_viewport'], ['div.nav-item'])
        self.assertEqual(d['desktop']['image_placeholders'], ['div.cover'])
        self.assertNotIn('horizontal_overflow', d['desktop'])  # passing values are omitted
        self.assertIn('error', d['mobile'])

    def test_respects_limit_with_valid_json(self):
        s = paper_mode.summary(self.M, limit=300)
        json.loads(s)
        self.assertLessEqual(len(s), 400)

    def test_bridge_uses_summary(self):
        import judge_demo_adapter as adapter
        self.assertIn('paper_mode.summary(', Path(adapter.__file__).read_text(encoding='utf-8'))
