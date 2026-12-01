"""Pure enhancement decisions and bounded screenshot retries."""
import json
import re
import time
import unicodedata


def normalized(text):
    return unicodedata.normalize('NFKC', text).strip() if isinstance(text, str) else ''


def stat_kind(text):
    text = normalized(text).upper()
    if text == 'MAX':
        return 'max'
    if text in ('-', '—', '不可强化'):
        return 'not_applicable'
    if re.fullmatch(r'\+?\d+|\+', text):
        return 'available'
    return 'unknown'


def material_value(text):
    text = normalized(text)
    return int(text) if re.fullmatch(r'[0-9]+', text) else None


def result_kind(text):
    return {'max':'MAX', 'available':'可强化', 'not_applicable':'不可强化'}.get(stat_kind(text))


def detail_from(reco):
    if not reco or not reco.hit or reco.best_result is None:
        return {}
    value = reco.best_result.detail
    for _ in range(3):
        if isinstance(value, dict):
            return value
        if not isinstance(value, str):
            break
        try:
            value = json.loads(value)
        except (ValueError, TypeError):
            break
    return value if isinstance(value, dict) else {}


def read_retry(context, image, read, complete, attempts=3):
    """Every retry uses a fresh screenshot; attempts includes the original frame."""
    value = read(image)
    for _ in range(attempts-1):
        if complete(value):
            return value
        time.sleep(.15)
        controller = context.tasker.controller
        try:
            if not controller.post_screencap().wait().succeeded:
                break
            fresh = controller.cached_image
        except RuntimeError:
            break
        value = read(fresh)
    return value


def material_decision(state, values):
    if not state.attributes or any(type(values.get(a)) is not int or values[a] < 0 for a in state.attributes):
        return 'unknown'
    state.depleted.update(a for a in state.attributes if values[a] == 0)
    return 'enhance' if any(values[a] > 0 and a not in state.depleted for a in state.attributes) else 'next_ship'


def result_decision(state, values):
    if not state.attributes or any(values.get(a) not in ('MAX','可强化') for a in state.attributes):
        return 'unknown'
    state.depleted.update(a for a in state.attributes if values[a] == '可强化')
    return 'complete' if all(values[a] == 'MAX' for a in state.attributes) else 'partial'
