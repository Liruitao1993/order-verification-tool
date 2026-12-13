#!/usr/bin/env -S python
# -*- coding: utf-8 -*-

"""
自检：配置派生字段（第 2 层目录名 → 产品名称，.bin → 产品软件信息，
信息条目[04]/[05] → 版本信息）

覆盖：
- 日期归一（21-04-25 / 2021-04-25 / 25/7/29）
- 版本信息推导（V0001-210425、V2507-250729）
- .bin 文件挑选（单个 / 多个按产品名匹配）
- enrich 只补空值、不覆盖模型给出的 V 版本号
- 压缩包第 2 层目录名 → 产品名称
- 压缩包解析能带出 .bin 文件名
- Agent 上下文预算默认值与 Harness 透传

用法：
    python test_config_fields.py
"""

import os
import sys
import tempfile
import zipfile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config_archive import read_config_text  # noqa: E402
from config_fields import (  # noqa: E402
    derive_version_info,
    enrich_config_info,
    normalize_date,
    pick_bin_file,
    product_name_from_archive,
)
from config_schema import normalize_config_info  # noqa: E402

FAILED = []
PASSED = 0


def check(condition, name, detail=''):
    global PASSED
    if condition:
        PASSED += 1
        print(f'  ✅ {name}')
    else:
        FAILED.append(name)
        print(f'  ❌ {name}' + (f'   （{detail}）' if detail else ''))


USER_SAMPLE = """生产测试架配置参数
信息条目[02]：分类ID[0] 数据ID[01] 编码(字符)          外部厂商代码   LH
信息条目[03]：分类ID[0] 数据ID[02] 编码(字符)          外部芯片代码   LH
信息条目[04]：分类ID[0] 数据ID[03] 编码(BCD )          外部版本日期   21-04-25
信息条目[05]：分类ID[0] 数据ID[04] 编码(BCD )            外部版本号   0001
"""

OTHER_SAMPLE = """生产测试架配置参数
信息条目[04]：外部版本日期 25-07-29
信息条目[05]：外部版本号 2507
"""

# 真实的 SCXQ202612044 配置：外部码编号比另一套模板整体后移一位，
# 而且同一份配置里还有「内部厂商代码/内部芯片代码」——按编号取必错。
SHIFTED_SAMPLE = """生产测试架配置参数
信息条目[03]：分类ID[0] 数据ID[01] 编码(字符)          外部厂商代码   CT
信息条目[04]：分类ID[0] 数据ID[02] 编码(字符)          外部芯片代码   90
信息条目[05]：分类ID[0] 数据ID[03] 编码(BCD )          外部版本日期   26-03-05
信息条目[06]：分类ID[0] 数据ID[04] 编码(BCD )            外部版本号   2603
信息条目[07]：分类ID[0] 数据ID[05] 编码(字符)          内部厂商代码   LH
信息条目[08]：分类ID[0] 数据ID[06] 编码(字符)          内部芯片代码   90
"""


def case_date():
    print('\n[1] 日期归一')
    check(normalize_date('21-04-25') == '210425', '21-04-25 → 210425', normalize_date('21-04-25'))
    check(normalize_date('2021-04-25') == '210425', '2021-04-25 → 210425', normalize_date('2021-04-25'))
    check(normalize_date('25/7/29') == '250729', '25/7/29 → 250729', normalize_date('25/7/29'))
    check(normalize_date('乱码') == '', '非法输入返回空', normalize_date('乱码'))


def case_version():
    print('\n[2] 版本信息推导')
    check(derive_version_info(USER_SAMPLE) == 'V0001-210425',
          '外部版本号 0001 + 21-04-25 → V0001-210425', derive_version_info(USER_SAMPLE))
    check(derive_version_info(OTHER_SAMPLE) == 'V2507-250729',
          '外部版本号 2507 + 25-07-29 → V2507-250729', derive_version_info(OTHER_SAMPLE))
    check(derive_version_info('只有 信息条目[05] 外部版本号 0001') == '', '缺日期时不推导')
    check(derive_version_info('') == '', '空文本返回空')


def case_bin():
    print('\n[3] .bin 挑选')
    one = ['LDSX_3960B_HSNW698(STD)_AMR(STD)_017F(2M_POE_Z0_2606120925)_B1010.bin']
    check(pick_bin_file(one) == one[0], '单个 .bin 直接返回')

    multi = [
        'LDSX_3960B_HSNW698(STD)_AMR(STD)_017F(2M_POE_Z0_2606120925)_B1010.bin',
        'LDSX_3960B_HSNW698(STD)_AMR(STD)_D10B(2M_POE_Z0_2605151053)_B1010.bin',
    ]
    picked = pick_bin_file(multi, '宽带双模通信单元（单相智能网关电能表）')
    check(picked in multi, '多个 .bin 也能选出（不报错）', picked)
    check(pick_bin_file([]) == '', '空列表返回空')


