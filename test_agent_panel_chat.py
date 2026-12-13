#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
自检：Agent 对话页（agent_panel.py）

- 面板无参构造不抛异常（offscreen 下 WebEngine 可能不可用，必须走降级路径）
- 消息模型：user / assistant（流式累积）/ system 三种角色
- 工具卡片条目：tool.start → running，tool.end → ok/error + 耗时 + 结果
- on_clear 清空消息与会话
- 降级渲染层（QTextBrowser）能写入消息且转义 HTML
- /tools 命令输出包含 TOOL_CATALOG 的工具名

用法：
    python test_agent_panel_chat.py
"""

import os
import sys
from types import SimpleNamespace

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication, QTextBrowser  # noqa: E402

import agent_panel  # noqa: E402
from agent_panel import AgentPanel, chat_html_path, clip_text  # noqa: E402

FAILED = []
PASSED = 0


def check(condition, name, detail=''):
    global PASSED
    if condition:
        PASSED += 1
        print(f'  ✅ {name}')
    else:
        FAILED.append(name)
        print(f'  ❌ {name}' + (f'   （{detail}）' if detail else ''))


def _fake_worker(panel):
    """把 AgentWorker 换成不真跑线程的壳，信号连接保持真实"""
    agent_panel.AgentWorker.start = lambda self: None
    agent_panel.AgentWorker.isRunning = lambda self: False
    agent_panel.agent_config.is_available = lambda: True
    agent_panel.save_config = lambda config: True


def case_construct():
    print('\n[1] 构造与状态栏')
    panel = AgentPanel()
    status = panel.status_label.text()
    check(status.startswith('模型 '), '状态栏以模型开头', status)
    check('config:' not in status, '不显示内部 ref', status)
    check('技能' in status and '策略' in status, '含技能与策略', status)
    check(panel._renderer.kind in ('web', 'text'), '渲染层就绪', panel._renderer.kind)
    check(bool(chat_html_path()), '对话页 HTML 资源存在', chat_html_path())
    panel.deleteLater()


def case_messages():
    print('\n[2] 消息模型（流式累积）')
    _fake_worker(None)
    panel = AgentPanel(force_fallback=True)
    panel._set_input_text('帮我核查这个订单')
    panel.on_send()

    users = [m for m in panel._messages if m['role'] == 'user']
    check(len(users) == 1 and users[0]['text'] == '帮我核查这个订单', 'on_send 追加 user 消息',
          str([m['role'] for m in panel._messages]))

    panel.worker.chunk_signal.emit('第一段')
    panel.worker.chunk_signal.emit('第二段')
    assistants = [m for m in panel._messages if m['role'] == 'assistant']
    check(len(assistants) == 1, '两次 chunk 只产生一条助手消息', str(len(assistants)))
    check(assistants[0]['text'] == '第一段第二段', '助手文本累积', assistants[0]['text'])
    check(assistants[0]['streaming'] is True, '流式标记为真', str(assistants[0]['streaming']))

    panel.worker.finished_signal.emit({'success': True, 'output': '', 'usage': {}, 'context': {}})
    check(assistants[0]['streaming'] is False, '完成后关闭流式', str(assistants[0]['streaming']))
    systems = [m for m in panel._messages if m['role'] == 'system']
    check(any('完成' in m['text'] for m in systems), '追加完成提示',
          str([m['text'][:20] for m in systems]))

    # 未流式时把 output 补进助手消息
    panel2 = AgentPanel(force_fallback=True)
    panel2._set_input_text('再问一次')
    panel2.on_send()
    panel2.worker.finished_signal.emit({'success': True, 'output': '最终答复', 'usage': {}, 'context': {}})
    answers = [m for m in panel2._messages if m['role'] == 'assistant']
    check(answers and answers[0]['text'] == '最终答复', '非流式时写入 output',
          str([m['text'] for m in answers]))

    panel.deleteLater()
    panel2.deleteLater()


def case_tools():
    print('\n[3] 工具卡片条目')
    _fake_worker(None)
    panel = AgentPanel(force_fallback=True)
    panel._set_input_text('跑一下工具')
    panel.on_send()

    panel.worker.event_signal.emit('tool.start', {
        'name': 'order_extract', 'call_id': 'c1', 'arguments': '{"html_path": "a.html"}'})
    found = panel._find_tool('c1')
    check(found is not None, 'tool.start 写入条目')
    if found:
        message, tool = found
        check(tool['status'] == 'running', '初始状态 running', tool['status'])
        check('html_path' in tool['args'], '参数已格式化', tool['args'])
        check(message['role'] == 'assistant', '挂载在助手消息上', message['role'])

        panel.worker._app = SimpleNamespace(messages=[
            {'role': 'tool', 'tool_call_id': 'c1', 'content': '抽取结果'},
        ])
        panel.worker.event_signal.emit('tool.end', {'name': 'order_extract', 'call_id': 'c1', 'error': False})
        check(tool['status'] == 'ok', 'tool.end 置为 ok', tool['status'])
        check(tool['result'] == '抽取结果', '结果写入卡片', tool['result'])
        check(tool['cost_ms'] >= 0, '耗时写入', str(tool['cost_ms']))

    panel.worker.event_signal.emit('tool.start', {'name': 'read_file', 'call_id': 'c2', 'arguments': ''})
    panel.worker.event_signal.emit('tool.end', {'name': 'read_file', 'call_id': 'c2', 'error': True})
    found2 = panel._find_tool('c2')
    check(found2 is not None and found2[1]['status'] == 'error', '失败工具置为 error',
          str(found2[1]['status']) if found2 else 'None')

    long_text, truncated = clip_text('x' * 2500)
    check(len(long_text) == 2000 and truncated is True, '超长结果截断到 2000 并标注')
    panel.deleteLater()


def case_clear():
    print('\n[4] 清屏')
    _fake_worker(None)
    panel = AgentPanel(force_fallback=True)
    panel._set_input_text('生成一条消息')
    panel.on_send()
    panel.worker.chunk_signal.emit('答复')
    check(any(m['role'] == 'user' for m in panel._messages), '清屏前有 user 消息')

    panel.on_clear()
    check(not any(m['role'] in ('user', 'assistant') for m in panel._messages), '清屏后只剩系统提示',
          str([m['role'] for m in panel._messages]))
    check(panel._session_path == '', '会话路径已重置', panel._session_path)
    panel.deleteLater()


def case_fallback_render():
    print('\n[5] 降级渲染层')
    panel = AgentPanel(force_fallback=True)
    check(panel._renderer.kind == 'text', '强制降级生效', panel._renderer.kind)
    check(isinstance(panel.chat_view, QTextBrowser), '容器是 QTextBrowser',
          type(panel.chat_view).__name__)

    panel._new_message('assistant', '助手内容 <script>alert(1)</script>')
    plain = panel.chat_view.toPlainText()
    check('助手内容' in plain, '消息写入降级容器', plain[:60])
    check('<script>' not in panel.chat_view.toHtml(), 'HTML 已转义，未注入脚本')

    panel._new_message('assistant', '工具卡片')
    message = panel._messages[-1]
    message['tools'].append({
        'call_id': 'c9', 'name': 'verify_fields', 'args': '{}',
        'status': 'ok', 'cost_ms': 12, 'result': '结论', 'truncated': False,
    })
    panel._push_updated(message)
    plain = panel.chat_view.toPlainText()
    check('verify_fields' in plain and '结论' in plain, '工具卡片渲染到容器', plain[-120:])
    panel.deleteLater()


def case_commands():
    print('\n[6] 命令与候选条')
    from agent_bridge import TOOL_CATALOG

    panel = AgentPanel(force_fallback=True)
    panel._handle_command('/tools')
    plain = panel.chat_view.toPlainText()
    names = [name for name, _ in TOOL_CATALOG]
    missing = [name for name in names if name not in plain]
    check(not missing, f'/tools 输出含全部 {len(names)} 个工具名', str(missing[:5]))

    panel._set_input_text('/')
    panel._on_input_changed()
    check(not panel.command_bar.isHidden(), '敲 / 出现命令候选条')
    buttons = [panel.command_bar_layout.itemAt(i).widget()
               for i in range(panel.command_bar_layout.count())]
    labels = [b.text() for b in buttons if b is not None]
    check('/help' in labels and '/tools' in labels, '候选条列出命令', str(labels))

    panel._set_input_text('普通输入')
    panel._on_input_changed()
    check(panel.command_bar.isHidden(), '非命令输入隐藏候选条')
    panel.deleteLater()


def main():
    print('=' * 70)
    print('Agent 对话页自检（agent_panel.py）')
    print('=' * 70)

    app = QApplication.instance() or QApplication([])

    case_construct()
    case_messages()
    case_tools()
    case_clear()
    case_fallback_render()
    case_commands()

    print('\n' + '=' * 70)
    print(f'通过 {PASSED} 项，失败 {len(FAILED)} 项')
    if FAILED:
        for name in FAILED:
            print(f'  ❌ {name}')
        return 1
    print('✅ 全部通过')
    return 0


if __name__ == '__main__':
    sys.exit(main())
