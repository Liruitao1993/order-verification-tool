#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
生产配置信息的输出契约

步骤 2 的模型输出必须固定为 10 个字段，键名形如 "3.产品硬件信息" 或 "产品硬件信息"。
本模块把这些变体统一收敛成标准键名，并补齐缺失字段，保证下游（步骤 3 比对）
每次拿到的结构完全一致，不因模型措辞或漏字段而抖动。
"""

import logging

logger = logging.getLogger("ConfigSchema")

# 步骤 2 的标准字段（顺序即界面/日志展示顺序）
STEP2_LABELS = (
    '序号',
    '产品名称',
    '产品硬件信息',
    '产品软件信息',
    '版本信息',
    '厂商代码',
    '芯片代码',
    '网省信息',
    '是否南网订单',
    '备注',
)

# 南网覆盖省份，用于校验模型给出的「是否南网订单」判断
SOUTH_GRID_PROVINCES = ('广东', '广西', '云南', '贵州', '海南')


def pick_value(data: dict, label: str):
    """在模型返回里按字段名取值：先精确匹配，再匹配带序号的键名"""
    if not isinstance(data, dict):
        return None
    if label in data:
        return data.get(label)

    # "3.产品硬件信息" / "产品硬件信息 " 这类变体：取结尾命中且最短的键，避免误命中
    candidates = [k for k in data if str(k).strip().endswith(label)]
    if not candidates:
        candidates = [k for k in data if label in str(k)]
    if not candidates:
        return None
    best = min(candidates, key=lambda k: len(str(k)))
    return data.get(best)


def _first_dict(result):
    """模型返回列表时取第一个有效字典"""
    if isinstance(result, dict):
        return result
    if isinstance(result, list):
        for item in result:
            if isinstance(item, dict):
                return item
    return {}


def normalize_config_info(result, user_serial: str = None, user_name: str = None) -> dict:
    """
    把步骤 2 的模型输出规整成 10 个标准字段。

    Args:
        result: 模型返回（dict 或 list[dict]）
        user_serial: 用户指定的产品序号（优先于模型输出）
        user_name: 用户指定的产品名称（优先于模型输出）

    Returns:
        dict: 固定含 STEP2_LABELS 全部键，值为字符串（缺失为 ""）
    """
    source = _first_dict(result)
    normalized = {}
    for label in STEP2_LABELS:
        value = pick_value(source, label)
        normalized[label] = '' if value is None else str(value).strip()

    # 保留模型额外给的、不属于标准字段的信息（不保留 "1.序号" 这类重复变体）
    for key, value in source.items():
        if any(label in str(key) for label in STEP2_LABELS):
            continue
        normalized[str(key)] = value

    if user_serial:
        normalized['序号'] = str(user_serial).strip()
    if user_name:
        normalized['产品名称'] = str(user_name).strip()

    return normalized


def normalize_extracted_info(result, user_serial: str = None, user_name: str = None) -> dict:
    """
    步骤 1（订单 HTML）与步骤 2（生产配置）共用：两者的提示词输出的是同一套 10 个字段，
    因此统一走同一个规整函数，保证步骤 3 比对时两侧键名一致。
    """
    return normalize_config_info(result, user_serial, user_name)


def check_south_grid(info: dict):
    """
    校验南网判定：返回 (是否一致, 说明)。
    规则：网省命中南网省份，或备注里出现版本块（Bootloader版本/Bootloader版本号），
    或备注里出现「南网」字样，都算南网订单。
    """
    if not isinstance(info, dict):
        return False, '配置信息为空'

    province = str(info.get('网省信息', ''))
    remark = str(info.get('备注', ''))
    claim = str(info.get('是否南网订单', '')).strip()

    by_province = any(p in province for p in SOUTH_GRID_PROVINCES)
    # 备注原文多为「Bootloader版本: 01」，部分配置文本写作「Bootloader版本号 = 01」
    by_remark = ('Bootloader版本' in remark) or ('南网' in remark)
    expected = '是' if (by_province or by_remark) else '否'

    consistent = claim == expected
    detail = (f"网省={province or '空'}，备注含版本块={by_remark}，"
              f"规则判定={expected}，模型输出={claim or '空'}")
    return consistent, detail


def missing_fields(info: dict):
    """列出被判定为「必须有内容」却为空的字段（序号/产品名称可能由用户输入补，故不计）"""
    required = ('产品硬件信息', '厂商代码', '芯片代码', '网省信息', '是否南网订单')
    return [label for label in required if not str(info.get(label, '')).strip()]
