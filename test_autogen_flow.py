#!/usr/bin/env -S python
# -*- coding: utf-8 -*-

"""
自检：AutoGen 路径的结果归一化与兜底（不依赖 AutoGen 运行时）

AutoGen 模式与正式链路必须共用同一套输出契约：
- 模型返回的 "1.序号" 这类带序号的键要归一化成标准 10 字段；
- 订单侧备注/网省信息要过 order_fallback 兜底；
- 多产品要保留 _all_products 供界面选择。

这些逻辑不依赖 autogen 包，因此即使 AutoGen 依赖损坏也能单独验证。

用法：
    python test_autogen_flow.py
    python test_autogen_flow.py --html <订单html>   # 追加真实 HTML 用例
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config_schema import STEP2_LABELS
from autogen_verification import (
    AUTOGEN_AVAILABLE,
    autogen_unavailable_reason,
    normalize_config_result,
    normalize_order_result,
    select_product,
)

FAILED = []
PASSED = 0

SOUTH_HTML = (
    '<div><span>产品软件-备注</span></div><div><div><pre>'
    '网省设置：南网标准 60 Bootloader版本: 01 硬件版本号(模块): 0001</pre></div></div>'
)

RAW_SINGLE = {
    "1.序号": "1",
    "2.产品名称": "LME3960单相双模模块",
    "3.产品硬件信息": "D-SM-LH-SZLH",
    "4.产品软件信息": "LDSX_3960B",
    "5.版本信息": "V0001-210425",
    "6.厂商代码": "LH",
    "7.芯片代码": "3960",
    "8.网省信息": "",
    "9.是否南网订单": "否",
    "10.备注": "",
}

RAW_MULTI = [
    RAW_SINGLE,
    {
        "1.序号": "2",
        "2.产品名称": "宽带双模通信单元",
        "8.网省信息": "广东",
        "9.是否南网订单": "是",
        "10.备注": "第二产品备注",
    },
]


def check(condition, name, detail=''):
    global PASSED
    if condition:
        PASSED += 1
        print(f'  ✅ {name}')
    else:
        FAILED.append(name)
        print(f'  ❌ {name}' + (f'   （{detail}）' if detail else ''))


def case_environment():
    print('\n[0] AutoGen 依赖状态')
    if AUTOGEN_AVAILABLE:
        print('  ℹ️  AutoGen 可用，本脚本只验证归一化逻辑')
    else:
        print(f'  ⚠️  AutoGen 不可用：{autogen_unavailable_reason()}')
        print('  ℹ️  归一化逻辑仍可验证（不依赖 autogen 包）')
    check(True, '依赖状态可查询（不作为失败项）')


def case_select_product():
    print('\n[1] 产品选择')
    products = [dict(RAW_SINGLE), dict(RAW_MULTI[1])]
    first, matched = select_product(products)
    check(matched is False and first['1.序号'] == '1', '未指定时取第一个产品')

    picked, matched = select_product(products, user_serial='2')
    check(matched and picked['1.序号'] == '2', '按序号 2 命中第二个产品')

    picked, matched = select_product(products, user_name='宽带双模通信单元')
    check(matched and picked['1.序号'] == '2', '按产品名称命中第二个产品')

    picked, matched = select_product(products, user_serial='9')
    check(not matched and picked['1.序号'] == '1', '未匹配时回退第一个产品')


def case_normalize_order():
    print('\n[2] 订单结果归一化 + 兜底')
    logs = []
    result = normalize_order_result(RAW_SINGLE, SOUTH_HTML, log_callback=logs.append)
    check(set(STEP2_LABELS).issubset(result.keys()), '包含 10 个标准字段', str(list(result.keys())))
    check('1.序号' not in result, '不再保留 "1.序号" 这类带序号键')
    check(result['备注'].startswith('网省设置：南网标准 60'), '备注由 HTML 兜底补齐', repr(result['备注'][:24]))
    check(result['是否南网订单'] == '是', '南网判定被纠正为「是」')
    check(any('订单兜底' in line for line in logs), '兜底动作写入日志', str(logs))


def case_multi_product():
    print('\n[3] 多产品')
    result = normalize_order_result(RAW_MULTI, SOUTH_HTML)
    check(result.get('_multi_product_count') == 2, '记录产品数量为 2', result.get('_multi_product_count'))
    all_products = result.get('_all_products') or []
    check(len(all_products) == 2, '_all_products 含 2 个产品', str(len(all_products)))
    check(all('1.序号' not in item for item in all_products), '_all_products 内也已归一化')
    check(all_products[1]['备注'] == '第二产品备注', '第二个产品保留自己的备注', all_products[1]['备注'][:20])

    picked = normalize_order_result(RAW_MULTI, SOUTH_HTML, user_serial='2')
    check(picked['产品名称'] == '宽带双模通信单元', '指定序号 2 时选中第二个产品', picked['产品名称'])


def case_normalize_config():
    print('\n[4] 配置结果归一化')
    raw = {'1.序号': '1', '2.产品名称': '单相双模通信模块', '8.网省信息': '广东', '9.是否南网订单': '是', '10.备注': 'x'}
    result = normalize_config_result(raw)
    check(set(STEP2_LABELS).issubset(result.keys()), '配置侧同样是 10 个标准字段')
    check(result['产品名称'] == '单相双模通信模块', '键名归一化后取值正确', result['产品名称'])
    check(result['备注'] == 'x', '配置侧备注不做订单兜底', result['备注'])


def case_empty():
    print('\n[5] 边界')
    check(normalize_order_result(None, SOUTH_HTML) == {}, 'None 输入返回空字典')
    check(normalize_config_result([]) == {}, '空列表返回空字典')
    detailed = normalize_order_result({}, SOUTH_HTML)
    check(detailed == {} or set(STEP2_LABELS).issubset(detailed.keys()), '空字典输入不崩')


def case_real_html(path):
    print(f'\n[6] 真实订单 HTML：{path}')
    with open(path, encoding='utf-8') as handle:
        html = handle.read()
    result = normalize_order_result(RAW_SINGLE, html)
    check(result['备注'].startswith('网省设置：南网标准'), '真实 HTML 补齐备注', repr(result['备注'][:24]))
    check(len(result['备注']) > 100, '备注内容完整', str(len(result['备注'])))


def main():
    parser = argparse.ArgumentParser(description='AutoGen 路径归一化/兜底自检')
    parser.add_argument('--html', help='追加一个真实订单 HTML 文件')
    args = parser.parse_args()

    print('=' * 70)
    print('AutoGen 路径归一化与兜底自检')
    print('=' * 70)

    case_environment()
    case_select_product()
    case_normalize_order()
    case_multi_product()
    case_normalize_config()
    case_empty()
    if args.html:
        case_real_html(args.html)

    print('\n' + '=' * 70)
    print(f'通过 {PASSED} 项，失败 {len(FAILED)} 项')
    if FAILED:
        for name in FAILED:
            print(f'  ❌ {name}')
        return 1
    print('✅ 全部通过')
    return 0


if __name__ == '__main__':
    sys.exit(main())
