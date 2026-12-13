#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
AutoGen 多智能体订单审核系统
基于 Microsoft AutoGen 框架实现三步核查流程

智能体架构：
- Agent1: 订单信息提取器 - 从订单HTML中提取关键信息
- Agent2: 配置信息提取器 - 从配置文本中提取关键信息  
- Agent3: 核查审核员 - 对比验证并输出审核结论
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Optional, Dict, Any, List, Callable
from dataclasses import dataclass
import re

# AutoGen 导入：依赖链里 opentelemetry 出问题时不能让整个模块导入即崩，
# 否则 GUI 一勾选 AutoGen 模式就报一个看不出原因的错误。
try:
    from autogen_agentchat.agents import AssistantAgent
    from autogen_agentchat.messages import TextMessage
    from autogen_core import CancellationToken
    from autogen_ext.models.openai import OpenAIChatCompletionClient

    AUTOGEN_AVAILABLE = True
    AUTOGEN_IMPORT_ERROR = ""
except Exception as _autogen_exc:  # ImportError 或 opentelemetry 之类的运行时异常
    AUTOGEN_AVAILABLE = False
    _detail = str(_autogen_exc).strip()
    _type = type(_autogen_exc).__name__
    if _detail == _type or not _detail:
        _detail = ""
    _hint = ""
    if isinstance(_autogen_exc, StopIteration) or 'opentelemetry' in _detail.lower():
        _hint = "（opentelemetry-api 安装不完整：dist-info 缺 entry_points.txt）"
    AUTOGEN_IMPORT_ERROR = (f"{_type}: {_detail}{_hint}" if _detail else f"{_type}{_hint}")
    AssistantAgent = Any          # type: ignore[assignment,misc]
    TextMessage = Any             # type: ignore[assignment,misc]
    CancellationToken = Any       # type: ignore[assignment,misc]
    OpenAIChatCompletionClient = Any  # type: ignore[assignment,misc]

from zhipu_ai import DEFAULT_MAX_TOKENS, MAX_OUTPUT_TOKENS, UNIVERSAL_API_TIMEOUT

logger = logging.getLogger("AutoGenVerification")


def autogen_unavailable_reason() -> str:
    """AutoGen 不可用时的原因（可用为空字符串）"""
    return "" if AUTOGEN_AVAILABLE else AUTOGEN_IMPORT_ERROR



@dataclass
class AgentTaskResult:
    """智能体任务结果"""
    success: bool
    data: Optional[Dict[str, Any]] = None
    raw_response: str = ""
    error_message: str = ""


def _pick_products(raw) -> List[Dict[str, Any]]:
    """把模型返回规整成产品列表（单产品也要能当列表处理）"""
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    if isinstance(raw, dict):
        return [raw]
    return []


def select_product(products: List[Dict[str, Any]], user_serial: str = '', user_name: str = ''):
    """
    按用户指定的序号/名称挑一个产品；没指定或没匹配上就取第一个。

    Returns:
        (选中的原始产品字典, 是否按用户输入命中)
    """
    if not products:
        return {}, False

    serial = (user_serial or '').strip()
    name = (user_name or '').strip()
    if not serial and not name:
        return products[0], False

    for item in products:
        item_serial = str(item.get('序号', item.get('1.序号', ''))).strip()
        item_name = str(item.get('产品名称', item.get('2.产品名称', ''))).strip()
        serial_ok = (not serial) or (item_serial == serial)
        name_ok = (not name) or (name in item_name) or (item_name in name)
        if serial_ok and name_ok:
            return item, True

    return products[0], False


def normalize_order_result(
    raw,
    html: str,
    user_serial: str = '',
    user_name: str = '',
    log_callback: Optional[Callable[[str], None]] = None
) -> Dict[str, Any]:
    """
    订单提取结果：挑产品 → 归一化 10 字段 → 程序化兜底（备注/网省/南网）。

    AutoGen 路径与正式链路共用同一套契约，避免键名（"1.序号" vs "序号"）不一致导致步骤 3 比对错位。
    """
    from config_schema import normalize_config_info
    from order_fallback import apply_order_fallback

    products = _pick_products(raw)
    if not products:
        return {}

    chosen, matched = select_product(products, user_serial, user_name)
    if not matched and len(products) > 1 and log_callback:
        log_callback(f"⚠️ 检测到 {len(products)} 个产品，未匹配到用户指定产品，使用第一个")

    result = normalize_config_info(chosen, user_serial, user_name)

    if len(products) > 1:
        result['_all_products'] = [normalize_config_info(item) for item in products]
        result['_multi_product_count'] = len(products)

    for note in apply_order_fallback(result, html):
        if log_callback:
            log_callback(f"🩹 订单兜底: {note}")

    return result


