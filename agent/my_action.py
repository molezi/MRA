# -*- coding: utf-8 -*-
from maa.agent.agent_server import AgentServer
from maa.custom_action import CustomAction
import json

import enhance_state as st
from enhance_policy import detail_from, material_decision, result_decision
from logger import logger


def fail_unknown(context, argv):
    logger.error('强化识别连续失败，已停止；没有把未知状态当作素材耗尽或强化完成')
    return context.override_next(argv.node_name, ['强化识别失败'])


@AgentServer.custom_action('reset_enhance_state')
class ResetEnhanceState(CustomAction):
    def run(self, context, argv):
        st.reset(argv.task_detail.task_id)
        st.清空共享数据()
        return True


@AgentServer.custom_action('apply_ship_selection')
class ApplyShipSelection(CustomAction):
    def run(self, context, argv):
        value = detail_from(argv.reco_detail)
        if value.get('status') == 'none':
            return context.override_next(argv.node_name, ['升级任务结束' if value.get('upgrade') else '返回选船界面3'])
        if value.get('status') != 'selected':
            return fail_unknown(context, argv)
        box = value['box']
        if not context.tasker.controller.post_click(box[0]+box[2]//2, box[1]+box[3]//2).wait().succeeded:
            return False
        state = st.get(argv.task_detail.task_id)
        state.ship_name, state.attributes = value['name'], value['attributes']
        target = '点击升级技能' if value.get('upgrade') else '点击添加素材'
        return context.override_next(argv.node_name, ['[JumpBack]重新连接',target])


@AgentServer.custom_action('judge_material')
class JudgeMaterial(CustomAction):
    def run(self, context, argv):
        state = st.get(argv.task_detail.task_id)
        decision = material_decision(state, detail_from(argv.reco_detail))
        if decision == 'unknown':
            return fail_unknown(context,argv)
        target = '点确定进强化确认' if decision == 'enhance' else '返回选船界面2'
        if set(st.属性列表) <= state.depleted:
            target = '返回选船界面3'
        return context.override_next(argv.node_name, ['[JumpBack]重新连接',target])


@AgentServer.custom_action('judge_enhance_result')
class JudgeEnhanceResult(CustomAction):
    def run(self, context, argv):
        state = st.get(argv.task_detail.task_id)
        decision = result_decision(state, detail_from(argv.reco_detail))
        if decision == 'unknown':
            return fail_unknown(context,argv)
        logger.info(f'{state.ship_name}: 强化材料预览 {decision}')
        return context.override_next(argv.node_name,['[JumpBack]重新连接','点强化按钮'])


@AgentServer.custom_action('report_upgrade_done')
class ReportUpgradeDone(CustomAction):
    def run(self, context, argv):
        level = detail_from(argv.reco_detail).get('技能等级')
        if not level:
            return fail_unknown(context,argv)
        state = st.get(argv.task_detail.task_id)
        logger.info(f'{state.ship_name}: 技能升级完成（当前等级 {level}）')
        return True


def action_param(argv):
    """custom_action_param arrives as a JSON string; tolerate empty or malformed input."""
    value = getattr(argv, 'custom_action_param', None)
    if isinstance(value, dict):
        return value
    try:
        value = json.loads(value) if value else {}
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


@AgentServer.custom_action('clear_node_hit')
class ClearNodeHit(CustomAction):
    """Reset a node's hit count so max_hit nodes (e.g. 识别战斗优劣) fire again next battle."""
    def run(self, context, argv):
        target = action_param(argv).get('target_node')
        if target:
            context.clear_hit_count(target)
        return True


@AgentServer.custom_action('accumulate_value')
class AccumulateValue(CustomAction):
    """Accumulate dynamic_ocr values from reco_node and report them.

    custom_action_param: {"reco_node": "...", "mode": "each"|"sum", "reset": false,
                          "prefix": "累计", "only_keys": [...]}
    """
    def run(self, context, argv):
        param = action_param(argv)
        reco_node = param.get('reco_node')
        prefix = param.get('prefix', '累计')
        if not reco_node:
            logger.error("[AccumulateValue] 请在 custom_action_param 中指定 'reco_node'")
            return True
        if param.get('reset', False):
            st.重置累加()
            logger.info(f'{prefix}：已清零')
        reco = context.run_recognition(reco_node, context.tasker.controller.cached_image)
        values = detail_from(reco).get('values', {})
        only_keys = param.get('only_keys')
        if only_keys:
            values = {k: v for k, v in values.items() if k in set(only_keys)}
        if not values:
            logger.warning(f'{prefix}：本次没有可累加的数值（节点 {reco_node}）')
            return True
        if param.get('mode', 'each') == 'sum':
            logger.info(f"{prefix}总和：{st.累加('总和', sum(values.values()))}")
        else:
            for key, value in values.items():
                logger.info(f'{prefix} {key}：{st.累加(key, value)}')
        return True
