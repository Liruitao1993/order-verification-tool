#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
单步骤执行线程
用于调试模式下单独执行步骤1、2、3
"""

from PySide6.QtCore import QThread, Signal
import time
import copy
from result_cache import ResultCache
from config_schema import normalize_config_info
from config_fields import enrich_config_info
from order_fallback import apply_order_fallback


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
            self.log_signal.emit("="*80)
            self.log_signal.emit("🔍 [DEBUG] SingleStep1Thread.run() 开始执行")
            self.log_signal.emit("="*80)
            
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

            # 检查缓存（只缓存AI原始响应,多产品选择每次都要做）
            result = None
            if not self.force_refresh:
                self.log_signal.emit("🔍 [DEBUG] 准备查询缓存...")
                cached_raw = self.cache.get(2, html_input + "_raw", params)
                self.log_signal.emit(f"🔍 [DEBUG] cached_raw 类型: {type(cached_raw)}")
                self.log_signal.emit(f"🔍 [DEBUG] cached_raw 为空: {cached_raw is None}")
                self.log_signal.emit(f"🔍 [DEBUG] cached_raw 值: {cached_raw}")
                if cached_raw:
                    self.log_signal.emit("⚡ 步骤2命中缓存（原始响应）")
                    result = cached_raw['output']
                    self.log_signal.emit(f"🔍 [DEBUG] result 类型: {type(result)}")
                    self.log_signal.emit(f"🔍 [DEBUG] result 是否列表: {isinstance(result, list)}")
                    if isinstance(result, list):
                        self.log_signal.emit(f"🔍 [DEBUG] result 长度: {len(result)}")
                else:
                    self.log_signal.emit("🔍 [DEBUG] 未命中缓存")
            
            # 如果没有缓存，调用API
            if result is None:
                self.log_signal.emit("🔍 [DEBUG] 准备调用API...")
                self.step_status_signal.emit(2, "running", False, model_display)
                self.progress_signal.emit(30, "正在分析订单HTML...")
            
                self.log_signal.emit("🔍 [DEBUG] 调用 zhipu_ai.analyze_order_content")
                result = self.zhipu_ai.analyze_order_content(
                    html_input,
                    content_type="html",
                    prompt=self.prompt,
                    model=model
                )
                self.log_signal.emit(f"🔍 [DEBUG] API返回，result 类型: {type(result)}")
                self.log_signal.emit(f"🔍 [DEBUG] API返回，result 是否列表: {isinstance(result, list)}")
                if isinstance(result, list):
                    self.log_signal.emit(f"🔍 [DEBUG] API返回，result 长度: {len(result)}")
            
                # 保存原始响应到缓存（用于多产品选择）
                if result and not self.force_refresh:
                    self.log_signal.emit("🔍 [DEBUG] 准备保存缓存...")
                    self.cache.set(2, html_input + "_raw", params, result, model)
                    self.log_signal.emit("🔍 [DEBUG] 缓存保存完成")
            
            # 统一处理结果（无论是从缓存还是API获取）
            self.log_signal.emit("🔍 [DEBUG] 开始处理结果...")
            if result:
                self.log_signal.emit("🔍 [DEBUG] result 不为空，开始处理")
                # 处理多产品匹配
                all_products = None
                if isinstance(result, list):
                    self.log_signal.emit(f"🔍 [DEBUG] result 是列表，长度: {len(result)}")
                    all_products = [dict(p) for p in result]  # 深拷贝每个产品，避免循环引用
                    if len(result) > 1:
                        self.log_signal.emit(f"⚠️ 检测到 {len(result)} 个产品，将使用第一个产品（可通过输入产品序号指定）")
                    result = result[0] if len(result) > 0 else None
                    self.log_signal.emit(f"🔍 [DEBUG] 提取第一个产品，result 类型: {type(result)}")

                if result is None:
                    self.log_signal.emit("❌ 步骤2失败: 无法解析产品信息")
                    self.step_status_signal.emit(2, "error", False, model_display)
                    self.finished_signal.emit(False, "步骤2失败: 无法解析产品信息", {})
                    return

                # 用户输入覆盖 + 统一成 10 个标准字段（避免 "1.序号" 与 "序号" 并存）
                self.log_signal.emit("🔍 [DEBUG] 处理用户输入覆盖...")
                result = normalize_config_info(result, self.user_serial, self.user_name)

                # 如果有多个产品，添加到结果中供GUI显示选择
                self.log_signal.emit(f"🔍 [DEBUG] 检查多产品: all_products={all_products is not None}, len={len(all_products) if all_products else 0}")
                if all_products and len(all_products) > 1:
                    self.log_signal.emit(f"🔍 [DEBUG] 添加 _all_products 字段")
                    result['_all_products'] = [normalize_config_info(item) for item in all_products]
                    result['_multi_product_count'] = len(all_products)
                    self.log_signal.emit(f"🔍 [DEBUG] _all_products 字段已添加，result keys: {list(result.keys())}")

                # 程序化兜底：模型漏掉「产品软件-备注」时直接从 HTML 补齐（详见 order_fallback）
                for note in apply_order_fallback(result, self.order_html_content):
                    self.log_signal.emit(f"🩹 订单兜底: {note}")

                elapsed = time.time() - start_time
                self.log_signal.emit(f"✅ 步骤2完成，耗时: {elapsed:.2f}秒")
                self.step_status_signal.emit(2, "success", False, model_display)
                self.progress_signal.emit(100, "步骤2完成")
                self.log_signal.emit("🔍 [DEBUG] 准备发送 finished_signal")
                self.finished_signal.emit(True, "步骤2完成", result)
                self.log_signal.emit("🔍 [DEBUG] finished_signal 已发送")
            else:
                self.log_signal.emit("❌ 步骤2失败: API返回空结果")
                self.step_status_signal.emit(2, "error", False, model_display)
                self.finished_signal.emit(False, "步骤2失败: API返回空结果", {})
            
            self.log_signal.emit("="*80)
            self.log_signal.emit("🔍 [DEBUG] SingleStep1Thread.run() 执行完毕")
            self.log_signal.emit("="*80)

        except Exception as e:
            self.log_signal.emit(f"❌ [FATAL] 步骤2线程异常: {str(e)}")
            import traceback
            self.log_signal.emit(f"❌ [FATAL] 异常堆栈:\n{traceback.format_exc()}")
            self.step_status_signal.emit(2, "error", False, "")
            self.finished_signal.emit(False, f"步骤2异常: {str(e)}", {})


class SingleStep2Thread(QThread):
    """步骤2: 分析配置信息"""
    log_signal = Signal(str)
    progress_signal = Signal(int, str)
    finished_signal = Signal(bool, str, dict)
    step_status_signal = Signal(int, str, bool, str)

    def __init__(self, zhipu_ai, config_text: str, prompt: str, config=None, 
                 user_serial: str = "", user_name: str = "", force_refresh=False,
                 bin_files=None, archive_paths=None):
        super().__init__()
        self.zhipu_ai = zhipu_ai
        self.config_text = config_text
        self.prompt = prompt
        self.config = config
        self.user_serial = user_serial
        self.user_name = user_name
        self.force_refresh = force_refresh
        # 压缩包内 .bin 文件名（= 产品软件信息）
        self.bin_files = list(bin_files or [])
        # 包内其它相对路径（配置文件 member），用于取第 2 层目录名当产品名称
        self.archive_paths = list(archive_paths or [])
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
                cached = self.cache.get(3, config_input, params)
                if cached:
                    self.log_signal.emit("⚡ 步骤3命中缓存")
                    self.step_status_signal.emit(3, "success", True, model_display)
                    self.progress_signal.emit(100, "步骤3完成（缓存）")
                    self.finished_signal.emit(True, "步骤3完成（使用缓存）", cached['output'])
                    return

            # 调用API
            self.step_status_signal.emit(3, "running", False, model_display)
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

                # 用户输入覆盖 + 统一成 10 个标准字段
                result = normalize_config_info(result, self.user_serial, self.user_name)

                # 派生字段：包内第 2 层目录名 → 产品名称；.bin 文件名 → 产品软件信息；
                # 信息条目（按标签）外部版本日期/版本号 → 版本信息
                result, notes = enrich_config_info(
                    result, self.config_text, self.bin_files, self.archive_paths)
                for note in notes:
                    self.log_signal.emit(f"🧩 {note}")

                # 保存缓存
                self.cache.set(3, config_input, params, result, model)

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
                cached = self.cache.get(4, verification_input, params)
                if cached:
                    self.log_signal.emit("⚡ 步骤4命中缓存")
                    self.step_status_signal.emit(4, "success", True, model_display)
                    self.progress_signal.emit(100, "步骤4完成（缓存）")
                    self.finished_signal.emit(True, "步骤4完成（使用缓存）", cached['output'])
                    return

            # 调用API
            self.step_status_signal.emit(4, "running", False, model_display)
            self.progress_signal.emit(30, "正在进行智能比对...")

            result = self.zhipu_ai.analyze_order_content(
                verification_input,
                content_type="text",
                prompt=self.prompt,
                model=model
            )

            if result:
                # 保存缓存
                self.cache.set(4, verification_input, params, result, model)

                elapsed = time.time() - start_time
                self.log_signal.emit(f"✅ 步骤4完成，耗时: {elapsed:.2f}秒")
                self.step_status_signal.emit(4, "success", False, model_display)
                self.progress_signal.emit(100, "步骤4完成")
                self.finished_signal.emit(True, "步骤4完成", result)
            else:
                self.log_signal.emit("❌ 步骤4失败: API返回空结果")
                self.step_status_signal.emit(4, "error", False, model_display)
                self.finished_signal.emit(False, "步骤4失败: API返回空结果", {})

        except Exception as e:
            self.log_signal.emit(f"❌ 步骤4异常: {str(e)}")
            self.step_status_signal.emit(4, "error", False, "")
            self.finished_signal.emit(False, f"步骤4异常: {str(e)}", {})