def normalize_config_result(
    raw,
    user_serial: str = '',
    user_name: str = '',
    log_callback: Optional[Callable[[str], None]] = None
) -> Dict[str, Any]:
    """配置提取结果：挑产品 → 归一化 10 字段（配置侧无 HTML，不做订单兜底）"""
    from config_schema import normalize_config_info

    products = _pick_products(raw)
    if not products:
        return {}

    chosen, matched = select_product(products, user_serial, user_name)
    if not matched and len(products) > 1 and log_callback:
        log_callback(f"⚠️ 配置侧检测到 {len(products)} 个产品，使用第一个")

    return normalize_config_info(chosen, user_serial, user_name)


class AutoGenVerificationSystem:
    """
    AutoGen 多智能体订单审核系统
    
    特点：
    - 支持并行执行订单提取和配置提取
    - 自动汇总结果并提交给核查审核员
    - 与现有模型配置管理系统兼容
    - 支持流式输出和进度回调
    """
    
    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        prompts: Dict[str, str],
        log_callback: Optional[Callable[[str], None]] = None,
        model_info: Optional[Dict[str, Any]] = None,
        step_models: Optional[Dict[str, Dict[str, Any]]] = None,
        max_tokens: Optional[int] = None,
        request_timeout: Optional[float] = None,
    ):
        """
        初始化 AutoGen 审核系统

        Args:
            api_key: 默认 API 密钥（step_models 未覆盖该步时使用）
            base_url: 默认 API 地址
            model: 默认模型名称
            prompts: 包含三个步骤提示词的字典
            log_callback: 日志回调函数
            model_info: 模型能力信息（必须含 family，否则 AutoGen 会拒绝创建客户端）
            step_models: 分步模型配置 {"order"/"config"/"verify": {api_key, base_url, model, max_tokens}}
            max_tokens: 起始输出预算，默认 zhipu_ai.DEFAULT_MAX_TOKENS
            request_timeout: 单次请求超时秒数，默认 zhipu_ai.UNIVERSAL_API_TIMEOUT
        """
        if not AUTOGEN_AVAILABLE:
            raise RuntimeError(
                "AutoGen 依赖不可用，无法启用多智能体模式："
                f"{AUTOGEN_IMPORT_ERROR}\n"
                "常见原因：opentelemetry-api 安装不完整（缺少 entry_points.txt）。"
                "修复：python -m pip install --force-reinstall --no-deps opentelemetry-api==1.39.1"
            )

        self.api_key = api_key
        self.base_url = base_url
        self.model = model
        self.prompts = prompts
        self.log_callback = log_callback or print
        self.step_models = step_models or {}

        # 输出预算：推理模型的思维链与正文共用 max_tokens，预算不足会返回空正文
        self.max_tokens = int(max_tokens or DEFAULT_MAX_TOKENS)
        self.max_output_tokens = max(self.max_tokens, MAX_OUTPUT_TOKENS)
        self.request_timeout = float(request_timeout or UNIVERSAL_API_TIMEOUT)

        # 默认模型能力配置：family 是 AutoGen 0.4.7+ 的必填字段，缺失会直接 ValueError
        self.model_info = model_info or {
            "vision": False,
            "function_calling": False,
            "json_output": True,
            "family": "unknown",
            "structured_output": False,
        }

        # 分步模型客户端（订单提取 / 配置提取 / 核查各自可用不同模型）
        self._clients: Dict[str, OpenAIChatCompletionClient] = {}

        # 兼容旧接口：默认客户端即「订单提取」那一个
        self.model_client: Optional[OpenAIChatCompletionClient] = None

        # 智能体实例
        self.order_extractor: Optional[AssistantAgent] = None
        self.config_extractor: Optional[AssistantAgent] = None
        self.verification_agent: Optional[AssistantAgent] = None

        # 取消令牌
        self._cancellation_token = CancellationToken()

        self._log("🔧 AutoGen 审核系统初始化...")
    
    def _log(self, message: str):
        """发送日志消息"""
        logger.info(message)
        if self.log_callback:
            try:
                self.log_callback(message)
            except Exception as e:
                logger.error(f"日志回调失败: {e}")
    
    def _client_for(self, step: str = 'order', max_tokens: Optional[int] = None) -> OpenAIChatCompletionClient:
        """
        取（或创建）某一步的模型客户端。

        AutoGen 的智能体绑定的就是客户端实例，所以「抬预算重试」需要按 step + 预算重建。

        Args:
            step: order / config / verify
            max_tokens: 指定输出预算；不传则用该步配置或默认预算
        """
        if max_tokens is None:
            cached = self._clients.get(step)
            if cached is not None:
                return cached

        spec = dict(self.step_models.get(step) or {})
        api_key = spec.get('api_key') or self.api_key
        base_url = spec.get('base_url') or self.base_url
        model = spec.get('model') or self.model
        budget = int(max_tokens or spec.get('max_tokens') or self.max_tokens)

        self._log(f"📡 模型客户端[{step}]: {model} | max_tokens={budget} | {base_url}")

        kwargs: Dict[str, Any] = {
            "model": model,
            "api_key": api_key,
            "base_url": base_url,
            "model_info": self.model_info,
            "max_tokens": budget,
            "temperature": 0.1,          # 与正式链路一致：低温度求稳定 JSON
            "timeout": self.request_timeout,
            "max_retries": 0,            # 重试/抬预算由本类负责，避免两层放大
        }
        try:
            client = OpenAIChatCompletionClient(**kwargs)
        except TypeError:
            # 老版本 AutoGen 没有这些关键字：退回最小参数，至少能跑
            self._log(f"⚠️ 当前 AutoGen 版本不支持 max_tokens/timeout 参数，改用默认预算")
            client = OpenAIChatCompletionClient(
                model=model,
                api_key=api_key,
                base_url=base_url,
                model_info=self.model_info,
            )

        if max_tokens is None:
            self._clients[step] = client
        if step == 'order' and self.model_client is None:
            self.model_client = client
        return client

    def _budget_chain(self, step: str) -> List[int]:
        """预算阶梯：先用配置预算，返回空正文时再抬到上限重试一次"""
        base = int((self.step_models.get(step) or {}).get('max_tokens') or self.max_tokens)
        if base < self.max_output_tokens:
            return [base, self.max_output_tokens]
        return [base]

    def _discard_clients(self, step: str):
        """丢弃某一步缓存的客户端（抬预算重试后重建）"""
        self._clients.pop(step, None)
    
    def _create_order_extractor(self, client: Optional[OpenAIChatCompletionClient] = None,
                                max_tokens: Optional[int] = None) -> AssistantAgent:
        """
        创建智能体1: 订单信息提取器
        负责从订单HTML内容中提取订单关键信息
        """
        client = client or self._client_for('order', max_tokens=max_tokens)

        system_message = f"""你是订单信息提取专家。

{self.prompts.get('order_html_prompt', '')}

重要规则：
1. 只输出JSON格式数据，不要添加任何解释性文字
2. 确保JSON格式正确，所有字符串用双引号包围
3. 完成任务后，在输出末尾添加 'TASK_COMPLETE' 标记"""

        self._log("🤖 创建智能体1: 订单信息提取器")

        return AssistantAgent(
            name="order_extractor",
            system_message=system_message,
            model_client=client,
        )

    def _create_config_extractor(self, client: Optional[OpenAIChatCompletionClient] = None,
                                 max_tokens: Optional[int] = None) -> AssistantAgent:
        """
        创建智能体2: 配置信息提取器
        负责从配置文本中提取配置关键信息
        """
        client = client or self._client_for('config', max_tokens=max_tokens)

        system_message = f"""你是生产配置分析专家。

{self.prompts.get('config_prompt', '')}

重要规则：
1. 只输出JSON格式数据，不要添加任何解释性文字
2. 确保JSON格式正确，所有字符串用双引号包围
3. 完成任务后，在输出末尾添加 'TASK_COMPLETE' 标记"""

        self._log("🤖 创建智能体2: 配置信息提取器")

        return AssistantAgent(
            name="config_extractor",
            system_message=system_message,
            model_client=client,
        )

    def _create_verification_agent(self, client: Optional[OpenAIChatCompletionClient] = None,
                                   max_tokens: Optional[int] = None) -> AssistantAgent:
        """
        创建智能体3: 核查审核员
        负责对比验证Agent1和Agent2提取的信息是否一致
        """
        client = client or self._client_for('verify', max_tokens=max_tokens)

        system_message = f"""你是订单核查审核专家。

{self.prompts.get('verification_prompt', '')}

重要规则：
1. 只输出JSON格式数据，不要添加任何解释性文字
2. 确保JSON格式正确，所有字符串用双引号包围
3. 完成核查后，在输出末尾添加 'VERIFICATION_COMPLETE' 标记"""

        self._log("🤖 创建智能体3: 核查审核员")

        return AssistantAgent(
            name="verification_agent",
            system_message=system_message,
            model_client=client,
        )
    
    def _extract_json_from_response(self, response: str) -> Optional[Dict[str, Any]]:
        """
        从响应文本中提取JSON内容
        
        Args:
            response: AI响应文本
            
        Returns:
            解析后的JSON对象或None
        """
        if not response:
            return None
        
        # 移除可能的标记
        response = response.replace("TASK_COMPLETE", "").strip()
        response = response.replace("VERIFICATION_COMPLETE", "").strip()
        
        # 尝试直接解析
        try:
            return json.loads(response)
        except json.JSONDecodeError:
            pass
        
        # 尝试提取JSON块
        json_patterns = [
            r'```json\s*([\s\S]*?)\s*```',  # ```json ... ```
            r'```\s*([\s\S]*?)\s*```',       # ``` ... ```
            r'\{[\s\S]*\}',                   # {...}
            r'\[[\s\S]*\]',                   # [...]
        ]
        
        for pattern in json_patterns:
            match = re.search(pattern, response)
            if match:
                try:
                    json_str = match.group(1) if '```' in pattern else match.group(0)
                    return json.loads(json_str)
                except (json.JSONDecodeError, IndexError):
                    continue
        
        self._log(f"⚠️ 无法从响应中提取有效JSON")
        return None
    
    async def _run_single_agent(
        self,
        agent: AssistantAgent,
        task: str,
        agent_name: str,
        factory: Optional[Callable[[int], AssistantAgent]] = None,
        step: str = 'order'
    ) -> AgentTaskResult:
        """
        运行单个智能体任务

        推理模型的思维链与正文共用 max_tokens：预算不足时正文为空、JSON 解析失败。
        传入 factory 时会在失败后抬到 MAX_OUTPUT_TOKENS 重建智能体重试一次。

        Args:
            agent: 智能体实例
            task: 任务内容
            agent_name: 智能体名称
            factory: 可选的 (max_tokens) -> AssistantAgent，用于抬预算重试
            step: 预算阶梯取哪一步的配置（order/config/verify）

        Returns:
            任务结果
        """
        budgets = self._budget_chain(step) if factory else [None]
        result: Optional[AgentTaskResult] = None

        for index, budget in enumerate(budgets):
            if index and factory:
                self._log(f"🔁 {agent_name} 上轮无有效 JSON，抬升 max_tokens={budget} 重试")
                self._discard_clients(step)
                agent = factory(budget)

            result = await self._run_agent_once(agent, task, agent_name)
            if result.success:
                return result
            if self._is_stopped_by_cancel(result):
                return result

        return result

    @staticmethod
    def _is_stopped_by_cancel(result: AgentTaskResult) -> bool:
        """取消/未返回内容的失败不再重试"""
        return result.error_message in ('任务已取消',)

    async def _run_agent_once(
        self,
        agent: AssistantAgent,
        task: str,
        agent_name: str
    ) -> AgentTaskResult:
        """执行一次智能体调用（不重试）"""
        try:
            self._log(f"▶️ {agent_name} 开始执行任务...")
            
            response = await agent.on_messages(
                [TextMessage(content=task, source="user")],
                self._cancellation_token
            )
            
            if response and response.chat_message:
                content = response.chat_message.content
                self._log(f"✅ {agent_name} 任务完成")
                
                # 调试：输出原始响应内容（前500字符）
                if content:
                    preview = content[:500] + "..." if len(content) > 500 else content
                    self._log(f"📝 {agent_name} 原始响应预览: {preview}")
                else:
                    self._log(f"⚠️ {agent_name} 响应内容为空")
                
                # 提取JSON
                json_data = self._extract_json_from_response(content)
                
                if json_data:
                    # 更准确的日志信息
                    if isinstance(json_data, list):
                        self._log(f"📊 {agent_name} 解析到数组，包含 {len(json_data)} 个元素")
                    else:
                        self._log(f"📊 {agent_name} 解析到 {len(json_data)} 个字段")
                else:
                    self._log(f"⚠️ {agent_name} 无法从响应中提取JSON")
                
                if json_data:
                    return AgentTaskResult(
                        success=True,
                        data=json_data,
                        raw_response=content
                    )
                else:
                    return AgentTaskResult(
                        success=False,
                        raw_response=content,
                        error_message="无法解析JSON响应"
                    )
            else:
                return AgentTaskResult(
                    success=False,
                    error_message="智能体未返回有效响应"
                )
                
        except asyncio.CancelledError:
            self._log(f"⚠️ {agent_name} 任务已取消")
            return AgentTaskResult(success=False, error_message="任务已取消")
        except Exception as e:
            self._log(f"❌ {agent_name} 任务执行异常: {e}")
            return AgentTaskResult(success=False, error_message=str(e))
    
    async def run_parallel_extraction(
        self,
        order_html: str,
        config_text: str,
        user_serial: str = "",
        user_name: str = ""
    ) -> tuple:
        """
        并行执行订单提取和配置提取
        
        Args:
            order_html: 订单HTML内容
            config_text: 配置文本内容
            user_serial: 用户指定的产品序号
            user_name: 用户指定的产品名称
            
        Returns:
            (订单结果, 配置结果) 元组
        """
        self._log("🚀 开始并行提取阶段...")

        # 两个提取器各用自己的模型客户端（step1_model / step2_model），真正并行
        self.order_extractor = self._create_order_extractor()
        self.config_extractor = self._create_config_extractor()

        # 构建用户信息前缀
        user_info = ""
        if user_serial or user_name:
            user_info = "\n\n【用户指定的产品信息】\n"
            if user_serial:
                user_info += f"产品序号: {user_serial}\n"
            if user_name:
                user_info += f"产品名称: {user_name}\n"
            user_info += "\n"

        # 构建任务
        order_task = f"{user_info}请从以下订单HTML中提取关键信息：\n\n{order_html}"
        config_task = f"{user_info}请从以下配置文本中提取关键信息：\n\n{config_text}"

        # 并行执行（asyncio.gather 同时发起两个请求）
        order_result, config_result = await asyncio.gather(
            self._run_single_agent(
                self.order_extractor,
                order_task,
                "订单信息提取器",
                factory=lambda budget: self._create_order_extractor(max_tokens=budget),
                step='order'
            ),
            self._run_single_agent(
                self.config_extractor,
                config_task,
                "配置信息提取器",
                factory=lambda budget: self._create_config_extractor(max_tokens=budget),
                step='config'
            )
        )

        return order_result, config_result
    
    async def run_verification(
        self,
        order_info: Dict[str, Any],
        config_info: Dict[str, Any]
    ) -> AgentTaskResult:
        """
        执行核查审核
        
        Args:
            order_info: 订单信息字典
            config_info: 配置信息字典
            
        Returns:
            核查结果
        """
        self._log("🔍 开始核查审核阶段...")

        self.verification_agent = self._create_verification_agent()

        # 构建核查任务
        verification_task = f"""请对比验证以下订单信息和配置信息是否一致：

【订单关键信息】
{json.dumps(order_info, ensure_ascii=False, indent=2)}

【生产配置关键信息】
{json.dumps(config_info, ensure_ascii=False, indent=2)}

请按照要求输出核查结果。"""

        result = await self._run_single_agent(
            self.verification_agent,
            verification_task,
            "核查审核员",
            factory=lambda budget: self._create_verification_agent(max_tokens=budget),
            step='verify'
        )

        return result
    
    async def run_full_verification(
        self,
        order_html: str,
        config_text: str,
        user_serial: str = "",
        user_name: str = ""
    ) -> Dict[str, Any]:
        """
        执行完整的三步核查流程
        
        Args:
            order_html: 订单HTML内容
            config_text: 配置文本内容
            user_serial: 用户指定的产品序号
            user_name: 用户指定的产品名称
            
        Returns:
            包含所有结果的字典
        """
        self._log("=" * 50)
        self._log("📋 AutoGen 多智能体核查流程启动")
        self._log("=" * 50)
        
        result = {
            "success": False,
            "order_info": None,
            "config_info": None,
            "verification_result": None,
            "error_message": ""
        }
        
        try:
            # 阶段1: 并行提取
            order_result, config_result = await self.run_parallel_extraction(
                order_html, config_text, user_serial, user_name
            )
            
            if not order_result.success:
                result["error_message"] = f"订单提取失败: {order_result.error_message}"
                return result
            
            if not config_result.success:
                result["error_message"] = f"配置提取失败: {config_result.error_message}"
                return result
            
            result["order_info"] = normalize_order_result(
                order_result.data, order_html, user_serial, user_name, self._log
            )
            result["config_info"] = normalize_config_result(
                config_result.data, user_serial, user_name, self._log
            )

            self._log("✅ 并行提取阶段完成")
            self._log(f"   订单信息: {result['order_info']}")
            self._log(f"   配置信息: {result['config_info']}")

            # 阶段2: 核查审核
            verification_result = await self.run_verification(
                result["order_info"],
                result["config_info"]
            )
            
            if not verification_result.success:
                result["error_message"] = f"核查审核失败: {verification_result.error_message}"
                return result
            
            result["verification_result"] = verification_result.data
            result["success"] = True
            
            self._log("=" * 50)
            self._log("✅ AutoGen 多智能体核查流程完成")
            self._log("=" * 50)
            
            return result
            
        except asyncio.CancelledError:
            result["error_message"] = "核查流程已取消"
            self._log("⚠️ 核查流程已取消")
            return result
        except Exception as e:
            result["error_message"] = str(e)
            self._log(f"❌ 核查流程异常: {e}")
            return result
        finally:
            # 清理资源
            await self.close()
    
    def cancel(self):
        """取消当前任务"""
        self._log("⚠️ 正在取消所有智能体任务...")
        self._cancellation_token.cancel()
    
    async def close(self):
        """清理资源（所有分步客户端）"""
        clients = dict(self._clients)
        if self.model_client and self.model_client not in clients.values():
            clients['order'] = self.model_client
        self._clients = {}
        self.model_client = None
        for step, client in clients.items():
            try:
                await client.close()
            except Exception as e:
                logger.error(f"关闭模型客户端[{step}]失败: {e}")


