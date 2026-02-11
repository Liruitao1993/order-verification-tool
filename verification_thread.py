#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
三步核查工作线程
完整实现订单信息提取、配置信息提取、核查比对
支持缓存、并行执行和重试机制
"""

from PySide6.QtCore import QThread, Signal
import configparser
import time
import concurrent.futures
from result_cache import ResultCache

class VerificationWorkerThread(QThread):
    """AI 核查工作线程 - 完整三步流程"""
    log_signal = Signal(str)
    progress_signal = Signal(int, str)  # 进度, 状态描述
    finished_signal = Signal(bool, str, dict)  # 成功, 消息, 结果数据
    order_extracted_signal = Signal(dict)  # 订单信息提取完成
    config_extracted_signal = Signal(dict)  # 配置信息提取完成
    step_status_signal = Signal(int, str, bool, str)  # 步骤ID, 状态, 是否缓存, 模型名称

    def __init__(self, zhipu_ai, order_html_content: str, config_text: str,
                 user_serial: str, user_name: str, prompts: dict, config=None,
                 force_refresh=False):
        super().__init__()
        self.zhipu_ai = zhipu_ai
        self.order_html_content = order_html_content
        self.config_text = config_text
        self.user_serial = user_serial
        self.user_name = user_name
        self.prompts = prompts
        self.config = config
        self.force_refresh = force_refresh
        self._is_stopped = False  # 停止标志
        self.cache = ResultCache()

        # 初始化模型配置管理器（用于获取友好的模型名称）
        try:
            from model_config_manager import ModelConfigManager
            self.model_config_manager = ModelConfigManager()
        except Exception:
            self.model_config_manager = None

        # 从配置获取重试次数
        try:
            self.max_retries = int(self.config.get('SETTINGS', 'max_retries', fallback='3'))
        except:
            self.max_retries = 3

        # 设置 zhipu_ai 的日志回调，将日志重定向到GUI
        from zhipu_ai import set_log_callback
        set_log_callback(self._emit_log)

    def _emit_log(self, message: str):
        """将日志消息发送到GUI（线程安全）"""
        try:
            self.log_signal.emit(message)
        except Exception as e:
            print(f"发送日志信号失败: {e}")

    def _get_model_display_name(self, model_id: str) -> str:
        """
        获取模型的友好显示名称

        Args:
            model_id: 模型标识符（格式: "config:model_id" 或 "sdk:model_name"）

        Returns:
            友好的显示名称
        """
        try:
            if model_id.startswith("config:"):
                # 从模型配置获取名称
                actual_id = model_id.split(":", 1)[1]
                if self.model_config_manager:
                    model_cfg = self.model_config_manager.get_model(actual_id)
                    if model_cfg:
                        return f"{model_cfg.name}"
                return actual_id
            elif model_id.startswith("sdk:"):
                # SDK模式，返回模型名称
                return model_id.split(":", 1)[1]
            else:
                # 兼容旧格式
                return model_id
        except Exception:
            return model_id

    def stop(self):
        """停止线程"""
        self._is_stopped = True
        self.log_signal.emit("⚠️ 正在停止核查...")

    def run(self):
        """执行三步核查流程"""
        try:
            start_time = time.time()
            
            # ========== 步骤 1 & 2: 并行执行 ==========
            self.log_signal.emit("开始执行步骤1和步骤2 (并行模式)...")
            self.progress_signal.emit(5, "正在并行分析订单和配置...")

            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
                future_step1 = executor.submit(self._execute_step1)
                future_step2 = executor.submit(self._execute_step2)
                
                # 等待步骤1和步骤2完成
                order_info = future_step1.result()
                config_info = future_step2.result()

            if self._is_stopped:
                self.finished_signal.emit(False, "核查已停止", {})
                return

            if not order_info or not config_info:
                error_msg = "步骤1或步骤2提取失败，无法继续核查。"
                self.finished_signal.emit(False, error_msg, {})
                return

            self.order_extracted_signal.emit(order_info)
            self.config_extracted_signal.emit(config_info)

            # ========== 步骤3: 核查比对 ==========
            self.log_signal.emit("开始步骤3: 信息核查比对...")
            self.progress_signal.emit(70, "正在进行智能比对...")

            verification_result = self._execute_step3(order_info, config_info)

            if self._is_stopped:
                self.finished_signal.emit(False, "核查已停止", {})
                return

            if verification_result:
                total_time = time.time() - start_time
                self.log_signal.emit(f"✅ 核查全部完成！总耗时: {total_time:.2f}s")
                self.progress_signal.emit(100, f"✅ 核查完成！({total_time:.2f}s)")
                self.finished_signal.emit(True, "核查成功", verification_result)
            else:
                self.finished_signal.emit(False, "核查比对失败", {})

        except Exception as e:
            self.log_signal.emit(f"核查异常: {str(e)}")
            import traceback
            traceback.print_exc()
            self.finished_signal.emit(False, f"核查异常: {str(e)}", {})

    def _execute_step1(self):
        """执行步骤1: 分析订单HTML"""
        prompt = self.prompts.get('order_html_prompt', '')
        model = self._get_model_config('step1_model', 'glm-4.6v-flash')
        model_display = self._get_model_display_name(model)
        params = {"prompt": prompt, "model": model, "user_serial": self.user_serial, "user_name": self.user_name}

        # 构建包含用户输入的HTML内容
        html_input = self.order_html_content
        if self.user_serial or self.user_name:
            user_info_prefix = "\n\n【用户指定的产品信息】\n"
            if self.user_serial:
                user_info_prefix += f"产品序号: {self.user_serial}\n"
            if self.user_name:
                user_info_prefix += f"产品名称: {self.user_name}\n"
            user_info_prefix += "\n请根据上述用户指定的产品信息，从下面的HTML中提取对应产品的订单数据：\n\n"
            html_input = user_info_prefix + self.order_html_content
            self.log_signal.emit(f"📋 步骤1: 用户指定产品 - 序号: {self.user_serial or '未指定'}, 名称: {self.user_name or '未指定'}")

        # 1. 检查缓存（原始响应）
        result = None
        if not self.force_refresh:
            cached_raw = self.cache.get(2, html_input + "_raw", params)
            if cached_raw:
                self.log_signal.emit("⚡ 步骤2命中缓存（原始响应）")
                result = cached_raw['output']

        # 2. 调用API (带重试)
        if result is None:
            self.step_status_signal.emit(2, "running", False, model_display)
            result = self._call_ai_with_retry(html_input, "html", prompt, model)
            
            # 保存原始响应到缓存
            if result and not self.force_refresh:
                self.cache.set(2, html_input + "_raw", params, result, model)

        # 3. 统一处理结果（无论是从缓存还是API获取）
        if result:
            # 处理多产品匹配
            all_products = None
            if isinstance(result, list):
                all_products = [dict(p) for p in result]  # 深拷贝每个产品，避免循环引用
                matched = self._match_product(result)
                if matched:
                    result = matched
                elif len(result) > 0:
                    if len(result) > 1:
                        self.log_signal.emit(f"⚠️ 检测到 {len(result)} 个产品，未匹配到用户指定产品，使用第一个")
                    result = result[0]
                else:
                    result = None

            if result is None:
                self.log_signal.emit("❌ 步骤2失败: 无法解析产品信息")
                self.step_status_signal.emit(2, "error", False, model_display)
                return None

            # 用户输入覆盖
            if self.user_serial: result['序号'] = self.user_serial
            if self.user_name: result['产品名称'] = self.user_name

            # 如果有多个产品，添加到结果中供GUI显示选择
            if all_products and len(all_products) > 1:
                result['_all_products'] = all_products
                result['_multi_product_count'] = len(all_products)
            self.step_status_signal.emit(2, "success", False, model_display)
            return result

        self.step_status_signal.emit(2, "error", False, model_display)
        return None

    def _execute_step2(self):
        """执行步骤2: 分析配置信息"""
        prompt = self.prompts.get('config_prompt', '')
        model = self._get_model_config('step2_model', 'glm-4.6v-flash')
        model_display = self._get_model_display_name(model)
        params = {"prompt": prompt, "model": model, "user_serial": self.user_serial, "user_name": self.user_name}

        # 构建包含用户输入的配置文本
        config_input = self.config_text
        if self.user_serial or self.user_name:
            user_info_prefix = "\n\n【用户指定的产品信息】\n"
            if self.user_serial:
                user_info_prefix += f"产品序号: {self.user_serial}\n"
            if self.user_name:
                user_info_prefix += f"产品名称: {self.user_name}\n"
            user_info_prefix += "\n请根据上述用户指定的产品信息，从下面的配置文本中提取对应产品的配置数据：\n\n"
            config_input = user_info_prefix + self.config_text
            self.log_signal.emit(f"📋 步骤2: 用户指定产品 - 序号: {self.user_serial or '未指定'}, 名称: {self.user_name or '未指定'}")

        # 1. 检查缓存
        if not self.force_refresh:
            cached = self.cache.get(3, config_input, params)
            if cached:
                self.log_signal.emit("⚡ 步骤3命中缓存")
                self.step_status_signal.emit(3, "success", True, model_display)
                return cached['output']

        # 2. 调用API (带重试)
        self.step_status_signal.emit(3, "running", False, model_display)
        result = self._call_ai_with_retry(config_input, "text", prompt, model)

        if result:
            if isinstance(result, list):
                result = self._match_product(result) or result[0]

            if self.user_serial: result['序号'] = self.user_serial
            if self.user_name: result['产品名称'] = self.user_name

            self.cache.set(3, config_input, params, result, model)
            self.step_status_signal.emit(3, "success", False, model_display)
            return result

        self.step_status_signal.emit(3, "error", False, model_display)
        return None

    def _execute_step3(self, order_info, config_info):
        """执行步骤3: 核查比对"""
        prompt = self.prompts.get('verification_prompt', '')
        model = self._get_model_config('step3_model', 'glm-4.6v-plus')
        model_display = self._get_model_display_name(model)
        verification_input = f"订单关键信息：{order_info} 生产配置关键信息：{config_info}"
        params = {"prompt": prompt, "model": model}

        # 1. 检查缓存
        if not self.force_refresh:
            cached = self.cache.get(4, verification_input, params)
            if cached:
                self.log_signal.emit("⚡ 步骤4命中缓存")
                self.step_status_signal.emit(4, "success", True, model_display)
                return cached['output']

        # 2. 调用API (带重试)
        self.step_status_signal.emit(4, "running", False, model_display)
        result = self._call_ai_with_retry(verification_input, "text", prompt, model)

        if result:
            self.cache.set(4, verification_input, params, result, model)
            self.step_status_signal.emit(4, "success", False, model_display)
            return result

        self.step_status_signal.emit(4, "error", False, model_display)
        return None

    def _call_ai_with_retry(self, content, content_type, prompt, model):
        """带重试机制的 AI 调用"""
        for i in range(self.max_retries):
            if self._is_stopped: return None
            try:
                result = self.zhipu_ai.analyze_order_content(
                    content, content_type=content_type, prompt=prompt, model=model
                )
                if result: return result
                self.log_signal.emit(f"⚠️ API 返回空结果，正在进行第 {i+1}/{self.max_retries} 次重试...")
            except Exception as e:
                self.log_signal.emit(f"❌ API 调用异常: {e}，正在进行第 {i+1}/{self.max_retries} 次重试...")
            time.sleep(1) # 重试间隔
        return None

    def _get_model_config(self, model_key: str, default_model: str) -> str:
        """
        从配置文件获取模型配置

        返回格式：
        - "config:model_id" - 使用已配置的模型（通用OpenAI API）
        - "sdk:model_name" - 使用智谱SDK
        - "model_name" - 兼容旧配置，使用智谱SDK

        Args:
            model_key: 配置键名（如 'step1_model'）
            default_model: 默认模型名称

        Returns:
            模型标识符
        """
        try:
            if self.config and 'AI_MODELS' in self.config:
                model = self.config.get('AI_MODELS', model_key, fallback=default_model)

                # 如果模型值不包含前缀，为兼容性添加sdk:前缀
                if not model.startswith("config:") and not model.startswith("sdk:"):
                    model = f"sdk:{model}"

                return model
            else:
                # 使用默认模型（添加sdk:前缀）
                if not default_model.startswith("config:") and not default_model.startswith("sdk:"):
                    return f"sdk:{default_model}"
                return default_model
        except Exception as e:
            # 出错时返回默认模型
            if not default_model.startswith("config:") and not default_model.startswith("sdk:"):
                return f"sdk:{default_model}"
            return default_model

    def _match_product(self, items: list) -> dict:
        """匹配用户指定的产品"""
        selected = None
        if self.user_serial:
            for item in items:
                if str(item.get('序号')) == str(self.user_serial):
                    selected = item
                    break
        if not selected and self.user_name:
            for item in items:
                if self.user_name in str(item.get('产品名称')):
                    selected = item
                    break
        return selected
