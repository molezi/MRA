import json
from pathlib import Path
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'agent'))
from decisive_vision import (resource_at_ship, flagship_status, enemy_flag,
                             normalize, should_pursue, resize, templates, resource_icon_score, match, components)
from synthetic_screens import screens, resource_samples


class PursuitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.images = screens()

    def test_neighbor_resources_are_not_current_resources(self):
        value, detail = resource_at_ship(self.images['map'])
        self.assertIs(value, False, detail)

    def test_resource_icons_at_multiple_scales(self):
        for name,image in resource_samples().items():
            self.assertGreaterEqual(resource_icon_score(image),.78,name)

    def test_uniform_image_is_not_a_template_match(self):
        frame=np.full((40,40,3),100,dtype=np.uint8)
        self.assertLess(match(frame,templates()['resource_box'])[0],.1)

    def test_resource_icon_next_to_current_ship(self):
        for kind in ('resource_box', 'resource_crate'):
            # Controlled positive fixture: icon in the current ship's own label area.
            image = self.images['map'].copy()
            image[62:78, 273:289] = resize(templates()[kind], 16, 16)
            self.assertIs(resource_at_ship(image)[0], True, kind)

    def test_enemy_flag_alive_and_own_flag_excluded(self):
        flag = enemy_flag(self.images['alive'])
        self.assertIsNotNone(flag)
        self.assertEqual(flagship_status(self.images['alive'], None), 'alive')
        self.assertIsNone(enemy_flag(self.images['sunk']))
        self.assertEqual(flagship_status(self.images['sunk'], flag), 'sunk')

    def test_no_prebattle_memory_required_but_dialog_is_required(self):
        self.assertEqual(flagship_status(self.images['sunk'], None), 'sunk')
        self.assertEqual(flagship_status(self.images['sunk'], [470, 180, 12, 14]), 'sunk')
        self.assertEqual(flagship_status(self.images['map'], [500, 320, 12, 14]), 'unknown')
        self.assertIsNone(normalize(None))
        self.assertIsNone(resource_at_ship(np.zeros((300, 100, 3), np.uint8))[0])

    def test_top_row_map_roi_is_clipped_not_rejected(self):
        image = self.images['map'].copy()
        image[:-57] = image[57:]
        image[-57:] = 0
        value, detail = resource_at_ship(image)
        self.assertIs(value, False, detail)
        image[5:21, 273:289] = resize(templates()['resource_box'], 16, 16)
        self.assertIs(resource_at_ship(image)[0], True)

    def test_flags_only_in_enemy_half_outside_dialog(self):
        flag = resize(templates()['flag'], 14, 16)
        for x,y,expected in [(150,320,'sunk'), (220,238,'sunk'),
                              (395,115,'sunk'), (365,320,'alive'), (550,290,'alive')]:
            image = self.images['sunk'].copy()
            image[y:y+16, x:x+14] = flag
            self.assertEqual(flagship_status(image), expected, (x,y))

    def test_decision_table(self):
        self.assertTrue(should_pursue(True, False, ['sunk', 'sunk']))
        self.assertTrue(should_pursue(False, True, ['sunk', 'sunk']))
        self.assertTrue(should_pursue(False, False, ['alive']))
        self.assertFalse(should_pursue(False, False, ['sunk', 'sunk']))
        for state in ([], ['sunk'], ['sunk', 'unknown'], ['unknown'], ['sunk', 'alive']):
            self.assertTrue(should_pursue(False, False, state))
        self.assertTrue(should_pursue(None, False, ['sunk', 'sunk']))

    def test_scaled_screens(self):
        for width, height in [(1280,720), (1120,630)]:
            self.assertEqual(flagship_status(resize(self.images['alive'], width, height), None), 'alive')

    def test_scenes_without_enemy_flag(self):
        for value in (30,65,100):
            image=self.images['sunk'].copy()
            image[275:310,500:600]=[value,value+10,10]
            self.assertEqual(flagship_status(image),'sunk')

    def test_gray_flag_shape_is_not_a_red_enemy_flag(self):
        image = self.images['sunk'].copy()
        flag = resize(templates()['flag'], 14, 16)
        gray = np.repeat(flag.mean(axis=2, keepdims=True), 3, axis=2).astype(np.uint8)
        image[320:336, 500:514] = gray
        self.assertEqual(flagship_status(image), 'sunk')

    def test_option_default_and_all_boss_routes(self):
        data = json.loads((ROOT/'assets/resource/tasks/决战.json').read_text('utf-8'))
        option = data['option']['决战追击策略']
        self.assertEqual(option['cases'][0]['pipeline_override'], {})
        overrides = option['cases'][1]['pipeline_override']
        base = json.loads((ROOT/'assets/resource/pipeline/決戰.json').read_text('utf-8'))
        for name, node in base.items():
            if name.startswith('决战开始出征'):
                param = overrides[name]['action']['param']['custom_action_param']
                self.assertEqual(param['boss'], 'BOSS' in name)
                self.assertEqual(overrides[name]['next'], node['next'])
            if name.startswith('决战阵型'):
                self.assertEqual(overrides[name]['next'], node['next'])

    def test_components_matches_pixel_bfs(self):
        def reference_bfs(mask):
            remaining = set(zip(*np.where(mask)))
            out = set()
            while remaining:
                first = remaining.pop()
                stack, points = [first], [first]
                while stack:
                    y, x = stack.pop()
                    for pt in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                        if pt in remaining:
                            remaining.remove(pt)
                            stack.append(pt)
                            points.append(pt)
                ys, xs = zip(*points)
                out.add((int(min(xs)), int(min(ys)), int(max(xs) - min(xs) + 1),
                         int(max(ys) - min(ys) + 1), len(points)))
            return out

        mask = np.zeros((20, 24), dtype=bool)
        # U-shape (merges two branches at bottom)
        mask[2:8, 2:4] = True
        mask[2:8, 7:9] = True
        mask[7:9, 2:9] = True
        # Hollow ring
        mask[11:18, 12:20] = True
        mask[13:16, 14:18] = False
        # Diagonal-only pixels (must remain separate in 4-connectivity)
        mask[0, 20] = True
        mask[1, 21] = True
        mask[2, 22] = True
        # Full-width row
        mask[19, :] = True

        self.assertEqual(set(components(mask)), reference_bfs(mask))
        self.assertEqual(list(components(np.zeros((5, 5), dtype=bool))), [])


if __name__ == '__main__':
    unittest.main()
