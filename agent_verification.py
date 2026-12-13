#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Agent 版订单核查流水线

把订单审核的三个 AI 步骤交给 MiniAgent 完成：

    步骤2 分析HTML ─┐
                    ├─ 并行 ─→ 步骤4 智能比对
    步骤3 分析配置 ─┘

每个步骤是一个独立的 Harness（独立会话、独立技能）：
- 步骤2：skill=order_html_extractor，工具 order_extract(html_path)
- 步骤3：skill=config_extractor，工具 config_extract(config_text)
- 步骤4：skill=verification_reviewer，工具 verify_fields(order_json, config_json)

默认走**直连**（use_agent=False）：三步直接调 agent_bridge 的抽取/比对实现
（内部已含模型调用 + 归一化 + 兜底/派生），不构造 Harness、不进 agent 循环。
实测 agent 循环包住一次模型调用会退化成 20+ 次工具调用、3.5 分钟一步；
use_agent=True 保留旧的 agent 循环（慢但会自我复核）。
"""

import asyncio
import json
import logging
import os
import re
import time
from typing import Any, Callable, Dict, Optional

from agent_config import AgentConfig, load_config
from agent_api import build_harness, new_session_path

logger = logging.getLogger("AgentPipeline")

VERIFY_TASK = (
    "订单侧 10 字段：\n{order_json}\n\n配置侧 10 字段：\n{config_json}\n\n"
    "请用 verify_fields 工具比对，最终只输出核对 JSON（含 1-11 项与总体结论）。"
)


def materialize_html(html: str, workspace: str, order_number: str = '') -> str:
    """
    把订单 HTML 落盘成文件，返回相对 workspace 的路径（agent 工具只接受路径）。

    放在 workspace/tmp_agent_workspace/ 下，避免污染仓库根目录。
    """
    folder = os.path.join(workspace, 'tmp_agent_workspace')
    os.makedirs(folder, exist_ok=True)
    name = f"order_{order_number or int(time.time())}.html"
    path = os.path.join(folder, name)
    with open(path, 'w', encoding='utf-8') as handle:
        handle.write(html)
    return os.path.join('tmp_agent_workspace', name)


CONFIG_HEADER_LINES = 200


def build_config_header(source_archive: str = '', member: str = '', bin_files=None,
                        archive_paths=None, members=None, total_lines: int = 0) -> str:
    """
    配置落盘文件的头部：把压缩包信息写进正文，agent 不必再靠旁挂文件或猜。

    结构（`#` 开头，read_file/config_key_info 都能直接看到）：
        # === 压缩包信息（自动写入） ===
        # 源压缩包：…
        # 配置成员：…
        # 第 2 层目录（= 产品名称）：…
        # 包内 .bin（= 产品软件信息）：…
        # 包内文件清单：…
    """
    from config_fields import product_name_from_archive

    paths = list(archive_paths or []) + list(bin_files or [])
    product_folder = product_name_from_archive(paths)
    lines = ['# === 压缩包信息（工具自动写入，勿删） ===']
    lines.append(f"# 源压缩包：{source_archive or '（未知，可能是手工粘贴的文本）'}")
    lines.append(f"# 配置成员：{member or '（未知）'}")
    lines.append(f"# 第 2 层目录（= 产品名称）：{product_folder or '（无法判定）'}")
    bins = [os.path.basename(str(name)) for name in (bin_files or [])]
    lines.append("# 包内 .bin（= 产品软件信息）：" + ('、'.join(bins) if bins else '（无）'))
    if members:
        shown = list(members)[:80]
        lines.append(f"# 包内文件清单（共 {len(members)} 个，最多列 80 个）：")
        lines.extend(f"#   {name}" for name in shown)
    if total_lines:
        lines.append(f"# 原始配置共 {total_lines} 行，下面保留前 {CONFIG_HEADER_LINES} 行（关键信息都在其中）")
    lines.append('# === 压缩包信息结束，以下为配置原文 ===')
    return '\n'.join(lines) + '\n'


def materialize_config(config_text: str, workspace: str, order_number: str = '',
                       bin_files=None, archive_paths=None, source_archive: str = '',
                       member: str = '', members=None) -> str:
    """
    把生产配置文本落盘成 agent 可读的文件，返回相对 workspace 的路径。

    文件内容 = **压缩包信息头**（源包/成员/第 2 层目录/.bin/文件清单）
              + 配置原文**前 200 行**（关键信息都在其中）。
    完整原文另存 `<同名>.full.txt`，抽取时优先读它，保证不丢信息。

    为什么要这样：交互式对话里 agent 只拿到一个路径，十万字正文塞不进上下文，
    而产品名称/.bin 只能从压缩包结构推出来 —— 所以结构信息必须写进文件本身。
    """
    folder = os.path.join(workspace, 'tmp_agent_workspace')
    os.makedirs(folder, exist_ok=True)
    name = f"config_{order_number or int(time.time())}.txt"
    path = os.path.join(folder, name)

    text = config_text or ''
    lines = text.splitlines()
    head = '\n'.join(lines[:CONFIG_HEADER_LINES])
    header = build_config_header(
        source_archive=source_archive or '',
        member=member or (archive_paths[0] if archive_paths else ''),
        bin_files=bin_files,
        archive_paths=archive_paths,
        members=members,
        total_lines=len(lines),
    )
    with open(path, 'w', encoding='utf-8') as handle:
        handle.write(header)
        handle.write(head)
        if len(lines) > CONFIG_HEADER_LINES:
            handle.write(f"\n# …（以下省略 {len(lines) - CONFIG_HEADER_LINES} 行，"
                         f"完整原文见 {os.path.splitext(name)[0]}.full.txt）\n")

    # 完整原文另存：config_extract 读取时优先用它，交互式浏览看的是精简版。
    # 必须无条件重写：只在超 200 行时写的话，同单号换一份短配置会留下上一份的旧全文，
    # 抽取时优先读 .full.txt 就会把旧内容发给模型。
    try:
        with open(os.path.splitext(path)[0] + '.full.txt', 'w', encoding='utf-8') as handle:
            handle.write(text)
    except OSError as exc:  # noqa: BLE001
        logger.warning('写配置全文失败（忽略）：%s', exc)

    # 旁挂 meta 保留（老流程/外部调用仍可用）
    try:
        meta_path = os.path.splitext(path)[0] + '.meta.json'
        with open(meta_path, 'w', encoding='utf-8') as handle:
            json.dump({
                'order_number': order_number,
                'source_archive': source_archive,
                'member': member,
                'bin_files': list(bin_files or []),
                'archive_paths': list(archive_paths or []),
                'members': list(members or [])[:80],
            }, handle, ensure_ascii=False, indent=2)
    except OSError as exc:  # noqa: BLE001
        logger.warning('写配置 meta 失败（忽略）：%s', exc)
    return os.path.join('tmp_agent_workspace', name)


def _json_score(value) -> int:
    """结构"丰富度"打分：字段越多越像我们要的结果"""
    if isinstance(value, dict):
        return len(value)
    if isinstance(value, list):
        return sum(_json_score(item) for item in value) + 1
    return 0


def _find_json(text: str):
    """
    从 agent 回答里挑出最像结果的 JSON。

    不能简单地取第一个 '[' 或 '{'：正文里常见「不匹配项：[...]」这类片段，
    会把真正的核对结果挤掉。这里把所有可解析候选都试一遍，取字段最多的那个。
    """
    if not text:
        return None
    cleaned = text.strip()

    block = re.search(r'```(?:json)?\s*([\s\S]*?)```', cleaned)
    if block:
        try:
            return json.loads(block.group(1).strip())
        except json.JSONDecodeError:
            cleaned = block.group(1).strip()

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    candidates = []
    for opener, closer in (('{', '}'), ('[', ']')):
        start = 0
        while True:
            begin = cleaned.find(opener, start)
            if begin < 0:
                break
            end = cleaned.rfind(closer)
            if end > begin:
                try:
                    candidates.append(json.loads(cleaned[begin:end + 1]))
                except json.JSONDecodeError:
                    pass
            start = begin + 1

    if not candidates:
        return None

    return max(candidates, key=_json_score)


def _pick_products(data) -> list:
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        return [data]
    return []


def _first_product(data) -> Dict[str, Any]:
    """递归剥掉数组外壳，取第一个字典"""
    while isinstance(data, list):
        if not data:
            return {}
        data = data[0]
    return data if isinstance(data, dict) else {}


def _find_verify_dict(data) -> Optional[Dict[str, Any]]:
    """
    在步骤4的回答里找出真正装着核对结论的那个字典。

    模型经常把结论包一层（`{"核对结果": {...}}` 或 `{"result": [...]}`），
    直接取第一个字典会拿不到「总体结论」，界面上就显示成没有结论。
    """
    if isinstance(data, dict):
        if any('总体结论' in str(key) for key in data):
            return data
        for value in data.values():
            found = _find_verify_dict(value)
            if found:
                return found
    elif isinstance(data, list):
        for item in data:
            found = _find_verify_dict(item)
            if found:
                return found
    return None


async def _run_agent(skill: str, task: str, config: AgentConfig,
                     on_event: Optional[Callable[[str, dict], None]] = None,
                     policy: str = 'readonly') -> str:
    """跑一个 agent 步骤，返回最终文本"""
    session = new_session_path(f'pipeline_{skill}')
    app = build_harness(
        config=config,
        session_path=session,
        skill=skill,
        policy=policy,
        on_event=on_event,
    )
    async with app:
        output = await app.arun(task, max_steps=app._max_iterations)
    return output if isinstance(output, str) else json.dumps(output, ensure_ascii=False, default=str)


def _parse_tool_payload(raw: Any, what: str) -> Dict[str, Any]:
    """
    抽取类工具的返回值 → dict。

    工具失败时返回 `{'error': ...}`；这里统一抛 ValueError，
    由调用方写进 result['error'] 并判该步失败。
    """
    data = raw
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{what}返回的不是合法 JSON：{exc}") from exc
    if isinstance(data, dict) and data.get('error'):
        raise ValueError(str(data['error']))
    if not isinstance(data, dict):
        raise ValueError(f"{what}返回结构异常：{type(data).__name__}")
    return data


def _first_product_of(payload: Dict[str, Any], what: str) -> Dict[str, Any]:
    """从工具返回的 `{'products': [...]}` 外壳里取第一个产品"""
    products = payload.get('products')
    if isinstance(products, list) and products and isinstance(products[0], dict):
        return dict(products[0])
    raise ValueError(f"{what}没有返回产品字段")


async def run_pipeline(
    order_html: str,
    config_text: str,
    order_number: str = '',
    agent_config: Optional[AgentConfig] = None,
    user_serial: str = '',
    user_name: str = '',
    bin_files=None,
    archive_paths=None,
    on_log: Optional[Callable[[str], None]] = None,
    on_step: Optional[Callable[[int, str, str], None]] = None,
    on_event: Optional[Callable[[str, dict], None]] = None,
    use_agent: bool = False,
):
    """
    执行核查流水线：步骤2/3 并行 → 步骤4 比对。

    Args:
        order_html: 订单 HTML 内容
        config_text: 生产配置文本
        order_number: 订单号（用于文件命名与日志）
        agent_config: AgentConfig；默认读 agent_config.json
        on_log: 日志回调
        on_step: (步骤号, 状态, 模型说明) 回调，步骤号与 GUI 一致：2/3/4
        on_event: 透传 MiniAgent 事件（工具调用可视化），仅 use_agent=True 时有内容
        use_agent: True 时步骤4 交给 agent 复核；步骤2/3 始终直连，保证抽取干净不拖时间

    Returns:
        dict: {success, order_info, config_info, verification_result, error, html_path}
    """
    config = agent_config or load_config()
    return await _run_direct_pipeline(
        order_html, config_text, order_number, config,
        user_serial, user_name, bin_files, archive_paths,
        on_log, on_step, on_event=on_event, verify_with_agent=use_agent,
    )


async def _run_direct_pipeline(
    order_html: str,
    config_text: str,
    order_number: str,
    config: AgentConfig,
    user_serial: str,
    user_name: str,
    bin_files,
    archive_paths,
    on_log: Optional[Callable[[str], None]],
    on_step: Optional[Callable[[int, str, str], None]],
    on_event: Optional[Callable[[str, dict], None]] = None,
    verify_with_agent: bool = False,
) -> Dict[str, Any]:
    """
    直连三步：order_extract / config_extract / verify_fields 各调一次。

    抽取与派生都在工具内部完成（归一化、订单兜底、配置派生），这里不再重复 enrich；
    配置传全文，不走 materialize_config 的 200 行精简。
    verify_with_agent=True 时只有步骤4 改走 agent 复核，抽取步骤保持直连。
    """
    import agent_bridge

    log = on_log or (lambda message: None)
    step = on_step or (lambda number, status, model='': None)

    result: Dict[str, Any] = {
        'success': False,
        'order_info': None,
        'config_info': None,
        'verification_result': None,
        'error': '',
        'html_path': '',
    }

    html_path = materialize_html(order_html, config.workspace, order_number)
    result['html_path'] = html_path
    log(f"订单 HTML 已落盘：{html_path}")
    log("直连模式：步骤2/3 直接调用抽取实现（不进 agent 循环），"
        + ("步骤4 交给 agent 复核" if verify_with_agent else "步骤4 直接比对"))

    step(2, 'running')
    step(3, 'running')
    log('步骤2（分析HTML）与步骤3（分析配置）并行执行…')

    order_raw, config_raw = await asyncio.gather(
        asyncio.to_thread(agent_bridge.order_extract, config.workspace, html_path),
        asyncio.to_thread(agent_bridge.config_extract, config_text, bin_files, archive_paths),
        return_exceptions=True,
    )

    if isinstance(order_raw, BaseException):
        step(2, 'error')
        result['error'] = f'步骤2失败：{type(order_raw).__name__}: {order_raw}'
        log(result['error'])
        return result
    if isinstance(config_raw, BaseException):
        step(3, 'error')
        result['error'] = f'步骤3失败：{type(config_raw).__name__}: {config_raw}'
        log(result['error'])
        return result

    try:
        order_payload = _parse_tool_payload(order_raw, '步骤2')
        order_info = _first_product_of(order_payload, '步骤2')
    except ValueError as exc:
        step(2, 'error')
        result['error'] = f'步骤2失败：{exc}'
        log(result['error'])
        return result

    try:
        config_payload = _parse_tool_payload(config_raw, '步骤3')
        config_info = _first_product_of(config_payload, '步骤3')
    except ValueError as exc:
        step(3, 'error')
        result['error'] = f'步骤3失败：{exc}'
        log(result['error'])
        return result

    for note in order_payload.get('fallback_notes') or []:
        log(f"🩹 {note}")
    for note in config_payload.get('derived_notes') or []:
        log(f"🧩 {note}")

    # 用户指定的序号/名称优先
    if user_serial:
        order_info['序号'] = str(user_serial)
    if user_name:
        order_info['产品名称'] = str(user_name)

    result['order_info'] = order_info
    result['config_info'] = config_info
    step(2, 'success')
    step(3, 'success')
    log(f"步骤2完成：{len(order_info)} 个字段；步骤3完成：{len(config_info)} 个字段")

    step(4, 'running')
    if verify_with_agent:
        log('步骤4（智能比对）交给 agent 复核…')
        verify_task = (VERIFY_TASK
                       .replace('{order_json}', json.dumps(order_info, ensure_ascii=False))
                       .replace('{config_json}', json.dumps(config_info, ensure_ascii=False)))
        try:
            verify_output = await _run_agent('verification_reviewer', verify_task, config, on_event)
            verify_data = _find_json(verify_output)
            if verify_data is None:
                raise ValueError('agent 没有返回可解析的 JSON')
        except Exception as exc:  # noqa: BLE001
            step(4, 'error')
            result['error'] = f'步骤4失败：{type(exc).__name__}: {exc}'
            log(result['error'])
            return result
    else:
        log('步骤4（智能比对）开始…')
        try:
            verify_raw = await asyncio.to_thread(
                agent_bridge.verify_fields,
                json.dumps(order_info, ensure_ascii=False),
                json.dumps(config_info, ensure_ascii=False),
            )
            verify_data = json.loads(verify_raw) if isinstance(verify_raw, str) else verify_raw
        except Exception as exc:  # noqa: BLE001
            step(4, 'error')
            result['error'] = f'步骤4失败：{type(exc).__name__}: {exc}'
            log(result['error'])
            return result

    if isinstance(verify_data, dict) and verify_data.get('error'):
        step(4, 'error')
        result['error'] = f"步骤4失败：{verify_data['error']}"
        log(result['error'])
        return result

    verify_info = _first_product(verify_data)
    if not any('总体结论' in str(key) for key in (verify_info or {})):
        nested = _find_verify_dict(verify_data)
        if nested:
            verify_info = nested
    if not verify_info:
        log('步骤4返回的不是字段字典，已原样保留（GUI 可能无法渲染）')
        verify_info = {'raw': verify_data}
    result['verification_result'] = verify_info
    result['success'] = True
    step(4, 'success')
    log('直连核查完成')

    # 写跨会话审计历史：用户回头问「刚才那个订单怎么样」，agent 靠 recent_audits 回答
    try:
        from agent_memory import record_audit
        record_audit(config.workspace, order_number, verify_info, mode='agent')
    except Exception as exc:  # noqa: BLE001
        logger.warning("写审计历史失败（忽略）：%s", exc)
    return result
