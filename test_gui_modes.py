#!/usr/bin/env -S python
# -*- coding: utf-8 -*-
"""
自检：默认极简界面 / 开发者模式开关（gui/main_window.py + gui/config/config_manager.py）

- 极简模式下调试控件不可见，员工流程控件可见
- 切到开发者模式后全部可见，切回后全部隐藏
- 停止按钮显隐联动（极简模式只在核查运行中显示）
- 开发者模式持久化往返（用 config.ini 的临时副本，不写用户真实配置）

注意：构造 MainWindow 前关掉了三个有副作用的启动动作（启动服务端 / 订阅服务端日志 /
初始化模型客户端），避免自检弹模态框或拉起子进程。

用法：
    QT_QPA_PLATFORM=offscreen python test_gui_modes.py
"""

import os
import shutil
import sys
import tempfile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication  # noqa: E402

from gui.config import ConfigManager  # noqa: E402
from gui.main_window import MainWindow  # noqa: E402

FAILED = []
PASSED = 0

# 开发者模式才显示的控件
DEV_ONLY_WIDGETS = [
    'step_flow_widget', 'product_group', 'crawl_button',
    'step1_button', 'step2_button', 'step3_button', 'force_refresh_checkbox',
    'autogen_mode_checkbox', 'agent_mode_checkbox', 'auto_pipeline_checkbox',
    'view_cache_button', 'reset_button', 'config_info_label', 'connect_server_btn',
]

# 两种模式都保留的控件（时间统计在简洁模式下也显示，用于统计工具效率）
ALWAYS_WIDGETS = [
    'order_number_input', 'config_text', 'verify_button',
    'overall_conclusion_label', 'status_label', 'server_status_label',
    'time_stats_group',
]


def check(condition, name, detail=''):
    global PASSED
    if condition:
        PASSED += 1
        print(f'  ✅ {name}')
    else:
        FAILED.append(name)
        print(f'  ❌ {name}' + (f'   （{detail}）' if detail else ''))


def tab_index(tabs, keyword):
    for index in range(tabs.count()):
        if keyword in tabs.tabText(index):
            return index
    return -1


def build_window():
    """离屏构造主窗口（屏蔽启动副作用）"""
    patched = {}
    for name in ('start_service_log_tail', 'try_auto_start_server', 'init_zhipu_ai'):
        patched[name] = getattr(MainWindow, name)
        setattr(MainWindow, name, lambda self: None)
    try:
        window = MainWindow()
    finally:
        for name, original in patched.items():
            setattr(MainWindow, name, original)
    return window


def case_simple_mode(window):
    print('\n[1] 极简模式：调试控件不可见')
    window.set_developer_mode(False, persist=False)

    for name in DEV_ONLY_WIDGETS:
        widget = getattr(window, name)
        check(not widget.isVisible(), f'{name} 隐藏', 'isVisible=True')

    check(not window.toolbar_stop_server_action.isVisible(), '工具栏「停止服务」隐藏')

    visible_tools = [a for a in window.tools_menu.actions() if a.isVisible()]
    check(len(visible_tools) == 1 and visible_tools[0] is window.exit_action,
          '工具菜单只剩「退出」', [a.text() for a in visible_tools])

    for keyword in ('HTML预览', 'Agent'):
        index = tab_index(window.right_tabs, keyword)
        check(index >= 0 and not window.right_tabs.isTabVisible(index),
              f'配置区页签「{keyword}」隐藏')
    index = tab_index(window.right_tabs, '配置输入')
    check(window.right_tabs.isTabVisible(index), '配置区页签「配置输入」可见')

    for keyword in ('HTML源码', '日志'):
        index = tab_index(window.result_tabs, keyword)
        check(index >= 0 and not window.result_tabs.isTabVisible(index),
              f'输出区页签「{keyword}」隐藏')
    for keyword in ('订单信息', '配置信息', '核查结果'):
        index = tab_index(window.result_tabs, keyword)
        check(window.result_tabs.isTabVisible(index), f'输出区页签「{keyword}」可见')

    for name in ALWAYS_WIDGETS:
        widget = getattr(window, name)
        check(widget.isVisible(), f'{name} 可见')
    check(window.result_dock.isVisible(), '输出区面板可见')
    check(window.dev_mode_badge.text() == '👤 简洁模式', '状态栏徽标为简洁模式',
          window.dev_mode_badge.text())
    check(not window.dev_mode_action.isChecked(), '视图菜单勾选项未勾选')


