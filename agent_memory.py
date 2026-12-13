#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
核查审计历史（跨会话记忆）

Agent 页签的会话是「一次 GUI 运行一个 JSONL」，而核查流水线又跑在各自的独立会话里，
所以用户回头问「刚才哪个订单、结论是什么」时 agent 看不到。这里把每次核查的结论落成
一份**与会话无关**的历史文件，agent 用 `recent_audits` 工具读它。

位置：`<workspace>/tmp_agent_workspace/audit_history.jsonl`（已 gitignore，不进仓库）
每行一条记录，字段固定，便于 agent 直接读：
    {time, order_number, mode, success, conclusion, mismatches, summary}
"""

import json
import logging
import os
import time
from typing import Any, Dict, List, Optional

logger = logging.getLogger("AgentMemory")

HISTORY_DIR = 'tmp_agent_workspace'
HISTORY_FILE = 'audit_history.jsonl'
MAX_RECORDS = 500


def history_path(workspace: str) -> str:
    return os.path.join(workspace, HISTORY_DIR, HISTORY_FILE)


def _conclusion_of(verification_result: Optional[Dict[str, Any]]) -> tuple:
    """从比对结果里取总体结论与不匹配项（键名兼容带序号前缀的写法）"""
    data = verification_result or {}
    if not isinstance(data, dict):
        return '', []

    conclusion = ''
    mismatches: List[str] = []
    for key, value in data.items():
        compact = str(key).replace(' ', '')
        if '总体结论' in compact:
            conclusion = str(value).strip()
        elif '不匹配项' in compact:
            if isinstance(value, list):
                mismatches = [str(item) for item in value]
            elif value:
                mismatches = [str(value)]
    return conclusion, mismatches


def record_audit(workspace: str, order_number: str, verification_result: Optional[Dict[str, Any]],
                 mode: str = '', success: bool = True, error: str = '') -> str:
    """
    追加一条核查记录，返回写入的路径；失败只记日志，不影响主流程。
    """
    path = history_path(workspace)
    conclusion, mismatches = _conclusion_of(verification_result)
    record = {
        'time': time.strftime('%Y-%m-%d %H:%M:%S'),
        'order_number': str(order_number or '').strip(),
        'mode': mode or 'unknown',
        'success': bool(success),
        'conclusion': conclusion or ('失败：' + error if error else ''),
        'mismatches': mismatches,
        'summary': ('；'.join(mismatches) if mismatches else '无差异'),
    }
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        lines = []
        if os.path.isfile(path):
            with open(path, encoding='utf-8') as handle:
                lines = handle.read().splitlines()
        lines = [line for line in lines if line.strip()][-MAX_RECORDS:]
        lines.append(json.dumps(record, ensure_ascii=False))
        with open(path, 'w', encoding='utf-8') as handle:
            handle.write('\n'.join(lines) + '\n')
    except OSError as exc:
        logger.warning("写审计历史失败：%s", exc)
        return ''
    return path


def read_audits(workspace: str, limit: int = 5, order_number: str = '') -> List[Dict[str, Any]]:
    """读最近的核查记录（新的在前）"""
    path = history_path(workspace)
    if not os.path.isfile(path):
        return []

    records: List[Dict[str, Any]] = []
    keyword = str(order_number or '').strip().upper()
    try:
        with open(path, encoding='utf-8') as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if keyword and keyword not in str(item.get('order_number', '')).upper():
                    continue
                records.append(item)
    except OSError as exc:
        logger.warning("读审计历史失败：%s", exc)
        return []

    records.reverse()
    return records[:max(1, min(int(limit or 5), 50))]
