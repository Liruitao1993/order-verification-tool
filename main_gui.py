#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
订单审核工具 - PySide6 桌面客户端（入口）

B3 之后主体在 gui/main_window.py，这里只保留：
- 打包态 stdout/stderr 重定向
- 全局/线程异常钩子
- 日志初始化
- 入口调用

用法：python main_gui.py
"""

import sys
import logging
import os
import threading

# PyInstaller --windowed 模式下 sys.stdout/stderr 可能为 None，需要重定向到 devnull
if sys.stdout is None:
    sys.stdout = open(os.devnull, 'w')
if sys.stderr is None:
    sys.stderr = open(os.devnull, 'w')

# Qt 6 不再自带字体，PySide6 的 lib/fonts 目录不存在时会刷
# `QFontDatabase: Cannot find font directory ...`。指向系统字体目录即可。
os.environ.setdefault(
    'QT_QPA_FONTDIR',
    os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts'),
)

# 启用 faulthandler 来捕捉段错误
try:
    import faulthandler
    faulthandler.enable()
except Exception:
    pass


def _global_excepthook(exc_type, exc_value, exc_tb):
    """全局异常钩子：忽略 Ctrl+C，其余写日志后交给默认处理"""
    if exc_type is KeyboardInterrupt:
        return
    import traceback
    error_msg = ''.join(traceback.format_exception(exc_type, exc_value, exc_tb))
    try:
        logging.getLogger('GUI_Main').critical(f"[GLOBAL EXCEPTHOOK] {error_msg}")
    except Exception:
        pass
    sys.__excepthook__(exc_type, exc_value, exc_tb)


sys.excepthook = _global_excepthook


def _thread_excepthook(args):
    """线程异常钩子：忽略 Ctrl+C"""
    if args.exc_type is KeyboardInterrupt:
        return
    import traceback
    error_msg = ''.join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
    try:
        logging.getLogger('GUI_Main').critical(f"[THREAD EXCEPTHOOK] {error_msg}")
    except Exception:
        pass


threading.excepthook = _thread_excepthook

# 配置日志
os.makedirs("logs", exist_ok=True)
_console_handler = logging.StreamHandler()
_console_handler.setLevel(logging.WARNING)  # 终端只留警告与错误，INFO 全部进文件
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("logs/gui_client.log", encoding='utf-8'),
        _console_handler
    ]
)
logger = logging.getLogger("GUI_Main")

# 兼容旧引用：main_gui.MainWindow / ConfigManager / ThemeManager / APIClient 仍然可用
from gui.api import APIClient  # noqa: E402
from gui.config import ConfigManager, ThemeManager  # noqa: E402
from gui.main_window import MainWindow, main  # noqa: E402


if __name__ == "__main__":
    main()