def case_enrich():
    print('\n[4] enrich：派生字段取值')
    info = normalize_config_info({'1.序号': '1', '2.产品名称': 'LME3960单相双模模块'})
    enriched, notes = enrich_config_info(
        info, USER_SAMPLE,
        ['LDSX_3960B_HSNW698(STD)_AMR(STD)_017F(2M_POE_Z0_2606120925)_B1010.bin'])
    check(enriched['产品软件信息'].endswith('.bin'), '产品软件信息用 .bin 文件名补齐',
          enriched['产品软件信息'][:40])
    check(enriched['版本信息'] == 'V0001-210425', '版本信息按条目推导', enriched['版本信息'])
    check(len(notes) >= 2, '产生补齐说明', str(notes))

    # .bin 全名就是产品软件信息：模型写成版本串时以压缩包为准
    info = normalize_config_info({'1.序号': '1', '4.产品软件信息': '程序总版本 017F', '5.版本信息': 'V9999-999999'})
    enriched, notes = enrich_config_info(info, USER_SAMPLE, ['LDSX_3960B_REAL.bin'])
    check(enriched['产品软件信息'] == 'LDSX_3960B_REAL.bin', '.bin 覆盖模型给的软件版本串',
          enriched['产品软件信息'])
    check(any('原值：程序总版本' in note for note in notes), '覆盖时记录原值', str(notes))
    check(enriched['版本信息'] == 'V0001-210425', '信息条目优先于模型给出的其它版本号',
          enriched['版本信息'])

    # 模型常只抄日期、漏掉外部版本号 → 用完整推导值补全
    info = normalize_config_info({'1.序号': '1', '5.版本信息': '21-04-25'})
    enriched, notes = enrich_config_info(info, USER_SAMPLE, [])
    check(enriched['版本信息'] == 'V0001-210425', '只有日期时补全为完整版本信息', enriched['版本信息'])
    check(any('版本信息' in note for note in notes), '改写时记录说明', str(notes))

    # 只是顺序/分隔符不同（21-04-25 0001）→ 统一成 V 格式
    info = normalize_config_info({'1.序号': '1', '5.版本信息': '21-04-25 0001'})
    enriched, _ = enrich_config_info(info, USER_SAMPLE, [])
    check(enriched['版本信息'] == 'V0001-210425', '日期与版本号顺序不同时统一写法',
          enriched['版本信息'])

    # 模型把同一版本写了两遍（实测出现在交互式对话里）
    info = normalize_config_info({'1.序号': '1', '5.版本信息': '21-04-25 (0001); 21-04-25 (0001)'})
    enriched, _ = enrich_config_info(info, USER_SAMPLE, [])
    check(enriched['版本信息'] == 'V0001-210425', '同一版本重复两遍也统一写法',
          enriched['版本信息'])

    info = normalize_config_info({'1.序号': '1', '5.版本信息': '0001'})
    enriched, _ = enrich_config_info(info, USER_SAMPLE, [])
    check(enriched['版本信息'] == 'V0001-210425', '只有版本号时补全为完整版本信息', enriched['版本信息'])

    info = normalize_config_info({'1.序号': '1', '5.版本信息': '2507-250729'})
    enriched, notes = enrich_config_info(info, USER_SAMPLE, [])
    check(enriched['版本信息'] == 'V0001-210425', '与信息条目无关的写法以推导值为准',
          enriched['版本信息'])
    check(any('为准' in note for note in notes), '覆盖时记录原值', str(notes))


