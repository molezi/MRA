# -*- coding: utf-8 -*-
import json
import re

from maa.agent.agent_server import AgentServer
from maa.custom_recognition import CustomRecognition
import enhance_state as st
from enhance_policy import stat_kind, material_value, result_kind, read_retry
from logger import logger

船位表 = [
    {
        "点击框": [59, 347, 124, 27],
        "格子": {
            "火力": [70, 282, 23, 16],
            "鱼雷": [100, 282, 23, 16],
            "装甲": [130, 282, 23, 16],
            "对空": [160, 282, 23, 16],
        },
    },
    {
        "点击框": [200, 347, 124, 27],
        "格子": {
            "火力": [211, 282, 23, 16],
            "鱼雷": [241, 282, 23, 16],
            "装甲": [271, 282, 23, 16],
            "对空": [301, 282, 23, 16],
        },
    },
    {
        "点击框": [341, 347, 124, 27],
        "格子": {
            "火力": [351, 282, 23, 16],
            "鱼雷": [381, 282, 23, 16],
            "装甲": [411, 282, 23, 16],
            "对空": [441, 282, 23, 16],
        },
    },
    {
        "点击框": [482, 347, 124, 27],
        "格子": {
            "火力": [492, 282, 23, 16],
            "鱼雷": [522, 282, 23, 16],
            "装甲": [552, 282, 23, 16],
            "对空": [582, 282, 23, 16],
        },
    },
    {
        "点击框": [622, 347, 124, 27],
        "格子": {
            "火力": [633, 282, 23, 16],
            "鱼雷": [663, 282, 23, 16],
            "装甲": [693, 282, 23, 16],
            "对空": [723, 282, 23, 16],
        },
    },
]

def ocr(context, image, name, roi):
    reco = context.run_recognition(name, image, pipeline_override={name: {'roi': roi}})
    if not reco or not reco.hit or reco.best_result is None:
        return None
    return getattr(reco.best_result, 'text', None)


def selection(context, image, state, upgrade):
    unknown = False
    for ship in 船位表:
        kinds = {}
        ship_unknown = False
        for attribute, roi in ship['格子'].items():
            kind = stat_kind(ocr(context, image, '读强化格子', roi))
            if kind == 'unknown':
                ship_unknown = True
                break
            kinds[attribute] = kind
        if ship_unknown:
            unknown = True
            continue
        available = [a for a, kind in kinds.items() if kind == 'available']
        suitable = (not available and 'max' in kinds.values()) if upgrade else any(a not in state.depleted for a in available)
        if suitable:
            name = ocr(context, image, '读强化格子', ship['点击框']) or '未知舰船'
            return {'status':'selected', 'box':ship['点击框'], 'name':name,
                    'attributes':available, 'upgrade':upgrade, 'readings':kinds}
    return {'status':'unknown' if unknown else 'none', 'upgrade':upgrade}


def select(context, argv, upgrade):
    state = st.get(argv.task_detail.task_id)
    result = read_retry(context, argv.image,
                        lambda image: selection(context, image, state, upgrade),
                        lambda value: value['status'] != 'unknown')
    logger.debug(f'选船识别: {result}')
    # A guarded action handles unknown results without ever clicking a dummy box.
    return CustomRecognition.AnalyzeResult(box=result.get('box', [0,0,1,1]), detail=result)


@AgentServer.custom_recognition('select_ship_to_enhance')
class SelectShipToEnhance(CustomRecognition):
    def analyze(self, context, argv):
        return select(context, argv, False)


@AgentServer.custom_recognition('select_ship_to_upgrade')
class SelectShipToUpgrade(CustomRecognition):
    def analyze(self, context, argv):
        return select(context, argv, True)


MATERIAL_ROIS = {'火力':[1172,106,77,31], '鱼雷':[1172,142,77,31],
                 '装甲':[1172,178,77,31], '对空':[1172,214,77,31]}
RESULT_ROIS = {'火力':[1204,119,53,30], '鱼雷':[1204,205,53,30],
               '装甲':[1204,291,53,30], '对空':[1204,377,53,30]}


def read_attributes(context, argv, rois, node, parse):
    required = st.get(argv.task_detail.task_id).attributes
    cached = {}
    def read(image):
        for a in required:
            if cached.get(a) is None:
                cached[a] = parse(ocr(context, image, node, rois[a]))
        return dict(cached)
    values = read_retry(context, argv.image, read,
                        lambda value: bool(value) and all(v is not None for v in value.values()))
    return CustomRecognition.AnalyzeResult(box=[0,0,1,1], detail=values)


@AgentServer.custom_recognition('read_material_values')
class ReadMaterialValues(CustomRecognition):
    def analyze(self, context, argv):
        return read_attributes(context,argv,MATERIAL_ROIS,'读素材数值',material_value)


