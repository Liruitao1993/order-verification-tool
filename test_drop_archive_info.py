#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
自检：压缩包解析信息展示 + 按包内产品名自动选产品

覆盖：
- config_fields.product_names_from_archive / match_archive_product
- 配置页「📦 压缩包解析结果」面板文字（订单号 / 产品名称 / 包内文件清单 / .bin）
- 唯一产品目录自动填入「产品名称」；多目录不猜
- 抓单后用包内产品名匹配订单产品（两个产品时员工不用手选），匹配不上才弹窗
- 预热线程：AI 未初始化时不起线程

用法：
    QT_QPA_PLATFORM=offscreen python test_drop_archive_info.py
"""

import os
import sys

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication  # noqa: E402

import gui.main_window as mw_module  # noqa: E402
from config_fields import match_archive_product, product_names_from_archive  # noqa: E402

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


BIN_NAME = 'LDSX_3960B_HSNW698(STD)_AMR(STD)_017F(2M_POE_Z0_2606120925)_B1010.bin'


def sample_info(products=None, archive='SCXQ202609332软件包-WW26090211.rar'):
    """构造一份 read_config_text() 风格的解析结果"""
    products = products or ['LME3960单相双模模块']
    members = ['SCXQ202609332软件包/说明.txt']
    for product in products:
        members.append(f'SCXQ202609332软件包/{product}/生产测试架配置参数-单相.txt')
        members.append(f'SCXQ202609332软件包/{product}/{BIN_NAME}')
    member = f'SCXQ202609332软件包/{products[0]}/生产测试架配置参数-单相.txt'
    return {
        'text': '生产测试架配置参数\n产品名称：\n外部版本号：0001\n外部版本日期：21-04-25\n',
        'member': member,
        'members': members,
        'bin_files': [f'SCXQ202609332软件包/{product}/{BIN_NAME}' for product in products],
        'archive': archive,
        'encoding': 'gb18030',
        'low_confidence': False,
        'source_path': f'E:/tmp/{archive}',
    }


def new_window():
    window = mw_module.MainWindow()
    # 关掉有副作用的启动动作（本自检不跑爬虫、不连服务端）
    window.start_auto_pipeline = lambda order_number: None
    window.preheat_thread = None
    window.zhipu_ai = None
    return window


def case_fields():
    print('\n[1] 包内产品目录与匹配')
    single = sample_info()
    names = product_names_from_archive([single['member']] + single['bin_files'] + single['members'])
    check(names == ['LME3960单相双模模块'], '唯一产品目录可识别', str(names))

    two = sample_info(['LME3960单相双模模块', 'LME3960三相双模模块'])
    names2 = product_names_from_archive([two['member']] + two['members'])
    check(len(names2) == 2, '两个产品目录都识别出来', str(names2))
    check('说明.txt' not in names2, '顶层/说明文件不算产品目录', str(names2))

    hit = match_archive_product(names2, ['LME3960三相双模模块'])
    check(hit == ('LME3960三相双模模块', 'LME3960三相双模模块'), '精确匹配', str(hit))

    hit = match_archive_product(['LME3960单相双模模块'], ['单相双模模块(南网)'])
    check(hit[1] == '单相双模模块(南网)', '包含关系可匹配', str(hit))

    hit = match_archive_product(names2, ['单相双模模块'])
    check(hit == ('LME3960单相双模模块', '单相双模模块'), '只命中一个候选才返回', str(hit))

    hit = match_archive_product(names2, ['3960双模模块'])
    check(hit == ('', ''), '两个候选都像时不猜', str(hit))

    hit = match_archive_product(['LME3960单相双模模块'], ['ABCD9999其他产品'])
    check(hit == ('', ''), '完全对不上返回空', str(hit))


def case_render():
    print('\n[2] 压缩包解析结果面板')
    window = new_window()
    window.config_text.last_load_result = sample_info()
    window.config_text.setPlainText(sample_info()['text'])
    window._render_archive_info('E:/tmp/SCXQ202609332软件包-WW26090211.rar')
    text = window.archive_summary_text.toPlainText()
    check('SCXQ202609332' in text, '显示订单号')
    check('LME3960单相双模模块' in text, '显示产品名称')
    check('包内文件（共 3 个）' in text, '显示包内文件总数')
    check('生产测试架配置参数-单相.txt' in text, '显示选中的配置文件')
    check(BIN_NAME in text, '显示 .bin（= 产品软件信息）')
    check('gb18030' in text, '显示编码')
    check(window._archive_info.get('order_number') == 'SCXQ202609332', '解析结果可结构化取用')
    window.close()


def case_auto_fill():
    print('\n[3] 拖包后自动填产品名称')
    window = new_window()
    window.config_text.last_load_result = sample_info()
    window._auto_fill_product_from_archive()
    check(window.product_name.text() == 'LME3960单相双模模块', '唯一目录自动填入', window.product_name.text())

    window2 = new_window()
    window2.config_text.last_load_result = sample_info(
        ['LME3960单相双模模块', 'LME3960三相双模模块'])
    window2._auto_fill_product_from_archive()
    check(window2.product_name.text() == '', '多目录不猜，留给抓单后匹配', window2.product_name.text())
    window.close()
    window2.close()


def case_auto_select_after_crawl():
    print('\n[4] 抓单后按包内产品名自动选产品')
    # 场景 A：订单两个产品，包里有唯一产品目录 → 自动匹配，不弹窗
    window = new_window()
    window.config_text.last_load_result = sample_info(['LME3960三相双模模块'])
    dialog_calls = []
    window.show_product_selection_dialog = lambda order_info: dialog_calls.append(order_info)
    window._auto_select_product_after_crawl({
        '产品名称': 'LME3960单相双模模块',
        '物料名称': 'LME3960三相双模模块',
    })
    check(window.product_name.text() == 'LME3960三相双模模块', '自动选中匹配的产品', window.product_name.text())
    check(dialog_calls == [], '没有打扰员工弹窗')

    # 场景 B：压缩包两个目录，订单两个产品 → 仍能唯一匹配
    window = new_window()
    window.config_text.last_load_result = sample_info(
        ['LME3960单相双模模块', 'LME3960三相双模模块'])
    dialog_calls = []
    window.show_product_selection_dialog = lambda order_info: dialog_calls.append(order_info)
    window._auto_select_product_after_crawl({
        '产品名称': 'LME3960单相双模模块',
        '物料名称': 'LME3960三相双模模块',
    })
    check(window.product_name.text() == 'LME3960单相双模模块', '多产品包也能按订单名挑对', window.product_name.text())
    check(dialog_calls == [], '仍不弹窗')

    # 场景 C：对不上 → 才弹窗
    window = new_window()
    window.config_text.last_load_result = sample_info(['完全不同的产品目录'])
    dialog_calls = []
    window.show_product_selection_dialog = lambda order_info: dialog_calls.append(order_info)
    window._auto_select_product_after_crawl({
        '产品名称': 'LME3960单相双模模块',
        '物料名称': 'LME3960三相双模模块',
    })
    check(len(dialog_calls) == 1, '对不上时弹窗让员工选')

    # 场景 D：订单只有一个产品 → 直接用它
    window = new_window()
    window.config_text.last_load_result = {}
    dialog_calls = []
    window.show_product_selection_dialog = lambda order_info: dialog_calls.append(order_info)
    window._auto_select_product_after_crawl({'产品名称': 'LME3960单相双模模块'})
    check(window.product_name.text() == 'LME3960单相双模模块', '单产品订单自动选中')
    check(dialog_calls == [], '单产品不弹窗')
    window.close()


def case_preheat_guard():
    print('\n[5] 步骤2 预热的前置条件')
    window = new_window()
    window.config_text.last_load_result = sample_info()
    window.config_text.setPlainText(sample_info()['text'])
    window._start_step2_preheat()
    check(window.preheat_thread is None, 'AI 未初始化时不起预热线程')
    window.close()


def main():
    global PASSED, FAILED
    _app = QApplication.instance() or QApplication(sys.argv[:1])

    print('=' * 70)
    print('自检：压缩包解析信息 + 自动选产品')
    print('=' * 70)

    case_fields()
    case_render()
    case_auto_fill()
    case_auto_select_after_crawl()
    case_preheat_guard()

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