def case_developer_mode(window):
    print('\n[2] 开发者模式：全部调试能力可见')
    window.set_developer_mode(True, persist=False)

    for name in DEV_ONLY_WIDGETS:
        widget = getattr(window, name)
        check(widget.isVisible(), f'{name} 可见')

    check(window.toolbar_stop_server_action.isVisible(), '工具栏「停止服务」可见')

    hidden_tools = [a.text() for a in window.tools_menu.actions() if not a.isVisible()]
    check(not hidden_tools, '工具菜单全部条目可见', hidden_tools)

    for keyword in ('HTML预览', 'Agent'):
        index = tab_index(window.right_tabs, keyword)
        check(window.right_tabs.isTabVisible(index), f'配置区页签「{keyword}」可见')
    for keyword in ('HTML源码', '日志'):
        index = tab_index(window.result_tabs, keyword)
        check(window.result_tabs.isTabVisible(index), f'输出区页签「{keyword}」可见')

    for name in ALWAYS_WIDGETS:
        widget = getattr(window, name)
        check(widget.isVisible(), f'{name} 仍可见')

    check(window.dev_mode_badge.text() == '🛠 开发者模式', '状态栏徽标为开发者模式',
          window.dev_mode_badge.text())
    check(window.dev_mode_action.isChecked(), '视图菜单勾选项已勾选')

    print('\n[3] 切回极简模式：重新隐藏')
    window.set_developer_mode(False, persist=False)
    hidden_again = [name for name in DEV_ONLY_WIDGETS if getattr(window, name).isVisible()]
    check(not hidden_again, '调试控件全部重新隐藏', hidden_again)
    check(not window.toolbar_stop_server_action.isVisible(), '工具栏「停止服务」重新隐藏')


def case_stop_button(window):
    print('\n[4] 停止按钮显隐联动')
    window.set_developer_mode(False, persist=False)

    window.set_stop_buttons_enabled(True)
    check(window.stop_verify_button.isVisible() and window.stop_verify_button.isEnabled(),
          '极简模式：核查运行中显示停止按钮')
    window.set_stop_buttons_enabled(False)
    check(not window.stop_verify_button.isVisible(),
          '极简模式：核查结束后隐藏停止按钮')

    window.set_developer_mode(True, persist=False)
    check(window.stop_verify_button.isVisible(), '开发者模式：停止按钮常显')
    window.set_stop_buttons_enabled(True)
    check(window.stop_verify_button.isVisible(), '开发者模式：运行中仍可见')
    window.set_stop_buttons_enabled(False)
    check(window.stop_verify_button.isVisible(), '开发者模式：结束后仍常显')
    window.set_developer_mode(False, persist=False)


def case_persist_wiring(window):
    print('\n[5] 模式切换写回配置（不落盘真实 config.ini）')
    calls = []
    window.config_manager.save_developer_mode = lambda enabled: calls.append(enabled) or True

    window.set_developer_mode(True)
    check(calls == [True], '切到开发者模式时写回 True', str(calls))
    window.set_developer_mode(False)
    check(calls == [True, False], '切回极简模式时写回 False', str(calls))

    window.set_developer_mode(True, persist=False)
    check(calls == [True, False], 'persist=False 时不写回', str(calls))
    window.set_developer_mode(False, persist=False)


def case_config_roundtrip():
    print('\n[6] ConfigManager 持久化往返（临时副本）')
    source = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.ini')
    if not os.path.exists(source):
        check(False, 'config.ini 存在', source)
        return

    tmp_dir = tempfile.mkdtemp(prefix='gui_modes_')
    try:
        target = os.path.join(tmp_dir, 'config.ini')
        shutil.copy(source, target)
        manager = ConfigManager(target)
        original = manager.get_developer_mode()
        check(isinstance(original, bool), '缺省值可读取（默认极简）', str(original))

        check(manager.save_developer_mode(True) is True, '写入 True 成功')
        check(ConfigManager(target).get_developer_mode() is True, '重新读取为 True')
        check(manager.save_developer_mode(False) is True, '写入 False 成功')
        check(ConfigManager(target).get_developer_mode() is False, '重新读取为 False')

        # 缺 [SETTINGS] 节
        minimal = os.path.join(tmp_dir, 'minimal.ini')
        with open(minimal, 'w', encoding='utf-8') as f:
            f.write('[SERVER]\nbase_url = http://localhost:8000\n')
        manager = ConfigManager(minimal)
        check(manager.get_developer_mode() is False, '缺 SETTINGS 节时回落 False')
        check(manager.save_developer_mode(True) is True, '缺节时可写入')
        check(ConfigManager(minimal).get_developer_mode() is True, '写入后补出 SETTINGS 节')

        # 非法值
        broken = os.path.join(tmp_dir, 'broken.ini')
        with open(broken, 'w', encoding='utf-8') as f:
            f.write('[SETTINGS]\ndeveloper_mode = maybe\n')
        check(ConfigManager(broken).get_developer_mode() is False, '非法值回落 False')
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main():
    print('=' * 70)
    print('GUI 模式自检（极简界面 / 开发者模式）')
    print('=' * 70)

    app = QApplication.instance() or QApplication([])

    window = build_window()
    window.show()
    app.processEvents()
    try:
        check(window._developer_mode == window.config_manager.get_developer_mode(),
              '启动时按 config.ini 应用模式')
        case_simple_mode(window)
        case_developer_mode(window)
        case_stop_button(window)
        case_persist_wiring(window)
        case_config_roundtrip()
    finally:
        try:
            window.server_check_timer.stop()
        except Exception:  # noqa: BLE001
            pass
        window.close()
        window.deleteLater()
        app.processEvents()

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
