"""Same-label entry consistency: catches "only the first one works" without false alarms."""
import os
import shutil
import tempfile
import unittest
from pathlib import Path

CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
if Path(CHROME).is_file():
    os.environ.setdefault('CHROMIUM_EXECUTABLE', CHROME)

from judge_engine import entry_check

PAGES = {
    # compare table: 1st navigates, 2nd/3rd alert their own label (the M2 pattern)
    'mixed': '''<div id=listPage><h1>列表</h1>
      <table><tr><td><button onclick="show('detailPage')">查看详情</button></td>
      <td><button onclick="alert('查看详情')">查看详情</button></td>
      <td><button onclick="alert('查看详情')">查看详情</button></td></tr></table></div>
      <div id=detailPage style=display:none><h1>详情</h1></div>
      <script>function show(id){document.getElementById('listPage').style.display='none';
      document.getElementById(id).style.display='block'}</script>''',
    # every item calls the same handler and never says which item
    'no_object': '''<div id=listPage><ul>
      <li>A <button onclick="show()">查看详情</button></li><li>B <button onclick="show()">查看详情</button></li>
      <li>C <button onclick="show()">查看详情</button></li></ul></div>
      <div id=detailPage style=display:none>详情</div>
      <script>function show(){listPage.style.display='none';detailPage.style.display='block'}</script>''',
    # correct: each item passes its id
    'ok': '''<div id=listPage><ul>
      <li>A <button onclick="show(1)">查看详情</button></li><li>B <button onclick="show(2)">查看详情</button></li>
      <li>C <button onclick="show(3)">查看详情</button></li></ul></div>
      <div id=detailPage style=display:none><span id=t></span></div>
      <script>function show(i){t.textContent='item '+i;listPage.style.display='none';detailPage.style.display='block'}</script>''',
    # all placeholders
    'todo': '''<div id=homePage><button onclick="alert('功能开发中')">导出</button>
      <button onclick="alert('功能开发中')">导出</button></div>''',
}


class EntryCheckTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from judge_engine.browser import chromium, local_site
        cls.results = {}
        with chromium() as browser:
            for name, body in PAGES.items():
                d = Path(tempfile.mkdtemp())
                (d / 'index.html').write_text('<meta charset=utf-8>' + body, encoding='utf-8')
                with local_site(d) as url:
                    ctx = browser.new_context()
                    page = ctx.new_page()
                    page.goto(url + '/index.html')
                    cls.results[name] = entry_check.check(page)
                    ctx.close()
                shutil.rmtree(d)

    def test_mixed_group_is_inconsistent_with_per_member_detail(self):
        r = self.results['mixed']
        self.assertEqual(len(r), 1)
        self.assertTrue(r[0]['finding'][0].startswith('inconsistent'))
        runtime = [m['runtime'] for m in r[0]['members']]
        self.assertEqual(runtime, ['view-changed', 'dialog-only', 'dialog-only'])
        self.assertEqual(r[0]['members'][1]['dialog'], '查看详情')

    def test_same_handler_without_object_is_flagged(self):
        r = self.results['no_object']
        self.assertEqual(len(r), 1)
        self.assertTrue(any(f.startswith('no-object') for f in r[0]['finding']))

    def test_correct_implementation_has_no_finding(self):
        self.assertEqual(self.results['ok'], [])

    def test_all_placeholder_group(self):
        r = self.results['todo']
        self.assertEqual(len(r), 1)
        self.assertTrue(r[0]['finding'][0].startswith('placeholder'))

    def test_summary_lines(self):
        lines = entry_check.summarize(self.results['mixed'])
        self.assertEqual(len(lines), 1)
        self.assertIn('inconsistent', lines[0])
        self.assertIn('alert「查看详情」', lines[0])


class SampleTest(unittest.TestCase):
    def test_distinct_variants_survive_sampling(self):
        members = [{'idx': i, 'view': 'list', 'onclick': 'go()'} for i in range(10)] + \
                  [{'idx': 10, 'view': 'list', 'onclick': "alert('x')"}]
        picked = entry_check._sample(members, 4)
        self.assertIn(10, [m['idx'] for m in picked])
        self.assertLessEqual(len(picked), 4)


if __name__ == '__main__':
    unittest.main()


class CriticSurfacingTest(unittest.TestCase):
    def test_entry_findings_shown_on_first_turn_only(self):
        import json
        from critic_harness import CriticHarness
        content = json.dumps({'desktop': {'same_label_entries': ['「查看详情」@comparePage ×3：inconsistent — ...']}},
                             ensure_ascii=False)
        ev = [{'id': 'requirement', 'kind': 'requirement', 'content': 'r'},
              {'id': 'measure-dom', 'kind': 'measurement', 'content': content}]
        h = CriticHarness(lambda *a, **k: None, {'inputId': 'x'}, ev, {'scores': []})
        first = ' '.join(p.get('text', '') for p in h._turn_content())
        self.assertIn('同名入口实测', first)
        self.assertIn('inconsistent', first)
        h.transcript.append({'turn': 1, 'thought': '', 'calls': []})
        later = ' '.join(p.get('text', '') for p in h._turn_content())
        self.assertNotIn('同名入口实测', later)

    def test_no_section_without_entries(self):
        from critic_harness import CriticHarness
        ev = [{'id': 'requirement', 'kind': 'requirement', 'content': 'r'},
              {'id': 'measure-dom', 'kind': 'measurement', 'content': '{"desktop": {}}'}]
        h = CriticHarness(lambda *a, **k: None, {'inputId': 'x'}, ev, {'scores': []})
        self.assertNotIn('同名入口实测', ' '.join(p.get('text', '') for p in h._turn_content()))
