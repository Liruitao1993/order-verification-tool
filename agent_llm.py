#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
LLM 兼容层：把部分模型的"文本工具调用"转成 MiniAgent 认识的原生 tool_calls

背景：火山方舟的 doubao 系列（以及部分国产模型）在 OpenAI 兼容接口下不返回
`tool_calls` 字段，而是把调用写进正文：

    <seed:tool_call>
    <function>read</function>
    <parameter name="file_name">xxx.html</parameter>
    </seed:tool_call>

MiniAgent 的循环只认 `message["tool_calls"]`，于是模型"想调工具"会被当成普通回答直接结束。
这里继承 MiniAgent 的 LLMBackend，在 complete() 返回前把这种标记解析成标准工具调用，
模型本身不需要换，也不需要改 MiniAgent 源码。
"""

import json
import logging
import re
import uuid
from typing import Any, Dict, List, Tuple

logger = logging.getLogger("AgentLLM")

# <seed:tool_call>…</seed:tool_call>，内部是 <function>name</function> + 若干 <parameter name="k">v</parameter>
_SEED_BLOCK = re.compile(r'<seed:tool_call>([\s\S]*?)</seed:tool_call>', re.IGNORECASE)
_FUNCTION = re.compile(r'<function>\s*([^<\s]+)\s*</function>', re.IGNORECASE)
_PARAMETER = re.compile(
    r'<parameter\s+name="([^"]+)"\s*>\s*([\s\S]*?)\s*</parameter>', re.IGNORECASE
)
# 有些模型写成 <function=read>…</function> 或 function: read
_FUNCTION_ALT = re.compile(r'<function\s*=\s*([^>\s]+)\s*>', re.IGNORECASE)

# 另一族标记：<|FunctionCallBegin|>[{"name":..,"parameters":{..}}]<|FunctionCallEnd|>
_FCALL_BLOCK = re.compile(r'<\|FunctionCallBegin\|>([\s\S]*?)<\|FunctionCallEnd\|>')
_FCALL_OPEN = re.compile(r'<\|FunctionCallBegin\|>([\s\S]*)$')

_MARKERS = ('tool_call', 'functioncallbegin')


def _new_call(name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    return {
        'id': f'call_{uuid.uuid4().hex[:12]}',
        'type': 'function',
        'function': {'name': name, 'arguments': json.dumps(arguments, ensure_ascii=False)},
    }


def _calls_from_json(payload: str) -> List[Dict[str, Any]]:
    """把 <|FunctionCallBegin|> 里的 JSON 转成工具调用"""
    text = payload.strip()
    if not text:
        return []
    # 有些模型在 JSON 前后带多余字符，按最外层括号截取
    start = min((i for i in (text.find('['), text.find('{')) if i >= 0), default=-1)
    if start > 0:
        text = text[start:]
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return []

    items = data if isinstance(data, list) else [data]
    calls = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = item.get('name') or item.get('function') or item.get('tool')
        params = item.get('parameters') or item.get('arguments') or item.get('args') or {}
        if isinstance(params, str):
            try:
                params = json.loads(params)
            except json.JSONDecodeError:
                params = {'input': params}
        if isinstance(name, str) and name.strip():
            calls.append(_new_call(name.strip(), params if isinstance(params, dict) else {}))
    return calls


def parse_text_tool_calls(text: str) -> Tuple[List[Dict[str, Any]], str]:
    """
    从正文里解析文本形式的工具调用（支持 seed XML 与 FunctionCallBegin JSON 两种）。

    Returns:
        (tool_calls, 去掉标记后的正文)
    """
    if not text or not any(marker in text.lower() for marker in _MARKERS):
        return [], text

    calls: List[Dict[str, Any]] = []
    remaining = text

    # 1) seed XML 形式
    for match in _SEED_BLOCK.finditer(text):
        body = match.group(1)
        name_match = _FUNCTION.search(body) or _FUNCTION_ALT.search(body)
        if not name_match:
            continue
        arguments: Dict[str, Any] = {}
        for key, value in _PARAMETER.findall(body):
            arguments[key.strip()] = value.strip()
        calls.append(_new_call(name_match.group(1).strip(), arguments))
    if calls:
        remaining = _SEED_BLOCK.sub('', remaining)

    # 2) <|FunctionCallBegin|>JSON<|FunctionCallEnd|>
    for match in _FCALL_BLOCK.finditer(text):
        calls.extend(_calls_from_json(match.group(1)))
    if _FCALL_BLOCK.search(text):
        remaining = _FCALL_BLOCK.sub('', remaining)
    else:
        opened = _FCALL_OPEN.search(remaining)
        if opened:
            calls.extend(_calls_from_json(opened.group(1)))
            remaining = remaining[:opened.start()]

    remaining = re.sub(r'<\|?/?FunctionCall(End|Begin)\|?>', '', remaining)

    if calls:
        logger.info("已把 %d 个文本工具调用转换为原生 tool_calls", len(calls))

    return calls, remaining.strip()



def build_backend(info: Dict[str, Any], temperature=None):
    """
    构造带兼容层的 LLM 后端。

    Args:
        info: agent_config.resolve_model()/prepare_runtime() 的返回
        temperature: 采样温度，None 用渠道默认
    """
    from miniagent.llm import LLMBackend

    class CompatibleBackend(LLMBackend):
        """在标准后端上加一层文本工具调用解析"""

        async def complete(self, messages, tools, stream=None):
            message = await super().complete(messages, tools, stream)
            if message.get('tool_calls'):
                return message

            calls, cleaned = parse_text_tool_calls(message.get('content') or '')
            if calls:
                message['tool_calls'] = calls
                message['content'] = cleaned or None
            return message

    return CompatibleBackend(
        info['model'],
        providers=info.get('providers') or None,
        api_key=info.get('api_key') or None,
        temperature=temperature,
    )