def case_codes():
    print('\n[5] 厂商代码 / 芯片代码（只认外部码，按标签不看编号）')
    from config_fields import (derive_chip_code, derive_inner_chip_code,
                               derive_inner_vendor_code, derive_vendor_code)

    check(derive_vendor_code(USER_SAMPLE) == 'LH', '按标签取外部厂商代码',
          derive_vendor_code(USER_SAMPLE))
    check(derive_chip_code(USER_SAMPLE) == 'LH', '按标签取外部芯片代码',
          derive_chip_code(USER_SAMPLE))
    check(derive_vendor_code('无代码') == '', '缺失时返回空')
    check(derive_vendor_code('内部厂商代码   LH') == '', '没有外部标签时不拿内部码顶替')

    # 另一套模板：外部码编号整体后移（真实的 SCXQ202612044 配置就是这样）
    check(derive_vendor_code(SHIFTED_SAMPLE) == 'CT', '编号错位时仍取到外部厂商代码 CT',
          derive_vendor_code(SHIFTED_SAMPLE))
    check(derive_chip_code(SHIFTED_SAMPLE) == '90', '编号错位时仍取到外部芯片代码 90',
          derive_chip_code(SHIFTED_SAMPLE))
    check(derive_vendor_code(SHIFTED_SAMPLE) != derive_inner_vendor_code(SHIFTED_SAMPLE),
          '外部码与内部码确实是两个值',
          f"{derive_vendor_code(SHIFTED_SAMPLE)}/{derive_inner_vendor_code(SHIFTED_SAMPLE)}")
    check(derive_inner_chip_code(SHIFTED_SAMPLE) == '90', '内部芯片代码可单独取出（仅诊断）')

    info = normalize_config_info({'1.序号': ''})
    enriched, notes = enrich_config_info(info, USER_SAMPLE, [])
    check(enriched['序号'] == '1', '序号为空时补 1', enriched['序号'])
    check(enriched['厂商代码'] == 'LH', '厂商代码为空时补齐', enriched['厂商代码'])
    check(enriched['芯片代码'] == 'LH', '芯片代码为空时补齐', enriched['芯片代码'])
    check(any('厂商代码' in note for note in notes), '补齐代码时记录说明', str(notes))

    # 模型取成了「内部厂商代码」：必须改回外部码，并说清楚原因
    info = normalize_config_info({'1.序号': '2', '6.厂商代码': 'LH', '7.芯片代码': '90'})
    enriched, notes = enrich_config_info(info, SHIFTED_SAMPLE, [])
    check(enriched['厂商代码'] == 'CT', '模型的内部厂商代码被改成外部码 CT',
          enriched['厂商代码'])
    check(any('内部厂商代码' in note for note in notes), '覆盖时点明取成了内部码',
          str([n for n in notes if '厂商' in n]))
    check(enriched['芯片代码'] == '90', '芯片代码与外部码一致时保持', enriched['芯片代码'])
    check(enriched['序号'] == '2', '序号有值时不动', enriched['序号'])

    # 模型给了个完全无关的值：配置里的外部码是唯一权威
    info = normalize_config_info({'1.序号': '1', '6.厂商代码': 'ZW'})
    enriched, notes = enrich_config_info(info, USER_SAMPLE, [])
    check(enriched['厂商代码'] == 'LH', '与配置不一致时以外部厂商代码为准',
          enriched['厂商代码'])
    check(any('为准' in note for note in notes), '覆盖无关值时记录原值', str(notes))


def case_product_name():
    print('\n[6] 产品名称取压缩包第 2 层目录名')

    two_levels = ['SCXQ202609332软件包-WW26090211/LME3960单相双模模块/LDSX_3960B_A.bin']
    check(product_name_from_archive(two_levels) == 'LME3960单相双模模块',
          '两级目录取第 2 层', product_name_from_archive(two_levels))

    one_level = ['LME3960单相双模模块/LDSX_3960B_A.bin']
    check(product_name_from_archive(one_level) == 'LME3960单相双模模块',
          '包内只有一层目录时取该层', product_name_from_archive(one_level))

    member = 'SCXQ202609332软件包-WW26090211/LME3960单相双模模块/生产测试架配置参数-单相.txt'
    check(product_name_from_archive([member]) == 'LME3960单相双模模块',
          '配置文件 member 也能推出目录名', product_name_from_archive([member]))

    multi = ['包/LME3960单相双模模块/a.bin', '包/宽带双模通信单元/b.bin']
    check(product_name_from_archive(multi) == '', '多产品目录不猜（返回空）',
          product_name_from_archive(multi))

    check(product_name_from_archive([]) == '', '无路径时返回空')
    check(product_name_from_archive(['包/说明文档/a.txt']) == '', '说明类目录不算产品名',
          product_name_from_archive(['包/说明文档/a.txt']))

    # 模型抄了开头的工装/脚本标识时，用目录名纠正
    info = normalize_config_info({
        '1.序号': '1',
        '2.产品名称': 'LME3960_DSX_NW&DH_CSGZ_20251009_V1.002',
    })
    enriched, notes = enrich_config_info(info, USER_SAMPLE, two_levels)
    check(enriched['产品名称'] == 'LME3960单相双模模块', '工装标识被目录名替换', enriched['产品名称'])
    check(any('第 2 层目录名' in note for note in notes), '替换时记录说明', str(notes))

    # 没有目录依据时保留模型值
    info = normalize_config_info({'1.序号': '1', '2.产品名称': '模型给的名字'})
    enriched, _ = enrich_config_info(info, USER_SAMPLE, [])
    check(enriched['产品名称'] == '模型给的名字', '无目录依据时保留模型值', enriched['产品名称'])


