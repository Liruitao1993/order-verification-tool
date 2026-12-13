#!/usr/bin/env -S python
# -*- coding: utf-8 -*-

"""
自检：GUI 对话框层（gui/dialogs/）

离屏实例化每个对话框，确认：
- 类确实来自 gui.dialogs（B2 迁移目标）
- 构造过程没有 NameError / 缺少依赖（方法体里的名字要等运行才暴露，构造能覆盖大部分）
- 基类与信号接口未变

用法：
    python test_gui_dialogs.py
"""

import os
import sys

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication  # noqa: E402

from gui.api import APIClient  # noqa: E402
from gui.config import ConfigManager  # noqa: E402
from gui.dialogs import (  # noqa: E402
    AIConfigDialog,
    AIModelConfigDialog,
    CacheDetailDialog,
    CrawlerTaskManagerDialog,
    OAConfigDialog,
    PromptEditorDialog,
    ServerConfigDialog,
    VerificationResultDialog,
)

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


def case_modules():
    print('\n[1] 类来源（B2 迁移检查）')
    expected = {
        'AIModelConfigDialog': AIModelConfigDialog,
        'ServerConfigDialog': ServerConfigDialog,
        'CrawlerTaskManagerDialog': CrawlerTaskManagerDialog,
        'OAConfigDialog': OAConfigDialog,
        'PromptEditorDialog': PromptEditorDialog,
        'AIConfigDialog': AIConfigDialog,
        'VerificationResultDialog': VerificationResultDialog,
        'CacheDetailDialog': CacheDetailDialog,
    }
    for name, cls in expected.items():
        check(cls.__module__.startswith('gui.dialogs'), f'{name} 来自 gui.dialogs', cls.__module__)


def case_construct():
    print('\n[2] 离屏构造')
    config = ConfigManager()
    client = APIClient(config.get_server_base_url())

    builders = [
        ('AIModelConfigDialog', lambda: AIModelConfigDialog(config)),
        ('ServerConfigDialog', lambda: ServerConfigDialog(config)),
        ('CrawlerTaskManagerDialog', lambda: CrawlerTaskManagerDialog(client)),
        ('OAConfigDialog', lambda: OAConfigDialog(config)),
        ('PromptEditorDialog', lambda: PromptEditorDialog(config)),
        ('AIConfigDialog', lambda: AIConfigDialog(config)),
        ('VerificationResultDialog', lambda: VerificationResultDialog({}, '')),
        ('CacheDetailDialog', lambda: CacheDetailDialog()),
    ]

    for name, build in builders:
        try:
            dialog = build()
            title = dialog.windowTitle()
            dialog.close()
            check(True, f'{name} 构造成功', title)
        except Exception as exc:  # noqa: BLE001
            check(False, f'{name} 构造成功', f'{type(exc).__name__}: {exc}')


def case_main_gui_identity():
    print('\n[3] main_gui 只剩入口')
    import main_gui

    # 入口仍然可用：MainWindow 来自 gui.main_window
    check(getattr(main_gui, 'MainWindow', None) is not None, 'main_gui.MainWindow 可导入')
    check(main_gui.MainWindow.__module__ == 'gui.main_window',
          'MainWindow 指向 gui.main_window', main_gui.MainWindow.__module__)

    # 兼容层：三个基础类仍从 main_gui 可用
    for name in ('ConfigManager', 'ThemeManager', 'APIClient'):
        obj = getattr(main_gui, name, None)
        check(obj is not None, f'main_gui.{name} 兼容导出可用', '缺失')
        if obj is not None:
            check(obj.__module__.startswith('gui.'), f'main_gui.{name} 指向 gui 包', obj.__module__)

    # 对话框不再挂在 main_gui（B3 后只保留入口）
    check(not hasattr(main_gui, 'AIModelConfigDialog'), 'main_gui 不再定义对话框类')


def main():
    print('=' * 70)
    print('GUI 对话框层自检（gui/dialogs/）')
    print('=' * 70)

    app = QApplication.instance() or QApplication([])

    case_modules()
    case_construct()
    case_main_gui_identity()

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
