"""Validate shared reward/exit and startup timing optimizations."""
import json
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1] / "assets" / "resource"
ALLOWED_OVERRIDE_KEYS = {
    "pre_delay",
    "post_delay",
    "post_wait_freezes",
    "rate_limit",
    "timeout",
    "roi",
    "repeat",
}
FORBIDDEN_KEYWORDS = ("大破", "修理", "回港", "撤退", "放弃")


def read(relative):
    text = (ROOT / relative).read_text(encoding="utf-8")
    return json.loads(re.sub(r",(\s*[}\]])", r"\1", text))


class CommonAndStartupSpeedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.common = read("pipeline/通用.json")
        cls.battle = read("pipeline/戰鬥.json")
        cls.nav = read("pipeline/關卡導航.json")
        cls.startup = read("pipeline/開始前任務.json")
        cls.startup_overrides = read("tasks/开始前任务.json")["task"][0]["pipeline_override"]
        cls.all_nodes = {}
        for path in (ROOT / "pipeline").glob("*.json"):
            cls.all_nodes.update(read(f"pipeline/{path.name}"))

    def test_shared_reward_and_exit_waits_are_bounded_and_safe(self):
        for name in ("领取奖励", "确认领取奖励", "领奖舰船", "退出"):
            node = self.common[name]
            self.assertLessEqual(node["post_delay"], 500, name)
            self.assertGreaterEqual(node["post_delay"], 200, name)
            self.assertIn("post_wait_freezes", node, name)
            self.assertLessEqual(node["post_wait_freezes"], 500, name)
            if node.get("recognition"):
                self.assertIn("rate_limit", node, name)
                self.assertLessEqual(node["rate_limit"], 350, name)

    def test_startup_overrides_only_touch_timing_fields_and_valid_nodes(self):
        self.assertTrue(set(self.startup_overrides) <= set(self.startup))
        for name, override in self.startup_overrides.items():
            self.assertFalse(any(word in name for word in FORBIDDEN_KEYWORDS), name)
            self.assertTrue(set(override) <= ALLOWED_OVERRIDE_KEYS, (name, set(override)))
            effective = self.startup[name] | override
            for field in ("recognition", "expected", "action", "next", "inverse", "target", "timeout"):
                self.assertEqual(effective.get(field), self.startup[name].get(field), (name, field))

    def test_navigation_recovers_from_missed_retreat_and_battle_rois_contain_observed_buttons(self):
        self.assertEqual(self.nav["开始导航"]["on_error"], ["战斗大破回港", "战斗SL", "任务出错"])
        observed_start = (1021, 646, 200, 50)
        for name in ("确认进入关卡", "战斗开始出征"):
            rx, ry, rw, rh = self.battle[name]["recognition"]["param"]["roi"]
            ox, oy, ow, oh = observed_start
            self.assertTrue(rx <= ox and ry <= oy and rx + rw >= ox + ow and ry + rh >= oy + oh, name)
        self.assertEqual(self.battle["进入关卡"]["post_wait_freezes"], 0)
        self.assertLessEqual(self.battle["进入关卡"]["post_delay"], 300)
        for index in range(1, 7):
            click_node = self.battle[f"节点{index}点击继续"]
            self.assertEqual(click_node["post_wait_freezes"], 0)
            self.assertLessEqual(click_node["post_delay"], 200)
            form_node = self.common[f"节点{index}识别阵型"]
            self.assertLessEqual(form_node["post_delay"], 200)
            self.assertLessEqual(form_node["rate_limit"], 250)

    def test_loot40_buff_option_and_preset(self):
        sortie = read("tasks/出征.json")
        cases = {c["name"]: c for c in sortie["option"]["战斗使用军阶buff"]["cases"]}
        self.assertIn("战利品达40开启战利品加成", cases)
        ov = cases["战利品达40开启战利品加成"]["pipeline_override"]
        self.assertEqual(ov["启用军阶buff"]["enabled"], False)
        self.assertEqual(ov["关闭军阶buff"]["enabled"], False)
        self.assertEqual(ov["战利品40检测"]["enabled"], True)
        self.assertEqual(ov["战利品未满40检测"]["enabled"], True)

        detect = self.battle["战利品40检测"]
        self.assertIs(detect["enabled"], False)
        self.assertEqual(detect["max_hit"], 1)
        self.assertEqual(detect["anchor"]["战利品40启用军阶buff"], "战利品40启用军阶buff")
        pattern = detect["recognition"]["param"]["expected"]
        self.assertIsNone(re.fullmatch(pattern, "39/50"))
        self.assertIsNotNone(re.fullmatch(pattern, "40/50"))
        self.assertIsNotNone(re.fullmatch(pattern, "49/50"))
        self.assertIsNotNone(re.fullmatch(pattern, "50/50"))

        below = self.battle["战利品未满40检测"]
        self.assertIs(below["enabled"], False)
        self.assertEqual(below["max_hit"], 1)
        self.assertEqual(below["anchor"]["战利品40启用军阶buff"], "战利品未满40关闭军阶buff")
        below_pat = below["recognition"]["param"]["expected"]
        self.assertIsNotNone(re.fullmatch(below_pat, "0/50"))
        self.assertIsNotNone(re.fullmatch(below_pat, "9/50"))
        self.assertIsNotNone(re.fullmatch(below_pat, "39/50"))
        self.assertIsNone(re.fullmatch(below_pat, "40/50"))
        self.assertIsNone(re.fullmatch(below_pat, "50/50"))
        self.assertEqual(self.battle["战利品未满40关闭军阶buff"]["next"], ["[JumpBack]重新连接", "关闭当前BUFF"])

        self.assertIn("[JumpBack]战利品40检测", self.battle["战斗次数"]["next"])
        self.assertIn("[JumpBack]战利品未满40检测", self.battle["战斗次数"]["next"])
        self.assertIn("[JumpBack]战利品40检测", self.common["战斗SL"]["next"])
        self.assertIn("[JumpBack]战利品未满40检测", self.common["战斗SL"]["next"])
        self.assertIn("[JumpBack][Anchor]战利品40启用军阶buff", self.battle["确认进入关卡"]["next"])

        interface = json.loads((ROOT.parent / "interface.json").read_text(encoding="utf-8"))
        daily = next(p for p in interface["preset"] if p["name"] == "日常配置")
        loot10_1 = next(t for t in daily["task"] if t.get("label") == "战利品10-1")
        self.assertEqual(loot10_1["option"]["选择章节"], "第十章")
        self.assertEqual(loot10_1["option"]["战斗使用军阶buff"], "战利品达40开启战利品加成")

    def test_campaign_and_exercise_overrides_and_scouting_skip_helpers(self):
        observed_start = (1021, 646, 200, 50)
        observed_battle = (1064, 647, 182, 45)
        observed_end = (206, 15, 64, 36)
        observed_check = (52, 658, 27, 28)
        exercise_closed_routes = {
            "演习挑战": ("演习已挑战关闭", "演习关闭"),
            "演习刷新失败1": ("演习已挑战关闭1", "演习关闭1"),
            "演习刷新失败2": ("演习已挑战关闭2", "演习关闭2"),
            "演习刷新失败3": ("演习已挑战关闭3", "演习关闭3"),
            "演习挑战2": ("演习已挑战关闭4", "演习关闭已挑战顶部"),
        }
        exercise_ready_routes = {
            f"演习开始挑战{s}": f"演习进入编队界面{s}" for s in ("", "1", "2", "3", "4")
        }
        configs = (
            ("tasks/战役.json", "pipeline/戰役.json", "pipeline/戰役加速.json", {"战役开始出征": "战役跳过索敌"}, {}),
            (
                "tasks/演习.json",
                "pipeline/演習.json",
                "pipeline/演習加速.json",
                {
                    "演习开始出征": "演习跳过索敌",
                    "演习开始出征1": "演习跳过索敌1",
                    "演习开始出征2": "演习跳过索敌2",
                    "演习开始出征3": "演习跳过索敌3",
                    "演习开始出征4": "演习跳过索敌4",
                },
                exercise_closed_routes,
            ),
        )
        for task_file, pipe_file, helper_file, skip_routes, closed_routes in configs:
            overrides = read(task_file)["task"][0]["pipeline_override"]
            base = read(pipe_file)
            helpers = read(helper_file)
            self.assertTrue(overrides, task_file)
            self.assertTrue(set(overrides) <= set(base), task_file)
            expected_helpers = set(skip_routes.values()) | {h for h, _ in closed_routes.values()}
            ready_routes = exercise_ready_routes if closed_routes else {}
            if closed_routes:
                expected_helpers.update({"演习关闭已挑战顶部", "演习关闭残留弹窗"})
                expected_helpers.update(ready_routes.values())
            self.assertEqual(set(helpers), expected_helpers, helper_file)
            end_routes = {f"演习结束{s}" for s in ("", "1", "2", "3", "4")} if closed_routes else set()
            for name, override in overrides.items():
                self.assertFalse(any(word in name for word in FORBIDDEN_KEYWORDS), (task_file, name))
                allowed = ALLOWED_OVERRIDE_KEYS | ({"next"} if name in skip_routes or name in closed_routes or name in end_routes or name in ready_routes else set())
                self.assertTrue(set(override) <= allowed, (task_file, name, set(override)))
                effective = base[name] | override
                checked_fields = ("recognition", "expected", "action", "inverse", "target", "timeout")
                if name not in skip_routes and name not in closed_routes and name not in end_routes and name not in ready_routes:
                    checked_fields = checked_fields + ("next",)
                for field in checked_fields:
                    self.assertEqual(effective.get(field), base[name].get(field), (task_file, name, field))
                if "roi" in override:
                    rx, ry, rw, rh = override["roi"]
                    if "开始战斗" in name:
                        ox, oy, ow, oh = observed_battle
                    elif name.startswith("演习结束"):
                        ox, oy, ow, oh = observed_end
                    elif name == "演习自动补给":
                        ox, oy, ow, oh = observed_check
                    else:
                        ox, oy, ow, oh = observed_start
                    self.assertTrue(rx <= ox and ry <= oy and rx + rw >= ox + ow and ry + rh >= oy + oh, (task_file, name))
            for parent, helper_name in skip_routes.items():
                self.assertEqual(overrides[parent]["next"], ["[JumpBack]重新连接", helper_name], (task_file, parent))
                helper = helpers[helper_name]
                self.assertTrue(helper["inverse"], helper_name)
                self.assertEqual(helper["recognition"]["param"]["template"], "战斗/开始出征.png", helper_name)
                self.assertEqual(helper["action"]["param"]["target"], [550, 15, 180, 40], helper_name)
                self.assertGreaterEqual(helper["repeat"], 1, helper_name)
                self.assertLessEqual(helper["repeat"], 6, helper_name)
                self.assertEqual(helper["post_wait_freezes"], 0, helper_name)
                self.assertLessEqual(helper["rate_limit"], 250, helper_name)
                self.assertEqual(helper["next"], base[parent]["next"], helper_name)
            for parent, (closed_helper, close_target) in closed_routes.items():
                base_next = base[parent]["next"]
                expected_next = [base_next[0], closed_helper] + base_next[1:]
                self.assertEqual(overrides[parent]["next"], expected_next, (task_file, parent))
                ch = helpers[closed_helper]
                self.assertEqual(ch["recognition"]["type"], "OCR", closed_helper)
                self.assertEqual(ch["recognition"]["param"]["expected"], "挑战结果", closed_helper)
                self.assertEqual(ch["recognition"]["param"]["roi"], [940, 490, 280, 70], closed_helper)
                self.assertEqual(ch["next"], ["[JumpBack]重新连接", close_target], closed_helper)
            if closed_routes:
                self.assertEqual(helpers["演习关闭已挑战顶部"]["next"], ["[JumpBack]重新连接", "演习退出"])
                self.assertEqual(helpers["演习关闭残留弹窗"]["action"]["type"], "Click")
                for s in ("", "1", "2", "3", "4"):
                    end_name = f"演习结束{s}"
                    self.assertGreaterEqual(overrides[end_name]["post_wait_freezes"], 500, end_name)
                    base_end_next = base[end_name]["next"]
                    self.assertEqual(
                        overrides[end_name]["next"],
                        [base_end_next[0], "[JumpBack]演习关闭残留弹窗"] + base_end_next[1:],
                        end_name,
                    )
                    for prefix in ("演习点击继续", "演习再点继续"):
                        target = base[f"{prefix}{s}"]["action"]["param"]["target"]
                        self.assertEqual(target, [420, 675, 400, 35], f"{prefix}{s}")
                        self.assertGreaterEqual(target[1], 670, f"{prefix}{s}")
                for swipe_name in ("演习向下滑", "演习向下滑1", "演习向下滑2", "演习向下滑3", "演习向上滑"):
                    self.assertGreaterEqual(overrides[swipe_name]["post_wait_freezes"], 400, swipe_name)
                for challenge_name, ready_name in ready_routes.items():
                    self.assertEqual(overrides[challenge_name]["next"], ["[JumpBack]重新连接", ready_name], challenge_name)
                    ready = helpers[ready_name]
                    self.assertFalse(ready.get("inverse", False), ready_name)
                    self.assertEqual(ready["recognition"]["param"]["template"], "战斗/开始出征.png", ready_name)
                    self.assertEqual(ready["next"], base[challenge_name]["next"], ready_name)
                    self.assertGreaterEqual(ready["post_delay"], 100, ready_name)
                self.assertEqual(overrides["演习自动补给"]["post_wait_freezes"], 0)
                self.assertLessEqual(overrides["演习自动补给"]["post_delay"], 350)

    def test_sortie_tap_acceleration_and_settlement_handoff(self):
        accel = self.common["点击加速"]
        self.assertEqual(accel["post_wait_freezes"], 0)
        self.assertGreaterEqual(accel["repeat"], 2)
        self.assertLessEqual(accel["repeat"], 4)
        self.assertLessEqual(accel["repeat_delay"], 150)

        in_battle = self.common["处于战斗中"]
        self.assertEqual(in_battle["post_wait_freezes"], 0)
        self.assertLessEqual(in_battle["rate_limit"], 400)

        observed_start = (1021, 646, 200, 50)
        rx, ry, rw, rh = self.battle["进入战斗节点1"]["recognition"]["param"]["roi"]
        self.assertTrue(rx <= observed_start[0] and ry <= observed_start[1]
                        and rx + rw >= observed_start[0] + observed_start[2]
                        and ry + rh >= observed_start[1] + observed_start[3])

        for index in range(1, 7):
            pursuit = self.common[f"节点{index}追击"]
            reco = pursuit["recognition"]
            self.assertEqual(reco["type"], "OCR", f"节点{index}追击")
            self.assertEqual(reco["param"]["expected"], ["追击"], f"节点{index}追击")
            px, py, pw, ph = reco["param"]["roi"]
            self.assertTrue(320 <= px and 410 <= py and px + pw <= 570 and py + ph <= 530, f"节点{index}追击")
            scout = self.battle[f"节点{index}索敌成功"]
            self.assertEqual(scout["post_wait_freezes"], 0, f"节点{index}索敌成功")
            self.assertLessEqual(scout["rate_limit"], 250, f"节点{index}索敌成功")
            start = self.battle[f"节点{index}战斗开始"]
            self.assertEqual(start["post_wait_freezes"], 0, f"节点{index}战斗开始")
            self.assertLessEqual(start["rate_limit"], 400, f"节点{index}战斗开始")
            click = self.battle[f"节点{index}点击继续"]
            self.assertEqual(click["post_wait_freezes"], 0, f"节点{index}点击继续")
            self.assertLessEqual(click["post_delay"], 150, f"节点{index}点击继续")
            self.assertLessEqual(click["rate_limit"], 200, f"节点{index}点击继续")


if __name__ == "__main__":
    unittest.main()
