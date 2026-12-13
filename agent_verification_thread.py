#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Agent 版核查线程（QThread）

与 verification_thread.VerificationWorkerThread 的**信号完全一致**，
GUI 只需要换一个 worker 类：

    log_signal / progress_signal / finished_signal
    order_extracted_signal / config_extracted_signal / step_status_signal

内部跑 agent_verification.run_pipeline：步骤2、步骤3 并行，步骤4 依赖两者输出。
"""

import asyncio
import logging
import time
from typing import Optional

from PySide6.QtCore import QThread, Signal

from agent_config import load_config, resolve_model

logger = logging.getLogger("AgentVerificationThread")


class AgentVerificationThread(QThread):
    """用 MiniAgent 跑「分析HTML / 分析配置（并行）→ 智能比对」"""

    log_signal = Signal(str)
    progress_signal = Signal(int, str)
    finished_signal = Signal(bool, str, dict)
    order_extracted_signal = Signal(dict)
    config_extracted_signal = Signal(dict)
    step_status_signal = Signal(int, str, bool, str)

    def __init__(self, zhipu_ai, order_html_content: str, config_text: str,
                 user_serial: str, user_name: str, prompts: dict,
                 config=None, force_refresh: bool = False, order_number: str = '',
                 bin_files=None, archive_paths=None, parent=None):
        super().__init__(parent)
        self.zhipu_ai = zhipu_ai
        self.order_html_content = order_html_content
        self.config_text = config_text
        self.user_serial = user_serial or ''
        self.user_name = user_name or ''
        self.prompts = prompts or {}
        self.config = config
        self.force_refresh = force_refresh
        self.order_number = order_number
        # 压缩包内 .bin 文件名（= 产品软件信息）
        self.bin_files = list(bin_files or [])
        # 包内其它相对路径（配置文件 member），用于取第 2 层目录名当产品名称
        self.archive_paths = list(archive_paths or [])

        self._loop = None
        self._task = None
        self._stopped = False

        try:
            self.agent_config = load_config()
            self.model_label = resolve_model(self.agent_config).get('label', '')
        except Exception:  # noqa: BLE001
            self.agent_config = None
            self.model_label = ''

    # ---------------- 控制

    def stop(self):
        self._stopped = True
        self.log_signal.emit("⚠️ 正在停止 Agent 核查...")
        loop, task = self._loop, self._task
        if loop and task:
            try:
                loop.call_soon_threadsafe(task.cancel)
            except RuntimeError:
                pass

    # ---------------- 回调

    def _on_log(self, message: str):
        self.log_signal.emit(message)

    def _on_step(self, number: int, status: str, model: str = ''):
        self.step_status_signal.emit(number, status, False, model or self.model_label)
        if status == 'running':
            text = {2: '正在分析订单 HTML...', 3: '正在分析生产配置...', 4: '正在进行智能比对...'}
            self.progress_signal.emit({2: 10, 3: 10, 4: 70}.get(number, 0), text.get(number, '处理中...'))
        elif status == 'success':
            self.progress_signal.emit({2: 55, 3: 55, 4: 100}.get(number, 0), '完成')

    def _on_event(self, name: str, payload: dict):
        """把工具调用过程打到日志（GUI 已按行着色）"""
        if name == 'tool.start':
            self.log_signal.emit(f"▶ {payload.get('name', '?')} {str(payload.get('arguments', ''))[:200]}")
        elif name == 'tool.end':
            flag = '✖' if payload.get('error') else '✔'
            self.log_signal.emit(f"{flag} {payload.get('name', '?')} 完成")

    # ---------------- 线程主体

    async def _run(self):
        from agent_verification import run_pipeline

        if self.agent_config is None:
            self.agent_config = load_config()

        return await run_pipeline(
            order_html=self.order_html_content,
            config_text=self.config_text,
            order_number=self.order_number,
            agent_config=self.agent_config,
            user_serial=self.user_serial,
            user_name=self.user_name,
            bin_files=self.bin_files,
            archive_paths=self.archive_paths,
            on_log=self._on_log,
            on_step=self._on_step,
            on_event=self._on_event,
            use_agent=True,
        )

    def run(self):
        started = time.time()
        try:
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)

            async def _main():
                self._task = asyncio.current_task()
                return await self._run()

            result = self._loop.run_until_complete(_main())

            if self._stopped:
                self.finished_signal.emit(False, "核查已停止", {})
                return

            if result.get('order_info'):
                self.order_extracted_signal.emit(result['order_info'])
            if result.get('config_info'):
                self.config_extracted_signal.emit(result['config_info'])

            if result.get('success'):
                cost = time.time() - started
                self.log_signal.emit(f"✅ Agent 核查完成，总耗时 {cost:.1f}s")
                self.finished_signal.emit(True, "核查成功", result.get('verification_result') or {})
            else:
                self.finished_signal.emit(False, result.get('error') or 'Agent 核查失败', {})

        except asyncio.CancelledError:
            self.finished_signal.emit(False, "核查已停止", {})
        except Exception as exc:  # noqa: BLE001
            logger.exception("Agent 核查异常")
            self.log_signal.emit(f"❌ Agent 核查异常：{type(exc).__name__}: {exc}")
            self.finished_signal.emit(False, f"Agent 核查异常：{exc}", {})
        finally:
            if self._loop:
                try:
                    self._loop.close()
                except Exception:  # noqa: BLE001
                    pass