class AutoGenVerificationManager:
    """
    AutoGen 审核系统管理器
    
    与现有模型配置系统集成，提供统一的接口
    """
    
    def __init__(self, config, model_config_manager=None):
        """
        初始化管理器
        
        Args:
            config: 配置对象 (configparser)
            model_config_manager: 模型配置管理器实例
        """
        self.config = config
        self.model_config_manager = model_config_manager
        
        # 当前活动的审核系统实例
        self._active_system: Optional[AutoGenVerificationSystem] = None
    
    def _get_model_config(self, model_key: str, default_model: str) -> tuple:
        """
        获取模型配置
        
        Returns:
            (api_key, base_url, model_name) 元组
        """
        try:
            model_value = self.config.get('AI_MODELS', model_key, fallback=default_model)
            
            # 检查是否使用配置的模型
            if model_value.startswith("config:"):
                model_id = model_value.split(":", 1)[1]
                if self.model_config_manager:
                    model_cfg = self.model_config_manager.get_model(model_id)
                    if model_cfg:
                        return (
                            model_cfg.api_key,
                            model_cfg.base_url,
                            model_cfg.model
                        )
            
            # 使用默认智谱AI配置
            api_key = self.config.get('API', 'zhipu_api_key', fallback='')
            base_url = "https://open.bigmodel.cn/api/paas/v4"
            
            if model_value.startswith("sdk:"):
                model_name = model_value.split(":", 1)[1]
            else:
                model_name = model_value
            
            return (api_key, base_url, model_name)
            
        except Exception as e:
            logger.error(f"获取模型配置失败: {e}")
            # 返回默认配置
            return (
                self.config.get('API', 'zhipu_api_key', fallback=''),
                "https://open.bigmodel.cn/api/paas/v4",
                default_model
            )
    
    def _get_prompts(self) -> Dict[str, str]:
        """获取提示词配置"""
        return {
            'order_html_prompt': self.config.get('PROMPTS', 'order_html_prompt', fallback=''),
            'config_prompt': self.config.get('PROMPTS', 'config_prompt', fallback=''),
            'verification_prompt': self.config.get('PROMPTS', 'verification_prompt', fallback=''),
        }
    
    def build_step_models(self) -> Dict[str, Dict[str, Any]]:
        """
        按 config.ini [AI_MODELS] 组装三步各自的模型配置。

        这样订单提取、配置提取可以并行跑在不同模型上，核查再走自己的模型。
        """
        steps = (
            ('order', 'step1_model', 'glm-4-flash'),
            ('config', 'step2_model', 'glm-4-flash'),
            ('verify', 'step3_model', 'glm-4-plus'),
        )
        step_models: Dict[str, Dict[str, Any]] = {}
        for step, key, default in steps:
            api_key, base_url, model = self._get_model_config(key, default)
            step_models[step] = {'api_key': api_key, 'base_url': base_url, 'model': model}
        return step_models

    def create_verification_system(
        self,
        model_key: str = 'step3_model',
        default_model: str = 'glm-4-flash',
        log_callback: Optional[Callable[[str], None]] = None
    ) -> AutoGenVerificationSystem:
        """
        创建审核系统实例

        Args:
            model_key: 兜底使用的模型配置键（step_models 已按三步各自取配置）
            default_model: 默认模型名称
            log_callback: 日志回调函数

        Returns:
            AutoGenVerificationSystem 实例
        """
        api_key, base_url, model = self._get_model_config(model_key, default_model)
        prompts = self._get_prompts()

        self._active_system = AutoGenVerificationSystem(
            api_key=api_key,
            base_url=base_url,
            model=model,
            prompts=prompts,
            log_callback=log_callback,
            step_models=self.build_step_models()
        )

        return self._active_system
    
    def cancel_active(self):
        """取消当前活动的任务"""
        if self._active_system:
            self._active_system.cancel()
    
    async def close_active(self):
        """关闭当前活动的系统"""
        if self._active_system:
            await self._active_system.close()
            self._active_system = None


