# -*- coding: utf-8 -*-
"""
服务器健康检查线程

用于检查爬虫服务端是否可用；由 MainWindow 周期性启动。
"""

import logging

from PySide6.QtCore import QThread, Signal

logger = logging.getLogger("GUI_ServerCheckThread")


class ServerCheckThread(QThread):
    """服务器健康检查线程"""

    finished_signal = Signal(bool)  # 连接状态

    def __init__(self, api_client, parent=None):
        """
        Args:
            api_client: 具备 health_check() 的客户端（main_gui.APIClient）
            parent: Qt 父对象
        """
        super().__init__(parent)
        self.api_client = api_client

    def run(self):
        """执行健康检查"""
        try:
            is_connected = bool(self.api_client.health_check())
        except Exception as exc:  # noqa: BLE001
            logger.warning("服务端健康检查异常：%s", exc)
            is_connected = False
        self.finished_signal.emit(is_connected)
