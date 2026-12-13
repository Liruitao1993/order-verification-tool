#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
AutoGen 多智能体核查工作线程
与 PySide6 GUI 集成，提供与现有 verification_thread.py 兼容的接口

使用方式：
替换原有的 VerificationWorkerThread 为 VerificationWorkerThreadAutoGen
即可无缝切换到多智能体模式
"""

import asyncio
import json
import time
import configparser
from typing import Optional, Dict, Any
from PySide6.QtCore import QThread, Signal

from result_cache import ResultCache


class VerificationWorkerThreadAutoGen(QThread):
    """
    AutoGen 多智能体核查工作线程
    
    与原 VerificationWorkerThread 保持接口兼容：
    - 相同的信号定义
    - 相同的调用方式
    - 相同的输出格式
    
    增强功能：
    - 使用 AutoGen 多智能体架构
    - 并行执行订单提取和配置提取
    - 智能体协作完成核查
    - 可视化信号支持
    """
    
    # 与原线程相同的信号定义
    log_signal = Signal(str)
    progress_signal = Signal(int, str)  # 进度, 状态描述
    finished_signal = Signal(bool, str, dict)  # 成功, 消息, 结果数据
    order_extracted_signal = Signal(dict)  # 订单信息提取完成
    config_extracted_signal = Signal(dict)  # 配置信息提取完成
    step_status_signal = Signal(int, str, bool, str)  # 步骤ID, 状态, 是否缓存, 模型名称
    
    # 可视化相关信号
    agent_status_signal = Signal(str, str)  # agent_id, status
    agent_log_signal = Signal(str, str)  # agent_id, message
    agent_response_signal = Signal(str, str)  # agent_id, response
    data_flow_signal = Signal(str, str, str)  # from_agent, to_agent, data_type
    total_status_signal = Signal(str, str)  # status, text
    
    def __init__(
        self,
        zhipu_ai,  # 保留参数以兼容现有接口，但可能不使用
        order_html_content: str,
        config_text: str,
        user_serial: str,
        user_name: str,
        prompts: dict,
        config=None,
        force_refresh: bool = False
    ):
        """
        初始化 AutoGen 核查工作线程
        
        参数与原 VerificationWorkerThread 保持一致以兼容现有代码
        """
        super().__init__()
        
        self.zhipu_ai = zhipu_ai  # 保留引用以兼容
        self.order_html_content = order_html_content
        self.config_text = config_text
        self.user_serial = user_serial
        self.user_name = user_name
        self.prompts = prompts
        self.config = config
        self.force_refresh = force_refresh
        
        # 停止标志
        self._is_stopped = False
        
        # 缓存
        self.cache = ResultCache()
        
        # AutoGen 系统实例
        self._autogen_system = None
        
        # 事件循环（用于在 QThread 中运行异步代码）
        self._event_loop = None
        
        # 初始化模型配置管理器
        try:
            from model_config_manager import ModelConfigManager
            self.model_config_manager = ModelConfigManager()
        except Exception:
            self.model_config_manager = None
        
        # 获取重试次数
        try:
            self.max_retries = int(self.config.get('SETTINGS', 'max_retries', fallback='3'))
        except:
            self.max_retries = 3
    
    def _emit_log(self, message: str):
        """发送日志到 GUI（线程安全）"""
        try:
            self.log_signal.emit(message)
        except Exception as e:
            print(f"发送日志信号失败: {e}")
    
    def _get_model_config(self, model_key: str, default_model: str) -> tuple:
        """
        获取模型配置
        
        Returns:
            (api_key, base_url, model_name, model_display_name) 元组
        """
        try:
            if self.config and 'AI_MODELS' in self.config:
                model = self.config.get('AI_MODELS', model_key, fallback=default_model)
            else:
                model = default_model
            
            # 处理模型标识前缀
            if model.startswith("config:"):
                model_id = model.split(":", 1)[1]
                if self.model_config_manager:
                    model_cfg = self.model_config_manager.get_model(model_id)
                    if model_cfg:
                        return (
                            model_cfg.api_key,
                            model_cfg.base_url,
                            model_cfg.model,
                            model_cfg.name
                        )
                return ("", "", model_id, model_id)
            
            elif model.startswith("sdk:"):
                model_name = model.split(":", 1)[1]
                # 使用智谱AI默认配置
                api_key = self.config.get('API', 'zhipu_api_key', fallback='') if self.config else ''
                return (api_key, "https://open.bigmodel.cn/api/paas/v4", model_name, model_name)
            
            else:
                # 兼容旧配置
                api_key = self.config.get('API', 'zhipu_api_key', fallback='') if self.config else ''
                return (api_key, "https://open.bigmodel.cn/api/paas/v4", model, model)
                
        except Exception as e:
            self._emit_log(f"⚠️ 获取模型配置失败: {e}")
            return ("", "", default_model, default_model)
    
    def stop(self):
        """停止线程"""
        self._is_stopped = True
        self._emit_log("⚠️ 正在停止 AutoGen 核查...")
        
        # 取消 AutoGen 任务
        if self._autogen_system:
            try:
                self._autogen_system.cancel()
            except Exception as e:
                self._emit_log(f"⚠️ 取消 AutoGen 任务时出错: {e}")
    
    def run(self):
        """执行 AutoGen 多智能体核查流程"""
        try:
            start_time = time.time()
            
            # 创建新的事件循环（QThread 中需要）
            self._event_loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._event_loop)
            
            try:
                # 运行异步任务
                result = self._event_loop.run_until_complete(
                    self._run_async_verification()
                )
            finally:
                self._event_loop.close()
            
            if self._is_stopped:
                self.finished_signal.emit(False, "核查已停止", {})
                return
            
            if result.get("success"):
                total_time = time.time() - start_time
                self._emit_log(f"✅ AutoGen 核查完成！总耗时: {total_time:.2f}s")
                self.progress_signal.emit(100, f"✅ 核查完成！({total_time:.2f}s)")
                # 发送核查结果（与原 verification_thread.py 格式一致，直接发送 verification_result）
                verification_result = result.get("verification_result", {})
                self.finished_signal.emit(True, "核查成功", verification_result)
            else:
                error_msg = result.get("error_message", "核查失败")
                self.finished_signal.emit(False, error_msg, {})
                
        except Exception as e:
            self._emit_log(f"❌ AutoGen 核查异常: {str(e)}")
            import traceback
            traceback.print_exc()
            self.finished_signal.emit(False, f"核查异常: {str(e)}", {})
    
    async def _run_async_verification(self) -> Dict[str, Any]:
        """异步执行核查流程"""
        from autogen_verification import (
            AutoGenVerificationSystem,
            normalize_config_result,
            normalize_order_result,
        )

        
        result = {
            "success": False,
            "order_info": None,
            "config_info": None,
            "verification_result": None,
            "error_message": ""
        }
        
        try:
            # ========== 阶段1: 并行提取 ==========
            self._emit_log("🚀 AutoGen 阶段1: 并行提取订单和配置信息...")
            self.progress_signal.emit(10, "智能体并行提取中...")
            
            # 发送可视化信号：开始执行
            self.total_status_signal.emit("running", "并行提取中...")
            self.agent_status_signal.emit("order_extractor", "running")
            self.agent_status_signal.emit("config_extractor", "running")
            self.agent_log_signal.emit("order_extractor", "开始分析订单HTML...")
            self.agent_log_signal.emit("config_extractor", "开始分析配置文本...")
            
            # 获取订单提取模型配置
            order_api_key, order_base_url, order_model, order_model_display = \
                self._get_model_config('step1_model', 'glm-4-flash')

            # 获取配置提取模型配置
            config_api_key, config_base_url, config_model, config_model_display = \
                self._get_model_config('step2_model', 'glm-4-flash')

            # 获取核查模型配置（提前取好，整套系统一次建好，核查阶段复用同一实例）
            verify_api_key, verify_base_url, verify_model, verify_model_display = \
                self._get_model_config('step3_model', 'glm-4-plus')

            # 三步各自的模型客户端：订单/配置可以跑在不同模型上并行
            step_models = {
                'order': {'api_key': order_api_key, 'base_url': order_base_url, 'model': order_model},
                'config': {'api_key': config_api_key, 'base_url': config_base_url, 'model': config_model},
                'verify': {'api_key': verify_api_key, 'base_url': verify_base_url, 'model': verify_model},
            }

            # 更新步骤状态
            self.step_status_signal.emit(2, "running", False, order_model_display)
            self.step_status_signal.emit(3, "running", False, config_model_display)

            # 检查缓存
            order_cached = None
            config_cached = None

            order_params = {
                "prompt": self.prompts.get('order_html_prompt', ''),
                "model": order_model,
                "user_serial": self.user_serial,
                "user_name": self.user_name
            }
            config_params = {
                "prompt": self.prompts.get('config_prompt', ''),
                "model": config_model,
                "user_serial": self.user_serial,
                "user_name": self.user_name
            }

            if not self.force_refresh:
                # 与正式链路共用缓存键（输入 + "_raw"），两个模式互相受益
                order_cached = self.cache.get(2, self.order_html_content + "_raw", order_params)
                config_cached = self.cache.get(3, self.config_text + "_raw", config_params)

            # 如果都有缓存，直接使用
            if order_cached and config_cached:
                self._emit_log("⚡ 命中缓存，跳过提取阶段")
                self.step_status_signal.emit(2, "success", True, order_model_display)
                self.step_status_signal.emit(3, "success", True, config_model_display)

                # 发送可视化信号：缓存命中
                self.agent_status_signal.emit("order_extractor", "success")
                self.agent_status_signal.emit("config_extractor", "success")
                self.agent_log_signal.emit("order_extractor", "⚡ 命中缓存")
                self.agent_log_signal.emit("config_extractor", "⚡ 命中缓存")
                self.data_flow_signal.emit("order_extractor", "verification_agent", "订单信息(缓存)")
                self.data_flow_signal.emit("config_extractor", "verification_agent", "配置信息(缓存)")

                # 缓存里存的是模型原始响应，仍要归一化 + 兜底
                result["order_info"] = normalize_order_result(
                    order_cached['output'], self.order_html_content,
                    self.user_serial, self.user_name, self._emit_log
                )
                result["config_info"] = normalize_config_result(
                    config_cached['output'], self.user_serial, self.user_name, self._emit_log
                )
            else:
                # 创建 AutoGen 系统进行并行提取（每步用自己的模型客户端）
                self._autogen_system = AutoGenVerificationSystem(
                    api_key=order_api_key,
                    base_url=order_base_url,
                    model=order_model,
                    prompts=self.prompts,
                    log_callback=self._emit_log,
                    step_models=step_models
                )

                # 并行跑两个提取器（内部 asyncio.gather，两个请求同时发出）
                order_result, config_result = await self._autogen_system.run_parallel_extraction(
                    self.order_html_content,
                    self.config_text,
                    self.user_serial,
                    self.user_name
                )

                # 处理订单结果
                if order_result.success:
                    order_data = order_result.data
                    field_count = len(order_data) if isinstance(order_data, dict) else (
                        len(order_data) if isinstance(order_data, list) else 0
                    )
                    self._emit_log(f"📊 订单提取结果字段数: {field_count}")
                    self.step_status_signal.emit(2, "success", False, order_model_display)

                    # 发送可视化信号：订单提取完成
                    self.agent_status_signal.emit("order_extractor", "success")
                    self.agent_log_signal.emit("order_extractor", f"✅ 提取完成，共 {field_count} 个字段")
                    self.agent_response_signal.emit("order_extractor", order_result.raw_response[:2000] if order_result.raw_response else "")
                    self.data_flow_signal.emit("order_extractor", "verification_agent", "订单信息")

                    # 缓存存模型原始响应，归一化与兜底每次读的时候做
                    if not self.force_refresh and order_data:
                        self.cache.set(2, self.order_html_content + "_raw", order_params, order_data, order_model)

                    result["order_info"] = normalize_order_result(
                        order_data, self.order_html_content,
                        self.user_serial, self.user_name, self._emit_log
                    )
                else:
                    self._emit_log(f"❌ 订单提取失败: {order_result.error_message}")
                    self._emit_log(f"📊 订单提取原始响应: {order_result.raw_response[:500] if order_result.raw_response else 'None'}")
                    self.step_status_signal.emit(2, "error", False, order_model_display)

                    # 发送可视化信号：订单提取失败
                    self.agent_status_signal.emit("order_extractor", "error")
                    self.agent_log_signal.emit("order_extractor", f"❌ 失败: {order_result.error_message}")

                    result["error_message"] = f"订单提取失败: {order_result.error_message}"
                    return result

                # 处理配置结果
                if config_result.success:
                    config_data = config_result.data
                    field_count = len(config_data) if isinstance(config_data, dict) else (
                        len(config_data) if isinstance(config_data, list) else 0
                    )
                    self._emit_log(f"📊 配置提取结果字段数: {field_count}")
                    self.step_status_signal.emit(3, "success", False, config_model_display)

                    # 发送可视化信号：配置提取完成
                    self.agent_status_signal.emit("config_extractor", "success")
                    self.agent_log_signal.emit("config_extractor", f"✅ 提取完成，共 {field_count} 个字段")
                    self.agent_response_signal.emit("config_extractor", config_result.raw_response[:2000] if config_result.raw_response else "")
                    self.data_flow_signal.emit("config_extractor", "verification_agent", "配置信息")

                    # 保存缓存
                    if not self.force_refresh and config_data:
                        self.cache.set(3, self.config_text + "_raw", config_params, config_data, config_model)

                    result["config_info"] = normalize_config_result(
                        config_data, self.user_serial, self.user_name, self._emit_log
                    )
                else:
                    self._emit_log(f"❌ 配置提取失败: {config_result.error_message}")
                    self.step_status_signal.emit(3, "error", False, config_model_display)

                    # 发送可视化信号：配置提取失败
                    self.agent_status_signal.emit("config_extractor", "error")
                    self.agent_log_signal.emit("config_extractor", f"❌ 失败: {config_result.error_message}")

                    result["error_message"] = f"配置提取失败: {config_result.error_message}"
                    return result
            
            self.progress_signal.emit(60, "提取完成，准备核查...")
            
            # 发送提取完成信号
            if result["order_info"]:
                self.order_extracted_signal.emit(result["order_info"])
            if result["config_info"]:
                self.config_extracted_signal.emit(result["config_info"])
            
            # ========== 阶段2: 核查审核 ==========
            self._emit_log("🔍 AutoGen 阶段2: 智能体核查审核...")
            self.progress_signal.emit(70, "智能体核查审核中...")
            
            # 发送可视化信号：开始核查
            self.total_status_signal.emit("running", "核查审核中...")
            self.agent_status_signal.emit("verification_agent", "running")
            self.agent_log_signal.emit("verification_agent", "开始接收订单和配置信息...")
            self.agent_log_signal.emit("verification_agent", "开始进行核查比对...")
            
            # 核查模型配置已在提取前取好（verify_* 变量），这里直接用
            self.step_status_signal.emit(4, "running", False, verify_model_display)
            
            # 检查核查缓存
            verification_input = f"订单关键信息：{result['order_info']} 生产配置关键信息：{result['config_info']}"
            verify_params = {
                "prompt": self.prompts.get('verification_prompt', ''),
                "model": verify_model
            }
            
            verify_cached = None
            if not self.force_refresh:
                verify_cached = self.cache.get(4, verification_input, verify_params)
            
            if verify_cached:
                self._emit_log("⚡ 核查命中缓存")
                self.step_status_signal.emit(4, "success", True, verify_model_display)
                
                # 发送可视化信号：核查缓存命中
                self.agent_status_signal.emit("verification_agent", "success")
                self.agent_log_signal.emit("verification_agent", "⚡ 核查命中缓存")
                
                result["verification_result"] = verify_cached['output']
            else:
                # 复用同一个系统实例（它已带 verify 步的模型客户端），无需重建
                if self._autogen_system is None:
                    self._autogen_system = AutoGenVerificationSystem(
                        api_key=verify_api_key,
                        base_url=verify_base_url,
                        model=verify_model,
                        prompts=self.prompts,
                        log_callback=self._emit_log,
                        step_models=step_models
                    )
                
                verification_result = await self._autogen_system.run_verification(
                    result["order_info"],
                    result["config_info"]
                )
                
                if verification_result.success:
                    result["verification_result"] = verification_result.data
                    self.step_status_signal.emit(4, "success", False, verify_model_display)
                    
                    # 发送可视化信号：核查完成
                    self.agent_status_signal.emit("verification_agent", "success")
                    self.agent_log_signal.emit("verification_agent", "✅ 核查比对完成")
                    self.agent_response_signal.emit("verification_agent", verification_result.raw_response[:2000] if verification_result.raw_response else "")
                    
                    # 保存缓存
                    if not self.force_refresh:
                        self.cache.set(4, verification_input, verify_params, verification_result.data, verify_model)
                else:
                    self._emit_log(f"❌ 核查审核失败: {verification_result.error_message}")
                    self.step_status_signal.emit(4, "error", False, verify_model_display)
                    
                    # 发送可视化信号：核查失败
                    self.agent_status_signal.emit("verification_agent", "error")
                    self.agent_log_signal.emit("verification_agent", f"❌ 失败: {verification_result.error_message}")
                    
                    result["error_message"] = f"核查审核失败: {verification_result.error_message}"
                    return result
            
            result["success"] = True
            self._emit_log("✅ AutoGen 多智能体核查流程完成")
            
            # 发送可视化信号：全部完成
            self.total_status_signal.emit("success", "核查完成")
            
            return result
            
        except asyncio.CancelledError:
            result["error_message"] = "核查已取消"
            self._emit_log("⚠️ AutoGen 核查已取消")
            return result
        except Exception as e:
            result["error_message"] = str(e)
            self._emit_log(f"❌ AutoGen 核查异常: {e}")
            import traceback
            traceback.print_exc()
            return result
        finally:
            # 清理资源
            if self._autogen_system:
                try:
                    await self._autogen_system.close()
                except Exception:
                    pass


class VerificationWorkerThreadAutoGenSimple(QThread):
    """
    AutoGen 多智能体核查工作线程 - 简化版
    
    直接使用 AutoGenVerificationSystem.run_full_verification()
    适合快速测试和简单场景
    """
    
    log_signal = Signal(str)
    progress_signal = Signal(int, str)
    finished_signal = Signal(bool, str, dict)
    order_extracted_signal = Signal(dict)
    config_extracted_signal = Signal(dict)
    step_status_signal = Signal(int, str, bool, str)
    
    def __init__(
        self,
        zhipu_ai,
        order_html_content: str,
        config_text: str,
        user_serial: str,
        user_name: str,
        prompts: dict,
        config=None,
        force_refresh: bool = False
    ):
        super().__init__()
        self.zhipu_ai = zhipu_ai
        self.order_html_content = order_html_content
        self.config_text = config_text
        self.user_serial = user_serial
        self.user_name = user_name
        self.prompts = prompts
        self.config = config
        self.force_refresh = force_refresh
        self._is_stopped = False
        self._autogen_system = None
    
    def _emit_log(self, message: str):
        try:
            self.log_signal.emit(message)
        except Exception:
            print(message)
    
    def stop(self):
        self._is_stopped = True
        if self._autogen_system:
            self._autogen_system.cancel()
    
    def run(self):
        """执行核查"""
        try:
            self._event_loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._event_loop)
            
            try:
                result = self._event_loop.run_until_complete(self._run_simple())
            finally:
                self._event_loop.close()
            
            if self._is_stopped:
                self.finished_signal.emit(False, "核查已停止", {})
            elif result.get("success"):
                # 发送核查结果（与原 verification_thread.py 格式一致）
                self.finished_signal.emit(True, "核查成功", result.get("verification_result", {}))
            else:
                self.finished_signal.emit(False, result.get("error_message", "核查失败"), {})
                
        except Exception as e:
            self.finished_signal.emit(False, str(e), {})
    
    async def _run_simple(self):
        from autogen_verification import AutoGenVerificationManager
        
        manager = AutoGenVerificationManager(self.config)
        self._autogen_system = manager.create_verification_system(
            model_key='step1_model',
            default_model='glm-4-flash',
            log_callback=self._emit_log
        )
        
        return await self._autogen_system.run_full_verification(
            order_html=self.order_html_content,
            config_text=self.config_text,
            user_serial=self.user_serial,
            user_name=self.user_name
        )


# 测试代码
if __name__ == "__main__":
    import configparser
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    # 创建配置
    config = configparser.ConfigParser()
    config.read('config.ini', encoding='utf-8')
    
    # 测试数据
    test_prompts = {
        'order_html_prompt': config.get('PROMPTS', 'order_html_prompt', fallback=''),
        'config_prompt': config.get('PROMPTS', 'config_prompt', fallback=''),
        'verification_prompt': config.get('PROMPTS', 'verification_prompt', fallback=''),
    }
    
    # 创建线程
    thread = VerificationWorkerThreadAutoGen(
        zhipu_ai=None,
        order_html_content="<html><body>测试订单HTML</body></html>",
        config_text="测试配置文本",
        user_serial="1",
        user_name="测试产品",
        prompts=test_prompts,
        config=config
    )
    
    # 连接信号
    thread.log_signal.connect(print)
    thread.finished_signal.connect(lambda success, msg, data: print(f"完成: {success}, {msg}"))
    
    # 启动
    thread.start()
    thread.wait()
