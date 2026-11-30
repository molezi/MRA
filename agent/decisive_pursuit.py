"""Optional resource/Boss/flagship policy. Existing SS pursuit stays unchanged."""
from collections import OrderedDict
import json
import logging
import time

from maa.agent.agent_server import AgentServer
from maa.custom_action import CustomAction

from decisive_vision import (
    normalize, resource_at_ship, analyze_flagship, should_pursue,
)
from pursuit_diagnostics import submit_decision

log = logging.getLogger(__name__)
states = OrderedDict()


def cached_image(controller):
    try:
        return controller.cached_image
    except RuntimeError:
        log.warning('当前截图缓存不可用，按识别未知处理')
        return None


def state_for(task_id):
    if task_id not in states:
        states[task_id] = {'pending': None, 'resource': None, 'boss': False, 'map': None}
        while len(states) > 8:
            states.popitem(last=False)
    return states[task_id]


def click_recognized(context, box):
    result = context.tasker.controller.post_click(
        box.x + box.w // 2, box.y + box.h // 2).wait()
    if not result.succeeded:
        log.warning('决战点击未成功: %s', result.status)
    return bool(result.succeeded)


@AgentServer.custom_action('decisive_capture_map')
class CaptureMap(CustomAction):
    def run(self, context, argv):
        state = state_for(argv.task_detail.task_id)
        image = normalize(cached_image(context.tasker.controller))
        value, detail = resource_at_ship(image)
        state['pending'] = {'resource': value, 'detail': detail, 'image': image}
        log.info('决战资源点识别: %s %s', value, detail)
        return click_recognized(context, argv.box)


@AgentServer.custom_action('decisive_begin_battle')
class BeginBattle(CustomAction):
    def run(self, context, argv):
        state = state_for(argv.task_detail.task_id)
        params = json.loads(argv.custom_action_param or '{}') or {}
        if not click_recognized(context, argv.box):
            return False
        captured = state['pending']
        state.update(resource=captured['resource'] if captured else None, boss=bool(params.get('boss')),
                     map=captured, pending=None)
        log.info('决战新追击策略: 资源点=%s Boss=%s', state['resource'], state['boss'])
        return True


@AgentServer.custom_action('decisive_choose_pursuit')
class ChoosePursuit(CustomAction):
    def run(self, context, argv):
        state = state_for(argv.task_detail.task_id)
        statuses = []
        analyses = []
        frames = []
        controller = context.tasker.controller
        first = cached_image(controller)
        if first is not None:
            frames.append(first.copy())
        if not state['boss'] and state['resource'] is False:
            analyses.append(analyze_flagship(first))
            time.sleep(.2)
            if controller.post_screencap().wait().succeeded:
                second = cached_image(controller)
                analyses.append(analyze_flagship(second))
                if second is not None:
                    frames.append(second.copy())
            else:
                analyses.append({'status': 'unknown', 'flag': None, 'reason': 'screenshot_failed'})
        statuses = [result['status'] for result in analyses]
        pursue = should_pursue(state['resource'], state['boss'], statuses)
        reason = ('Boss' if state['boss'] else '资源点' if state['resource'] is True
                  else '资源点识别不确定' if state['resource'] is None
                  else '旗舰确认击沉' if not pursue else '旗舰存活或识别不确定')
        details = [result['flag'] for result in analyses]
        captured = state['map']
        submit_decision(frames, {'task_id': argv.task_detail.task_id,
                        'resource': state['resource'], 'boss': state['boss'],
                        'statuses': statuses, 'flags': details, 'analyses': analyses,
                        'map': captured['detail'] if captured else None,
                        'pursue': pursue, 'reason': reason}, captured['image'] if captured else None)
        log.info('决战追击决定: %s (%s; 资源点=%s; Boss=%s; 右侧旗舰=%s)',
                 '追击' if pursue else '放弃', reason, state['resource'], state['boss'], statuses)
        log.info('右侧红旗匹配位置与分数（640x360坐标）: %s', details)
        return context.override_next(argv.node_name, ['决战追击点击' if pursue else '决战追击放弃'])