@AgentServer.custom_recognition('read_enhance_result')
class ReadEnhanceResult(CustomRecognition):
    def analyze(self, context, argv):
        return read_attributes(context,argv,RESULT_ROIS,'读强化结果',result_kind)


@AgentServer.custom_recognition('read_skill_level')
class ReadSkillLevel(CustomRecognition):
    def analyze(self, context, argv):
        value = read_retry(context,argv.image,
                           lambda image: ocr(context,image,'读强化格子',[1047,345,105,141]),
                           lambda text: text is not None and str(text).strip() != '')
        return CustomRecognition.AnalyzeResult(box=[0,0,1,1], detail={'技能等级':value})


def _digits(text, mode, default_value):
    """Return (value, valid) for dynamic_ocr digit modes: none / strict / loose."""
    if mode == 'strict':
        return (int(text), True) if re.fullmatch(r'[0-9]+', text) else (None, False)
    found = re.search(r'[0-9]+', text.replace(',', ''))
    if mode == 'loose':
        return (int(found.group(0)) if found else default_value), True
    return (int(found.group(0)) if found else None), True


def _render_colored(line):
    """loguru renders <color> tags; the standard-library fallback prints plain text."""
    if hasattr(logger, 'opt'):
        logger.opt(colors=True).info(line)
    else:
        logger.info(re.sub(r'</?[a-zA-Z]+>', '', line))


@AgentServer.custom_recognition('dynamic_ocr')
class DynamicOCR(CustomRecognition):
    """Generic multi-ROI OCR that reports readings to the UI (ported from the upstream Agent).

    custom_recognition_param:
      base_node: OCR node used for every item (default 读强化格子)
      items: [{key, roi, digit_mode: none|strict|loose, expected?, threshold?, recognition?,
               base_node?, default_value?, return_text?, from_cache?, cache_key?}]
      line_formats: ["text {key} ..."]  each line is printed only when all referenced keys are valid
      save_keys: keys whose valid text is cached for later from_cache reads
      silent: true to skip UI output
    detail: {"texts": {...}, "values": {...}, "valid": {...}}
    """
    def analyze(self, context, argv):
        raw = argv.custom_recognition_param
        try:
            param = json.loads(raw) if isinstance(raw, str) and raw else (raw or {})
        except (TypeError, ValueError):
            param = {}
        items = param.get('items', [])
        if not items:
            logger.warning('dynamic_ocr: 未提供识别区域 items')
            return CustomRecognition.AnalyzeResult(box=None, detail={'texts': {}, 'values': {}, 'valid': {}})
        default_base = param.get('base_node', '读强化格子')
        texts, values, valid = {}, {}, {}
        for i, item in enumerate(items):
            key = item.get('key', f'区域{i + 1}')
            roi = item.get('roi')
            mode = item.get('digit_mode', 'none')
            default_value = item.get('default_value', 0)
            if not roi:
                texts[key], valid[key] = '<未提供ROI>', False
                continue
            text = st.取识别缓存(item.get('cache_key', key)) if item.get('from_cache', False) else ''
            if not text:
                base_node = item.get('base_node', default_base)
                override = {'roi': roi}
                for field in ('expected', 'threshold', 'recognition'):
                    if field in item:
                        override[field] = item[field]
                reco = context.run_recognition(base_node, argv.image, pipeline_override={base_node: override})
                if not reco or not reco.hit or reco.best_result is None:
                    texts[key], valid[key] = '<未命中>', False
                    continue
                text = str(getattr(reco.best_result, 'text', '')).strip()
            texts[key] = text
            value, valid[key] = _digits(text, mode, default_value)
            if value is not None:
                values[key] = value
        if not param.get('silent', False):
            line_formats = param.get('line_formats', [])
            if line_formats:
                for line in line_formats:
                    keys = re.findall(r'\{([^{}]+)\}', line)
                    if not keys or all(valid.get(k, False) for k in keys):
                        for k in keys:
                            line = line.replace('{' + k + '}', str(texts.get(k, '')))
                        _render_colored(line)
            else:
                for i, item in enumerate(items):
                    key = item.get('key', f'区域{i + 1}')
                    if valid.get(key, False):
                        label = item.get('return_text', '{key}：').replace('{key}', key)
                        logger.info(f'{label}{texts[key]}')
        logger.debug(f'dynamic_ocr: texts={texts} values={values} valid={valid}')
        for k in param.get('save_keys', []):
            if valid.get(k, False) and k in texts:
                st.存识别缓存(k, texts[k])
        return CustomRecognition.AnalyzeResult(box=[0, 0, 1, 1], detail={'texts': texts, 'values': values, 'valid': valid})
