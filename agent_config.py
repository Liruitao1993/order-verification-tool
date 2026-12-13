#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Agent 配置与运行环境准备

本项目用 MiniAgent（Python Agent Harness）给工具加"智能体"能力：
工具调用、会话记忆、Skills、MCP。这里集中解决三件事：

1. 配置文件 agent_config.json 的读写（模型 / policy / skill / MCP servers）；
2. 把本项目的 models_config.json 翻译成 MiniAgent 的 provider 与 model 字符串；
3. 重定向 MINIAGENT_HOME 到 %LOCALAPPDATA%\\订单审核工具\\agent，不污染用户目录。

注意：MiniAgent 是可选依赖。未安装时本模块仍可导入，只是 is_available() 返回 False。
"""

import configparser
import json
import logging
import os
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional

logger = logging.getLogger("AgentConfig")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, 'agent_config.json')
SKILLS_DIR = os.path.join(BASE_DIR, 'skills')
APP_NAME = '订单审核工具'

# 默认技能必须放行全部工具：受限技能（如 config_extractor）看不到 crawl_order /
# order_extract / verify_fields，模型会去读源码、用 run_command 手动调函数绕路。
DEFAULT_SKILL = 'order_config_audit'
DEFAULT_POLICY = 'confirm'
VALID_POLICIES = ('readonly', 'confirm', 'trusted')
# Agent 的显示名（启动页与对话里都显示这个）；用户可以在「身份」对话框里改
DEFAULT_DISPLAY_NAME = 'MiniAgent'


def skill_exists(name: str) -> bool:
    """skills/<name>/SKILL.md 是否存在"""
    return bool(name) and os.path.isfile(os.path.join(SKILLS_DIR, str(name), 'SKILL.md'))


def agent_home() -> str:
    """MiniAgent 的家目录（会话、connections.json 都落在这里）"""
    local = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
    path = os.path.join(local, APP_NAME, 'agent')
    os.makedirs(path, exist_ok=True)
    return path


@dataclass
class AgentConfig:
    """agent_config.json 的结构"""

    enabled: bool = False
    # config:<models_config.json 里的 id> 或 provider:model-id
    model_ref: str = ''
    policy: str = DEFAULT_POLICY
    skill: str = DEFAULT_SKILL
    max_iterations: int = 40
    temperature: Optional[float] = None
    # 单轮上下文预算（MiniAgent 按 UTF-8 字节估算；中文 3 字节/字）。
    # 交互式对话一个回合常连调十来个工具，64K 不够用（实测 read_file 读大 JSON 后直接报
    # ValueError: Current turn exceeds context budget），默认给到 128K。
    # 注意：切模型时 `context_budget_for_model()` 会按该模型的上下文窗口重算。
    context_budget: int = 131072
    # Agent 的工作目录，默认仓库根目录（决定它能看到哪些文件）
    workspace: str = BASE_DIR
    # MCP servers：[{"name":..., "command":..., "args":[...], "env":{...}}]
    mcp_servers: List[Dict[str, Any]] = field(default_factory=list)
    # 额外 provider（{name: {"type","base_url","api_key_env"}}）
    providers: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    # ---- 身份（persona）：启动页与对话里显示的名字，以及写进系统提示的角色与规则 ----
    # 显示名：默认 MiniAgent，可改成「订单审查员」这类业务化称呼
    display_name: str = DEFAULT_DISPLAY_NAME
    # 角色：一句话说明它是干什么的（进系统提示 + 显示在名字下面）
    role: str = ''
    # 规则要求：额外约束，按行/段落写，原样进系统提示
    rules: str = ''
    # 自定义头像（图片路径）；留空则用内置的 MiniAgent 标识（内联 SVG）
    logo_path: str = ''

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def load_config(path: str = CONFIG_PATH) -> AgentConfig:
    """读配置；文件缺失或损坏时返回默认配置（不抛异常）"""
    if not os.path.isfile(path):
        return AgentConfig()

    try:
        with open(path, encoding='utf-8') as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("读取 agent_config.json 失败，使用默认配置：%s", exc)
        return AgentConfig()

    default = AgentConfig()
    kwargs = {}
    for key, value in (data or {}).items():
        if not hasattr(default, key):
            continue
        kwargs[key] = value

    config = AgentConfig(**kwargs)
    if config.policy not in VALID_POLICIES:
        config.policy = DEFAULT_POLICY
    if not skill_exists(config.skill):
        logger.warning("技能 %s 不存在（skills/%s/SKILL.md），回落到默认技能 %s",
                       config.skill, config.skill, DEFAULT_SKILL)
        config.skill = DEFAULT_SKILL
    if not isinstance(config.mcp_servers, list):
        config.mcp_servers = []
    if not isinstance(config.providers, dict):
        config.providers = {}
    # 身份字段做一次清洗：名字不能空/过长，规则太长会挤爆上下文预算
    config.display_name = (config.display_name or '').strip()[:40] or DEFAULT_DISPLAY_NAME
    config.role = (config.role or '').strip()[:300]
    config.rules = (config.rules or '').strip()[:4000]
    if config.logo_path and not os.path.isfile(config.logo_path):
        config.logo_path = ''
    if not config.workspace or not os.path.isdir(config.workspace):
        config.workspace = BASE_DIR
    # 老配置里写死的 64K 是当年的默认值，多轮工具调用会直接撑爆；
    # 低于新默认值时按新默认值跑（不改用户显式调大的值）
    try:
        if int(config.context_budget or 0) <= 65536:
            config.context_budget = AgentConfig().context_budget
    except (TypeError, ValueError):
        config.context_budget = AgentConfig().context_budget
    # 老配置里的 12 步是当年默认值：抓单要等 1~2 分钟、一个回合还会连调多个工具，
    # 12 步经常没走完就报「Agent reached max_steps」
    try:
        if int(config.max_iterations or 0) <= 12:
            config.max_iterations = AgentConfig().max_iterations
    except (TypeError, ValueError):
        config.max_iterations = AgentConfig().max_iterations
    return config


def save_config(config: AgentConfig, path: str = CONFIG_PATH) -> bool:
    """保存配置（原子替换）"""
    try:
        temp = path + '.tmp'
        with open(temp, 'w', encoding='utf-8') as handle:
            json.dump(config.to_dict(), handle, ensure_ascii=False, indent=2)
        os.replace(temp, path)
        return True
    except OSError as exc:
        logger.error("保存 agent_config.json 失败：%s", exc)
        return False


# ---------------------------------------------------------------- 身份（persona）

def display_name(config: Optional[AgentConfig] = None) -> str:
    """Agent 显示名（配置为空时回落到 MiniAgent）"""
    name = (getattr(config, 'display_name', '') or '').strip()
    return name or DEFAULT_DISPLAY_NAME


def persona_prompt(config: Optional[AgentConfig] = None) -> str:
    """
    把身份写进系统提示：名字 / 角色 / 规则要求。

    这三项都是用户显式配置的，原样进提示词，不做自由发挥。
    """
    if config is None:
        return ''
    lines = []
    name = display_name(config)
    lines.append(f'你的名字是「{name}」，界面与对话里都以这个名字出现。')
    role = (config.role or '').strip()
    if role:
        lines.append(f'你的角色：{role}')
    rules = (config.rules or '').strip()
    if rules:
        lines.append('用户要求你遵守的规则（优先级高于默认习惯，硬性执行）：')
        for line in rules.splitlines():
            text = line.strip()
            if text:
                lines.append(f'- {text.lstrip("-•· ").strip()}')
    return '\n'.join(lines)


def persona_payload(config: Optional[AgentConfig] = None) -> Dict[str, Any]:
    """给界面用的身份信息（名字 / 角色 / 规则 / 头像 URL）"""
    if config is None:
        return {'name': DEFAULT_DISPLAY_NAME, 'role': '', 'rules': '', 'logo': ''}
    logo = ''
    path = (config.logo_path or '').strip()
    if path and os.path.isfile(path):
        logo = 'file:///' + os.path.abspath(path).replace('\\', '/').lstrip('/')
    return {
        'name': display_name(config),
        'role': (config.role or '').strip(),
        'rules': (config.rules or '').strip(),
        'logo': logo,
    }


# ---------------------------------------------------------------- 模型解析

def _read_ini() -> configparser.ConfigParser:
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read(os.path.join(BASE_DIR, 'config.ini'), encoding='utf-8-sig')
    return cfg


def _model_manager():
    try:
        from model_config_manager import ModelConfigManager
        return ModelConfigManager()
    except Exception as exc:  # noqa: BLE001
        logger.warning("加载模型清单失败：%s", exc)
        return None


def model_context_window(config: AgentConfig) -> int:
    """取当前模型配置里的上下文窗口（tokens）；未知返回 0"""
    ref = str(getattr(config, 'model_ref', '') or '').strip()
    if not ref.startswith('config:'):
        return 0
    try:
        manager = _model_manager()
        entry = manager.get_model(ref.split(':', 1)[1]) if manager else None
        return int(getattr(entry, 'context_window', 0) or 0) if entry else 0
    except Exception:  # noqa: BLE001
        return 0


# 预算下限：再小的模型也要留够「系统提示 + 工具清单 + 一轮工具结果」
MIN_CONTEXT_BUDGET = 24576
# 预算上限：MiniAgent 按字节估算，超过 1MB 已无实际意义
MAX_CONTEXT_BUDGET = 1024 * 1024
# tokens → UTF-8 字节 的保守换算（中文约 1 token ≈ 1.5 字 ≈ 4.5 字节，这里取 3 留余量）
BYTES_PER_TOKEN = 3


def context_budget_for_model(config: AgentConfig) -> int:
    """
    按模型上下文窗口换算消息预算（UTF-8 字节）。

    换模型时预算要跟着换：低成本小窗口模型（32K tokens）不能沿用 256K 模型的预算，
    否则一张大工具结果就能把窗口撑爆；反过来大模型也不该被 64K 卡住。
    """
    window = model_context_window(config)
    if window <= 0:
        return int(getattr(config, 'context_budget', 0) or AgentConfig().context_budget)
    return max(MIN_CONTEXT_BUDGET, min(window * BYTES_PER_TOKEN, MAX_CONTEXT_BUDGET))


def resolve_model(config: AgentConfig) -> Dict[str, Any]:
    """
    把 model_ref 解析成 MiniAgent 需要的四件套。

    Returns:
        {"model": "<model-id>", "provider": "<provider-id>", "base_url": str,
         "api_key": str, "api_key_env": str, "label": str}
    """
    ref = (config.model_ref or '').strip()

    # 未指定时退回 config.ini 的 step3_model（核查用模型，通常最强）
    if not ref:
        cfg = _read_ini()
        ref = cfg.get('AI_MODELS', 'step3_model', fallback='') or cfg.get('AI_MODELS', 'step1_model', fallback='')

    if ref.startswith('config:'):
        model_id = ref.split(':', 1)[1]
        manager = _model_manager()
        entry = manager.get_model(model_id) if manager else None
        if entry is None:
            raise RuntimeError(f"models_config.json 里找不到模型配置：{model_id}")

        provider = (entry.name or 'model').strip().lower().replace(' ', '_')
        # provider id 只允许小写字母数字下划线
        provider = ''.join(ch if ch.isalnum() or ch == '_' else '_' for ch in provider) or 'model'
        api_key_env = f'MINIAGENT_{provider.upper()}_API_KEY'
        providers = dict(config.providers)
        if entry.base_url:
            providers.setdefault(provider, {
                'type': 'openai-compatible',
                'base_url': entry.base_url,
                'api_key_env': api_key_env,
            })
        return {
            'model': f'{provider}:{entry.model}',
            'model_name': entry.model,
            'provider': provider,
            'base_url': entry.base_url or '',
            'api_key': entry.api_key or '',
            'api_key_env': api_key_env,
            'label': entry.name or entry.model,
            'providers': providers,
        }

    if ':' in ref:
        provider, model_name = ref.split(':', 1)
        return {
            'model': ref,
            'model_name': model_name,
            'provider': provider,
            'base_url': '',
            'api_key': '',
            'api_key_env': '',
            'label': ref,
        }

    # 裸模型名按 OpenAI 兼容处理（依赖 LLM_API_BASE）
    return {
        'model': ref,
        'model_name': ref,
        'provider': 'openai',
        'base_url': '',
        'api_key': '',
        'api_key_env': '',
        'label': ref,
    }


def prepare_runtime(config: AgentConfig) -> Dict[str, Any]:
    """
    设置 MiniAgent 需要的环境变量，返回解析后的模型信息。

    - MINIAGENT_HOME 指向应用目录，会话不落到用户家目录；
    - provider 的 key 通过环境变量传入，不写进配置文件。
    """
    os.environ['MINIAGENT_HOME'] = agent_home()

    info = resolve_model(config)
    if info.get('api_key') and info.get('api_key_env'):
        os.environ[info['api_key_env']] = info['api_key']
    if info.get('base_url'):
        os.environ.setdefault('LLM_API_BASE', info['base_url'])

    providers = dict(config.providers)
    providers.update(info.get('providers') or {})
    info['providers'] = providers
    return info


# ---------------------------------------------------------------- 依赖可用性

def is_available() -> bool:
    """MiniAgent 是否可用（未安装时返回 False，调用方给提示而不是崩）"""
    try:
        import miniagent  # noqa: F401
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("MiniAgent 不可用：%s", exc)
        return False


def unavailable_reason() -> str:
    """不可用原因（可用时返回空字符串）"""
    try:
        import miniagent  # noqa: F401
        return ''
    except Exception as exc:  # noqa: BLE001
        return f"{type(exc).__name__}: {exc}"
