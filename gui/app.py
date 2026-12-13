#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
订单审核工具 - 重构后的GUI入口
从 main_gui.py 拆分后的主入口
"""

import sys
import os
import logging
import threading

# PyInstaller --windowed 模式下 sys.stdout/stderr 可能为 None，需要重定向到 devnull
if sys.stdout is None:
    sys.stdout = open(os.devnull, 'w')
if sys.stderr is None:
    sys.stderr = open(os.devnull, 'w')

# 启用 faulthandler 来捕捉段错误
try:
    import faulthandler
    faulthandler.enable()
except Exception:
    pass

# 全局异常钩子
def _global_excepthook(exc_type, exc_value, exc_tb):
    # 忽略键盘中断（用户按Ctrl+C）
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

# 线程异常钩子
def _thread_excepthook(args):
    # 忽略键盘中断
    if args.exc_type is KeyboardInterrupt:
        return
    import traceback
    error_msg = ''.join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
    try:
        logging.getLogger('GUI_Main').critical(f"[THREAD EXCEPTHOOK] {error_msg}")
    except Exception:
        pass

threading.excepthook = _thread_excepthook

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSize

# 导入重构后的模块
from gui.main_window import MainWindow
from gui.config import ThemeManager, ConfigManager

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("logs/gui_client.log", encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger("GUI_Main")


def main():
    """主函数"""
    # 创建应用
    app = QApplication(sys.argv)
    app.setApplicationName("订单审核工具")
    app.setOrganizationName("YourCompany")
    app.setApplicationVersion("1.0.0")

    # 加载配置
    config_manager = ConfigManager()

    # 应用主题
    theme = config_manager.get_theme()
    if theme == ThemeManager.DARK_THEME:
        ThemeManager.apply_dark_theme(app)
    else:
        ThemeManager.apply_light_theme(app)

    logger.info(f"应用主题: {theme}")

    # 创建并显示主窗口
    window = MainWindow()
    window.show()

    logger.info("GUI客户端启动成功")

    # 运行应用
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
