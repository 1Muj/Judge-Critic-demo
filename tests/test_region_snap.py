"""Model-estimated boxes are snapped onto measured page elements."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from region_snap import snap

ELEMENTS = [
    {'tag': 'header', 'cls': 'topbar', 'text': '惠邻生活 · 收货工作台 2026-11-23 星期一', 'x': 0, 'y': 0, 'w': 390, 'h': 88},
    {'tag': 'span', 'cls': 'tchip', 'text': '2026-11-23 星期一', 'x': 224, 'y': 12, 'w': 146, 'h': 46},
    {'tag': 'span', 'cls': 'uchip', 'text': '', 'x': 351, 'y': 66, 'w': 19, 'h': 10},
    {'tag': 'b', 'cls': '', 'text': '惠邻生活 · 收货工作台', 'x': 70, 'y': 22, 'w': 142, 'h': 44},
]
REGION = {'evidenceId': 'screenshot-mobile', 'x': 170, 'y': 36, 'width': 210, 'height': 88,
          'imageWidth': 390, 'imageHeight': 844, 'label': '顶栏日期/用户 chip 折行挤压'}


class RegionSnapTests(unittest.TestCase):
    def test_box_covers_every_named_object_not_the_whole_bar(self):
        new, info = snap(REGION, {'title': '移动端顶栏日期/用户 chip 折行挤压'}, ELEMENTS)
        self.assertEqual(info['reason'], 'snapped')
        self.assertLessEqual(new['x'], 224)
        self.assertLessEqual(new['y'], 12)
        self.assertGreaterEqual(new['x'] + new['width'], 370)
        self.assertGreaterEqual(new['y'] + new['height'], 76)
        self.assertGreater(new['x'], 100, '不应扩成整条顶栏')

    def test_no_trustworthy_match_keeps_the_original(self):
        far = dict(REGION, x=10, y=700, width=40, height=30, label='页脚链接')
        new, info = snap(far, {'title': '页脚链接颜色过浅'}, ELEMENTS)
        self.assertIsNone(new)


if __name__ == '__main__':
    unittest.main()
