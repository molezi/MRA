"""Validate decisive-battle timing overrides (small-ROI OCR pursuit) without a connected game."""
import json
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1] / "assets" / "resource"


def read(relative):
    text = (ROOT / relative).read_text(encoding="utf-8")
    return json.loads(re.sub(r",(\s*[}\]])", r"\1", text))


def effective_roi(node):
    if "roi" in node:
        return node["roi"]
    reco = node.get("recognition")
    if isinstance(reco, dict):
        return reco.get("param", {}).get("roi")
    return None


def contains(outer, inner):
    ox, oy, ow, oh = outer
    ix, iy, iw, ih = inner
    return ox <= ix and oy <= iy and ox + ow >= ix + iw and oy + oh >= iy + ih


class DecisiveSpeedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = read("pipeline/決戰.json")
        cls.helpers = read("pipeline/決戰加速.json")
        cls.overrides = read("tasks/决战.json")["task"][0]["pipeline_override"]

    def test_pursuit_decision_is_unchanged(self):
        for name, node in self.base.items():
            if name == "决战追击" or name.startswith(("决战追击检查SS", "决战追击检查其他船")):
                effective = node | self.overrides.get(name, {})
                for key in ("next", "expected", "recognition", "action", "inverse"):
                    self.assertEqual(effective.get(key), node.get(key), (name, key))

    def test_all_eight_settlement_routes_keep_click_target_and_exits(self):
        names = [n for n in self.base if n.startswith("决战再点继续")]
        self.assertEqual(len(names), 8)
        for name in names:
            effective = self.base[name] | self.overrides[name]
            self.assertEqual(effective["action"], self.base[name]["action"])
            self.assertEqual(effective["next"], self.base[name]["next"])
            self.assertEqual(effective["next"][-1], name)
            self.assertEqual(effective["repeat"], 1)
            self.assertEqual(effective["post_wait_freezes"], 0)
            self.assertEqual(effective["post_delay"], 100)

    def test_pursuit_retry_is_bounded_and_cannot_change_choice(self):
        for choice, word in (("点击", "追击"), ("放弃", "放弃")):
            initial = self.base["决战追击" + choice] | self.overrides["决战追击" + choice]
            self.assertNotIn("roi", self.overrides["决战追击" + choice])
            gone_name = initial["next"][0]
            gone = self.helpers[gone_name]
            self.assertTrue(gone["inverse"])
            self.assertEqual(gone["recognition"]["type"], "OCR")
            self.assertEqual(set(gone["recognition"]["param"]["expected"]), {"追击", "放弃"})
            self.assertNotIn("next", gone)
            self.assertEqual(initial["on_error"][0], gone_name)
            retry = self.helpers[initial["on_error"][1]]
            self.assertEqual(retry["recognition"]["type"], "OCR")
            self.assertEqual(retry["recognition"]["param"]["expected"], [word])
            self.assertEqual(retry["recognition"]["param"]["roi"],
                             self.base["决战追击" + choice]["recognition"]["param"]["roi"])
            self.assertEqual(retry["next"], [gone_name])
            self.assertEqual(retry["on_error"], ["任务出错"])
            self.assertLessEqual(initial["timeout"], 2000)
            self.assertLessEqual(retry["timeout"], 2000)

    def test_regions_contain_observed_buttons(self):
        button_samples = {
            "决战开始出征": [1021, 646, 200, 50],
            "决战开始战斗": [1064, 647, 182, 45],
        }
        for name, box in button_samples.items():
            roi = effective_roi(self.base[name] | self.overrides[name])
            self.assertIsNotNone(roi, name)
            self.assertTrue(contains(roi, box), (name, roi, box))

        # Close-check OCR ROI must contain both pursuit and abandon small OCR ROIs.
        pursuit_roi = effective_roi(self.base["决战追击点击"])
        abandon_roi = effective_roi(self.base["决战追击放弃"])
        for gone_name in ("决战快速点击窗口已关闭", "决战快速放弃窗口已关闭"):
            gone_roi = effective_roi(self.helpers[gone_name])
            self.assertTrue(contains(gone_roi, pursuit_roi), (gone_name, gone_roi, pursuit_roi))
            self.assertTrue(contains(gone_roi, abandon_roi), (gone_name, gone_roi, abandon_roi))

    def test_scope_and_references(self):
        nodes = {}
        for path in (ROOT / "pipeline").glob("*.json"):
            nodes.update(read(f"pipeline/{path.name}"))
        self.assertTrue(set(self.overrides) <= set(nodes))
        for name, node in (self.helpers | self.overrides).items():
            for field in ("next", "on_error"):
                for target in node.get(field, []):
                    bare = target.removeprefix("[JumpBack]").removeprefix("[Anchor]")
                    self.assertIn(bare, nodes, (name, target))
        self.assertFalse(any("大破" in n or "修理" in n for n in self.overrides))
        for path in (ROOT / "tasks").glob("*.json"):
            if path.name != "决战.json":
                text = path.read_text(encoding="utf-8")
                self.assertFalse(any(name in text for name in self.helpers))

    def test_experience_purchase_keeps_budget_and_level_checks(self):
        checks = ["决战检测经验将满", "决战检测拥有点数", "决战检测等级小于9", "决战检测等级"]
        buys = ["决战购买经验值", "使用紫貂技能后购买经验", "使用紫貂技能后购买经验1"]
        for name in checks + buys:
            effective = self.base[name] | self.overrides[name]
            for field in ("recognition", "expected", "roi", "action", "next", "inverse"):
                self.assertEqual(effective.get(field), self.base[name].get(field), (name, field))
            self.assertEqual(effective["post_wait_freezes"], 0)
        for name in buys:
            self.assertEqual(self.overrides[name]["repeat"], 1)
            self.assertGreaterEqual(self.overrides[name]["post_delay"], 250)

    def test_reward_click_uses_its_own_clear_confirmation(self):
        for suffix in ("", "2", "3", "4"):
            name = "决战奖励舰船" + suffix
            target = "决战再次确认通关" + suffix
            self.assertEqual(self.base[name]["target"], target)
            self.assertIn(name, self.base[target]["next"])

    def test_stage1_entry_handles_resumed_waypoint_modal_after_a1(self):
        entry_next = self.base['进入沉默战士决战E6-1']['next']
        self.assertIn('选择前进点A1', entry_next)
        self.assertIn('决战续打选择前进点', entry_next)
        self.assertLess(entry_next.index('选择前进点A1'), entry_next.index('决战续打选择前进点'))
        resume = self.base['决战续打选择前进点']
        self.assertEqual(resume['expected'], '请选择前进点')
        self.assertEqual(
            resume['next'],
            [
                '[JumpBack]重新连接',
                '[JumpBack]决战前进点选择X1',
                '决战识别boss点',
                '决战检查编队',
                '决战解装',
            ],
        )

    def test_all_eight_sortie_routes_have_bounded_scouting_skip_and_lag_retry(self):
        for suffix in ('', '2', '3', '4', 'BOSS', 'BOSS2', 'BOSS3', 'BOSS4'):
            start_name = f'决战开始出征{suffix}'
            skip_name = f'决战跳过索敌{suffix}'
            retry_name = f'决战开始出征补点{suffix}'

            ov = self.overrides[start_name]
            self.assertEqual(ov['next'], ['[JumpBack]重新连接', skip_name], start_name)
            self.assertEqual(ov['on_error'], ['[JumpBack]重新连接', retry_name, '任务出错'], start_name)
            self.assertLessEqual(ov['timeout'], 8000, start_name)

            skip = self.helpers[skip_name]
            self.assertTrue(skip['inverse'], skip_name)
            self.assertEqual(skip['recognition']['param']['template'], '战斗/开始出征.png', skip_name)
            self.assertEqual(skip['action']['param']['target'], [550, 15, 180, 40], skip_name)
            self.assertGreaterEqual(skip['repeat'], 1, skip_name)
            self.assertLessEqual(skip['repeat'], 6, skip_name)
            self.assertEqual(skip['post_wait_freezes'], 0, skip_name)
            self.assertEqual(skip['timeout'], 120000, skip_name)
            self.assertEqual(skip['next'], self.base[start_name]['next'], skip_name)

            retry = self.helpers[retry_name]
            self.assertEqual(retry['next'], ['[JumpBack]重新连接', skip_name], retry_name)
            self.assertEqual(retry['on_error'], ['任务出错'], retry_name)

    def test_waypoint_retry_and_recruit_refresh_guard_against_lag(self):
        wp = self.overrides['决战前进点选择X1']
        self.assertEqual(wp['on_error'], ['[JumpBack]重新连接', '决战前进点补点', '任务出错'])
        wp_retry = self.helpers['决战前进点补点']
        self.assertEqual(wp_retry['next'], ['[JumpBack]重新连接', '决战确认前进点'])
        self.assertEqual(wp_retry['on_error'], ['任务出错'])

        for name in ('决战招募刷新', '决战招募刷新2', '决战招募刷新3', '决战凹开局刷新'):
            self.assertGreaterEqual(self.overrides[name]['post_wait_freezes'], 200, name)

    def test_fleet_entry_and_add_ship_avoid_unbounded_wait_loops(self):
        for i in range(1, 5):
            dec = self.overrides[f'决战决策{i}']
            self.assertGreaterEqual(dec['post_delay'], 200, f'决战决策{i}')
            self.assertGreaterEqual(dec['post_wait_freezes'], 150, f'决战决策{i}')

        fleet = self.overrides['决战进入编队']
        self.assertNotIn('[JumpBack]决战进入编队等待', fleet['next'])
        self.assertEqual(fleet['next'], ['[JumpBack]重新连接', '决战进入编队已离页', '决战进入编队遇弹窗'])
        self.assertEqual(fleet['on_error'], ['[JumpBack]重新连接', '决战进入编队补点', '任务出错'])
        self.assertEqual(self.helpers['决战进入编队补点']['on_error'], ['任务出错'])
        modal = self.helpers['决战进入编队遇弹窗']
        self.assertIn('战备舰队获取', modal['expected'])
        self.assertIn('请选择前进点', modal['expected'])

        for tag in ('', '2', 'BOSS'):
            name = f'决战添加舰船{tag}'
            ov = self.overrides[name]
            expected_base_next = [n for n in self.base[name]['next'] if n != '[JumpBack]决战添加舰船等待']
            left_name = f'{name}已离页'
            retry_name = f'{name}补点'
            self.assertNotIn('[JumpBack]决战添加舰船等待', ov['next'])
            self.assertEqual(ov['next'], ['[JumpBack]重新连接', left_name], name)
            self.assertEqual(ov['on_error'], ['[JumpBack]重新连接', retry_name, '任务出错'], name)
            self.assertEqual(self.helpers[left_name]['next'], expected_base_next, left_name)
            self.assertEqual(self.helpers[retry_name]['on_error'], ['任务出错'], retry_name)

    def test_recruit_and_waypoint_modals_confirm_close_and_escape_cleanly(self):
        recruit_closed = self.helpers['决战招募窗口已关闭']
        self.assertTrue(recruit_closed['inverse'])
        self.assertEqual(recruit_closed['expected'], '战备舰队获取')
        rx, ry, rw, rh = recruit_closed['roi']
        self.assertTrue(rx <= 497 and ry <= 43 and rx + rw >= 497 + 295 and ry + rh >= 43 + 58)

        for name, retry_name in (
            ('战备舰队获取确定', '战备舰队获取确定补点'),
            ('决战招募确定', '战备舰队获取确定补点'),
            ('关闭招募', '关闭招募补点'),
        ):
            ov = self.overrides[name]
            self.assertEqual(ov['next'], ['[JumpBack]重新连接', '决战招募窗口已关闭'], name)
            self.assertEqual(ov['on_error'], ['[JumpBack]重新连接', '决战招募窗口已关闭', retry_name, '任务出错'], name)
            self.assertEqual(self.helpers[retry_name]['on_error'], ['任务出错'], retry_name)

        recruit_base = read('pipeline/決戰招募.json')
        for name in ('决战招募识别', '决战招募'):
            ov = self.overrides[name]
            self.assertEqual(ov['next'], list(recruit_base[name]['next']) + ['决战招募窗口已关闭'], name)
            self.assertEqual(ov['on_error'], ['决战招募窗口已关闭', '任务出错'], name)

        wp_closed = self.helpers['决战前进点窗口已关闭']
        self.assertTrue(wp_closed['inverse'])
        self.assertEqual(wp_closed['expected'], '请选择前进点')
        for name in ('决战确认前进点', '决战确认A1'):
            ov = self.overrides[name]
            self.assertEqual(ov['next'], ['[JumpBack]重新连接', '决战前进点窗口已关闭'], name)
            self.assertEqual(ov['on_error'], ['[JumpBack]重新连接', '决战前进点窗口已关闭', '决战确认前进点补点', '任务出错'], name)
        self.assertEqual(self.helpers['决战确认前进点补点']['on_error'], ['任务出错'])
        self.assertEqual(self.overrides['决战请选择前进点']['next'][-1], '决战前进点窗口已关闭')

        for name in ('决战使用紫貂技能', '决战使用紫貂技能2', '决战检测等级大于8', '决战检测紫貂技能3'):
            self.assertGreaterEqual(self.overrides[name]['post_delay'], 250, name)
            self.assertGreaterEqual(self.overrides[name]['post_wait_freezes'], 200, name)

    def test_opening_sl_and_fleet_clear_rois_contain_observed_buttons(self):
        roi_samples = {
            '决战决策1': [889, 640, 125, 52],
            '决战决策2': [889, 640, 125, 52],
            '决战决策3': [889, 640, 125, 52],
            '决战决策4': [889, 640, 125, 52],
            '决战进入编队': [889, 640, 125, 52],
            '决战检查编队': [889, 640, 125, 52],
            '决战沉默战士E6完成': [593, 645, 172, 48],
            '上次选船': [1098, 269, 140, 46],
            '上次选船确认': [1120, 629, 89, 39],
            '战备舰队获取': [497, 43, 295, 58],
            '初始确定': [707, 650, 154, 40],
            '决战凹开局确定': [707, 650, 154, 40],
        }
        for name, (x, y, w, h) in roi_samples.items():
            rx, ry, rw, rh = self.overrides[name]['roi']
            self.assertTrue(rx <= x and ry <= y and rx + rw >= x + w and ry + rh >= y + h, name)

        rx, ry, rw, rh = self.helpers['决战进入编队补点']['roi']
        self.assertTrue(rx <= 889 and ry <= 640 and rx + rw >= 889 + 125 and ry + rh >= 640 + 52, '决战进入编队补点')

        fleet_ready = self.helpers['决战进入编队已离页']
        self.assertEqual(fleet_ready['recognition'], 'OCR')
        self.assertFalse(fleet_ready.get('inverse', False))
        self.assertEqual(fleet_ready['expected'], '开始出征')
        rx, ry, rw, rh = fleet_ready['roi']
        self.assertEqual([rx, ry, rw, rh], [985, 629, 259, 82])
        self.assertTrue(rx <= 1021 and ry <= 646 and rx + rw >= 1021 + 200 and ry + rh >= 646 + 50)
        self.assertGreaterEqual(fleet_ready['post_delay'], 200)
        self.assertEqual(fleet_ready['post_wait_freezes'], 0)
        for entry_name in ('自动决战', '点击决战', '决战沉默战士', '检查副官', '更换副官'):
            ov = self.overrides[entry_name]
            self.assertEqual(ov['post_wait_freezes'], 0, entry_name)
            self.assertLessEqual(ov['post_delay'], 350, entry_name)

        self.assertNotIn('next', self.overrides['决战沉默战士E6完成'])
        self.assertGreaterEqual(self.overrides['战备舰队获取刷新']['post_wait_freezes'], 200)

        for name in ('进入沉默战士决战E6-1', '决战沉默战士E6-2', '决战沉默战士E6-22', '决战沉默战士E6-3', '进入沉默战士决战E6-3'):
            ov = self.overrides[name]
            self.assertFalse({'roi', 'template', 'next'} & set(ov), (name, set(ov)))
        for name in ('检查开局舰船1', '检查开局舰船2'):
            self.assertNotIn('expected', self.overrides[name], name)
        for sl_retreat in ('放弃重开', '放弃确定', '放弃撤退', '确认退出', '放弃重开2', '放弃撤退2', '确认退出2', '放弃重开3', '放弃撤退3', '确认退出3'):
            self.assertNotIn(sl_retreat, self.overrides, sl_retreat)

    def test_level_check_uses_positive_ocr_without_false_matching_blank_or_lv10(self):
        node = self.base['决战检测等级']
        self.assertEqual(node['recognition'], 'OCR')
        self.assertFalse(node.get('inverse', False))
        pattern = node['expected']
        for sample in ('Lv.1', 'Lv.1(0/10)', 'Lv.2(2/10)', 'Lv.7(0/20)', 'Lv.8(15/20)'):
            self.assertRegex(sample, pattern, sample)
        for sample in ('', '出征', '工姚出行', 'Lv.9', 'Lv.9(0/20)', 'Lv.10', 'Lv.10(Max)', 'Lv.10(0/20)'):
            self.assertNotRegex(sample, pattern, sample)
        for i in range(1, 5):
            for target in self.base[f'决战决策{i}']['next']:
                bare = target.removeprefix('[JumpBack]').removeprefix('[Anchor]')
                if bare in self.base:
                    self.assertFalse(self.base[bare].get('inverse', False), (f'决战决策{i}', target))


if __name__ == "__main__":
    unittest.main()
