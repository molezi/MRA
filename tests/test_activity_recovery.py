import copy
import json
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[1]/'assets/resource'


class ActivityRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.nodes={}
        for path in (ROOT/'pipeline').glob('*.json'):
            self.nodes.update(json.loads(path.read_text('utf-8')))
        self.task=json.loads((ROOT/'tasks/活动.json').read_text('utf-8'))
        self.overrides=self.task['option']['活动选择模式']['cases'][0]['pipeline_override']
        self.effective=copy.deepcopy(self.nodes)
        for name, patch in self.overrides.items():self.effective[name].update(patch)

    def test_retreat_and_completed_battle_use_distinct_count_routes(self):
        for name in ['战斗SL','结束开始唤醒','开始导航']:
            self.assertIn('活动恢复不计次',self.effective[name]['next'])
        for name in ['战斗SL记入次数','战斗大破回港','战斗回港']:
            self.assertIn('活动恢复计次',self.effective[name]['next'])
        self.assertEqual(self.nodes['活动恢复不计次']['anchor']['活动恢复目标'],'进入关卡')
        self.assertEqual(self.nodes['活动恢复计次']['anchor']['活动恢复目标'],'战斗次数')

    def test_exhausted_count_terminates_instead_of_starting_another_battle(self):
        # Resolve the routing node using the framework's ordered first-hit rule.
        def choose(anchor, exhausted):
            for name in self.nodes['活动恢复分流']['next']:
                if name.startswith('[Anchor]'):name=anchor
                if name in ['500船检测','[JumpBack]重新连接'] or not name:continue
                if name=='战斗次数' and exhausted:continue
                return name
        self.assertEqual(choose('战斗次数',True),'无动作结束')
        self.assertEqual(choose('战斗次数',False),'战斗次数')
        self.assertEqual(choose('进入关卡',True),'进入关卡')  # Retry already-counted attempt.
        self.assertEqual(self.effective['进入关卡']['anchor']['活动恢复目标'],'')

    def test_recovery_does_not_bypass_damage_or_termination_checks(self):
        self.assertEqual(self.effective['确认进入关卡'],self.nodes['确认进入关卡'])
        self.assertIn('战斗修理检测大破',self.nodes['确认进入关卡']['next'])
        for name in ['500船检测','战斗检测等级','战斗修理检测大破','战斗修理检测中破']:
            self.assertEqual(self.effective[name],self.nodes[name])
        for name in ['活动恢复计次','活动恢复不计次','活动恢复分流']:
            self.assertEqual(self.nodes[name]['next'][0],'500船检测')

    def test_navigation_disabled_waits_then_stops(self):
        no,yes=self.task['option']['使用自定义导航']['cases']
        self.assertFalse(no['pipeline_override']['活动恢复导航']['enabled'])
        self.assertTrue(yes['pipeline_override']['活动恢复导航']['enabled'])
        for case in [no,yes]:
            self.assertEqual(case['pipeline_override']['拆船结束退出']['next'],['活动恢复不计次'])
        self.assertEqual(self.nodes['活动恢复不计次']['timeout'],10000)
        self.assertEqual(self.nodes['活动恢复无法继续']['action'],'StopTask')

    def test_timeout_requires_recognized_recovery_screen(self):
        for i in range(1,7):
            for name in [f'进入战斗节点{i}',f'节点{i}战斗开始']:
                routes=self.effective[name]['on_error']
                self.assertEqual(routes[-1],'任务出错')
                for target in routes[:-1]:
                    self.assertIn(self.nodes[target]['recognition'],['OCR','TemplateMatch'])

    def test_other_tasks_and_original_retreat_actions_unchanged(self):
        for name in ['战斗SL','战斗SL记入次数','战斗回港','战斗大破回港']:
            self.assertEqual(self.effective[name]['action'],self.nodes[name]['action'])
            self.assertEqual(self.effective[name].get('anchor'),self.nodes[name].get('anchor'))
        self.assertIn('开始导航',self.nodes['战斗SL']['next'])


if __name__=='__main__':unittest.main()
