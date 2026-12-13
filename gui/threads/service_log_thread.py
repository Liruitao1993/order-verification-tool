# -*- coding: utf-8 -*-
"""
服务端日志订阅线程

背景：爬虫服务是独立进程，它的 stdout/日志文件在服务端那边。为了在 GUI 的
「日志」页签里直接看到服务端输出，服务端提供了 `GET /logs/tail?offset=`，
这里按偏移量增量拉取，把新行通过 Signal 送回主线程。
"""

import logging

import requests
from PySide6.QtCore import QThread, Signal

logger = logging.getLogger("GUI_ServiceLogThread")


class ServiceLogThread(QThread):
    """轮询服务端日志（增量）"""

    lines_signal = Signal(list)   # 新日志行
    state_signal = Signal(bool)   # 是否连通

    def __init__(self, base_url: str, interval_ms: int = 1000, parent=None):
        super().__init__(parent)
        self.base_url = base_url.rstrip('/')
        self.interval_ms = max(300, int(interval_ms))
        self._stopped = False
        self._offset = 0
        self._connected = None

    def set_base_url(self, base_url: str):
        if base_url and base_url != self.base_url:
            self.base_url = base_url.rstrip('/')
            self._offset = 0

    def stop(self):
        """请求停止（下一次循环退出）"""
        self._stopped = True

    def _set_connected(self, value: bool):
        if value != self._connected:
            self._connected = value
            self.state_signal.emit(value)

    def run(self):
        while not self._stopped:
            try:
                response = requests.get(
                    f'{self.base_url}/logs/tail',
                    params={'offset': self._offset, 'limit': 400},
                    timeout=5,
                )
                if response.status_code == 200:
                    data = response.json() or {}
                    self._offset = int(data.get('offset') or 0)
                    lines = data.get('lines') or []
                    self._set_connected(True)
                    if lines:
                        self.lines_signal.emit(lines)
                else:
                    self._set_connected(False)
            except Exception:  # noqa: BLE001  服务没起时静默重试
                self._set_connected(False)

            self.msleep(self.interval_ms)
