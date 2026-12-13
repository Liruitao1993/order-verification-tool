#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
三步核查工作线程
完整实现订单信息提取、配置信息提取、核查比对
支持缓存、并行执行和重试机制
"""

from PySide6.QtCore import QThread, Signal
import time
import concurrent.futures
from result_cache import ResultCache
from config_schema import normalize_config_info
from config_fields import enrich_config_info
from order_fallback import apply_order_fallback


def build_user_prefix(user_serial: str, user_name: str, content_label: str) -> str:
    """构建「用户指定的产品信息」前缀。

    步骤1/2 原先各自拼一遍，这里收口成一份：改了文案两边同时生效，
    也保证「拖包预热」和「正式核查」拼出来的输入文本完全一致（缓存键才命中）。

    Args:
        content_label: 'HTML' 或 '配置文本'
    """
    if not user_serial and not user_name:
        return ''
    prefix = "\n\n【用户指定的产品信息】\n"
    if user_serial:
        prefix += f"产品序号: {user_serial}\n"
    if user_name:
        prefix += f"产品名称: {user_name}\n"
    if content_label == 'HTML':
        prefix += "\n请根据上述用户指定的产品信息，从下面的HTML中提取对应产品的订单数据：\n\n"
    else:
        prefix += "\n请根据上述用户指定的产品信息，从下面的配置文本中提取对应产品的配置数据：\n\n"
    return prefix


def call_ai_with_retry(zhipu_ai, content, content_type, prompt, model,
                       max_retries=3, log=None, is_stopped=None):
    """带重试机制的 AI 调用（模块级版本，正式链路与预热线程共用）"""
    log = log or (lambda message: None)
    for i in range(max_retries):
        if is_stopped and is_stopped():
            return None
        try:
            result = zhipu_ai.analyze_order_content(
                content, content_type=content_type, prompt=prompt, model=model
            )
            if result:
                return result
            log(f"⚠️ API 返回空结果，正在进行第 {i+1}/{max_retries} 次重试...")
        except Exception as e:
            log(f"❌ API 调用异常: {e}，正在进行第 {i+1}/{max_retries} 次重试...")
        time.sleep(1)  # 重试间隔
    return None


def run_step2_extract(zhipu_ai, cache, config_text: str, user_serial: str, user_name: str,
                      prompt: str, model: str, max_retries: int = 3, force_refresh: bool = False,
                      bin_files=None, archive_paths=None, log=None, on_status=None,
                      is_stopped=None):
    """步骤2：生产配置文本 → 10 字段配置信息（含缓存、归一化、派生字段）。

    Args:
        cache: ResultCache 实例（缓存 id 3）
        on_status: 回调 (state, cached)，state 为 'running' / 'success' / 'error'
        log: 日志回调
        is_stopped: 停止判定回调
    返回配置信息 dict；失败返回 None。
    """
    log = log or (lambda message: None)
    on_status = on_status or (lambda state, cached: None)
    bin_files = list(bin_files or [])
    archive_paths = list(archive_paths or [])

    params = {"prompt": prompt, "model": model,
              "user_serial": user_serial, "user_name": user_name}
    config_input = build_user_prefix(user_serial, user_name, '配置文本') + config_text
    if user_serial or user_name:
        log(f"📋 步骤2: 用户指定产品 - 序号: {user_serial or '未指定'}, 名称: {user_name or '未指定'}")

    # 1. 检查缓存
    if not force_refresh:
        cached = cache.get(3, config_input, params)
        if cached:
            log("⚡ 步骤3命中缓存")
            on_status('success', True)
            cached_output, notes = enrich_config_info(
                dict(cached['output']), config_text, bin_files, archive_paths)
            for note in notes:
                log(f"🧩 {note}")
            return cached_output

    # 2. 调用API（带重试）
    on_status('running', False)
    result = call_ai_with_retry(zhipu_ai, config_input, "text", prompt, model,
                                max_retries=max_retries, log=log, is_stopped=is_stopped)

    if not result:
        on_status('error', False)
        return None

    if isinstance(result, list):
        result = match_product_in_items(result, user_serial, user_name) or result[0]

    # 统一成 10 个标准字段，缺失补 ""，并让用户输入覆盖序号/产品名称
    result = normalize_config_info(result, user_serial, user_name)

    # 派生字段：包内第 2 层目录名 → 产品名称；.bin 文件名 → 产品软件信息；
    # 信息条目（按标签）外部版本日期/版本号 → 版本信息
    result, notes = enrich_config_info(result, config_text, bin_files, archive_paths)
    for note in notes:
        log(f"🧩 {note}")

    cache.set(3, config_input, params, result, model)
    on_status('success', False)
    return result


def match_product_in_items(items, user_serial: str, user_name: str):
    """从多产品列表里按用户指定的序号/名称挑一个；挑不到返回 None"""
    selected = None
    if user_serial:
        for item in items:
            if str(item.get('序号')) == str(user_serial):
                selected = item
                break
    if not selected and user_name:
        for item in items:
            if user_name in str(item.get('产品名称')):
                selected = item
                break
    return selected


def resolve_model_config(config, model_key: str, default_model: str) -> str:
    """从 configparser 配置里解析某一步用的模型标识。

    返回 `config:<id>`（走 OpenAI 兼容渠道）、`sdk:<name>`（走智谱 SDK）或裸模型名。
    无前缀时按旧配置习惯补 `sdk:`。
    """
    try:
        if config is not None and 'AI_MODELS' in config:
            model = config.get('AI_MODELS', model_key, fallback=default_model)
            if not model.startswith(("config:", "sdk:")):
                model = f"sdk:{model}"
            return model
    except Exception:
        pass
    if not default_model.startswith(("config:", "sdk:")):
        return f"sdk:{default_model}"
    return default_model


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
                 force_refresh=False, bin_files=None, archive_paths=None):
        super().__init__()
        self.zhipu_ai = zhipu_ai
        self.order_html_content = order_html_content
        self.config_text = config_text
        self.user_serial = user_serial
        self.user_name = user_name
        self.prompts = prompts
        self.config = config
        self.force_refresh = force_refresh
        # 压缩包里的 .bin 文件名（对应订单侧「产品软件信息」）
        self.bin_files = list(bin_files or [])
        # 包内其它相对路径（选定配置文件的 member），用于取第 2 层目录名当产品名称
        self.archive_paths = list(archive_paths or [])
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
            self.max_retries = int(self.config.get('SETTINGS', 'max_retries', fallback='3')) if self.config else 3
        except Exception:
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
        user_prefix = build_user_prefix(self.user_serial, self.user_name, 'HTML')
        if user_prefix:
            html_input = user_prefix + self.order_html_content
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

            # 用户输入覆盖 + 统一键名（订单信息与配置信息同为 10 个标准字段，
            # 避免 "1.序号" 与 "序号" 并存导致步骤 3 比对错位）
            result = normalize_config_info(result, self.user_serial, self.user_name)

            # 始终添加产品列表到结果中供GUI显示选择（无论是一个还是多个产品）
            if all_products and len(all_products) > 0:
                all_products = [normalize_config_info(item) for item in all_products]
                result['_all_products'] = all_products
                result['_multi_product_count'] = len(all_products)

            # 程序化兜底：模型偶尔漏掉「产品软件-备注」→ 网省为空 → 判非南网 → 备注按规则置空，
            # 这里直接从 HTML 补齐，避免备注/南网判定随模型抖动
            for note in apply_order_fallback(result, self.order_html_content):
                self.log_signal.emit(f"🩹 订单兜底: {note}")

            self.step_status_signal.emit(2, "success", False, model_display)
            return result

        self.step_status_signal.emit(2, "error", False, model_display)
        return None

    def _execute_step2(self):
        """执行步骤2: 分析配置信息"""
        prompt = self.prompts.get('config_prompt', '')
        model = self._get_model_config('step2_model', 'glm-4.6v-flash')
        model_display = self._get_model_display_name(model)

        # 复用模块级实现：拖包预热线程走的就是这份代码，缓存键天然一致
        return run_step2_extract(
            zhipu_ai=self.zhipu_ai, cache=self.cache, config_text=self.config_text,
            user_serial=self.user_serial, user_name=self.user_name,
            prompt=prompt, model=model, max_retries=self.max_retries,
            force_refresh=self.force_refresh, bin_files=self.bin_files,
            archive_paths=self.archive_paths,
            log=self.log_signal.emit,
            on_status=lambda state, cached: self.step_status_signal.emit(3, state, cached, model_display),
            is_stopped=lambda: self._is_stopped,
        )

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
        从配置文件获取模型配置（具体解析见 :func:`resolve_model_config`）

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
        return resolve_model_config(self.config, model_key, default_model)

    def _match_product(self, items: list):
        """匹配用户指定的产品（挑不到返回 None）"""
        return match_product_in_items(items, self.user_serial, self.user_name)
