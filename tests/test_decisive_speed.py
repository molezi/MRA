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
                    self.assertIn(target, nodes, (name, target))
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


if __name__ == "__main__":
    unittest.main()
