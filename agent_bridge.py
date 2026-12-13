#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
把本项目的订单核查能力包装成 MiniAgent 工具

Agent 需要"能动手"：读订单 HTML、抽字段、跑兜底、做比对。这里把这些能力注册成
MiniAgent 插件工具，agent 就能在一个会话里反复调用、对照结果、迭代规则。

工具清单：
- order_extract(html_path)          订单 HTML → 10 字段（含 order_fallback 兜底）
- config_extract(config_text)       配置文本 → 10 字段
- verify_fields(order_json, config_json)  两侧信息 → 比对结论

只读工具（access="read"，readonly 策略下也能用）：
list_files / read_file / grep_files / list_orders / recent_audits / service_health /
order_extract / config_extract / config_key_info / verify_fields / show_result

动手工具（需要 confirm 或 trusted 策略）：
- write_file(path, content, append)     写文件（沿用原编码与换行）
- edit_file(path, old_string, new_string)  精确替换改文件
- run_command(command, cwd, timeout)    执行 PowerShell 命令（超时/限长/危险命令拦截）
- extract_archive / update_skill / create_skill
"""

import configparser
import fnmatch
import glob as glob_module
import json
import logging
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger("AgentBridge")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

ORDER_EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {
        "html_path": {
            "type": "string",
            "description": "订单详情 HTML 路径（相对工作目录或绝对路径）",
        },
        "file": {"type": "string", "description": "html_path 的别名"},
        "file_name": {"type": "string", "description": "html_path 的别名"},
    },
    # 模型偶尔会换参数名（file / file_name），这里放宽到任一即可
    "anyOf": [{"required": ["html_path"]}, {"required": ["file"]}, {"required": ["file_name"]}],
}

CONFIG_EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {
        "config_path": {
            "type": "string",
            "description": "配置文本文件路径（相对工作目录或绝对路径）",
        },
        "file": {"type": "string", "description": "config_path 的别名"},
        "file_name": {"type": "string", "description": "config_path 的别名"},
        "config_text": {
            "type": "string",
            "description": "生产配置文本（已解压的配置内容）；只有拿不到文件路径时才用",
        },
        "text": {"type": "string", "description": "config_text 的别名"},
        "content": {"type": "string", "description": "config_text 的别名"},
    },
    # 模型偶尔会换参数名（file / file_name），这里放宽到任一即可。
    # 注意不要要求模型把整份配置文本当参数回填：正文动辄十万字，输出会被截断
    # （finish_reason=length → MiniAgent 抛 Incomplete LLM response）。
    "anyOf": [
        {"required": ["config_path"]},
        {"required": ["file"]},
        {"required": ["file_name"]},
        {"required": ["config_text"]},
        {"required": ["text"]},
        {"required": ["content"]},
    ],
}

VERIFY_SCHEMA = {
    "type": "object",
    "properties": {
        "order_json": {"type": "string", "description": "订单侧 10 字段 JSON 字符串"},
        "config_json": {"type": "string", "description": "配置侧 10 字段 JSON 字符串"},
    },
    "required": ["order_json", "config_json"],
}

LIST_FILES_SCHEMA = {
    "type": "object",
    "properties": {
        "path": {"type": "string", "description": "目录（相对工作目录），默认 ."},
        "pattern": {"type": "string", "description": "文件名通配，默认 *（如 *.html、普通订单_*.html）"},
        "recursive": {"type": "boolean", "description": "是否递归子目录，默认 false"},
        "limit": {"type": "integer", "description": "最多返回条数，默认 200"},
    },
}

READ_FILE_SCHEMA = {
    "type": "object",
    "properties": {
        "path": {"type": "string", "description": "文件路径（相对工作目录）"},
        "offset": {"type": "integer", "description": "起始行号（1 起），默认 1"},
        "limit": {"type": "integer", "description": "最多读取行数，默认 200"},
    },
    "required": ["path"],
}

GREP_FILES_SCHEMA = {
    "type": "object",
    "properties": {
        "pattern": {"type": "string", "description": "要搜索的文本或正则"},
        "path": {"type": "string", "description": "起始目录，默认 ."},
        "glob": {"type": "string", "description": "只搜哪些文件，默认 *.html"},
        "limit": {"type": "integer", "description": "最多返回匹配数，默认 50"},
    },
    "required": ["pattern"],
}

LIST_ORDERS_SCHEMA = {
    "type": "object",
    "properties": {
        "order_number": {"type": "string", "description": "订单号，留空则列出全部"},
    },
}

CRAWL_ORDER_SCHEMA = {
    "type": "object",
    "properties": {
        "order_number": {"type": "string", "description": "要抓取的订单号，如 SCXQ202609332"},
        "server": {"type": "string", "description": "爬虫服务地址，默认取 config.ini [SERVER] base_url"},
        "timeout": {"type": "integer", "description": "最长等待秒数，默认 300"},
    },
    "required": ["order_number"],
}

SERVICE_HEALTH_SCHEMA = {
    "type": "object",
    "properties": {
        "server": {"type": "string", "description": "爬虫服务地址，默认取 config.ini [SERVER] base_url"},
    },
}

RECENT_AUDITS_SCHEMA = {
    "type": "object",
    "properties": {
        "limit": {"type": "integer", "description": "返回最近几条，默认 5"},
        "order_number": {"type": "string", "description": "只看某个订单号"},
    },
}

CONFIG_KEY_INFO_SCHEMA = {
    "type": "object",
    "properties": {
        "config_path": {"type": "string", "description": "配置文件路径（相对工作目录），如 tmp_agent_workspace/config_SCXQ202609332.txt"},
        "max_lines": {"type": "integer", "description": "最多返回多少行，默认 200（真正有用的信息都在前 200 行）"},
        "file": {"type": "string", "description": "config_path 的别名"},
    },
    "anyOf": [{"required": ["config_path"]}, {"required": ["file"]}],
}

EXTRACT_ARCHIVE_SCHEMA = {
    "type": "object",
    "properties": {
        "archive_path": {"type": "string", "description": "压缩包路径（.zip/.rar/.7z）；留空则按 order_number 在工作目录里找"},
        "order_number": {"type": "string", "description": "订单号，用于定位压缩包与命名落盘文件"},
    },
}

SHOW_RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "result_json": {"type": "string", "description": "核对结果 JSON（含 10.总体结论 / 11.不匹配项 及各项明细）"},
        "open_dialog": {"type": "boolean", "description": "是否同时弹出结果窗（默认 true）"},
    },
    "required": ["result_json"],
}

CREATE_SKILL_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": "string", "description": "技能名（小写字母/数字/下划线，3~40 字符），如 order_pdf_extractor"},
        "description": {"type": "string", "description": "一句话说明这个技能解决什么问题（写进 frontmatter）"},
        "content": {"type": "string", "description": "技能正文（Markdown）：输入、输出契约、硬性规则、工作流程"},
        "allowed_tools": {
            "type": "array",
            "items": {"type": "string"},
            "description": "该技能允许调用的工具名；默认给常用的只读工具",
        },
        "max_iterations": {"type": "integer", "description": "该技能的最大步数，默认 20"},
    },
    "required": ["name", "description", "content"],
}

UPDATE_SKILL_SCHEMA = {
    "type": "object",
    "properties": {
        "skill": {"type": "string", "description": "技能名（skills/ 下的目录名），如 order_html_extractor"},
        "content": {"type": "string", "description": "要写入/追加的规则正文（中文，写清「哪类字段容易错、正确做法」）"},
        "mode": {"type": "string", "enum": ["append", "replace"], "description": "append 追加到「## 经验沉淀」小节；replace 覆盖整份 SKILL.md"},
        "reason": {"type": "string", "description": "为什么改（来自本次核查的错误证据）"},
    },
    "required": ["skill", "content"],
}

WRITE_FILE_SCHEMA = {
    "type": "object",
    "properties": {
        "path": {"type": "string", "description": "目标文件路径（相对工作目录，不能跳出工作目录）"},
        "content": {"type": "string", "description": "要写入的文本内容"},
        "append": {"type": "boolean", "description": "true 追加到文件末尾；默认 false（覆盖）"},
        "encoding": {
            "type": "string",
            "enum": ["auto", "utf-8", "gb18030"],
            "description": "编码，默认 auto（已有文件沿用原编码，新文件 utf-8）",
        },
    },
    "required": ["path", "content"],
}

EDIT_FILE_SCHEMA = {
    "type": "object",
    "properties": {
        "path": {"type": "string", "description": "要修改的文件路径（相对工作目录）"},
        "old_string": {"type": "string", "description": "被替换的原文（要足够长以唯一命中，包含缩进）"},
        "new_string": {"type": "string", "description": "替换后的文本；传空串表示删除这段原文"},
        "replace_all": {"type": "boolean", "description": "true 替换全部命中；默认 false（要求 old_string 唯一）"},
    },
    "required": ["path", "old_string", "new_string"],
}

RUN_COMMAND_SCHEMA = {
    "type": "object",
    "properties": {
        "command": {"type": "string", "description": "要执行的命令（默认用 PowerShell 执行）"},
        "cwd": {"type": "string", "description": "工作目录（相对工作目录；默认就是工作目录本身）"},
        "timeout": {"type": "integer", "description": "超时秒数，默认 120，最大 900"},
    },
    "required": ["command"],
}


# 列目录/搜索时跳过的目录（依赖、缓存、日志，噪声大且与订单无关）
SKIP_DIRS = {
    '.git', '.hg', '.svn', '__pycache__', 'node_modules', '.venv', 'venv',
    '.idea', '.vscode', '.pytest_cache', '.mypy_cache', '.alma-snapshots',
    'logs', 'json_error_logs', 'build', 'dist_backup',
}


# ---------------------------------------------------------------- 内部工具

def _read_ini() -> configparser.ConfigParser:
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read(os.path.join(BASE_DIR, 'config.ini'), encoding='utf-8-sig')
    return cfg


def _make_ai(cfg: configparser.ConfigParser):
    from zhipu_ai import ZhipuAI

    return ZhipuAI(
        api_key=cfg.get('API', 'zhipu_api_key', fallback=''),
        model=cfg.get('API', 'zhipu_model', fallback='glm-4.6v-flash'),
        config=cfg,
    )


def _step_model(cfg: configparser.ConfigParser, key: str, fallback: str) -> str:
    return cfg.get('AI_MODELS', key, fallback=fallback) or fallback


def _resolve_path(workspace: str, path: str) -> str:
    """把相对路径解析到工作目录下，并禁止跳出工作目录"""
    if not path:
        raise ValueError("路径为空")
    candidate = path if os.path.isabs(path) else os.path.join(workspace, path)
    candidate = os.path.abspath(candidate)
    root = os.path.abspath(workspace)
    if os.path.commonpath([root, candidate]) != root:
        raise ValueError(f"路径超出工作目录：{path}")
    return candidate


def _first_value(kwargs: Dict[str, Any], names) -> str:
    """按别名顺序取第一个非空字符串参数"""
    for name in names:
        value = kwargs.get(name)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ''


def _accept_order_args(workspace: str, kwargs: Dict[str, Any]) -> str:
    """
    兼容模型给的参数名（html_path / file / file_name / path）。

    注意：policy 会给每个 read/write 工具注入一个 `path`（默认是工作目录），
    所以只有当它看起来是文件（不是目录）时才当成 html_path 用。
    """
    value = _first_value(kwargs, ('html_path', 'file', 'file_name', 'html'))
    if value:
        return order_extract(workspace, value)

    injected = kwargs.get('path')
    if isinstance(injected, str) and injected and not os.path.isdir(injected):
        return order_extract(workspace, injected)

    return json.dumps(
        {'error': '缺少 html_path 参数（可写 html_path / file / file_name）'},
        ensure_ascii=False,
    )


def order_extract(workspace: str, html_path: str) -> str:
    """订单 HTML → 10 字段（含兜底），返回 JSON 字符串"""
    from config_schema import normalize_config_info
    from order_fallback import apply_order_fallback

    full = _resolve_path(workspace, html_path)
    if not os.path.isfile(full):
        return json.dumps({'error': f'文件不存在：{html_path}'}, ensure_ascii=False)

    with open(full, encoding='utf-8') as handle:
        html = handle.read()

    cfg = _read_ini()
    prompt = cfg.get('PROMPTS', 'order_html_prompt', fallback='')
    model = _step_model(cfg, 'step1_model', 'glm-4.6v-flash')

    raw = _make_ai(cfg).analyze_order_content(
        html, content_type='html', prompt=prompt, model=model
    )
    if not raw:
        return json.dumps({'error': '模型没有返回可解析的 JSON'}, ensure_ascii=False)

    items = raw if isinstance(raw, list) else [raw]
    products = [normalize_config_info(item) for item in items]

    notes = []
    for position, product in enumerate(products):
        if position == 0:
            notes.extend(apply_order_fallback(product, html))
        else:
            product_notes = []
            apply_order_fallback(product, html, product_notes)
            notes.extend(product_notes)

    return json.dumps(
        {
            'source': os.path.basename(full),
            'products': products,
            'fallback_notes': notes,
        },
        ensure_ascii=False,
        separators=(',', ':'),
    )


def config_extract(config_text: str, bin_files=None, archive_paths=None) -> str:
    """
    配置文本 → 10 字段，返回 JSON 字符串。

    bin_files / archive_paths 用于派生字段（压缩包第 2 层目录名 → 产品名称、
    .bin 文件名 → 产品软件信息、信息条目里的外部版本日期/版本号 → 版本信息、外部厂商/芯片代码）。
    交互式对话里如果没传，会尝试读同名的 `.meta.json` 旁挂文件（GUI 拖包时会写）。
    """
    from config_fields import enrich_config_info
    from config_schema import normalize_config_info

    if not config_text or not config_text.strip():
        return json.dumps({'error': '配置文本为空'}, ensure_ascii=False)

    cfg = _read_ini()
    prompt = cfg.get('PROMPTS', 'config_prompt', fallback='')
    model = _step_model(cfg, 'step2_model', 'glm-4.6v-flash')

    raw = _make_ai(cfg).analyze_order_content(
        config_text, content_type='text', prompt=prompt, model=model
    )
    if not raw:
        return json.dumps({'error': '模型没有返回可解析的 JSON'}, ensure_ascii=False)

    items = raw if isinstance(raw, list) else [raw]
    products = [normalize_config_info(item) for item in items]
    notes = []
    for product in products:
        product, product_notes = enrich_config_info(
            product, config_text, bin_files, archive_paths)
        notes.extend(product_notes)
    payload = {'products': products}
    if notes:
        payload['derived_notes'] = notes
    return json.dumps(payload, ensure_ascii=False, separators=(',', ':'))


def _sidecar_meta(config_full_path: str) -> Dict[str, Any]:
    """
    读配置 txt 旁边的 `.meta.json`（GUI 拖包时写：bin_files / archive_paths）。

    交互式对话里 agent 只给一个路径，靠它才能补出产品名称、.bin、版本等派生字段。
    """
    base, _ = os.path.splitext(config_full_path)
    candidate = base + '.meta.json'
    if not os.path.isfile(candidate):
        return {}
    try:
        with open(candidate, encoding='utf-8') as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


TEXT_SUFFIXES = ('.txt', '.log', '.ini', '.conf', '.cfg', '.dat', '.json', '.md')


HEADER_MARK_END = '# === 压缩包信息结束，以下为配置原文 ==='


def _strip_config_header(text: str) -> str:
    """去掉落盘文件头部的 `#` 说明段，只留配置原文（头部信息另作派生依据）"""
    if not text.startswith('#'):
        return text
    position = text.find(HEADER_MARK_END)
    if position < 0:
        return text
    return text[position + len(HEADER_MARK_END):].lstrip('\n')


def _parse_config_header(text: str) -> Dict[str, Any]:
    """
    从落盘文件头部解析压缩包信息（bin 列表、产品目录、成员）。

    这样即使旁挂 meta 丢了/没写，只给一个 txt 路径也能补出产品名称与产品软件信息。
    """
    info: Dict[str, Any] = {'bin_files': [], 'archive_paths': [], 'product_folder': ''}
    if not text.startswith('#'):
        return info
    for line in text.splitlines():
        if not line.startswith('#'):
            break
        body = line[1:].strip()
        if body.startswith('第 2 层目录'):
            value = body.split('：', 1)[-1].strip()
            if value and not value.startswith('（'):
                info['product_folder'] = value
        elif body.startswith('包内 .bin'):
            value = body.split('：', 1)[-1].strip()
            if value and not value.startswith('（'):
                info['bin_files'] = [item.strip() for item in value.split('、') if item.strip()]
        elif body.startswith('配置成员'):
            value = body.split('：', 1)[-1].strip()
            if value and not value.startswith('（'):
                info['archive_paths'] = [value]
    return info


def config_extract_file(workspace: str, config_path: str) -> str:
    """
    配置文本文件 → 10 字段。

    落盘文件是「压缩包信息头 + 原文前 200 行」，抽取时优先读旁边的 `.full.txt` 全文，
    头部/旁挂 meta 提供 bin 列表与产品目录，用于派生产品名称、软件信息、版本等。
    """
    full = _resolve_path(workspace, config_path)
    if not os.path.isfile(full):
        return json.dumps({'error': f'文件不存在：{config_path}'}, ensure_ascii=False)

    # 有全文就用全文，避免 200 行精简版丢信息
    full_text_path = os.path.splitext(full)[0] + '.full.txt'
    source_path = full_text_path if os.path.isfile(full_text_path) else full

    text = ''
    for encoding in ('utf-8-sig', 'utf-8', 'gb18030', 'big5'):
        try:
            with open(source_path, encoding=encoding) as handle:
                text = handle.read()
            break
        except UnicodeDecodeError:
            continue
    if not text.strip():
        return json.dumps({'error': f'配置文本为空或无法解码：{config_path}'}, ensure_ascii=False)

    # 头部信息优先取旁挂 meta，其次从（精简版）文件头部解析
    meta = _sidecar_meta(full)
    header: Dict[str, Any] = {}
    if not meta.get('bin_files') or not meta.get('archive_paths'):
        try:
            with open(full, encoding='utf-8') as handle:
                header = _parse_config_header(handle.read())
        except UnicodeDecodeError:
            header = {}

    bin_files = meta.get('bin_files') or header.get('bin_files') or []
    archive_paths = meta.get('archive_paths') or header.get('archive_paths') or []
    if not archive_paths and header.get('product_folder'):
        archive_paths = [f"<压缩包>/{header['product_folder']}/配置.txt"]

    payload = config_extract(
        _strip_config_header(text) if source_path == full else text,
        bin_files=bin_files,
        archive_paths=archive_paths,
    )
    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        return payload
    if isinstance(data, dict) and 'products' in data:
        data['source'] = os.path.basename(full)
        return json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    return payload


def _accept_config_args(workspace: str, kwargs: Dict[str, Any]) -> str:
    """
    兼容模型给的参数名：优先按路径读文件，其次才用内联文本。

    policy 会注入一个 `path` 参数（默认工作目录），只有它指向文件时才当路径用。
    """
    value = _first_value(kwargs, ('config_path', 'config_file', 'file', 'file_name'))
    if value:
        return config_extract_file(workspace, value)

    text = _first_value(kwargs, ('config_text', 'text', 'content'))
    if text:
        # 模型有时把路径塞进 config_text
        looks_like_path = (
            len(text) < 260
            and not text.count('\n')
            and text.lower().endswith(TEXT_SUFFIXES)
        )
        if looks_like_path:
            try:
                return config_extract_file(workspace, text)
            except ValueError:
                pass
        return config_extract(text)

    injected = kwargs.get('path')
    if isinstance(injected, str) and injected and not os.path.isdir(injected):
        return config_extract_file(workspace, injected)

    return json.dumps(
        {'error': '缺少配置参数（可写 config_path / file / file_name / config_text）'},
        ensure_ascii=False,
    )


def verify_fields(order_json: str, config_json: str) -> str:
    """两侧 10 字段 → 比对结论，返回 JSON 字符串"""
    try:
        order_info = json.loads(order_json) if isinstance(order_json, str) else order_json
        config_info = json.loads(config_json) if isinstance(config_json, str) else config_json
    except json.JSONDecodeError as exc:
        return json.dumps({'error': f'JSON 解析失败：{exc}'}, ensure_ascii=False)

    if isinstance(order_info, list):
        order_info = order_info[0] if order_info else {}
    if isinstance(config_info, list):
        config_info = config_info[0] if config_info else {}

    cfg = _read_ini()
    prompt = cfg.get('PROMPTS', 'verification_prompt', fallback='')
    model = _step_model(cfg, 'step3_model', 'glm-4.6v-plus')

    content = f"订单关键信息：{order_info} 生产配置关键信息：{config_info}"
    raw = _make_ai(cfg).analyze_order_content(
        content, content_type='text', prompt=prompt, model=model
    )
    if not raw:
        return json.dumps({'error': '模型没有返回可解析的 JSON'}, ensure_ascii=False)
    return json.dumps(raw, ensure_ascii=False, separators=(',', ':'))


# ---------------------------------------------------------------- 文件类工具
# agent 需要先"看得见"项目里的东西：列目录、读文件、搜关键字、找订单。
# 全部 access="read"：只读工作目录，不跑命令、不改文件。

def _rel(workspace: str, full: str) -> str:
    return os.path.relpath(full, workspace).replace('\\', '/')


def _skip_path(workspace: str, full: str) -> bool:
    """依赖目录/缓存目录不列出来"""
    parts = _rel(workspace, full).split('/')[:-1]
    return any(part in SKIP_DIRS for part in parts)


def _file_entry(workspace: str, full: str) -> Dict[str, Any]:
    stat = os.stat(full)
    return {
        'path': _rel(workspace, full),
        'size': stat.st_size,
        'mtime': time.strftime('%Y-%m-%d %H:%M', time.localtime(stat.st_mtime)),
    }


def list_files(workspace: str, path: str = '.', pattern: str = '*',
               recursive: bool = False, limit: int = 200) -> str:
    """列出工作目录里的文件（可按通配符与递归过滤）"""
    root_path = Path(_resolve_path(workspace, path or '.'))
    if not root_path.exists():
        return json.dumps({'error': f'路径不存在：{path}'}, ensure_ascii=False)

    limit = max(1, min(int(limit or 200), 500))
    files: List[Dict[str, Any]] = []
    if root_path.is_file():
        files.append(_file_entry(workspace, str(root_path)))
    else:
        iterator = (root_path.rglob(pattern or '*') if recursive
                    else root_path.glob(pattern or '*'))
        for item in iterator:
            full = str(item)
            if not item.is_file() or _skip_path(workspace, full):
                continue
            files.append(_file_entry(workspace, full))

    files.sort(key=lambda entry: entry['path'])
    payload = {
        'root': _rel(workspace, str(root_path)),
        'count': len(files),
        'files': files[:limit],
    }
    if len(files) > limit:
        payload['truncated'] = True
        payload['hint'] = f'只返回前 {limit} 条，可用 pattern 缩小范围'
    return json.dumps(payload, ensure_ascii=False, separators=(',', ':'))


def _decode_lines(full: str) -> List[str]:
    for encoding in ('utf-8-sig', 'utf-8', 'gb18030', 'big5'):
        try:
            with open(full, encoding=encoding, errors='replace') as handle:
                return handle.read().splitlines()
        except UnicodeDecodeError:
            continue
    return []


def read_file(workspace: str, path: str, offset: int = 1, limit: int = 200) -> str:
    """按行读取工作目录里的文本文件（带行号，可分段）"""
    full = _resolve_path(workspace, path)
    if not os.path.isfile(full):
        return json.dumps({'error': f'文件不存在：{path}'}, ensure_ascii=False)

    lines = _decode_lines(full)
    total = len(lines)
    start = max(1, int(offset or 1))
    limit = max(1, min(int(limit or 200), 2000))
    end = min(total, start + limit - 1)
    if start > total:
        return json.dumps({'path': _rel(workspace, full), 'total_lines': total,
                           'content': '', 'note': '起始行超过文件长度'}, ensure_ascii=False)

    width = len(str(end))
    # 单行也限长：压缩包里的 JSON/HTML 常有整行几十万字符，一行就能把上下文吃掉
    rows = []
    for index in range(start, end + 1):
        line = lines[index - 1]
        if len(line) > 400:
            line = line[:400] + f'…（本行共 {len(line)} 字符，已截断）'
        rows.append(f'{str(index).rjust(width)}| {line}')
    body = '\n'.join(rows)
    payload = {
        'path': _rel(workspace, full),
        'total_lines': total,
        'range': f'{start}-{end}',
        'size': os.path.getsize(full),
        'content': body,
    }
    if end < total:
        payload['next_offset'] = end + 1
    return json.dumps(payload, ensure_ascii=False, separators=(',', ':'))


def grep_files(workspace: str, pattern: str, path: str = '.', glob: str = '*.html',
               limit: int = 50) -> str:
    """在工作目录的文本文件里搜关键字/正则，返回命中行"""
    if not pattern:
        return json.dumps({'error': '缺少 pattern'}, ensure_ascii=False)

    root = _resolve_path(workspace, path or '.')
    if not os.path.exists(root):
        return json.dumps({'error': f'路径不存在：{path}'}, ensure_ascii=False)

    try:
        matcher = re.compile(pattern)
    except re.error:
        matcher = re.compile(re.escape(pattern))

    limit = max(1, min(int(limit or 50), 200))
    matches: List[Dict[str, Any]] = []
    for base, dirnames, filenames in os.walk(root):
        dirnames[:] = [name for name in dirnames if name not in SKIP_DIRS]
        for name in filenames:
            if glob and not fnmatch.fnmatch(name, glob):
                continue
            full = os.path.join(base, name)
            if os.path.getsize(full) > 20 * 1024 * 1024:  # 超大文件跳过
                continue
            for number, line in enumerate(_decode_lines(full), 1):
                if matcher.search(line):
                    matches.append({
                        'file': _rel(workspace, full),
                        'line': number,
                        'text': line.strip()[:300],
                    })
                    if len(matches) >= limit:
                        return json.dumps({'count': len(matches), 'matches': matches,
                                           'truncated': True}, ensure_ascii=False,
                                          separators=(',', ':'))
    return json.dumps({'count': len(matches), 'matches': matches},
                      ensure_ascii=False, separators=(',', ':'))


ORDER_FILE_PATTERNS = ('普通订单_*.html', '*订单*detail.html', '*detail*.html')


def list_orders(workspace: str, order_number: str = '') -> str:
    """列出工作目录里已抓取/缓存的订单文件（可按订单号过滤）"""
    folders = ['.', 'dist', 'html_cache', 'tmp_crawl_test', 'tmp_agent_workspace']
    keyword = str(order_number or '').strip().upper()

    found: List[Dict[str, Any]] = []
    for folder in folders:
        root = os.path.join(workspace, folder)
        if not os.path.isdir(root):
            continue
        for pattern in ORDER_FILE_PATTERNS:
            for full in glob_module.glob(os.path.join(root, pattern)):
                name = os.path.basename(full)
                if keyword and keyword not in name.upper():
                    continue
                if os.path.isfile(full):
                    entry = _file_entry(workspace, full)
                    entry['kind'] = 'html'
                    found.append(entry)
        cache_dir = os.path.join(root, '')
        for name in os.listdir(cache_dir):
            if not name.lower().endswith('.json'):
                continue
            if keyword and keyword not in name.upper():
                continue
            full = os.path.join(cache_dir, name)
            if os.path.isfile(full) and name.startswith('SCXQ'):
                entry = _file_entry(workspace, full)
                entry['kind'] = 'html_cache'
                found.append(entry)

    # 去重（同一文件可能命中多个通配符）
    unique = {item['path']: item for item in found}
    items = sorted(unique.values(), key=lambda item: item['mtime'], reverse=True)
    payload = {
        'count': len(items),
        'orders': items[:50],
        'hint': 'html 可直接交给 order_extract(html_path)；html_cache 是简化版缓存',
    }
    return json.dumps(payload, ensure_ascii=False, separators=(',', ':'))


# ---------------------------------------------------------------- 文件写入 / 命令执行
# 只有只读工具时，agent 遇到「把结果存成文件、改一行配置、跑个脚本看一眼报错」就动不了手。
# 这三个工具补上「能动手」的部分，授权靠 Policy 的 access 分层：
#   write_file / edit_file → access="write"（readonly 拒绝，confirm 弹窗，trusted 放行）
#   run_command           → access="external"（同上；另有一层危险命令拦截）

MAX_WRITE_CHARS = 2_000_000        # 单次写入上限（约 2MB），防止模型把超大正文往里灌
COMMAND_TIMEOUT_DEFAULT = 120
COMMAND_TIMEOUT_MAX = 900

# 明确会造成不可逆破坏的命令直接拒绝（执行前拦，不做"问了再说"）
BLOCKED_COMMANDS = (
    (r'(?i)(?:^|[\s;&|(])format\s+[a-z]:', '格式化磁盘'),
    (r'(?i)\bdiskpart\b', 'diskpart 分区操作'),
    (r'(?i)\bbcdedit\b', 'bcdedit 引导配置'),
    (r'(?i)(?:^|[\s;&|(])(?:shutdown|logoff)\b', '关机/注销'),
    (r'(?i)\b(?:restart|stop)-computer\b', '关机/重启'),
    (r'(?i)\breg\s+delete\b[^\n]*hklm', '删除 HKLM 注册表'),
    (r'(?i)\b(?:rm|del|rd|rmdir|remove-item)\b[^\n]*(?:[a-z]:\\?\s*$|[a-z]:\\\s+'
     r'|\\windows\b|system32)', '删除系统目录或盘根'),
    (r'(?i)\bgit\s+push\b[^\n]*--force', '强推远端分支'),
    (r'(?i)\bgit\s+reset\b[^\n]*--hard', '丢弃本地改动'),
    (r'(?i)>\s*[a-z]:\\(?:windows|program files)', '覆盖系统目录文件'),
)


def _detect_encoding(path: str, explicit: str = '') -> str:
    """已有文件沿用原编码；新文件或拿不准时用 utf-8"""
    if explicit and explicit != 'auto':
        return explicit
    if not os.path.isfile(path):
        return 'utf-8'
    # utf-8-sig 能解码任何 UTF-8 文件，先试它会把 BOM 写进本来没有 BOM 的文件，
    # 所以只在文件真的以 BOM 开头时才用它。
    try:
        with open(path, 'rb') as handle:
            if handle.read(3) == b'\xef\xbb\xbf':
                return 'utf-8-sig'
    except OSError:
        return 'utf-8'
    for encoding in ('utf-8', 'gb18030'):
        try:
            with open(path, encoding=encoding) as handle:
                handle.read()
            return encoding
        except UnicodeDecodeError:
            continue
        except OSError:
            break
    return 'utf-8'


def _read_text_raw(path: str, encoding: str) -> str:
    """按原样读文本（newline='' 保留 CRLF/LF，避免写回时把整个文件换行改掉）"""
    with open(path, encoding=encoding, newline='') as handle:
        return handle.read()


def _dominant_newline(text: str) -> str:
    """文件主要用 CRLF 还是 LF"""
    crlf = text.count('\r\n')
    lf = text.count('\n') - crlf
    return '\r\n' if crlf > lf else '\n'


def _apply_newline_style(text: str, style: str) -> str:
    """把文本换行统一成目标风格"""
    normalized = text.replace('\r\n', '\n').replace('\r', '\n')
    return normalized.replace('\n', style) if style == '\r\n' else normalized


def _write_text_raw(path: str, text: str, encoding: str) -> int:
    """原样写回（不额外加 BOM、不改换行），返回写入字节数"""
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, 'w', encoding=encoding, newline='') as handle:
        handle.write(text)
    return len(text.encode(encoding, errors='ignore'))


def write_file(workspace: str, path: str, content: str, append: bool = False,
               encoding: str = 'auto') -> str:
    """
    写文件：默认覆盖，append=True 追加。

    - 已有文件沿用原编码与换行风格（GBK 配置、CRLF 源码不会被改坏）；
    - 新文件 UTF-8 无 BOM，换行按内容原样；
    - 目录不存在会自动建。
    """
    full = _resolve_path(workspace, path)
    if content is None:
        content = ''
    if not isinstance(content, str):
        content = str(content)
    if len(content) > MAX_WRITE_CHARS:
        return json.dumps({'error': f'内容过大（{len(content)} 字符，上限 {MAX_WRITE_CHARS}）'},
                          ensure_ascii=False)

    created = not os.path.isfile(full)
    if os.path.isdir(full):
        return json.dumps({'error': f'这是一个目录，不能当文件写：{path}'}, ensure_ascii=False)

    chosen = _detect_encoding(full, encoding)
    old_text = '' if created else _read_text_raw(full, chosen)
    style = _dominant_newline(old_text or content)
    body = _apply_newline_style(content, style)

    if append:
        merged = old_text + ('' if (not old_text or old_text.endswith(('\n', '\r')))
                             else style) + body
        mode = 'append'
    else:
        merged = body
        mode = 'overwrite'

    if not created and merged == old_text:
        return json.dumps({'ok': True, 'path': os.path.relpath(full, workspace),
                           'unchanged': True, 'mode': mode,
                           'lines': old_text.count('\n') + 1}, ensure_ascii=False)

    size = _write_text_raw(full, merged, chosen)
    return json.dumps({
        'ok': True,
        'path': os.path.relpath(full, workspace),
        'created': created,
        'mode': mode,
        'encoding': chosen,
        'newline': 'CRLF' if style == '\r\n' else 'LF',
        'bytes': size,
        'lines': merged.count('\n') + 1,
    }, ensure_ascii=False)


def edit_file(workspace: str, path: str, old_string: str, new_string: str,
              replace_all: bool = False) -> str:
    """
    精确文本替换（比整篇重写安全：只动这一处）。

    要求 old_string 唯一命中；多处命中时要么给更长的上下文，要么显式 replace_all。
    换行风格与编码都按原文件来。
    """
    full = _resolve_path(workspace, path)
    if not os.path.isfile(full):
        return json.dumps({'error': f'文件不存在：{path}'}, ensure_ascii=False)
    if not old_string:
        return json.dumps({'error': 'old_string 不能为空（整篇重写请用 write_file）'},
                          ensure_ascii=False)

    encoding = _detect_encoding(full)
    text = _read_text_raw(full, encoding)
    style = _dominant_newline(text)

    old, new = old_string, new_string or ''
    if old not in text:
        # 模型给的换行风格可能和文件不一致，按文件风格再试一次
        old = _apply_newline_style(old, style)
        new = _apply_newline_style(new, style)
    if old not in text:
        return json.dumps({'error': f'old_string 没有出现在 {path} 里（注意缩进与空格要完全一致）'},
                          ensure_ascii=False)
    if old == new:
        return json.dumps({'ok': True, 'unchanged': True, 'path': path}, ensure_ascii=False)

    count = text.count(old)
    if count > 1 and not replace_all:
        numbers = []
        cursor = 0
        for _ in range(min(count, 5)):
            cursor = text.find(old, cursor) + 1
            numbers.append(text[:cursor].count('\n') + 1)
        return json.dumps({
            'error': f'old_string 命中 {count} 处（行 {numbers}），不足以唯一定位',
            'hint': '把上下文写长一点，或传 replace_all=true 全部替换',
        }, ensure_ascii=False)

    updated = text.replace(old, new) if replace_all else text.replace(old, new, 1)
    size = _write_text_raw(full, updated, encoding)
    return json.dumps({
        'ok': True,
        'path': os.path.relpath(full, workspace),
        'replacements': count if replace_all else 1,
        'encoding': encoding,
        'bytes': size,
        'lines': updated.count('\n') + 1,
    }, ensure_ascii=False)


def _blocked_reason(command: str) -> str:
    """命中危险命令黑名单则返回原因（空串表示放行）"""
    for pattern, reason in BLOCKED_COMMANDS:
        if re.search(pattern, command):
            return reason
    return ''


def _shell_argv(command: str) -> List[str]:
    """Windows 用 PowerShell（优先 pwsh 7），其它平台退回 bash -lc"""
    if os.name == 'nt':
        for name in ('pwsh', 'powershell'):
            exe = shutil.which(name)
            if exe:
                # 统一输出编码，中文不再乱码；-NonInteractive 防止脚本卡在确认提示上
                prefix = ("try { [Console]::OutputEncoding=[Text.Encoding]::UTF8 } catch {}; "
                          "$ProgressPreference='SilentlyContinue'; ")
                return [exe, '-NoLogo', '-NoProfile', '-NonInteractive',
                        '-ExecutionPolicy', 'Bypass', '-Command', prefix + command]
        return ['cmd', '/c', command]
    return ['bash', '-lc', command]


def _kill_tree(process) -> None:
    """超时后连同子进程一起杀掉（PowerShell 常拉子进程，只 kill 父进程会留孤儿）"""
    try:
        if os.name == 'nt':
            subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'],
                           capture_output=True, timeout=15,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        else:
            os.killpg(os.getpgid(process.pid), 9)
    except Exception:  # noqa: BLE001
        logger.warning("结束命令进程失败", exc_info=True)
    finally:
        try:
            process.kill()
        except Exception:  # noqa: BLE001
            pass


def _decode_output(raw: bytes) -> str:
    """PowerShell 管道输出可能是 UTF-8 也可能是 GBK，按序回退"""
    if not raw:
        return ''
    for encoding in ('utf-8', 'gb18030'):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode('utf-8', errors='replace')


def run_command(workspace: str, command: str, cwd: str = '',
                timeout: int = COMMAND_TIMEOUT_DEFAULT) -> str:
    """
    在工作目录里执行一条命令（Windows 走 PowerShell），返回 exit_code / stdout / stderr。

    安全边界：cwd 必须落在工作目录内；危险命令（格式化、关机、删系统目录、强推远端…）
    直接拒绝并让用户手动执行；超时杀整棵进程树；输出按上下文预算截断。
    """
    command = (command or '').strip()
    if not command:
        return json.dumps({'error': 'command 为空'}, ensure_ascii=False)

    reason = _blocked_reason(command)
    if reason:
        return json.dumps({
            'error': f'已拒绝执行：命令涉及「{reason}」，属于不可逆操作',
            'hint': '这类操作请让用户在终端里手动执行',
        }, ensure_ascii=False)

    try:
        work_dir = _resolve_path(workspace, cwd) if cwd else os.path.abspath(workspace)
    except ValueError as exc:
        return json.dumps({'error': str(exc)}, ensure_ascii=False)
    if not os.path.isdir(work_dir):
        return json.dumps({'error': f'工作目录不存在：{cwd or work_dir}'}, ensure_ascii=False)

    try:
        timeout = max(1, min(int(timeout or COMMAND_TIMEOUT_DEFAULT), COMMAND_TIMEOUT_MAX))
    except (TypeError, ValueError):
        timeout = COMMAND_TIMEOUT_DEFAULT

    argv = _shell_argv(command)
    flags = 0
    if os.name == 'nt':
        flags = (getattr(subprocess, 'CREATE_NO_WINDOW', 0)
                 | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0))
    started = time.time()
    try:
        process = subprocess.Popen(
            argv, cwd=work_dir, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            creationflags=flags, env={**os.environ, 'PYTHONIOENCODING': 'utf-8'},
        )
    except OSError as exc:
        return json.dumps({'error': f'命令启动失败：{exc}'}, ensure_ascii=False)

    timed_out = False
    try:
        out, err = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill_tree(process)
        try:
            out, err = process.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            out, err = b'', b''

    # 单条输出不超过预算的三分之一，避免一条命令把整轮上下文挤爆
    per_stream = max(600, MAX_TOOL_OUTPUT_CHARS // 3)
    stdout = _decode_output(out).strip()
    stderr = _decode_output(err).strip()
    payload = {
        'exit_code': process.returncode,
        'timed_out': timed_out,
        'duration_ms': int((time.time() - started) * 1000),
        'cwd': work_dir,
        'stdout': _limit_output(stdout, per_stream),
        'stderr': _limit_output(stderr, per_stream),
    }
    if timed_out:
        payload['error'] = f'命令超时（{timeout}s），已结束进程树'
    return json.dumps(payload, ensure_ascii=False)


# 工具清单（GUI /tools 与自检用）；build_plugin 注册的名字必须与这里一致
TOOL_CATALOG = (
    ('list_files', '列出工作目录里的文件（找订单 HTML / 配置 / 缓存）'),
    ('read_file', '按行读取文本文件（带行号，可分段）'),
    ('grep_files', '在文本文件里搜关键字/正则，返回命中行'),
    ('write_file', '写文件（覆盖/追加，沿用原编码与换行）'),
    ('edit_file', '精确文本替换改文件（要求唯一命中）'),
    ('run_command', '执行 PowerShell 命令（超时/限长/拦截危险操作）'),
    ('list_orders', '列出已抓取/缓存的订单文件，给出可直接用的路径'),
    ('recent_audits', '最近的核查记录（订单号/结论/不匹配项），跨会话'),
    ('service_health', '爬虫服务存活、OA 登录态、排队任务数'),
    ('crawl_order', '输入订单号调爬虫服务抓取订单，返回 HTML 路径'),
    ('extract_archive', '解压压缩包 → 配置关键信息落盘，返回 config_path'),
    ('order_extract', '订单 HTML → 10 个标准字段（含兜底）'),
    ('config_extract', '配置文本/配置文件 → 10 个标准字段'),
    ('config_key_info', '配置关键信息段（前 200 行 + 信息条目），几 KB'),
    ('verify_fields', '两侧 10 字段 → 比对结论'),
    ('show_result', '把核对结论展示到主窗口（结论栏 + 结果窗）'),
    ('update_skill', '把规则漏洞写回 SKILL.md（带备份，可回退）'),
    ('create_skill', '新建技能（skills/<name>/SKILL.md），自己扩展能力'),
)


# 单个工具输出的字符上限：一次任务里往往连调十来个工具，
# 不设限的话单轮就把上下文预算撑爆，表现为 ValueError: Current turn exceeds context budget。
# build_harness 会按模型预算再调小（小窗口模型自动收紧）。
MAX_TOOL_OUTPUT_CHARS = 8000


def set_output_limit(limit: int) -> int:
    """按上下文预算收紧单次工具输出上限（返回生效值）"""
    global MAX_TOOL_OUTPUT_CHARS
    try:
        MAX_TOOL_OUTPUT_CHARS = max(1500, min(int(limit), 8000))
    except (TypeError, ValueError):
        pass
    return MAX_TOOL_OUTPUT_CHARS


def _limit_output(text: Any, limit: Optional[int] = None) -> Any:
    """超长输出截断并提示继续读，而不是让整轮上下文爆掉"""
    limit = int(limit or MAX_TOOL_OUTPUT_CHARS)
    if not isinstance(text, str) or len(text) <= limit:
        return text
    head = text[:limit]
    return (head + f"\n…[输出已截断：共 {len(text)} 字符，只返回前 {limit} 字符。"
                   "需要更多请用 offset/limit、pattern 或更小的 limit 继续读取]")


# ---------------------------------------------------------------- 界面联动
# GUI 启动时注册一个「把 agent 的结论送到主窗口」的回调；
# agent 工具在子线程里调用，回调里只能发 Qt 信号，不能直接碰控件。

_UI_SINK: Optional[Callable[[str, dict], bool]] = None


def set_ui_sink(sink: Optional[Callable[[str, dict], bool]]) -> None:
    """注册界面回调（action, payload) -> 是否已处理"""
    global _UI_SINK
    _UI_SINK = sink


def emit_ui(action: str, payload: Dict[str, Any]) -> bool:
    if _UI_SINK is None:
        return False
    try:
        return bool(_UI_SINK(action, payload))
    except Exception:  # noqa: BLE001
        logger.exception("界面联动失败")
        return False


# ---------------------------------------------------------------- 服务端 / 记忆 / 技能

def _server_base(server: str = '') -> str:
    """爬虫服务地址：参数优先，其次 config.ini [SERVER] base_url"""
    if server and str(server).strip():
        return str(server).strip().rstrip('/')
    try:
        cfg = _read_ini()
        base = cfg.get('SERVER', 'base_url', fallback='') or ''
    except Exception:  # noqa: BLE001
        base = ''
    return (base or 'http://127.0.0.1:8000').rstrip('/')


async def crawl_order(workspace: str, order_number: str, server: str = '',
                      timeout: int = 300) -> str:
    """
    调爬虫服务抓取订单详情（POST /crawl/start → 轮询 /crawl/status）。

    成功后返回 HTML 路径，可直接交给 order_extract；登录态与浏览器复用由服务端负责。
    """
    import asyncio

    import requests

    order_number = str(order_number or '').strip()
    if not order_number:
        return json.dumps({'error': '缺少 order_number'}, ensure_ascii=False)

    base = _server_base(server)
    try:
        await asyncio.to_thread(requests.get, f'{base}/health', timeout=5)
    except Exception as exc:  # noqa: BLE001
        return json.dumps({
            'error': f'爬虫服务不可用（{base}）：{type(exc).__name__}',
            'hint': '先启动服务：dist\\订单审核服务.exe 或 python start_server.py',
        }, ensure_ascii=False)

    try:
        started = await asyncio.to_thread(
            requests.post, f'{base}/crawl/start',
            json={'order_number': order_number}, timeout=20,
        )
        task_id = (started.json() or {}).get('task_id', '')
    except Exception as exc:  # noqa: BLE001
        return json.dumps({'error': f'启动抓取失败：{type(exc).__name__}: {exc}'},
                          ensure_ascii=False)
    if not task_id:
        return json.dumps({'error': '服务没有返回 task_id'}, ensure_ascii=False)

    limit = max(30, min(int(timeout or 300), 1800))
    deadline = time.time() + limit
    payload: Dict[str, Any] = {}
    status = 'pending'
    while time.time() < deadline:
        await asyncio.sleep(2)
        try:
            status_resp = await asyncio.to_thread(
                requests.get, f'{base}/crawl/status/{task_id}', timeout=15)
            payload = status_resp.json() or {}
        except Exception as exc:  # noqa: BLE001
            return json.dumps({'error': f'查询任务状态失败：{type(exc).__name__}: {exc}',
                               'task_id': task_id}, ensure_ascii=False)
        status = str(payload.get('status') or '')
        if status in ('completed', 'failed', 'cancelled'):
            break
    else:
        status = 'timeout'

    result = payload.get('result') or {}
    html_path = str(result.get('detail_html') or '')
    if html_path:
        full = os.path.abspath(html_path)
        if os.path.commonpath([os.path.abspath(workspace), full]) == os.path.abspath(workspace):
            html_path = _rel(workspace, full)

    report = {
        'status': status,
        'order_number': order_number,
        'task_id': task_id,
        'html_path': html_path,
        'data_path': str(result.get('data_json') or ''),
        'message': str(payload.get('message') or ''),
    }
    if status == 'completed' and html_path:
        report['hint'] = '抓到 HTML 了，接着用 order_extract(html_path) 抽字段'
    elif status != 'completed':
        report['hint'] = ('抓取未完成：先 service_health 看服务与登录态，'
                          '必要时提示用户人工登录 OA')
    return json.dumps(report, ensure_ascii=False, separators=(',', ':'))


def service_health(server: str = '') -> str:
    """查看爬虫服务是否存活、登录态是否可用、排队任务数"""
    import requests

    base = _server_base(server)
    report: Dict[str, Any] = {'server': base}
    try:
        health = requests.get(f'{base}/health', timeout=5).json()
        report['healthy'] = str(health.get('status')) == 'healthy'
    except Exception as exc:  # noqa: BLE001
        report['healthy'] = False
        report['error'] = f'{type(exc).__name__}: {exc}'
        report['hint'] = '先启动服务：dist\\订单审核服务.exe 或 python start_server.py'
        return json.dumps(report, ensure_ascii=False, separators=(',', ':'))

    try:
        session = requests.get(f'{base}/session/status', timeout=8).json()
        report['session'] = {
            'started': session.get('started'),
            'has_state': session.get('has_state'),
            'login_events': session.get('login_events'),
            'queue_size': session.get('queue_size'),
        }
    except Exception as exc:  # noqa: BLE001
        report['session'] = {'error': f'{type(exc).__name__}: {exc}'}
    return json.dumps(report, ensure_ascii=False, separators=(',', ':'))


def recent_audits(workspace: str, limit: int = 5, order_number: str = '') -> str:
    """读最近的核查记录（跨会话，回答「刚才那个订单怎么样了」用）"""
    from agent_memory import history_path, read_audits

    records = read_audits(workspace, limit, order_number)
    payload = {
        'count': len(records),
        'history_file': history_path(workspace),
        'records': records,
    }
    if not records:
        payload['hint'] = '还没有核查记录（每完成一次核查会自动写入）'
    return json.dumps(payload, ensure_ascii=False, separators=(',', ':'))


SKILLS_DIR = os.path.join(BASE_DIR, 'skills')
EXPERIENCE_HEADING = '## 经验沉淀（agent 依核查证据自动追加）'


def config_key_info(workspace: str, config_path: str, max_lines: int = 200) -> str:
    """
    配置文件的「关键信息段」——只回真正有用的那部分，不给 agent 整份十万字正文。

    配置 txt 前 200 行以内就能覆盖：产品/软件标识、信息条目
    （外部厂商代码/外部芯片代码/外部版本日期/外部版本号/程序版本…）、版本号与网省设置。
    注意信息条目的编号在不同模板里会整体错位，一律按标签找。
    返回 JSON 约几 KB，远小于上下文预算。
    """
    full = _resolve_path(workspace, config_path)
    if not os.path.isfile(full):
        return json.dumps({'error': f'文件不存在：{config_path}'}, ensure_ascii=False)

    lines = _decode_lines(full)
    total = len(lines)
    limit = max(20, min(int(max_lines or 200), 800))
    head = [line.rstrip() for line in lines[:limit] if line.strip()]

    # 关键行：信息条目、版本、厂商/芯片、产品标识、网省/应用方案
    key_pattern = re.compile(
        r'信息条目\s*\[\s*\d{1,2}\s*\]|外部版本|程序总版本|总工程版本|boot程序版本|芯片程序版本|'
        r'厂商代码|芯片代码|网省|应用方案|模块类型|软件版本号|硬件版本号|应用程序版本号|'
        r'产品名称|产品型号|LME\d|宽带双模|生产测试架'
    )
    key_lines = []
    for number, line in enumerate(lines, 1):
        text = line.strip()
        if not text or not key_pattern.search(text):
            continue
        key_lines.append(f'{number}| {text[:200]}')
        if len(key_lines) >= 80:
            break

    payload = {
        'path': _rel(workspace, full),
        'total_lines': total,
        'returned_lines': len(head),
        'key_lines': key_lines,
        'head': '\n'.join(head),
    }
    if total > limit:
        payload['note'] = (f'全文 {total} 行，这里只给前 {limit} 行 + 关键行；'
                          '真正的字段都在这些行里，不要整份读完')
    return json.dumps(payload, ensure_ascii=False, separators=(',', ':'))


DEFAULT_SKILL_TOOLS = ['list_files', 'read_file', 'grep_files', 'list_orders',
                       'order_extract', 'config_extract', 'config_key_info',
                       'extract_archive', 'verify_fields', 'show_result']


def create_skill(name: str, description: str, content: str,
                 allowed_tools=None, max_iterations: int = 20,
                 skills_dir: Optional[str] = None) -> str:
    """
    新建一个技能（`skills/<name>/SKILL.md`），让 agent 自己扩展能力。

    只写技能文件，不注册新工具：新技能能复用现有工具，或触发 `update_skill` 继续完善。
    """
    folder_root = skills_dir or SKILLS_DIR
    skill_name = str(name or '').strip().lower()
    if not re.fullmatch(r'[a-z0-9_]{3,40}', skill_name):
        return json.dumps({'error': '技能名只能用小写字母/数字/下划线，3~40 个字符'},
                          ensure_ascii=False)
    if not str(description or '').strip():
        return json.dumps({'error': '缺少 description'}, ensure_ascii=False)
    body = str(content or '').strip()
    if len(body) < 30:
        return json.dumps({'error': '技能正文太短（至少 30 个字符）'}, ensure_ascii=False)
    if len(body) > 20000:
        return json.dumps({'error': '技能正文过长（上限 20000 字符）'}, ensure_ascii=False)

    skill_dir = os.path.join(folder_root, skill_name)
    skill_file = os.path.join(skill_dir, 'SKILL.md')
    if os.path.exists(skill_file):
        return json.dumps({'error': f'技能已存在：{skill_name}（请改用 update_skill）'},
                          ensure_ascii=False)

    tools = [str(item) for item in (allowed_tools or DEFAULT_SKILL_TOOLS) if str(item).strip()]
    try:
        iterations = max(1, min(int(max_iterations or 20), 60))
    except (TypeError, ValueError):
        iterations = 20

    frontmatter = (
        '---\n'
        f'name: {skill_name}\n'
        f'description: {str(description).strip()}\n'
        f'allowed-tools: {json.dumps(tools, ensure_ascii=False)}\n'
        f'max-iterations: {iterations}\n'
        '---\n\n'
    )
    try:
        os.makedirs(skill_dir, exist_ok=True)
        with open(skill_file, 'w', encoding='utf-8') as handle:
            handle.write(frontmatter + body + '\n')
    except OSError as exc:
        return json.dumps({'error': f'写技能失败：{exc}'}, ensure_ascii=False)

    return json.dumps({
        'ok': True,
        'skill': skill_name,
        'file': skill_file,
        'allowed_tools': tools,
        'hint': '新技能已生效：下次在面板「技能」下拉里即可选择；用 update_skill 继续完善',
    }, ensure_ascii=False, separators=(',', ':'))


def update_skill(skill: str, content: str, mode: str = 'append', reason: str = '',
                 skills_dir: Optional[str] = None) -> str:
    """
    改写技能文件（skills/<name>/SKILL.md），让 agent 把踩过的坑沉淀下来。

    - 只能改 skills/ 下已存在的技能，禁止路径穿越；
    - 写前备份 `SKILL.md.bak-<时间戳>`；
    - append（默认）追加到「## 经验沉淀」小节，replace 才整份覆盖（必须保留 frontmatter）。
    """
    folder_root = skills_dir or SKILLS_DIR
    name = str(skill or '').strip()
    if not name or any(sep in name for sep in ('/', '\\', '..')):
        return json.dumps({'error': f'非法技能名：{skill}'}, ensure_ascii=False)

    skill_dir = os.path.join(folder_root, name)
    skill_file = os.path.join(skill_dir, 'SKILL.md')
    if not os.path.isfile(skill_file):
        return json.dumps({'error': f'技能不存在：{name}'}, ensure_ascii=False)

    body = str(content or '').strip()
    if len(body) < 10:
        return json.dumps({'error': '内容太短（至少 10 个字符）'}, ensure_ascii=False)
    if len(body) > 20000:
        return json.dumps({'error': '内容过长（上限 20000 字符），请写要点'}, ensure_ascii=False)

    with open(skill_file, encoding='utf-8') as handle:
        original = handle.read()

    mode = (mode or 'append').lower()
    if mode == 'replace':
        if 'name:' not in body:
            return json.dumps({'error': 'replace 模式必须保留 YAML frontmatter（含 name:）'},
                              ensure_ascii=False)
        updated = body if body.endswith('\n') else body + '\n'
    else:
        stamp = time.strftime('%Y-%m-%d %H:%M')
        entry = f"- {stamp}（{reason.strip() or '来自核查证据'}）：{body}"
        if EXPERIENCE_HEADING in original:
            updated = original.rstrip('\n') + '\n' + entry + '\n'
        else:
            updated = original.rstrip('\n') + '\n\n' + EXPERIENCE_HEADING + '\n\n' + entry + '\n'

    backup = f'{skill_file}.bak-{time.strftime("%Y%m%d_%H%M%S")}'
    try:
        with open(backup, 'w', encoding='utf-8') as handle:
            handle.write(original)
        with open(skill_file, 'w', encoding='utf-8') as handle:
            handle.write(updated)
    except OSError as exc:
        return json.dumps({'error': f'写技能失败：{exc}'}, ensure_ascii=False)

    return json.dumps({
        'ok': True,
        'skill': name,
        'mode': mode,
        'file': skill_file,
        'backup': backup,
        'lines': len(updated.splitlines()),
        'hint': '下次运行会重新加载该技能；如需回退，把 .bak 文件改回 SKILL.md',
    }, ensure_ascii=False, separators=(',', ':'))


def extract_archive(workspace: str, archive_path: str = '', order_number: str = '') -> str:
    """
    解压压缩包并**把配置关键信息落盘**，返回配置文件路径与结构信息。

    落盘文件（`tmp_agent_workspace/config_<单号>.txt`）头部带压缩包结构
    （源包/配置成员/第 2 层目录/.bin 清单/文件清单），正文只留原文前 200 行，
    完整原文另存 `<同名>.full.txt`。agent 拿到路径后直接 `config_extract` 即可。
    """
    import config_archive
    from agent_verification import materialize_config
    from config_fields import product_name_from_archive

    target = str(archive_path or '').strip()
    if not target:
        keyword = str(order_number or '').strip().upper()
        candidates = []
        for pattern in ('*.rar', '*.zip', '*.7z', '*.tar', '*.gz'):
            for full in glob_module.glob(os.path.join(workspace, pattern)):
                name = os.path.basename(full)
                if keyword and keyword not in name.upper():
                    continue
                candidates.append(full)
        if not candidates:
            return json.dumps({
                'error': '工作目录里没有找到压缩包，请提供 archive_path',
                'hint': '先用 list_files(pattern="*.rar") 确认文件名',
            }, ensure_ascii=False)
        candidates.sort(key=os.path.getmtime, reverse=True)
        target = candidates[0]

    try:
        info = config_archive.read_config_text(target)
    except Exception as exc:  # noqa: BLE001
        return json.dumps({'error': f'{type(exc).__name__}: {exc}'}, ensure_ascii=False)

    text = info.get('text') or ''
    if not text.strip():
        return json.dumps({'error': '压缩包里没有读到配置文本'}, ensure_ascii=False)

    bin_files = info.get('bin_files') or []
    member = info.get('member') or ''
    members = info.get('members') or []
    order = str(order_number or '').strip() or os.path.splitext(os.path.basename(target))[0]

    try:
        relative = materialize_config(
            text, workspace, order,
            bin_files=bin_files, archive_paths=[member] if member else [],
            source_archive=info.get('archive') or os.path.basename(target),
            member=member, members=members)
    except Exception as exc:  # noqa: BLE001
        return json.dumps({'error': f'配置落盘失败：{type(exc).__name__}: {exc}'},
                          ensure_ascii=False)

    return json.dumps({
        'ok': True,
        'archive': info.get('archive') or os.path.basename(target),
        'config_path': relative,
        'full_text_path': os.path.splitext(relative)[0] + '.full.txt',
        'member': member,
        'product_folder': product_name_from_archive([member] + list(bin_files)),
        'bin_files': [os.path.basename(str(name)) for name in bin_files],
        'members_count': len(members),
        'total_lines': len(text.splitlines()),
        'encoding': info.get('encoding'),
        'low_confidence': bool(info.get('low_confidence')),
        'hint': '配置已落盘，接着用 config_extract(config_path) 抽 10 字段',
    }, ensure_ascii=False, separators=(',', ':'))


def show_result(result_json: str = '', open_dialog: bool = True, **_) -> str:
    """
    把核对结论送到主窗口（结论栏 + 结果窗），供用户在 GUI 里直接看。

    没有 GUI（CLI/流水线）时返回说明而不是报错。
    """
    data: Any = result_json
    if isinstance(result_json, str):
        try:
            data = json.loads(result_json) if result_json.strip() else {}
        except json.JSONDecodeError:
            return json.dumps({'error': 'result_json 不是合法 JSON'}, ensure_ascii=False)
    if not isinstance(data, (dict, list)):
        return json.dumps({'error': 'result_json 需要 JSON 对象/数组'}, ensure_ascii=False)

    handled = emit_ui('show_result', {'result': data, 'open_dialog': bool(open_dialog)})
    if not handled:
        return json.dumps({
            'ok': False,
            'reason': '当前没有连接的 GUI（命令行/流水线模式），结果未展示',
        }, ensure_ascii=False)
    return json.dumps({'ok': True, 'shown': True, 'open_dialog': bool(open_dialog)},
                      ensure_ascii=False)


# ---------------------------------------------------------------- 插件入口

def build_plugin(workspace: str, on_event: Optional[Callable[[str, dict], None]] = None):
    """
    构造 MiniAgent 插件。

    Args:
        workspace: agent 的工作目录（工具只允许访问它下面的文件）
        on_event: 可选事件回调 (事件名, payload)，用于 GUI 展示工具调用过程；
                  事件：tool.start / tool.end / llm.response / agent.step

    Returns:
        Plugin 实例
    """
    from miniagent import Plugin, Tool

    def wrap(func: Callable[..., str]):
        """统一兜底：工具异常变成可读文本，让 agent 能自行修正重试"""
        def runner(**kwargs):
            try:
                return _limit_output(func(**{k: v for k, v in kwargs.items() if k != 'path'}))
            except Exception as exc:  # noqa: BLE001
                logger.exception("工具执行失败")
                return json.dumps({'error': f'{type(exc).__name__}: {exc}'}, ensure_ascii=False)
        return runner

    def wrap_path(func: Callable[..., str]):
        """
        带 path 的文件类工具：policy 会把 `path` 解析成工作目录内的绝对路径再传进来
        （越界/敏感文件已被 Policy 拦掉），这里补上 workspace 一起交给实现。
        """
        def runner(**kwargs):
            try:
                target = kwargs.get('path') or '.'
                rest = {k: v for k, v in kwargs.items() if k != 'path'}
                return _limit_output(func(workspace, target, **rest))
            except Exception as exc:  # noqa: BLE001
                logger.exception("工具执行失败")
                return json.dumps({'error': f'{type(exc).__name__}: {exc}'}, ensure_ascii=False)
        return runner

    def plugin(ctx):
        ctx.tool(Tool(
            "order_extract",
            "读取订单详情 HTML 并抽取 10 个标准字段（内部已做备注/网省兜底）",
            ORDER_EXTRACT_SCHEMA,
            wrap(lambda **kwargs: _accept_order_args(workspace, kwargs)),
            access="read",
        ))
        ctx.tool(Tool(
            "config_extract",
            "把生产配置文本抽取成 10 个标准字段（按 config_path 读取配置文件，或直接给 config_text）",
            CONFIG_EXTRACT_SCHEMA,
            wrap(lambda **kwargs: _accept_config_args(workspace, kwargs)),
            access="read",
        ))
        ctx.tool(Tool(
            "config_key_info",
            "读取配置文件的「关键信息段」（前 200 行 + 信息条目/版本/厂商芯片/网省），只回几 KB，别整读正文",
            CONFIG_KEY_INFO_SCHEMA,
            lambda config_path='', file='', max_lines=200, **_:
            _limit_output(config_key_info(workspace, config_path or file, max_lines)),
            access="read",
        ))
        ctx.tool(Tool(
            "verify_fields",
            "比对订单侧与配置侧的 10 个字段，输出每项是否匹配与差异说明",
            VERIFY_SCHEMA,
            wrap(lambda order_json, config_json, **_: verify_fields(order_json, config_json)),
            access="read",
        ))
        # ---- 文件类工具：没有这些，agent 只能干聊，看不到项目里的订单/配置/缓存 ----
        ctx.tool(Tool(
            "list_files",
            "列出工作目录里的文件（path 目录、pattern 通配、recursive 递归），用于找订单 HTML / 配置 / 缓存",
            LIST_FILES_SCHEMA,
            wrap_path(list_files),
            access="read",
        ))
        ctx.tool(Tool(
            "read_file",
            "按行读取工作目录里的文本文件（带行号，可用 offset/limit 分段读大文件）",
            READ_FILE_SCHEMA,
            wrap_path(read_file),
            access="read",
        ))
        ctx.tool(Tool(
            "grep_files",
            "在工作目录的文本文件里搜关键字/正则，返回命中文件与行号",
            GREP_FILES_SCHEMA,
            wrap_path(grep_files),
            access="read",
        ))
        # ---- 动手类工具：写文件 / 改文件 / 跑命令（readonly 策略下会被拒，需 confirm 或 trusted）----
        ctx.tool(Tool(
            "write_file",
            "写文件（默认覆盖，append=true 追加）。沿用已有文件的编码与换行，目录不存在会自动创建",
            WRITE_FILE_SCHEMA,
            wrap_path(write_file),
            access="write",
        ))
        ctx.tool(Tool(
            "edit_file",
            "按精确文本替换修改文件（old_string 必须唯一命中，否则用更长的上下文或 replace_all）",
            EDIT_FILE_SCHEMA,
            wrap_path(edit_file),
            access="write",
        ))
        ctx.tool(Tool(
            "run_command",
            "在工作目录里执行一条命令（Windows 走 PowerShell），返回 exit_code/stdout/stderr；"
            "有超时、输出限长与危险命令拦截",
            RUN_COMMAND_SCHEMA,
            lambda command, cwd='', timeout=COMMAND_TIMEOUT_DEFAULT, **_:
            _limit_output(run_command(workspace, command, cwd, timeout)),
            access="external",
        ))
        ctx.tool(Tool(
            "list_orders",
            "列出已抓取/缓存的订单文件（可按订单号过滤），给出可直接给 order_extract 的路径",
            LIST_ORDERS_SCHEMA,
            wrap(lambda order_number='', **_: list_orders(workspace, order_number)),
            access="read",
        ))
        ctx.tool(Tool(
            "recent_audits",
            "读取最近的核查记录（订单号 / 结论 / 不匹配项），回答「刚才那个订单怎么样」用",
            RECENT_AUDITS_SCHEMA,
            wrap(lambda limit=5, order_number='', **_: recent_audits(workspace, limit, order_number)),
            access="read",
        ))
        ctx.tool(Tool(
            "service_health",
            "检查爬虫服务是否存活、OA 登录态是否可用、排队任务数",
            SERVICE_HEALTH_SCHEMA,
            wrap(lambda server='', **_: service_health(server)),
            access="read",
        ))

        async def crawl_runner(order_number, server='', timeout=300, **_):
            return await crawl_order(workspace, order_number, server, timeout)

        ctx.tool(Tool(
            "crawl_order",
            "输入订单号调爬虫服务抓取订单详情，返回 HTML 路径（之后用 order_extract 抽字段）",
            CRAWL_ORDER_SCHEMA,
            crawl_runner,
            access="external",
        ))
        ctx.tool(Tool(
            "extract_archive",
            "解压压缩包并把配置关键信息落盘（头部带压缩包结构），返回 config_path 供 config_extract 使用",
            EXTRACT_ARCHIVE_SCHEMA,
            wrap(lambda archive_path='', order_number='', **_:
                 extract_archive(workspace, archive_path, order_number)),
            access="write",
        ))
        ctx.tool(Tool(
            "show_result",
            "把核对结论展示到主窗口（结论栏 + 结果窗），让用户直接看到",
            SHOW_RESULT_SCHEMA,
            lambda result_json='', open_dialog=True, **_: _limit_output(
                show_result(result_json, open_dialog)),
            access="read",
        ))
        ctx.tool(Tool(
            "create_skill",
            "新建一个技能（skills/<name>/SKILL.md），让 agent 自己扩展新的处理能力",
            CREATE_SKILL_SCHEMA,
            wrap(lambda name, description, content, allowed_tools=None, max_iterations=20, **_:
                 create_skill(name, description, content, allowed_tools, max_iterations)),
            access="write",
        ))
        ctx.tool(Tool(
            "update_skill",
            "把本次核查发现的规则漏洞写回技能文件（skills/<name>/SKILL.md），让同类错误不再犯",
            UPDATE_SKILL_SCHEMA,
            wrap(lambda skill, content, mode='append', reason='', **_:
                 update_skill(skill, content, mode, reason)),
            access="write",
        ))
        ctx.cleanup(lambda: logger.info("订单核查工具插件已卸载"))

        # 把工具/模型事件转给界面（GUI 线程通过 Signal 转交，回调里不要直接碰控件）
        if on_event:
            for event_name in ('tool.start', 'tool.end', 'llm.response', 'agent.step'):
                ctx.on(event_name, lambda payload, name=event_name: on_event(name, payload))

    return Plugin("order-review-tools", plugin)
