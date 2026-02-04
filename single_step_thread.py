#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
单步骤执行线程模块
用于单独执行三步核查流程中的每个步骤
"""

from PySide6.QtCore import QThread, Signal
import time
from typing import Optional, Dict, Any

class SingleStep1Thread(QThread):
    """步骤1线程: 提取订单信息"""
    log_signal = Signal(str)
    progress_signal = Signal(int, str)
    finished_signal = Signal(bool, str, dict)
    step_status_signal = Signal(int, str, bool, str)

    def __init__(self, zhipu_ai, html_content: str, prompt: str, config=None, force_refresh=False):
        super().__init__()
        self.zhipu_ai = zhipu_ai
        self.html_content = html_content
        self.prompt = prompt
        self.config = config
        self.force_refresh = force_refresh
        self._is_stopped = False

    def stop(self):
        self._is_stopped = True

    def run(self):
        try:
            self.log_signal.emit("🚀 开始执行步骤1: 提取订单信息")
            self.progress_signal.emit(10, "正在提取订单信息...")
            self.step_status_signal.emit(1, "running", False, "")

            if not self.zhipu_ai:
                raise Exception("AI服务未初始化")

            # 调用AI提取订单信息
            result = self.zhipu_ai.analyze_order_content(
                self.html_content,
                content_type="html",
                prompt=self.prompt
            )

            if self._is_stopped:
                self.step_status_signal.emit(1, "error", False, "")
                self.finished_signal.emit(False, "步骤1已停止", {})
                return

            if result:
                self.progress_signal.emit(100, "订单信息提取完成")
                self.step_status_signal.emit(1, "success", False, "")
                self.log_signal.emit(f"✅ 步骤1完成，提取到 {len(result)} 个字段")
                self.finished_signal.emit(True, "订单信息提取成功", result)
            else:
                self.step_status_signal.emit(1, "error", False, "")
                self.finished_signal.emit(False, "AI返回空结果", {})

        except Exception as e:
            self.log_signal.emit(f"❌ 步骤1执行失败: {e}")
            self.step_status_signal.emit(1, "error", False, "")
            self.finished_signal.emit(False, str(e), {})


class SingleStep2Thread(QThread):
    """步骤2线程: 提取配置信息"""
    log_signal = Signal(str)
    progress_signal = Signal(int, str)
    finished_signal = Signal(bool, str, dict)
    step_status_signal = Signal(int, str, bool, str)

    def __init__(self, zhipu_ai, config_text: str, prompt: str, config=None, force_refresh=False):
        super().__init__()
        self.zhipu_ai = zhipu_ai
        self.config_text = config_text
        self.prompt = prompt
        self.config = config
        self.force_refresh = force_refresh
        self._is_stopped = False

    def stop(self):
        self._is_stopped = True

    def run(self):
        try:
            self.log_signal.emit("🚀 开始执行步骤2: 提取配置信息")
            self.progress_signal.emit(10, "正在提取配置信息...")
            self.step_status_signal.emit(2, "running", False, "")

            if not self.zhipu_ai:
                raise Exception("AI服务未初始化")

            # 调用AI提取配置信息
            result = self.zhipu_ai.analyze_order_content(
                self.config_text,
                content_type="text",
                prompt=self.prompt
            )

            if self._is_stopped:
                self.step_status_signal.emit(2, "error", False, "")
                self.finished_signal.emit(False, "步骤2已停止", {})
                return

            if result:
                self.progress_signal.emit(100, "配置信息提取完成")
                self.step_status_signal.emit(2, "success", False, "")
                self.log_signal.emit(f"✅ 步骤2完成，提取到 {len(result)} 个字段")
                self.finished_signal.emit(True, "配置信息提取成功", result)
            else:
                self.step_status_signal.emit(2, "error", False, "")
                self.finished_signal.emit(False, "AI返回空结果", {})

        except Exception as e:
            self.log_signal.emit(f"❌ 步骤2执行失败: {e}")
            self.step_status_signal.emit(2, "error", False, "")
            self.finished_signal.emit(False, str(e), {})


class SingleStep3Thread(QThread):
    """步骤3线程: 核查比对"""
    log_signal = Signal(str)
    progress_signal = Signal(int, str)
    finished_signal = Signal(bool, str, dict)
    step_status_signal = Signal(int, str, bool, str)

    def __init__(self, zhipu_ai, order_info: dict, config_info: dict, prompt: str,
                 config=None, user_serial: str = "", user_name: str = "", force_refresh=False):
        super().__init__()
        self.zhipu_ai = zhipu_ai
        self.order_info = order_info
        self.config_info = config_info
        self.prompt = prompt
        self.config = config
        self.user_serial = user_serial
        self.user_name = user_name
        self.force_refresh = force_refresh
        self._is_stopped = False

    def stop(self):
        self._is_stopped = True

    def run(self):
        try:
            self.log_signal.emit("🚀 开始执行步骤3: 核查比对")
            self.progress_signal.emit(10, "正在进行核查比对...")
            self.step_status_signal.emit(3, "running", False, "")

            if not self.zhipu_ai:
                raise Exception("AI服务未初始化")

            # 用户输入覆盖
            if self.user_serial and '序号' in self.order_info:
                self.order_info['序号'] = self.user_serial
            if self.user_name and '产品名称' in self.order_info:
                self.order_info['产品名称'] = self.user_name

            # 构建核查输入
            verification_input = f"订单关键信息：{self.order_info} 生产配置关键信息：{self.config_info}"

            # 调用AI进行核查
            result = self.zhipu_ai.analyze_order_content(
                verification_input,
                content_type="text",
                prompt=self.prompt
            )

            if self._is_stopped:
                self.step_status_signal.emit(3, "error", False, "")
                self.finished_signal.emit(False, "步骤3已停止", {})
                return

            if result:
                self.progress_signal.emit(100, "核查比对完成")
                self.step_status_signal.emit(3, "success", False, "")
                self.log_signal.emit("✅ 步骤3完成: 核查比对成功")
                self.finished_signal.emit(True, "核查比对成功", result)
            else:
                self.step_status_signal.emit(3, "error", False, "")
                self.finished_signal.emit(False, "AI返回空结果", {})

        except Exception as e:
            self.log_signal.emit(f"❌ 步骤3执行失败: {e}")
            self.step_status_signal.emit(3, "error", False, "")
            self.finished_signal.emit(False, str(e), {})
