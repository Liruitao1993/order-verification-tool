#!/usr/bin/env -S python
# -*- coding: utf-8 -*-

"""
自检：订单 HTML 程序化兜底（order_fallback）

用途：
    1. 确认能从订单 HTML 抓出「产品软件-备注」；
    2. 确认模型漏提取时（备注空 / 网省空 / 南网判否）能补齐与纠正；
    3. 确认不覆盖模型已给出的非空值；
    4. 确认多产品按出现顺序分配备注；
    5. 回归 config_schema.check_south_grid 的备注判据（原文是「Bootloader版本:」不含「号」）。

用法：
    python test_order_fallback.py            # 只用合成样本
    python test_order_fallback.py --html <订单html>   # 追加真实订单 HTML 用例
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config_schema import check_south_grid, normalize_config_info
from order_fallback import (
    apply_order_fallback,
    extract_form_snapshot_fields,
    extract_province,
    extract_remarks,
    extract_report_row_fields,
    is_south_remark,
)
from order_crawler import inject_report_row

FAILED = []
PASSED = 0

SOUTH_HTML = (
    '<div><span>产品软件-备注</span></div><div><div><pre>'
    '网省设置：南网标准 60 Bootloader版本: 01 硬件版本号(模块): 0001 硬件发布日期(模块): 210425</pre>'
    '</div><textarea tabindex="-1">网省设置：南网标准 60 Bootloader版本: 01</textarea></div>'
)

EMPTY_HTML = '<div><span>产品软件-备注</span></div><div><pre>   </pre></div>'


def check(condition, name, detail=''):
    global PASSED
    if condition:
        PASSED += 1
        print(f'  ✅ {name}')
    else:
        FAILED.append(name)
        print(f'  ❌ {name}' + (f'   （{detail}）' if detail else ''))


def case_extract():
    print('\n[1] 备注文本抽取')
    remarks = extract_remarks(SOUTH_HTML)
    check(len(remarks) == 1, '同一段备注（pre 与 textarea 重复）去重为 1 条', str(remarks))
    check('网省设置：南网标准 60' in remarks[0], '备注内容被完整保留', remarks[0][:40] if remarks else '空')
    check(extract_remarks(EMPTY_HTML) == [], '空白备注不计入')
    check(extract_remarks('') == [], '空 HTML 返回空列表')
    check(extract_remarks('<html><body>无备注</body></html>') == [], '无「产品软件-备注」返回空列表')


def case_province():
    print('\n[2] 网省反推与南网判定')
    check(extract_province('网省设置云南（64） Bootloader版本:01') == '云南', '「网省设置云南（64）」→云南')
    check(extract_province('网省设置：广东 60 Bootloader版本: 01') == '广东', '「网省设置：广东 60」→广东')
    check(extract_province('网省设置：南网标准 60 Bootloader版本: 01') == '', '「南网标准」不含省份时返回空')
    check(extract_province('') == '', '空文本返回空')
    check(is_south_remark('网省设置：南网标准 60'), '「南网标准」判为南网')
    check(is_south_remark('网省设置海南（99）'), '南网省份判为南网')
    check(not is_south_remark('网省设置浙江-2.2M'), '浙江不判为南网')


def case_fill_when_empty():
    print('\n[3] 模型漏提取时补齐')
    result = normalize_config_info(
        {'1.序号': '1', '2.产品名称': 'LME3960', '8.网省信息': '', '9.是否南网订单': '否', '10.备注': ''}
    )
    notes = apply_order_fallback(result, SOUTH_HTML)
    check(result['备注'].startswith('网省设置：南网标准 60'), '备注已从 HTML 补齐', repr(result['备注'][:30]))
    check(result['是否南网订单'] == '是', '是否南网订单由「否」纠正为「是」', result['是否南网订单'])
    check(len(notes) == 2, '产生 2 条补齐说明（备注 + 南网判定）', str(notes))
    consistent, detail = check_south_grid(result)
    check(consistent, '补齐后南网校验一致', detail)


def case_keep_model_value():
    print('\n[4] 不覆盖模型已给出的非空值')
    html_guangdong = SOUTH_HTML + '<div>省局：广东</div>'
    result = normalize_config_info(
        {'1.序号': '1', '8.网省信息': '广东', '9.是否南网订单': '是', '10.备注': '模型自己的备注'}
    )
    notes = apply_order_fallback(result, html_guangdong)
    check(result['备注'] == '模型自己的备注', '备注保持模型值')
    check(result['网省信息'] == '广东', '网省信息保持模型值（页面有出处）')
    check(notes == [], '无补齐动作时不产生说明', str(notes))

    # 备注是模型给的（不含南网字样）时，不能凭 HTML 把「否」改掉
    result = normalize_config_info({'1.序号': '1', '9.是否南网订单': '否', '10.备注': '自定义备注'})
    apply_order_fallback(result, SOUTH_HTML)
    check(result['是否南网订单'] == '否', '备注非 HTML 原文时不做南网纠正', result['是否南网订单'])


def case_multi_product():
    print('\n[5] 多产品按顺序分配备注')
    html = (
        '<span>产品软件-备注</span><pre>备注甲 Bootloader版本: 01</pre>'
        '<span>产品软件-备注</span><pre>备注乙 Bootloader版本: 02</pre>'
    )
    first = normalize_config_info({'1.序号': '1', '2.产品名称': '产品A', '10.备注': ''})
    order_info = dict(first)
    order_info['_all_products'] = [
        dict(first),
        normalize_config_info({'1.序号': '2', '2.产品名称': '产品B', '10.备注': ''}),
    ]
    apply_order_fallback(order_info, html)
    check(order_info['备注'] == '备注甲 Bootloader版本: 01', '第一个产品取第一条备注', order_info['备注'])
    check(
        order_info['_all_products'][1]['备注'] == '备注乙 Bootloader版本: 02',
        '第二个产品取第二条备注',
        order_info['_all_products'][1]['备注'],
    )


def case_check_south_grid_remark():
    print('\n[6] 南网校验判据回归')
    info = {'网省信息': '', '备注': '网省设置：南网标准 60 Bootloader版本: 01', '是否南网订单': '是'}
    consistent, detail = check_south_grid(info)
    check(consistent, '原文「Bootloader版本:」能被识别为版本块', detail)
    check('备注含版本块=True' in detail, '说明里显示备注命中', detail)
    info = {'网省信息': '', '备注': '无版本信息', '是否南网订单': '否'}
    consistent, _ = check_south_grid(info)
    check(consistent, '无版本块且无省份时判「否」一致')


def case_no_html():
    print('\n[7] 边界')
    result = normalize_config_info({'1.序号': '1', '10.备注': ''})
    check(apply_order_fallback(result, '') == [], '空 HTML 不做兜底')
    check(result['备注'] == '', '空 HTML 时备注仍为空')
    check(apply_order_fallback({}, SOUTH_HTML) == [], '非字典结果直接返回')


REPORT_ROW_HTML = (
    '<html><body>'
    '<section data-source="报表列表行" data-order="SCXQ202609332">'
    '<h3>报表列表行</h3><table>'
    '<tr><th>省局</th><td>南网</td></tr>'
    '<tr><th>芯片ID</th><td>不设置</td></tr>'
    '<tr><th>产品名称</th><td>LME3960单相双模模块</td></tr>'
    '</table></section>'
    '<div>表单内容</div>'
    '</body></html>'
)

PROVINCE_ROW_HTML = (
    '<html><body><section data-source="报表列表行"><table>'
    '<tr><th>省局</th><td>广东</td></tr>'
    '</table></section></body></html>'
)


def case_report_row():
    print('\n[8] 报表列表行（省局）')
    row = extract_report_row_fields(REPORT_ROW_HTML)
    check(row.get('省局') == '南网', '解析出省局=南网', str(row))
    check(row.get('芯片ID') == '不设置', '解析出其它列', row.get('芯片ID', ''))

    result = normalize_config_info({'1.序号': '1', '9.是否南网订单': '否', '10.备注': '自定义备注'})
    notes = apply_order_fallback(result, REPORT_ROW_HTML)
    check(result['是否南网订单'] == '是', '省局=南网 → 是否南网订单纠正为「是」', result['是否南网订单'])
    check(result['网省信息'] == '', '「南网」不当成省份写进网省信息', result['网省信息'])
    check(any('省局' in note for note in notes), '日志说明来源是省局', str(notes))

    result = normalize_config_info({'1.序号': '1', '9.是否南网订单': '否'})
    apply_order_fallback(result, PROVINCE_ROW_HTML)
    check(result['网省信息'] == '广东', '省局=广东 → 网省信息补齐为广东', result['网省信息'])
    check(result['是否南网订单'] == '是', '广东属于南网 → 判「是」')

    result = normalize_config_info({'1.序号': '1'})
    check(apply_order_fallback(result, '<html><body>无列表行</body></html>') == [], '无列表行区块时不报错')


def case_inject_row():
    print('\n[9] 列表行注入与解析往返')
    html = inject_report_row('<html><body><p>详情</p></body></html>', {'省局': '南网', '备注': 'a<b>'})
    check(html.find('报表列表行') < html.find('<p>详情</p>'), '区块插在详情内容之前')
    fields = extract_report_row_fields(html)
    check(fields.get('省局') == '南网', '注入后能原样解析回来', str(fields))
    check(fields.get('备注') == 'a<b>', '值里的尖括号被正确反转义', fields.get('备注', ''))
    check(inject_report_row('<p>x</p>', {}) == '<p>x</p>', '空列表行不改动 HTML')



def case_province_clean():
    print('\n[10] 网省信息只保留省份')
    result = normalize_config_info(
        {'1.序号': '1', '8.网省信息': '南网', '9.是否南网订单': '是', '10.备注': '网省设置：南网标准 60'}
    )
    notes = apply_order_fallback(result, SOUTH_HTML)
    check(result['网省信息'] == '', '「南网」不是省份，被清空', result['网省信息'])
    check(any('不是省份' in note for note in notes), '日志说明清空原因', str(notes))

    result = normalize_config_info({'1.序号': '1', '8.网省信息': '广东60'})
    apply_order_fallback(result, SOUTH_HTML + '<div>省局：广东</div>')
    check(result['网省信息'] == '广东', '「广东60」归一为广东', result['网省信息'])

    result = normalize_config_info({'1.序号': '1', '8.网省信息': '山东'})
    notes = apply_order_fallback(result, SOUTH_HTML + '<div>省局：山东</div>')
    check(result['网省信息'] == '山东', '合法省份不被改动', result['网省信息'])
    check(not any('网省信息' in note for note in notes), '合法省份不产生说明', str(notes))


def case_province_evidence():
    print('\n[11] 网省信息必须有出处')
    html_with = '<html><body><div>网省设置：云南（64）</div></body></html>'
    html_without = '<html><body><div>网省设置：南网标准 60</div></body></html>'

    result = normalize_config_info({'1.序号': '1', '8.网省信息': '云南'})
    notes = apply_order_fallback(result, html_with)
    check(result['网省信息'] == '云南', '页面里有云南时保留', result['网省信息'])

    result = normalize_config_info({'1.序号': '1', '8.网省信息': '云南'})
    notes = apply_order_fallback(result, html_without)
    check(result['网省信息'] == '', '页面里没有云南时清空（疑似臆造）', result['网省信息'])
    check(any('找不到出处' in note for note in notes), '日志说明清空原因', str(notes))


SNAPSHOT_HTML = (
    '<html><body>'
    '<section data-source="表单字段快照" data-order="SCXQ202609332">'
    '<h3>表单字段快照</h3><table>'
    '<tr><th>厂商代码</th><td>LH（力合微）</td></tr>'
    '<tr><th>芯片代码</th><td>LH（力合微-南网单/双模）</td></tr>'
    '<tr><th>省局</th><td>南网</td></tr>'
    '</table></section>'
    '</body></html>'
)


def case_form_snapshot():
    print('\n[12] 运行时 DOM 快照（页面上有、HTML 里没有）')
    fields = extract_form_snapshot_fields(SNAPSHOT_HTML)
    check(fields.get('芯片代码', '').startswith('LH'), '解析出芯片代码', fields.get('芯片代码', ''))
    check(fields.get('厂商代码', '').startswith('LH'), '解析出厂商代码', fields.get('厂商代码', ''))

    result = normalize_config_info(
        {'1.序号': '1', '6.厂商代码': '', '7.芯片代码': '', '9.是否南网订单': '否'}
    )
    notes = apply_order_fallback(result, SNAPSHOT_HTML)
    check(result['芯片代码'].startswith('LH'), '芯片代码从快照补齐', result['芯片代码'])
    check(result['厂商代码'].startswith('LH'), '厂商代码从快照补齐', result['厂商代码'])
    check(result['是否南网订单'] == '是', '快照里的省局=南网 → 判「是」', result['是否南网订单'])
    check(any('运行时 DOM' in note for note in notes), '日志说明来源', str(notes))

    # 不覆盖模型已给出的值
    result = normalize_config_info({'1.序号': '1', '7.芯片代码': '90'})
    apply_order_fallback(result, SNAPSHOT_HTML)
    check(result['芯片代码'] == '90', '模型给出的芯片代码不被覆盖', result['芯片代码'])


def case_real_html(path):
    print(f'\n[13] 真实订单 HTML：{path}')
    with open(path, encoding='utf-8') as handle:
        html = handle.read()
    remarks = extract_remarks(html)
    check(len(remarks) >= 1, '抓到「产品软件-备注」', f'{len(remarks)} 条')
    if remarks:
        check('网省设置：南网标准' in remarks[0], '备注含网省设置', remarks[0][:40])
        check(len(remarks[0]) > 100, '备注内容完整（>100 字符）', str(len(remarks[0])))
    empty = normalize_config_info({'1.序号': '1', '2.产品名称': 'LME3960', '10.备注': ''})
    apply_order_fallback(empty, html)
    check(bool(empty['备注']), '空备注被真实 HTML 补齐', str(len(empty['备注'])))
    check(empty['是否南网订单'] == '是', '真实 HTML 判定为南网', empty['是否南网订单'])

    # 表单字段快照（重新抓取后才会有）：芯片代码/厂商代码应能补齐
    snapshot = extract_form_snapshot_fields(html)
    if snapshot:
        check(bool(snapshot.get('芯片代码')), '快照里抓到芯片代码', snapshot.get('芯片代码', ''))
        check(bool(snapshot.get('厂商代码')), '快照里抓到厂商代码', snapshot.get('厂商代码', ''))
        filled = normalize_config_info({'1.序号': '1', '6.厂商代码': '', '7.芯片代码': ''})
        apply_order_fallback(filled, html)
        check(bool(filled['芯片代码']), '芯片代码从快照补齐', filled['芯片代码'])
        check(bool(filled['厂商代码']), '厂商代码从快照补齐', filled['厂商代码'])
    else:
        print('  ℹ️  该 HTML 没有表单字段快照区块（旧抓取产物），跳过快照断言')


def main():
    parser = argparse.ArgumentParser(description='订单备注兜底自检')
    parser.add_argument('--html', help='追加一个真实订单 HTML 文件')
    args = parser.parse_args()

    print('=' * 70)
    print('订单 HTML 程序化兜底自检')
    print('=' * 70)

    case_extract()
    case_province()
    case_fill_when_empty()
    case_keep_model_value()
    case_multi_product()
    case_check_south_grid_remark()
    case_no_html()
    case_report_row()
    case_inject_row()
    case_province_clean()
    case_province_evidence()
    case_form_snapshot()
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
