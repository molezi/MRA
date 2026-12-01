"""Task-scoped enhancement state; uncertain readings never mutate resource facts."""
from collections import OrderedDict
from dataclasses import dataclass, field

属性列表 = ['火力', '鱼雷', '装甲', '对空']

@dataclass
class EnhanceState:
    depleted: set = field(default_factory=set)
    attributes: list = field(default_factory=list)
    ship_name: str = ''

states = OrderedDict()

def get(task_id):
    if task_id not in states:
        states[task_id] = EnhanceState()
        while len(states) > 32:
            states.popitem(last=False)
    states.move_to_end(task_id)
    return states[task_id]

def reset(task_id):
    states.pop(task_id, None)
    return get(task_id)


# Process-wide values shared by dynamic_ocr / accumulate_value (ported from the
# upstream Agent). They are cleared together with the enhancement state.
累加值 = {}
识别缓存 = {}


def 清空共享数据():
    累加值.clear()
    识别缓存.clear()


def 重置累加():
    累加值.clear()


def 累加(key, value):
    累加值[key] = 累加值.get(key, 0) + value
    return 累加值[key]


def 存识别缓存(key, value):
    识别缓存[key] = value


def 取识别缓存(key, default=''):
    return 识别缓存.get(key, default)
