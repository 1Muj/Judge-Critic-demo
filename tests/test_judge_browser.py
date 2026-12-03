"""Exercise the supplied UI with the same controls used by the Judge executor."""
from pathlib import Path
import os
import sys
import unittest
from unittest.mock import MagicMock, patch
from contextlib import closing
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from judge_engine.browser import JS_CONTROLS, execute
from judge_engine.schemas import Action, Plan, Task
from judge_engine.pipeline import _action_signature, explore_one
from judge_engine.browser import local_site
from judge_engine.models import JudgeServiceUnavailable


def launch_options():
    """Prefer a locally installed Chrome, otherwise use Playwright's own Chromium."""
    executable = os.getenv('CHROMIUM_EXECUTABLE') or '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
    return {'executable_path': executable} if Path(executable).is_file() else {}


class BrowserRegressionTests(unittest.TestCase):
    def test_existing_ui_favorites_card_remains_clickable_after_tab_switch(self):
        from playwright.sync_api import sync_playwright
        source = Path(__file__).resolve().parents[1] / 'dist/assets/M1_S1-D1_claude-opus-5.5.html'
        if not source.is_file():
            self.skipTest('缺少样例页面 dist/assets/M6_S1-D1_claude-opus-5.5.html')
        with sync_playwright() as p, closing(p.chromium.launch(headless=True, **launch_options())) as browser:
            context = browser.new_context(viewport={'width': 1440, 'height': 900})
            context.route('https://**/*', lambda route: route.abort())
            page = context.new_page()
            page.goto(source.as_uri())
            def act(selector, kind='click', value='', amount=550):
                controls = page.evaluate(JS_CONTROLS)
                element_id = page.locator(selector).get_attribute('data-ui-judge-id') if selector else ''
                execute(page, context, Action(kind=kind, element_id=element_id or '', value=value, amount=amount), controls)
            act('#search-input', kind='fill', value='川味')
            act('[data-cuisine="川菜"]')
            act('[data-sort="distance"]')
            act('[data-sort="rating"]')
            act('#restaurant-list .favorite-btn')
            act(None, kind='wait', amount=3)
            self.assertTrue(page.locator('#restaurant-list .favorite-btn').get_attribute('class').find('favorited') >= 0)
            act('[data-page="favorites-page"]')
            controls = page.evaluate(JS_CONTROLS)
            ids = page.locator('[data-ui-judge-id]').evaluate_all('(nodes) => nodes.map(n => n.getAttribute("data-ui-judge-id"))')
            self.assertEqual(len(ids), len(set(ids)), 'Hidden home controls retained reused Judge IDs')
            card = page.locator('#favorites-list .restaurant-card').filter(has_text='川味传奇')
            self.assertEqual(card.count(), 1)
            card_id = card.get_attribute('data-ui-judge-id')
            self.assertIsNotNone(card_id)
            execute(page, context, Action(kind='click', element_id=card_id), controls)
            self.assertTrue(page.locator('#detail-page').is_visible())
            self.assertIn('川味传奇', page.locator('#detail-header').inner_text())
            self.assertTrue(page.locator('#menu-section').inner_text().strip())
            self.assertTrue(page.locator('#rating-dist').inner_text().strip())
            self.assertTrue(page.locator('#announcement-content').inner_text().strip())

    def test_explicit_wait_uses_requested_seconds(self):
        page = MagicMock()
        page.is_closed.return_value = False
        context = MagicMock(pages=[page])
        execute(page, context, Action(kind='wait', amount=3), [])
        self.assertEqual(page.wait_for_timeout.call_args_list[0].args, (3000,))

    def test_same_header_does_not_hide_changed_list_or_control_state(self):
        base = {'url': 'http://local/A', 'text': 'same header ' * 40, 'controls': [{'id': 'j0', 'checked': False}]}
        action = Action(kind='click', element_id='j0')
        self.assertNotEqual(_action_signature(base, action), _action_signature({**base, 'text': base['text'] + 'new results'}, action))
        self.assertNotEqual(_action_signature(base, action), _action_signature({**base, 'controls': [{'id': 'j0', 'checked': True}]}, action))
        self.assertEqual(_action_signature(base, action), _action_signature({**base, 'id': 'new snapshot id'}, action))

    def test_service_outage_stops_before_later_tasks_and_scoring(self):
        from playwright.sync_api import sync_playwright
        class OfflineModel:
            def __init__(self, fail_verification):
                self.calls = []
                self.fail_verification = fail_verification
            def ask(self, schema, instructions, content, **kwargs):
                self.calls.append(kwargs.get('stage'))
                if schema is Action and self.fail_verification:
                    return Action(kind='finish', reason='离线控制流测试')
                raise JudgeServiceUnavailable('离线测试：模拟接口连接中断')
        with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
            root = Path(tmp)
            (root / 'site/A').mkdir(parents=True)
            (root / 'site/A/index.html').write_text('<button>本地测试</button>')
            plan = Plan(app_summary='离线测试', tasks=[Task(id='T01', goal='第一项', expected=['观察按钮']), Task(id='T02', goal='第二项', expected=['观察按钮'])])
            with local_site(root / 'site') as origin, closing(p.chromium.launch(headless=True, **launch_options())) as browser, \
                 patch.dict(os.environ, {'UI_JUDGE_HARNESS': '0'}):
                for fail_verification in (False, True):
                    with self.subTest(fail_verification=fail_verification):
                        model = OfflineModel(fail_verification)
                        with self.assertRaises(JudgeServiceUnavailable):
                            explore_one(browser, origin, 'A', '离线测试', plan, model, root / str(fail_verification), lambda _: None)
                        self.assertTrue(all('T01' in stage for stage in model.calls))
                        self.assertEqual(len(model.calls), 2 if fail_verification else 1)


if __name__ == '__main__':
    unittest.main()