# 测试代码
if __name__ == "__main__":
    import configparser
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    async def test_autogen():
        # 加载配置
        config = configparser.ConfigParser()
        config.read('config.ini', encoding='utf-8')
        
        # 创建管理器
        manager = AutoGenVerificationManager(config)
        
        # 创建审核系统
        system = manager.create_verification_system(
            model_key='step1_model',
            default_model='glm-4-flash',
            log_callback=print
        )
        
        # 测试数据
        test_order_html = """
        <html>
        <body>
        <table>
        <tr><td>产品序号</td><td>1</td></tr>
        <tr><td>产品名称</td><td>分布式电源接入单元双模模块</td></tr>
        <tr><td>硬件信息</td><td>PLC390B-BM021D-61</td></tr>
        </table>
        </body>
        </html>
        """
        
        test_config_text = """
        产品名称: 分布式电源接入单元双模模块
        硬件型号: PLC390B-BM021D61
        程序版本: C422
        """
        
        # 运行测试
        result = await system.run_full_verification(
            order_html=test_order_html,
            config_text=test_config_text,
            user_serial="1",
            user_name="分布式电源接入单元双模模块"
        )
        
        print("\n" + "=" * 50)
        print("测试结果:")
        print(json.dumps(result, ensure_ascii=False, indent=2))
    
    asyncio.run(test_autogen())
