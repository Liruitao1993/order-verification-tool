# -*- coding: utf-8 -*-
"""
爬虫工作线程

启动服务端抓取任务并轮询状态。服务端是串行执行的（同一浏览器不能并发导航），
所以这里要同时认识 running 与 queued 两种状态，并把轮询上限放宽到 15 分钟。
"""

import logging

from PySide6.QtCore import QThread, Signal

logger = logging.getLogger("GUI_CrawlWorkerThread")

# 服务端串行执行，排队时也会占时间，给足 15 分钟
MAX_POLL_SECONDS = 900


class CrawlWorkerThread(QThread):
    """爬虫任务工作线程"""

    log_signal = Signal(str)
    progress_signal = Signal(int, str)  # 进度, 状态描述
    finished_signal = Signal(bool, str, dict)  # 成功, 消息, 结果数据

    def __init__(self, api_client, order_number: str,
                 login_url: str, username: str, password: str, parent=None):
        super().__init__(parent)
        self.api_client = api_client
        self.order_number = order_number
        self.login_url = login_url
        self.username = username
        self.password = password
        self.task_id = None
        self._is_stopped = False  # 停止标志

    def stop(self):
        """停止爬虫线程（同时请求服务端取消任务）"""
        self._is_stopped = True
        if self.task_id and self.api_client:
            try:
                self.api_client.stop_task(self.task_id)
            except Exception as exc:  # noqa: BLE001
                logger.error("停止服务端任务失败: %s", exc)

    def run(self):
        """执行爬虫任务"""
        try:
            self.log_signal.emit(f"正在启动爬虫任务: {self.order_number}")
            result = self.api_client.start_crawl(
                self.order_number,
                self.login_url,
                self.username,
                self.password
            )

            if not result or 'task_id' not in result:
                self.finished_signal.emit(False, "启动爬虫任务失败", {})
                return

            self.task_id = result['task_id']
            self.log_signal.emit(f"任务已启动，Task ID: {self.task_id}")
            self.progress_signal.emit(10, "任务已启动，等待爬虫工作...")

            for i in range(MAX_POLL_SECONDS):
                if self._is_stopped:
                    self.log_signal.emit("⚠ 爬虫任务已被用户停止")
                    self.finished_signal.emit(False, "任务已被用户停止", {})
                    return

                status_data = self.api_client.get_crawl_status(self.task_id)

                if not status_data:
                    self.log_signal.emit(f"轮询 {i+1} 次: 无法获取状态")
                else:
                    status = status_data.get('status')
                    self.log_signal.emit(f"轮询 {i+1} 次: 状态={status}")

                    if status == 'completed':
                        self.progress_signal.emit(100, "订单抓取完成！")
                        result_data = status_data.get('result', {})
                        self.finished_signal.emit(True, "订单抓取成功", result_data)
                        return

                    elif status == 'failed':
                        error_msg = status_data.get('message', '未知错误')
                        self.finished_signal.emit(False, f"抓取失败: {error_msg}", {})
                        return

                    elif status == 'cancelled':
                        self.finished_signal.emit(False, "任务已被取消", {})
                        return

                    elif status == 'running':
                        progress = 10 + int((i + 1) / MAX_POLL_SECONDS * 80)
                        self.progress_signal.emit(progress, f"爬虫正在运行中... ({i+1}s)")

                    elif status in ('queued', 'pending'):
                        # 服务端串行执行，前面有任务时先排队
                        self.progress_signal.emit(5, f"排队等待中... ({i+1}s)")

                self.msleep(1000)  # 等待 1 秒

            self.finished_signal.emit(False, "任务超时", {})

        except Exception as e:
            logger.error("爬虫线程异常: %s", e)
            self.finished_signal.emit(False, f"发生异常: {str(e)}", {})