def case_whitelist():
    print('\n[7] 白名单开关（订单备注 ↔ 配置开关状态）')
    from config_fields import derive_whitelist_state, extract_whitelist_from_remark

    state, raw = derive_whitelist_state('白名单开关状态：01(打开)')
    check(state == '打开', '01(打开) → 打开', f'{state} | {raw}')

    for text, expected in (
        ('白名单开关状态：00(关闭)', '关闭'),
        ('白名单开关状态：02(关闭)', '关闭'),
        ('白名单开关状态: 打开', '打开'),
        ('白名单开关状态：关闭', '关闭'),
        ('白名单开关状态：1', '打开'),
    ):
        check(derive_whitelist_state(text)[0] == expected, f'{text} → {expected}',
              derive_whitelist_state(text)[0])

    check(derive_whitelist_state('没有这一项')[0] == '', '没有白名单行时返回空')

    for remark, expected in (
        ('网省设置湖南-2.2M 模块型号：B1D0X-LH11A 白名单打开', '打开'),
        ('白名单关闭', '关闭'),
        ('白名单：开启', '打开'),
        ('白名单:关', '关闭'),
        ('网省设置：南网标准 60', ''),
        ('', ''),
    ):
        check(extract_whitelist_from_remark(remark) == expected,
              f'备注「{remark[:18]}」→ {expected or "空"}', extract_whitelist_from_remark(remark))

    # 订单兜底会把备注里的白名单抽成字段（步骤3 直接比对）
    from order_fallback import _fill_one

    target = {'备注': '网省设置湖南-2.2M 模块型号：B1D0X-LH11A 白名单打开'}
    notes = []
    _fill_one(target, target['备注'], notes, '订单信息')
    check(target.get('白名单开关') == '打开', '订单兜底补出白名单开关', str(target.get('白名单开关')))

    # 配置侧 enrich 也会补该字段
    info = normalize_config_info({'1.序号': '1'})
    enriched, _ = enrich_config_info(info, '白名单开关状态：01(打开)', [])
    check(enriched.get('白名单开关') == '打开', '配置侧派生白名单开关',
          str(enriched.get('白名单开关')))


def case_archive_bins():
    print('\n[8] 压缩包解析带出 .bin')
    folder = tempfile.mkdtemp(prefix='cfg_test_')
    zip_path = os.path.join(folder, 'SCXQ202609332_test.zip')
    with zipfile.ZipFile(zip_path, 'w') as zf:
        zf.writestr('生产测试架配置参数-单相-测试.txt', USER_SAMPLE)
        zf.writestr('LDSX_3960B_TEST.bin', b'\x00\x01')

    result = read_config_text(zip_path)
    check(result.get('bin_files') == ['LDSX_3960B_TEST.bin'],
          '从 zip 里拿到 .bin 文件名', str(result.get('bin_files')))
    check('V0001-210425' == derive_version_info(result['text']), 'zip 内文本可推导版本信息')

    for name in os.listdir(folder):
        os.remove(os.path.join(folder, name))
    os.rmdir(folder)


def case_agent_budget():
    print('\n[9] Agent 上下文预算')
    import agent_config

    check(agent_config.AgentConfig().context_budget >= 65536,
          '默认预算 ≥ 64K 字节', str(agent_config.AgentConfig().context_budget))

    if not agent_config.is_available():
        print('  ℹ️  MiniAgent 不可用，跳过 Harness 透传检查')
        return

    from agent_api import build_harness
    config = agent_config.load_config()
    app = build_harness(config=config)
    check(app.context_budget >= 65536, 'Harness 使用配置里的预算', str(app.context_budget))


def main():
    print('=' * 70)
    print('配置派生字段自检')
    print('=' * 70)

    case_date()
    case_version()
    case_bin()
    case_enrich()
    case_codes()
    case_product_name()
    case_whitelist()
    case_archive_bins()
    case_agent_budget()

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
