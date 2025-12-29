#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
三步核查工作线程
完整实现订单信息提取、配置信息提取、核查比对
"""

from PySide6.QtCore import QThread, Signal


class VerificationWorkerThread(QThread):
    """AI 核查工作线程 - 完整三步流程"""
    log_signal = Signal(str)
    progress_signal = Signal(int, str)  # 进度, 状态描述
    finished_signal = Signal(bool, str, dict)  # 成功, 消息, 结果数据
    order_extracted_signal = Signal(dict)  # 订单信息提取完成
    config_extracted_signal = Signal(dict)  # 配置信息提取完成

    def __init__(self, zhipu_ai, order_html_content: str, config_text: str,
                 user_serial: str, user_name: str, prompts: dict):
        super().__init__()
        self.zhipu_ai = zhipu_ai
        self.order_html_content = order_html_content
        self.config_text = config_text
        self.user_serial = user_serial
        self.user_name = user_name
        self.prompts = prompts
        self._is_stopped = False  # 停止标志

    def stop(self):
        """停止线程"""
        self._is_stopped = True
        self.log_signal.emit("⚠️ 正在停止核查...")

    def run(self):
        """执行三步核查流程"""
        try:
            # ========== 步骤1: 分析订单 HTML ==========
            if self._is_stopped:
                self.finished_signal.emit(False, "核查已停止", {})
                return

            self.log_signal.emit("开始步骤1: 分析订单 HTML 内容...")
            self.progress_signal.emit(10, "正在分析订单 HTML...")

            # 从配置文件获取提示词
            order_html_prompt = self.prompts.get('order_html_prompt', '')

            order_info = self.zhipu_ai.analyze_order_content(
                self.order_html_content,
                content_type="html",
                prompt=order_html_prompt
            )

            if self._is_stopped:
                self.finished_signal.emit(False, "核查已停止", {})
                return

            if not order_info:
                error_msg = "订单信息提取失败：AI 返回的 JSON 格式错误或无法解析"
                self.log_signal.emit(f"❌ {error_msg}")
                self.log_signal.emit("💡 提示：请查看日志文件了解详细的错误信息")
                self.finished_signal.emit(False, error_msg, {})
                return

            # 处理多产品匹配
            if isinstance(order_info, list):
                self.log_signal.emit(f"AI返回了{len(order_info)}个产品信息，尝试匹配...")
                selected = self._match_product(order_info)
                if selected:
                    order_info = selected
                else:
                    order_info = order_info[0] if len(order_info) > 0 else {}

            # 用户输入覆盖
            if self.user_serial:
                order_info['序号'] = self.user_serial
                self.log_signal.emit(f"使用用户输入的产品序号: {self.user_serial}")
            if self.user_name:
                order_info['产品名称'] = self.user_name
                self.log_signal.emit(f"使用用户输入的产品名称: {self.user_name}")

            if self._is_stopped:
                self.finished_signal.emit(False, "核查已停止", {})
                return

            self.order_extracted_signal.emit(order_info)
            self.log_signal.emit(f"✅ 步骤1完成: 提取到 {len(order_info)} 个订单字段")

            # ========== 步骤2: 分析生产配置 ==========
            if self._is_stopped:
                self.finished_signal.emit(False, "核查已停止", {})
                return

            self.progress_signal.emit(40, "正在分析生产配置...")
            self.log_signal.emit("开始步骤2: 分析生产配置信息...")

            # 从配置文件获取提示词
            config_prompt = self.prompts.get('config_prompt', '')

            config_info = self.zhipu_ai.analyze_order_content(
                self.config_text,
                content_type="text",
                prompt=config_prompt
            )

            if self._is_stopped:
                self.finished_signal.emit(False, "核查已停止", {})
                return

            if not config_info:
                error_msg = "配置信息提取失败：AI 返回的 JSON 格式错误或无法解析"
                self.log_signal.emit(f"❌ {error_msg}")
                self.log_signal.emit("💡 提示：请查看日志文件了解详细的错误信息")
                self.finished_signal.emit(False, error_msg, {})
                return

            # 处理多配置匹配
            if isinstance(config_info, list):
                self.log_signal.emit(f"AI返回了{len(config_info)}个配置信息，尝试匹配...")
                selected = self._match_product(config_info)
                if selected:
                    config_info = selected
                else:
                    config_info = config_info[0] if len(config_info) > 0 else {}

            # 用户输入覆盖
            if self.user_serial:
                config_info['序号'] = self.user_serial
                self.log_signal.emit(f"配置信息: 使用用户输入的序号: {self.user_serial}")
            if self.user_name:
                config_info['产品名称'] = self.user_name
                self.log_signal.emit(f"配置信息: 使用用户输入的产品名称: {self.user_name}")

            if self._is_stopped:
                self.finished_signal.emit(False, "核查已停止", {})
                return

            self.config_extracted_signal.emit(config_info)
            self.log_signal.emit(f"✅ 步骤2完成: 提取到 {len(config_info)} 个配置字段")

            # ========== 步骤3: 核查比对 ==========
            if self._is_stopped:
                self.finished_signal.emit(False, "核查已停止", {})
                return

            self.progress_signal.emit(70, "正在进行智能比对...")
            self.log_signal.emit("开始步骤3: 信息核查比对...")

            # 从配置文件获取提示词
            verification_prompt = self.prompts.get('verification_prompt', '')

            verification_input = f"订单关键信息：{order_info} 生产配置关键信息：{config_info}"
            self.log_signal.emit(f"核查输入准备完毕")

            verification_result = self.zhipu_ai.analyze_order_content(
                verification_input,
                content_type="text",
                prompt=verification_prompt
            )

            if self._is_stopped:
                self.finished_signal.emit(False, "核查已停止", {})
                return

            if verification_result:
                self.progress_signal.emit(100, "✅ 核查完成！")
                self.log_signal.emit("✅ 步骤3完成: 核查比对完成")
                self.finished_signal.emit(True, "核查成功", verification_result)
            else:
                error_msg = "AI 核查失败：AI 返回的 JSON 格式错误或无法解析"
                self.log_signal.emit(f"❌ {error_msg}")
                self.log_signal.emit("💡 提示：请查看日志文件了解详细的错误信息")
                self.finished_signal.emit(False, error_msg, {})

        except Exception as e:
            self.log_signal.emit(f"核查异常: {str(e)}")
            import traceback
            traceback.print_exc()
            self.finished_signal.emit(False, f"核查异常: {str(e)}", {})

    def _match_product(self, items: list) -> dict:
        """匹配用户指定的产品"""
        selected = None

        # 1. 尝试匹配序号
        if self.user_serial:
            for item in items:
                if str(item.get('序号')) == str(self.user_serial):
                    selected = item
                    self.log_signal.emit(f"匹配到序号为 {self.user_serial} 的产品")
                    break

        # 2. 如果没匹配到序号，尝试匹配产品名称
        if not selected and self.user_name:
            for item in items:
                if self.user_name in str(item.get('产品名称')):
                    selected = item
                    self.log_signal.emit(f"匹配到包含名称 '{self.user_name}' 的产品")
                    break

        return selected
