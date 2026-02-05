#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
单步骤执行线程
用于调试模式下单独执行步骤1、2、3
"""

from PySide6.QtCore import QThread, Signal
import time
from result_cache import ResultCache


class SingleStep1Thread(QThread):
    """步骤1: 分析订单HTML"""
    log_signal = Signal(str)
    progress_signal = Signal(int, str)
    finished_signal = Signal(bool, str, dict)
    step_status_signal = Signal(int, str, bool, str)

    def __init__(self, zhipu_ai, order_html_content: str, prompt: str, config=None, 
                 user_serial: str = "", user_name: str = "", force_refresh=False):
        super().__init__()
        self.zhipu_ai = zhipu_ai
        self.order_html_content = order_html_content
        self.prompt = prompt
        self.config = config
        self.user_serial = user_serial
        self.user_name = user_name
        self.force_refresh = force_refresh
        self.cache = ResultCache()

        # 设置日志回调
        from zhipu_ai import set_log_callback
        set_log_callback(self._emit_log)

        # 初始化模型配置管理器
        try:
            from model_config_manager import ModelConfigManager
            self.model_config_manager = ModelConfigManager()
        except Exception:
            self.model_config_manager = None

    def _emit_log(self, message: str):
        """发送日志到GUI"""
        try:
            self.log_signal.emit(message)
        except Exception as e:
            print(f"发送日志信号失败: {e}")

    def _get_model_config(self, model_key: str, default_model: str) -> str:
        """从配置文件获取模型配置"""
        try:
            if self.config and 'AI_MODELS' in self.config:
                model = self.config.get('AI_MODELS', model_key, fallback=default_model)
                if not model.startswith("config:") and not model.startswith("sdk:"):
                    model = f"sdk:{model}"
                return model
            else:
                if not default_model.startswith("config:") and not default_model.startswith("sdk:"):
                    return f"sdk:{default_model}"
                return default_model
        except Exception:
            if not default_model.startswith("config:") and not default_model.startswith("sdk:"):
                return f"sdk:{default_model}"
            return default_model

    def _get_model_display_name(self, model_id: str) -> str:
        """获取模型的友好显示名称"""
        try:
            if model_id.startswith("config:"):
                actual_id = model_id.split(":", 1)[1]
                if self.model_config_manager:
                    model_cfg = self.model_config_manager.get_model(actual_id)
                    if model_cfg:
                        return f"{model_cfg.name}"
                return actual_id
            elif model_id.startswith("sdk:"):
                return model_id.split(":", 1)[1]
            else:
                return model_id
        except Exception:
            return model_id

    def run(self):
        """执行步骤1"""
        try:
            start_time = time.time()
            model = self._get_model_config('step1_model', 'glm-4.6v-flash')
            model_display = self._get_model_display_name(model)
            params = {"prompt": self.prompt, "model": model, "user_serial": self.user_serial, "user_name": self.user_name}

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

            # 检查缓存
            if not self.force_refresh:
                cached = self.cache.get(1, html_input, params)
                if cached:
                    self.log_signal.emit("⚡ 步骤1命中缓存")
                    self.step_status_signal.emit(1, "success", True, model_display)
                    self.progress_signal.emit(100, "步骤1完成（缓存）")
                    self.finished_signal.emit(True, "步骤1完成（使用缓存）", cached['output'])
                    return

            # 调用API
            self.step_status_signal.emit(1, "running", False, model_display)
            self.progress_signal.emit(30, "正在分析订单HTML...")
            
            result = self.zhipu_ai.analyze_order_content(
                html_input,
                content_type="html",
                prompt=self.prompt,
                model=model
            )

            if result:
                # 处理多产品匹配
                if isinstance(result, list) and len(result) > 0:
                    result = result[0]

                # 用户输入覆盖
                if self.user_serial: result['序号'] = self.user_serial
                if self.user_name: result['产品名称'] = self.user_name

                # 保存缓存
                self.cache.set(1, html_input, params, result, model)
                
                elapsed = time.time() - start_time
                self.log_signal.emit(f"✅ 步骤1完成，耗时: {elapsed:.2f}秒")
                self.step_status_signal.emit(1, "success", False, model_display)
                self.progress_signal.emit(100, "步骤1完成")
                self.finished_signal.emit(True, "步骤1完成", result)
            else:
                self.log_signal.emit("❌ 步骤1失败: API返回空结果")
                self.step_status_signal.emit(1, "error", False, model_display)
                self.finished_signal.emit(False, "步骤1失败: API返回空结果", {})

        except Exception as e:
            self.log_signal.emit(f"❌ 步骤1异常: {str(e)}")
            self.step_status_signal.emit(1, "error", False, "")
            self.finished_signal.emit(False, f"步骤1异常: {str(e)}", {})


class SingleStep2Thread(QThread):
    """步骤2: 分析配置信息"""
    log_signal = Signal(str)
    progress_signal = Signal(int, str)
    finished_signal = Signal(bool, str, dict)
    step_status_signal = Signal(int, str, bool, str)

    def __init__(self, zhipu_ai, config_text: str, prompt: str, config=None, 
                 user_serial: str = "", user_name: str = "", force_refresh=False):
        super().__init__()
        self.zhipu_ai = zhipu_ai
        self.config_text = config_text
        self.prompt = prompt
        self.config = config
        self.user_serial = user_serial
        self.user_name = user_name
        self.force_refresh = force_refresh
        self.cache = ResultCache()

        # 设置日志回调
        from zhipu_ai import set_log_callback
        set_log_callback(self._emit_log)

        # 初始化模型配置管理器
        try:
            from model_config_manager import ModelConfigManager
            self.model_config_manager = ModelConfigManager()
        except Exception:
            self.model_config_manager = None

    def _emit_log(self, message: str):
        """发送日志到GUI"""
        try:
            self.log_signal.emit(message)
        except Exception as e:
            print(f"发送日志信号失败: {e}")

    def _get_model_config(self, model_key: str, default_model: str) -> str:
        """从配置文件获取模型配置"""
        try:
            if self.config and 'AI_MODELS' in self.config:
                model = self.config.get('AI_MODELS', model_key, fallback=default_model)
                if not model.startswith("config:") and not model.startswith("sdk:"):
                    model = f"sdk:{model}"
                return model
            else:
                if not default_model.startswith("config:") and not default_model.startswith("sdk:"):
                    return f"sdk:{default_model}"
                return default_model
        except Exception:
            if not default_model.startswith("config:") and not default_model.startswith("sdk:"):
                return f"sdk:{default_model}"
            return default_model

    def _get_model_display_name(self, model_id: str) -> str:
        """获取模型的友好显示名称"""
        try:
            if model_id.startswith("config:"):
                actual_id = model_id.split(":", 1)[1]
                if self.model_config_manager:
                    model_cfg = self.model_config_manager.get_model(actual_id)
                    if model_cfg:
                        return f"{model_cfg.name}"
                return actual_id
            elif model_id.startswith("sdk:"):
                return model_id.split(":", 1)[1]
            else:
                return model_id
        except Exception:
            return model_id

    def run(self):
        """执行步骤2"""
        try:
            start_time = time.time()
            model = self._get_model_config('step2_model', 'glm-4.6v-flash')
            model_display = self._get_model_display_name(model)
            params = {"prompt": self.prompt, "model": model, "user_serial": self.user_serial, "user_name": self.user_name}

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

            # 检查缓存
            if not self.force_refresh:
                cached = self.cache.get(2, config_input, params)
                if cached:
                    self.log_signal.emit("⚡ 步骤2命中缓存")
                    self.step_status_signal.emit(2, "success", True, model_display)
                    self.progress_signal.emit(100, "步骤2完成（缓存）")
                    self.finished_signal.emit(True, "步骤2完成（使用缓存）", cached['output'])
                    return

            # 调用API
            self.step_status_signal.emit(2, "running", False, model_display)
            self.progress_signal.emit(30, "正在分析配置信息...")
            
            result = self.zhipu_ai.analyze_order_content(
                config_input,
                content_type="text",
                prompt=self.prompt,
                model=model
            )

            if result:
                # 处理多产品匹配
                if isinstance(result, list) and len(result) > 0:
                    result = result[0]

                # 用户输入覆盖
                if self.user_serial: result['序号'] = self.user_serial
                if self.user_name: result['产品名称'] = self.user_name

                # 保存缓存
                self.cache.set(2, config_input, params, result, model)
                
                elapsed = time.time() - start_time
                self.log_signal.emit(f"✅ 步骤2完成，耗时: {elapsed:.2f}秒")
                self.step_status_signal.emit(2, "success", False, model_display)
                self.progress_signal.emit(100, "步骤2完成")
                self.finished_signal.emit(True, "步骤2完成", result)
            else:
                self.log_signal.emit("❌ 步骤2失败: API返回空结果")
                self.step_status_signal.emit(2, "error", False, model_display)
                self.finished_signal.emit(False, "步骤2失败: API返回空结果", {})

        except Exception as e:
            self.log_signal.emit(f"❌ 步骤2异常: {str(e)}")
            self.step_status_signal.emit(2, "error", False, "")
            self.finished_signal.emit(False, f"步骤2异常: {str(e)}", {})


class SingleStep3Thread(QThread):
    """步骤3: 核查比对"""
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
        self.cache = ResultCache()

        # 设置日志回调
        from zhipu_ai import set_log_callback
        set_log_callback(self._emit_log)

        # 初始化模型配置管理器
        try:
            from model_config_manager import ModelConfigManager
            self.model_config_manager = ModelConfigManager()
        except Exception:
            self.model_config_manager = None

    def _emit_log(self, message: str):
        """发送日志到GUI"""
        try:
            self.log_signal.emit(message)
        except Exception as e:
            print(f"发送日志信号失败: {e}")

    def _get_model_config(self, model_key: str, default_model: str) -> str:
        """从配置文件获取模型配置"""
        try:
            if self.config and 'AI_MODELS' in self.config:
                model = self.config.get('AI_MODELS', model_key, fallback=default_model)
                if not model.startswith("config:") and not model.startswith("sdk:"):
                    model = f"sdk:{model}"
                return model
            else:
                if not default_model.startswith("config:") and not default_model.startswith("sdk:"):
                    return f"sdk:{default_model}"
                return default_model
        except Exception:
            if not default_model.startswith("config:") and not default_model.startswith("sdk:"):
                return f"sdk:{default_model}"
            return default_model

    def _get_model_display_name(self, model_id: str) -> str:
        """获取模型的友好显示名称"""
        try:
            if model_id.startswith("config:"):
                actual_id = model_id.split(":", 1)[1]
                if self.model_config_manager:
                    model_cfg = self.model_config_manager.get_model(actual_id)
                    if model_cfg:
                        return f"{model_cfg.name}"
                return actual_id
            elif model_id.startswith("sdk:"):
                return model_id.split(":", 1)[1]
            else:
                return model_id
        except Exception:
            return model_id

    def run(self):
        """执行步骤3"""
        try:
            start_time = time.time()
            model = self._get_model_config('step3_model', 'glm-4.6v-plus')
            model_display = self._get_model_display_name(model)
            
            verification_input = f"订单关键信息：{self.order_info} 生产配置关键信息：{self.config_info}"
            params = {"prompt": self.prompt, "model": model}

            # 检查缓存
            if not self.force_refresh:
                cached = self.cache.get(3, verification_input, params)
                if cached:
                    self.log_signal.emit("⚡ 步骤3命中缓存")
                    self.step_status_signal.emit(3, "success", True, model_display)
                    self.progress_signal.emit(100, "步骤3完成（缓存）")
                    self.finished_signal.emit(True, "步骤3完成（使用缓存）", cached['output'])
                    return

            # 调用API
            self.step_status_signal.emit(3, "running", False, model_display)
            self.progress_signal.emit(30, "正在进行智能比对...")
            
            result = self.zhipu_ai.analyze_order_content(
                verification_input,
                content_type="text",
                prompt=self.prompt,
                model=model
            )

            if result:
                # 保存缓存
                self.cache.set(3, verification_input, params, result, model)
                
                elapsed = time.time() - start_time
                self.log_signal.emit(f"✅ 步骤3完成，耗时: {elapsed:.2f}秒")
                self.step_status_signal.emit(3, "success", False, model_display)
                self.progress_signal.emit(100, "步骤3完成")
                self.finished_signal.emit(True, "步骤3完成", result)
            else:
                self.log_signal.emit("❌ 步骤3失败: API返回空结果")
                self.step_status_signal.emit(3, "error", False, model_display)
                self.finished_signal.emit(False, "步骤3失败: API返回空结果", {})

        except Exception as e:
            self.log_signal.emit(f"❌ 步骤3异常: {str(e)}")
            self.step_status_signal.emit(3, "error", False, "")
            self.finished_signal.emit(False, f"步骤3异常: {str(e)}", {})
