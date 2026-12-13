#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
MiniAgent 的 Python 调用入口（供 GUI / CLI / 其他脚本复用）

典型用法：

    from agent_api import run_agent
    out = run_agent("用 order_html_extractor 抽取 普通订单_SCXQ202609332_detail.html 的字段",
                    skill="order_html_extractor", policy="readonly")

设计要点：
- MiniAgent 是可选依赖：未安装时抛 AgentUnavailable，调用方给提示而不是崩；
- 会话默认落到 %LOCALAPPDATA%\\订单审核工具\\agent\\sessions，可用 session_path 指定；
- 只挂本项目的订单核查工具插件，agent 不会碰无关文件（policy + workspace 约束）。
"""

import asyncio
import json
import logging
import os
import re
import time
from typing import Any, Callable, Dict, Optional

from agent_config import (
    BASE_DIR,
    AgentConfig,
    agent_home,
    is_available,
    load_config,
    persona_prompt,
    prepare_runtime,
    resolve_model,
    unavailable_reason,
)
from agent_bridge import build_plugin

logger = logging.getLogger("AgentAPI")

SKILLS_DIR = os.path.join(BASE_DIR, 'skills')
DEFAULT_SYSTEM_PROMPT = (
    "你是「订单审核工具」的助手，只依据工作目录里的文件与工具结果作答。"
    "涉及订单字段时优先使用 order_html_extractor 技能里的规则。"
    "效率优先、结果先行：能直接做的不问「要不要做」，专用工具第一时间调用，"
    "无依赖的调用并行发出；用户赶时间时回复不超过两句，省略寒暄与能力讨论，直接给调用和结果。"
)

# 工作守则：每条守则是若干「变体」，变体按它点名的工具从全到缺排列。
# 生成提示词时取第一个「所需工具全部可见」的变体，一个都看不到就整条略过 ——
# 提示词指向技能白名单之外的工具，模型就会去读源码、用 run_command 手动调函数绕路。
WORK_RULES = (
    (
        (('list_orders', 'order_extract'),
         "1. 效率优先、结果先行：收到订单号立即 list_orders，命中缓存直接 order_extract 秒出字段，"
         "禁止命中后再 crawl_order 重抓；未命中才 crawl_order（一次等到底、不轮询）；\n"),
        (('list_files', 'order_extract'),
         "1. 效率优先、结果先行：先 list_files/list_orders 找已有 HTML，找到直接 order_extract，不要重抓；\n"),
        (('crawl_order',),
         "1. 效率优先、结果先行：crawl_order 一次等到底、不轮询，返回后立刻进入下一步，不要中途解释；\n"),
        ((),
         "1. 效率优先、结果先行：能直接做的不问「要不要做」，专用工具第一时间调用，先出结果再说；\n"),
    ),
    (
        (('order_extract', 'config_extract', 'verify_fields'),
         "2. 抽字段只调专用工具（order_extract / config_extract / verify_fields），"
         "禁止先 read_file/grep_files 整读大 HTML 或用 run_command 手动绕路；"
         "无依赖的只读调用放同一条消息并行；用户赶时间时每句回复不超过两行，省略寒暄与能力讨论；\n"),
        (('order_extract', 'config_extract'),
         "2. 抽字段只调专用工具（order_extract / config_extract），"
         "禁止先整读大 HTML 或手动绕路；无依赖的只读调用并行发出；赶时间时少废话直接给结果；\n"),
        (('order_extract',),
         "2. 抽订单字段只调 order_extract，禁止先整读大 HTML；赶时间时少废话直接给结果；\n"),
        (('config_extract',),
         "2. 抽配置字段只调 config_extract，禁止先整读正文；赶时间时少废话直接给结果；\n"),
        ((),
         "2. 专用工具第一时间用，无依赖的调用并行；用户赶时间时回复不超过两句，直接给结果；\n"),
    ),
    (((), "3. 结论必须给出证据（文件名 + 字段名 + 原文片段），不要凭印象；\n"),),
    (((), "4. 页面里没有的字段一律留空，禁止用型号、物料编码或其它文本推断；\n"),),
    (
        (('crawl_order', 'list_files', 'list_orders'),
         "5. 先自己动手找材料：需要订单就问单号去抓，需要文件就 list_files / list_orders，"
         "不要反过来向用户索要路径；\n"),
        (('list_files', 'list_orders'),
         "5. 先自己动手找材料：需要文件就 list_files / list_orders，不要反过来向用户索要路径；\n"),
        (('list_files',),
         "5. 先自己动手找材料：需要文件就 list_files，不要反过来向用户索要路径；\n"),
        (('list_orders',),
         "5. 先自己动手找材料：需要文件就 list_orders，不要反过来向用户索要路径；\n"),
    ),
    ((('recent_audits',),
      "6. 用户问「刚才那个订单怎么样了」时，先调 recent_audits 读历史记录再回答；\n"),),
    (
        (('update_skill', 'create_skill'),
         "7. 发现某类字段反复出错时，用 update_skill 把规则写回技能（append 模式）；"
         "需要一项现在工具做不了的新能力时，用 create_skill 新建技能（写清输入/输出契约与硬性规则），"
         "并说明依据；不要只停留在口头建议；\n"),
        (('update_skill',),
         "7. 发现某类字段反复出错时，用 update_skill 把规则写回技能（append 模式）；"
         "不要只停留在口头建议；\n"),
        (('create_skill',),
         "7. 需要一项现在工具做不了的新能力时，用 create_skill 新建技能"
         "（写清输入/输出契约与硬性规则），并说明依据；不要只停留在口头建议；\n"),
    ),
    (
        (('list_files',),
         "8. 用户在「配置输入」里拖入的配置包，正文已同步为 `tmp_agent_workspace/config_<单号>.txt`"
         "（先用 list_files('tmp_agent_workspace') 找，别去翻 config.ini / agent_config.json）；\n"),
        ((),
         "8. 用户在「配置输入」里拖入的配置包，正文已同步为 `tmp_agent_workspace/config_<单号>.txt`"
         "（别去翻 config.ini / agent_config.json）；\n"),
    ),
    ((('read_file',),
      "9. 大文件别一次读完：read_file 每次只给 200 行且单行限长，用 offset 续读，"
      "不要对几十万字符的 JSON 反复整读；\n"),),
    ((('crawl_order',),
      "10. crawl_order 会自己等待（最长 timeout 秒）直到抓取完成，**不要轮询状态**；"
      "抓单通常 1~2 分钟，期间保持调用即可；\n"),),
    (
        (('write_file', 'edit_file', 'read_file'),
         "11. 需要落盘就动手：write_file 写新文件、edit_file 精确改一处（old_string 要唯一，"
         "别整篇重写覆盖别人的改动）；改完用 read_file 复核关键行，并把路径告诉用户；\n"),
        (('write_file', 'edit_file'),
         "11. 需要落盘就动手：write_file 写新文件、edit_file 精确改一处（old_string 要唯一，"
         "别整篇重写覆盖别人的改动），并把路径告诉用户；\n"),
        (('write_file',),
         "11. 需要落盘就动手：write_file 写新文件，并把路径告诉用户；\n"),
        (('edit_file',),
         "11. 需要落盘就动手：edit_file 精确改一处（old_string 要唯一，"
         "别整篇重写覆盖别人的改动），并把路径告诉用户；\n"),
    ),
    ((('run_command',),
      "12. 需要看环境/跑脚本/查报错用 run_command（PowerShell）：一次一条命令，"
      "只读命令优先（Get-Content、Get-ChildItem、python xxx.py --help）；\n"
      "格式化磁盘、关机、删系统目录、强推远端这类不可逆操作会被拒绝，遇到就停下来说明原因，"
      "由用户手动执行；命令输出被截断时用更精准的命令（Select-String / Select-Object -First）缩小范围；\n"),),
    (((),
      "13. 这三类工具受策略约束：readonly 只允许只读工具；confirm 会逐次弹窗授权；"
      "trusted 直接执行。被拒绝时不要换个写法绕过，直接告诉用户需要什么授权。\n"),),
)

# 工具清单：只列当前技能白名单里真正看得到的工具
TOOL_SIGNATURES = {
    'list_files': '- list_files(path, pattern, recursive, limit)  列出工作目录里的文件；\n',
    'read_file': '- read_file(path, offset, limit)  按行读取文本文件，带行号；\n',
    'grep_files': '- grep_files(pattern, path, glob, limit)  在文本文件里搜关键字/正则；\n',
    'write_file': '- write_file(path, content, append, encoding)  写文件（默认覆盖，沿用原编码与换行）；\n',
    'edit_file': '- edit_file(path, old_string, new_string, replace_all)  精确文本替换改文件；\n',
    'run_command': '- run_command(command, cwd, timeout)  执行 PowerShell 命令，回 exit_code/stdout/stderr；\n',
    'list_orders': '- list_orders(order_number)  列出已抓取/缓存的订单文件，给出可直接用的路径；\n',
    'recent_audits': '- recent_audits(limit, order_number)  最近的核查记录（跨会话记忆）；\n',
    'service_health': '- service_health(server)  爬虫服务是否存活、OA 登录态、排队数；\n',
    'crawl_order': '- crawl_order(order_number, server, timeout)  输入订单号抓取订单，返回 HTML 路径；\n',
    'extract_archive': '- extract_archive(archive_path, order_number)  解压压缩包 → 配置关键信息落盘，返回 config_path；\n',
    'order_extract': '- order_extract(html_path)  读取订单 HTML 并抽取 10 字段；\n',
    'config_extract': '- config_extract(config_path)  读取配置文件抽取 10 字段（也可用 config_text 传正文）；\n',
    'config_key_info': '- config_key_info(config_path, max_lines)  只看配置关键信息段（前 200 行 + 信息条目），别整读十万字正文；\n',
    'verify_fields': '- verify_fields(order_json, config_json)  两侧信息 → 比对结论；\n',
    'show_result': '- show_result(result_json, open_dialog)  把比对结论展示到主窗口（结论栏 + 结果窗）；\n',
    'update_skill': '- update_skill(skill, content, mode, reason)  把规则漏洞写回 SKILL.md（带备份）；\n',
    'create_skill': '- create_skill(name, description, content, allowed_tools)  新建技能，自己扩展能力。\n',
}


def visible_tool_names(app) -> set:
    """
    当前技能白名单下模型真正能看到的工具名。

    插件的工具要到 Harness 进入上下文时才注册，构造阶段 registry.schemas() 可能是空的，
    这时按 apply_skill 写下的 registry.allowed 与已注册清单（TOOL_CATALOG）取交集。
    """
    from agent_bridge import TOOL_CATALOG

    catalog = {name for name, _ in TOOL_CATALOG}
    registry = getattr(app, 'registry', None)
    if registry is None:
        return catalog

    names = set()
    try:
        for schema in registry.schemas() or []:
            name = (schema.get('function') or {}).get('name') if isinstance(schema, dict) else None
            if name:
                names.add(name)
    except Exception:  # noqa: BLE001
        names = set()
    if names:
        return names

    allowed = getattr(registry, 'allowed', None)
    if allowed is None:
        return catalog
    return catalog & set(allowed)


def _audit_flow(visible) -> str:
    """按可见工具拼标准核查流程，缺哪一步就不写哪一步"""
    steps = []
    if 'crawl_order' in visible:
        steps.append('crawl_order' + ('（或 list_orders 找已有 HTML）' if 'list_orders' in visible else ''))
    elif 'list_orders' in visible:
        steps.append('list_orders 找已有 HTML')
    if 'order_extract' in visible:
        steps.append('order_extract')
    if 'extract_archive' in visible and 'config_extract' in visible:
        steps.append('extract_archive/config_extract')
    elif 'config_extract' in visible:
        steps.append('config_extract')
    elif 'extract_archive' in visible:
        steps.append('extract_archive')
    if 'verify_fields' in visible:
        steps.append('verify_fields')
    if 'show_result' in visible:
        steps.append('show_result')
    if not steps:
        return ''
    return '标准核查流程：' + ' → '.join(steps).replace('） → ', '）→ ') + '。'


_RULE_NUMBER = re.compile(r'^\d+\.\s*')


def build_system_prompt(visible_tools) -> str:
    """
    按当前可见的工具生成系统提示词附加段（工作守则 + 工具清单 + 标准核查流程）。
    """
    visible = set(visible_tools or ())

    rules = []
    for variants in WORK_RULES:
        for tools, text in variants:
            if set(tools) <= visible:
                rules.append(_RULE_NUMBER.sub(f'{len(rules) + 1}. ', text))
                break

    tools_text = ''.join(line for name, line in TOOL_SIGNATURES.items() if name in visible)
    flow = _audit_flow(visible)

    parts = []
    if rules:
        parts.append('\n\n工作守则：\n' + ''.join(rules))
    if tools_text:
        parts.append('\n可用工具与参数名（严格照抄参数名）：\n' + tools_text)
    if flow:
        parts.append(flow)
    return ''.join(parts)


class AgentUnavailable(RuntimeError):
    """MiniAgent 依赖缺失"""


def ensure_available():
    if not is_available():
        raise AgentUnavailable(
            "MiniAgent 未安装或不可用：" + unavailable_reason() + "\n"
            "安装：python -m pip install \"miniagent[credentials,mcp] @ git+https://github.com/ZhuLinsen/MiniAgent.git\""
        )


def skill_path(name: str) -> Optional[str]:
    """技能目录路径（skills/<name>/SKILL.md）"""
    if not name:
        return None
    candidate = os.path.join(SKILLS_DIR, name)
    return candidate if os.path.isdir(candidate) else None


def list_skills() -> list:
    """可用技能名（skills/ 下的目录）"""
    if not os.path.isdir(SKILLS_DIR):
        return []
    return sorted(
        name for name in os.listdir(SKILLS_DIR)
        if os.path.isfile(os.path.join(SKILLS_DIR, name, 'SKILL.md'))
    )


def new_session_path(prefix: str = 'session') -> str:
    """在 agent 家目录下生成一个新的会话文件路径"""
    folder = os.path.join(agent_home(), 'sessions')
    os.makedirs(folder, exist_ok=True)
    stamp = time.strftime('%Y%m%d_%H%M%S')
    return os.path.join(folder, f'{prefix}_{stamp}.jsonl')


def build_harness(
    config: Optional[AgentConfig] = None,
    session_path: Optional[str] = None,
    skill: Optional[str] = None,
    policy: Optional[str] = None,
    max_iterations: Optional[int] = None,
    on_event: Optional[Callable[[str, dict], None]] = None,
    approve: Optional[Callable[[str, dict], bool]] = None,
):
    """
    构造一个 Harness 实例（调用方负责 run/arun 与关闭）。

    Args:
        config: AgentConfig；不传则读 agent_config.json
        session_path: 会话 JSONL 路径；传 None 用内存会话
        skill: 技能名，覆盖配置里的 skill
        policy: readonly/confirm/trusted，覆盖配置
        max_iterations: 单次任务的最大步数
        on_event: 事件回调 (事件名, payload)，用于界面展示工具调用过程
    """
    ensure_available()

    from miniagent import Harness, Policy, Session
    from miniagent.skills import read_skill

    from agent_llm import build_backend

    config = config or load_config()
    info = prepare_runtime(config)

    chosen_policy = (policy or config.policy or 'confirm').lower()
    session = Session(session_path) if session_path else None

    # 用自定义后端（兼容文本形式的工具调用），因此不传 model 让 Harness 自己建 llm 插件
    backend = build_backend(info, temperature=config.temperature)

    # 预算跟着模型走：已知模型上下文窗口时取「配置值 与 模型换算值」的较小者，
    # 小窗口模型不会被大预算撑爆，大模型也不会被旧配置卡住。
    from agent_config import context_budget_for_model

    model_budget = context_budget_for_model(config)
    configured_budget = int(getattr(config, 'context_budget', 0) or model_budget)
    context_budget = min(configured_budget, model_budget) if model_budget else configured_budget

    app = Harness(
        backend=backend,
        policy=Policy(mode=chosen_policy, approve=approve),
        session=session,
        context_budget=context_budget,
        system_prompt=DEFAULT_SYSTEM_PROMPT,
    )

    # 小窗口模型自动收紧工具输出上限：预算的 1/10，最多 8000 字符
    try:
        from agent_bridge import set_output_limit
        set_output_limit(max(1500, context_budget // 10))
    except Exception:  # noqa: BLE001
        pass

    app.use(build_plugin(config.workspace, on_event=on_event))

    target_skill = skill or config.skill
    path = skill_path(target_skill) if target_skill else None
    if path:
        try:
            app.apply_skill(read_skill(path))
        except Exception as exc:  # noqa: BLE001
            logger.warning("加载技能 %s 失败：%s", target_skill, exc)
    else:
        logger.info("未加载技能（skills/%s 不存在）", target_skill)

    # 工具清单与标准流程按技能白名单重算（apply_skill 已写好 registry.allowed）：
    # 写死全部工具时，模型发现工具不在手上就会读源码、用 run_command 绕路。
    visible = visible_tool_names(app)
    # 身份（名字/角色/规则）放在最前面：模型对「你是谁」最敏感，放前面基本不会被忽略
    persona = persona_prompt(config)
    app._base_prompt = ((persona + '\n\n') if persona else '') \
        + DEFAULT_SYSTEM_PROMPT + build_system_prompt(visible)
    try:
        app.apply_skill(app.skill)
    except Exception as exc:  # noqa: BLE001
        logger.warning("按技能白名单刷新系统提示词失败：%s", exc)
        app.system_prompt = app._base_prompt

    # 记录步数上限，run_agent 里传给 arun
    app._max_iterations = max_iterations or config.max_iterations
    return app


def context_usage(app) -> Dict[str, Any]:
    """
    估算当前会话占用的上下文（按 UTF-8 字节，与 MiniAgent 的预算口径一致）。

    返回值给 GUI 状态栏/`/context` 用：{used, budget, percent}；
    预算到顶时 MiniAgent 会自动把早期轮次压缩成摘要（只留最近的关键内容）。
    """
    try:
        used = len(json.dumps(app.messages, ensure_ascii=False).encode('utf-8'))
        budget = int(getattr(app, 'context_budget', 0) or 0)
        percent = round(used * 100.0 / budget, 1) if budget else 0.0
        return {'used': used, 'budget': budget, 'percent': percent}
    except Exception:  # noqa: BLE001
        return {}


def run_agent(
    task: str,
    config: Optional[AgentConfig] = None,
    session_path: Optional[str] = None,
    skill: Optional[str] = None,
    policy: Optional[str] = None,
    max_iterations: Optional[int] = None,
    stream: Optional[Callable[[str], None]] = None,
    on_event: Optional[Callable[[str, dict], None]] = None,
) -> Dict[str, Any]:
    """
    同步执行一个 agent 任务（内部 asyncio.run）。

    Returns:
        {"success": bool, "output": str, "usage": dict, "model": str, "error": str}
    """
    ensure_available()

    from miniagent import Harness  # noqa: F401  （确认依赖可用）

    config = config or load_config()
    info = resolve_model(config)
    app = build_harness(
        config=config,
        session_path=session_path,
        skill=skill,
        policy=policy,
        max_iterations=max_iterations,
        on_event=on_event,
    )

    async def _run():
        try:
            async with app:
                return await app.arun(task, max_steps=app._max_iterations, stream=stream)
        finally:
            pass

    try:
        output = asyncio.run(_run())
    except Exception as exc:  # noqa: BLE001
        logger.exception("agent 执行失败")
        return {
            'success': False,
            'output': '',
            'usage': {},
            'model': info.get('model', ''),
            'error': f'{type(exc).__name__}: {exc}',
        }

    backend = app.backend or app.services.get('llm')
    usage = dict(getattr(backend, 'usage', {}) or {}) if backend else {}

    return {
        'success': True,
        'output': output if isinstance(output, str) else json.dumps(output, ensure_ascii=False, default=str),
        'usage': usage,
        'model': info.get('model', ''),
        'error': '',
    }
