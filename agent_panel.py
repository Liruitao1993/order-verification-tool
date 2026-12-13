#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
「Agent」页签 —— 对话式界面

设计：主流 agent 产品的对话流
- 消息流：用户（右）/ 助手（左，Markdown + 流式增量）/ 系统（居中灰字）
- 工具调用：折叠卡片（工具名 · 状态 · 耗时），展开看参数与结果摘要
- 输入区：多行（Enter 发送、Shift+Enter 换行）、↑/↓ 翻历史、敲 / 列出命令候选
- 渲染层：QWebEngineView + QWebChannel 优先，不可用时降级 QTextBrowser（消息模型一致）

消息模型以 Python 侧为权威（`_messages`），渲染层只负责显示；`_write` / `_writeln`
是「追加 system 消息并推送」的适配层，命令输出、横幅、日志都复用它。

线程模型与项目其他部分一致：
- AgentWorker（QThread）里跑 MiniAgent 的事件循环，所有 UI 更新通过 Signal 回主线程；
- confirm 策略下的授权请求：工作线程 emit 信号 → 主线程弹窗 → 结果写回 Event。
"""

import asyncio
import html as html_lib
import json
import logging
import os
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import QObject, QThread, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

import agent_config
from agent_config import AgentConfig, load_config, save_config

logger = logging.getLogger("AgentPanel")

THEME_DARK = 'dark'
THEME_LIGHT = 'light'
APPROVE_TIMEOUT = 180
# 收尾时等残留 task 自我取消的上限（秒），超时就不再等，避免退出卡死
SHUTDOWN_TIMEOUT = 5
# 输入框高度：默认一行，内容多了最多长到 4 行左右（日常不需要写长文）
INPUT_MIN_HEIGHT = 28
INPUT_MAX_HEIGHT = 84
# 工具卡片里参数/结果的显示上限，超出截断并标注
TOOL_RESULT_LIMIT = 2000

# 终端配色
PALETTE = {
    THEME_DARK: {
        'bg': '#0b0e14',
        'fg': '#d0d7de',
        'dim': '#6e7681',
        'accent': '#58a6ff',
        'ok': '#3fb950',
        'warn': '#d29922',
        'err': '#f85149',
        'border': '#1f242c',
        'input_bg': '#0d1117',
    },
    THEME_LIGHT: {
        'bg': '#f6f8fa',
        'fg': '#1f2328',
        'dim': '#6e7781',
        'accent': '#0969da',
        'ok': '#1a7f37',
        'warn': '#9a6700',
        'err': '#cf222e',
        'border': '#d0d7de',
        'input_bg': '#ffffff',
    },
}

BANNER = (
    "订单审核工具 · Agent 对话\n"
    "输入任务后按 Enter 发送；敲 / 列出命令，/clear 清屏，/stop 停止当前任务"
)

# 面板内置命令（敲 "/" 时由输入框上方的候选条列出）
COMMANDS = (
    '/help', '/tools', '/context', '/skills', '/session', '/config', '/persona',
    '/clear', '/stop',
)


def chat_html_path() -> str:
    """定位对话页 HTML（源码目录与打包后的 _MEIPASS 都要能找到）"""
    candidates = []
    bundle = getattr(sys, '_MEIPASS', '')
    if bundle:
        candidates.append(os.path.join(bundle, 'gui', 'resources', 'agent_chat.html'))
    here = os.path.dirname(os.path.abspath(__file__))
    candidates.append(os.path.join(here, 'gui', 'resources', 'agent_chat.html'))
    candidates.append(os.path.join(os.path.dirname(here), 'gui', 'resources', 'agent_chat.html'))
    for path in candidates:
        if os.path.isfile(path):
            return path
    return ''


def clip_text(text: str, limit: int = TOOL_RESULT_LIMIT) -> Tuple[str, bool]:
    """超长文本截断，返回 (文本, 是否被截断)"""
    value = str(text or '')
    if len(value) <= limit:
        return value, False
    return value[:limit], True


def format_arguments(arguments: Any) -> str:
    """工具参数统一成缩进 JSON，便于在卡片里阅读"""
    if isinstance(arguments, (dict, list)):
        try:
            return json.dumps(arguments, ensure_ascii=False, indent=2, default=str)
        except (TypeError, ValueError):
            return str(arguments)
    text = str(arguments or '')
    try:
        parsed = json.loads(text)
    except (TypeError, ValueError):
        return text
    if isinstance(parsed, (dict, list)):
        return json.dumps(parsed, ensure_ascii=False, indent=2, default=str)
    return text



# ---------------------------------------------------------------- 工作线程

class AgentWorker(QThread):
    """在子线程里执行一次 agent 任务"""

    log_signal = Signal(str)
    chunk_signal = Signal(str)
    event_signal = Signal(str, dict)
    approve_signal = Signal(str, str)      # 工具名, 参数 JSON
    finished_signal = Signal(dict)

    def __init__(self, task: str, config: AgentConfig, session_path: str = '',
                 skill: str = '', policy: str = '', max_steps: int = 0, parent=None):
        super().__init__(parent)
        self.task = task
        self.config = config
        self.session_path = session_path
        self.skill = skill
        self.policy = policy
        self.max_steps = max_steps

        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._task: Optional[asyncio.Task] = None
        self._stopped = False
        self._approval_event = threading.Event()
        self._approval_result = False
        self._app = None          # 用于估算上下文占用（状态栏显示剩余预算）
        self.context = {}         # 最近一次上下文占用 {used, budget, percent}
        self._auto_compacted = False  # 超预算时只自动压缩重试一次

    def stop(self):
        """请求停止（取消当前 asyncio 任务）"""
        self._stopped = True
        loop, task = self._loop, self._task
        if loop and task:
            try:
                loop.call_soon_threadsafe(task.cancel)
            except RuntimeError:
                pass

    def submit_approval(self, accepted: bool):
        """主线程回填授权结果"""
        self._approval_result = bool(accepted)
        self._approval_event.set()

    # -------- 回调（都在工作线程里）

    def _stream(self, text: str):
        self.chunk_signal.emit(text)

    def _on_event(self, name: str, payload: dict):
        payload = dict(payload or {})
        # 每次工具调用后带一份上下文占用，界面状态栏实时显示「用了多少 / 预算多少」
        if name in ('tool.end', 'llm.response', 'agent.step') and self._app is not None:
            from agent_api import context_usage
            usage = context_usage(self._app)
            if usage:
                self.context = usage
                payload['context'] = usage
        self.event_signal.emit(name, payload)

    def _approve(self, tool_name: str, arguments: dict) -> bool:
        if self._stopped:
            return False
        try:
            payload = json.dumps(arguments, ensure_ascii=False)
        except (TypeError, ValueError):
            payload = str(arguments)
        self._approval_event.clear()
        self._approval_result = False
        self.approve_signal.emit(tool_name, payload)
        if not self._approval_event.wait(timeout=APPROVE_TIMEOUT):
            self.log_signal.emit(f"授权超时（{APPROVE_TIMEOUT}s），已拒绝：{tool_name}")
            return False
        return self._approval_result

    # -------- 线程主体

    def run(self):
        result = self._run_once()
        # 小窗口模型偶尔还是会在单轮里超预算：自动压缩上下文后重试一次，而不是直接失败
        if (not result.get('success')
                and 'context budget' in str(result.get('error', '')).lower()
                and not self._auto_compacted):
            self._auto_compacted = True
            self.log_signal.emit('⚠️ 上下文超限，正在自动压缩（新会话 + 历史摘要）后重试…')
            self.event_signal.emit('context.compact', {'reason': 'budget'})
            self.session_path = self._new_compact_session()
            self.task = self._compacted_task()
            result = self._run_once()
            if result.get('success'):
                self.log_signal.emit('✅ 自动压缩后重试成功')
        self.finished_signal.emit(result)

    def _new_compact_session(self) -> str:
        try:
            from agent_api import new_session_path
            return new_session_path('gui_compact')
        except Exception:  # noqa: BLE001
            return ''

    def _compacted_task(self) -> str:
        """压缩后的任务：把最近核查记录当摘要带上，丢掉全部工具输出"""
        summary = ''
        try:
            from agent_memory import read_audits
            records = read_audits(self.config.workspace, 3)
            if records:
                summary = '；'.join(
                    f"{item.get('order_number')} {item.get('conclusion')}"
                    f"（{item.get('summary')}）" for item in records)
        except Exception:  # noqa: BLE001
            pass
        prefix = ('（上一轮上下文超限，已开启新会话并压缩历史。'
                  + (f'最近核查记录：{summary}。' if summary else '')
                  + '请基于当前问题继续，必要时用 recent_audits 重新查历史）\n\n')
        return prefix + self.task

    def _run_once(self) -> dict:
        from agent_api import build_harness

        result = {'success': False, 'output': '', 'usage': {}, 'error': '', 'session': self.session_path}
        try:
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)

            app = build_harness(
                config=self.config,
                session_path=self.session_path or None,
                skill=self.skill or None,
                policy=self.policy or None,
                max_iterations=self.max_steps or None,
                on_event=self._on_event,
                approve=self._approve if (self.policy or self.config.policy) == 'confirm' else None,
            )
            self._app = app

            async def _main():
                async with app:
                    self._task = asyncio.current_task()
                    return await app.arun(
                        self.task,
                        max_steps=app._max_iterations,
                        stream=self._stream,
                    )

            output = self._loop.run_until_complete(_main())
            backend = app.backend or app.services.get('llm')
            result['success'] = True
            result['output'] = output if isinstance(output, str) else json.dumps(output, ensure_ascii=False, default=str)
            result['usage'] = dict(getattr(backend, 'usage', {}) or {}) if backend else {}
            from agent_api import context_usage
            result['context'] = context_usage(app)
            self.context = result['context']
        except asyncio.CancelledError:
            result['error'] = '已停止'
        except Exception as exc:  # noqa: BLE001
            logger.exception("Agent 任务失败")
            result['error'] = f'{type(exc).__name__}: {exc}'
        finally:
            self._shutdown_loop()
        return result

    def _shutdown_loop(self):
        """
        干净收尾 asyncio：取消残留任务 + 关掉异步生成器，再关循环。

        不这么做终端会刷 `Task was destroyed but it is pending!` 和
        `RuntimeWarning: coroutine method 'aclose' of 'AsyncStream._iter_events' was never awaited`
        —— 都是 MiniAgent 的流式生成器没被 aclose 就随循环一起销毁导致的。
        """
        loop = self._loop
        if loop is None:
            return

        async def _graceful():
            # 必须排除自己：_graceful 本身也是这个循环里的 task，把它一起 cancel 再 gather
            # 会形成「gather 等自己 → cancel 链自引用」的死循环，直接 RecursionError。
            me = asyncio.current_task(loop)
            tasks = [task for task in asyncio.all_tasks(loop)
                     if task is not me and not task.done()]
            for task in tasks:
                task.cancel()
            if tasks:
                # 用 wait + 超时：个别 task 吞掉 CancelledError 时不能把收尾卡死
                await asyncio.wait(tasks, timeout=SHUTDOWN_TIMEOUT)
                for task in tasks:
                    if not task.done():
                        # 剩下的随循环一起销毁，但不许再刷 destroyed 警告
                        task._log_destroy_pending = False  # noqa: SLF001
            try:
                await asyncio.wait_for(loop.shutdown_asyncgens(), timeout=SHUTDOWN_TIMEOUT)
            except (Exception, asyncio.TimeoutError):  # noqa: BLE001
                pass

        try:
            if not loop.is_closed():
                loop.run_until_complete(_graceful())
        except Exception:  # noqa: BLE001
            pass
        try:
            if not loop.is_closed():
                loop.close()
        except Exception:  # noqa: BLE001
            pass
        self._loop = None


# ---------------------------------------------------------------- MCP 编辑

class McpServerDialog(QDialog):
    """编辑一个 MCP server（stdio）"""

    def __init__(self, parent=None, server: Optional[Dict[str, Any]] = None):
        super().__init__(parent)
        self.setWindowTitle("MCP 服务器（stdio）")
        self.resize(520, 320)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.name_edit = QLineEdit((server or {}).get('name', ''))
        self.name_edit.setPlaceholderText("如 filesystem")
        form.addRow("名称", self.name_edit)

        self.command_edit = QLineEdit((server or {}).get('command', ''))
        self.command_edit.setPlaceholderText("如 npx / python / uvx")
        form.addRow("命令", self.command_edit)

        self.args_edit = QLineEdit(' '.join((server or {}).get('args') or []))
        self.args_edit.setPlaceholderText("参数，空格分隔")
        form.addRow("参数", self.args_edit)

        self.env_edit = QPlainTextEdit()
        env = (server or {}).get('env') or {}
        self.env_edit.setPlainText('\n'.join(f'{k}={v}' for k, v in env.items()))
        self.env_edit.setPlaceholderText("环境变量，每行 KEY=VALUE（可留空）")
        form.addRow("环境变量", self.env_edit)

        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def value(self) -> Dict[str, Any]:
        env = {}
        for line in self.env_edit.toPlainText().splitlines():
            line = line.strip()
            if not line or '=' not in line:
                continue
            key, value = line.split('=', 1)
            env[key.strip()] = value.strip()

        server = {
            'name': self.name_edit.text().strip(),
            'command': self.command_edit.text().strip(),
            'args': self.args_edit.text().split(),
        }
        if env:
            server['env'] = env
        return server


# ---------------------------------------------------------------- 身份对话框

class AgentPersonaDialog(QDialog):
    """Agent 身份：显示名 / 角色 / 规则要求 / 头像"""

    def __init__(self, config: AgentConfig, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Agent 身份")
        self.resize(560, 520)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.name_edit = QLineEdit(config.display_name or agent_config.DEFAULT_DISPLAY_NAME)
        self.name_edit.setPlaceholderText("如 订单审查员")
        form.addRow("名字", self.name_edit)

        self.role_edit = QLineEdit(config.role or '')
        self.role_edit.setPlaceholderText("一句话说明它是干什么的，如：负责订单要求与生产配置的一致性核查")
        form.addRow("角色", self.role_edit)

        self.rules_edit = QPlainTextEdit(config.rules or '')
        self.rules_edit.setPlaceholderText(
            "规则要求，一行一条，会原样写进系统提示，例如：\n"
            "页面里没有的字段一律留空，禁止用型号推断\n"
            "每次比对后必须把结论展示到主窗口")
        self.rules_edit.setMinimumHeight(140)
        form.addRow("规则", self.rules_edit)

        logo_row = QWidget()
        logo_layout = QHBoxLayout(logo_row)
        logo_layout.setContentsMargins(0, 0, 0, 0)
        logo_layout.setSpacing(6)
        self.logo_edit = QLineEdit(config.logo_path or '')
        self.logo_edit.setPlaceholderText("头像图片（png/jpg/svg）；留空用内置 MiniAgent 标识")
        browse = QPushButton("选择…")
        browse.clicked.connect(self._pick_logo)
        logo_layout.addWidget(self.logo_edit, 1)
        logo_layout.addWidget(browse)
        form.addRow("头像", logo_row)

        layout.addLayout(form)
        hint = QLabel("名字显示在启动页和每条回复的作者上；角色与规则会写进系统提示词。"
                      "改动对下一次任务生效。")
        hint.setWordWrap(True)
        hint.setFont(QFont(hint.font().family(), 8))
        layout.addWidget(hint)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _pick_logo(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "选择头像图片", "", "图片 (*.png *.jpg *.jpeg *.svg *.ico);;所有文件 (*.*)")
        if path:
            self.logo_edit.setText(path)

    def values(self):
        """(名字, 角色, 规则, 头像路径)"""
        name = self.name_edit.text().strip() or agent_config.DEFAULT_DISPLAY_NAME
        return (name, self.role_edit.text().strip(),
                self.rules_edit.toPlainText().strip(), self.logo_edit.text().strip())


# ---------------------------------------------------------------- 渲染层

class ChatBridge(QObject):
    """Python ↔ 网页消息桥：Python 推消息，网页回调面板动作"""

    message_added = Signal(dict)
    message_updated = Signal(dict)
    tool_updated = Signal(dict)
    reset_messages = Signal(list)
    cleared = Signal()
    theme_changed = Signal(str)
    persona_changed = Signal(dict)

    def __init__(self, host):
        super().__init__(host)
        self._host = host

    @Slot()
    def ready(self):
        """网页完成 QWebChannel 注册后回调，之后才能推消息"""
        self._host._on_bridge_ready()

    @Slot(str)
    def send_message(self, text: str):
        self._host._submit_text(text)

    @Slot()
    def stop(self):
        self._host.on_stop()

    @Slot()
    def clear(self):
        self._host.on_clear()

    @Slot(str)
    def copy_text(self, text: str):
        self._host._copy_to_clipboard(text)

    @Slot(str)
    def command_clicked(self, text: str):
        self._host._on_command_completed(text)


class _ChatRenderer:
    """渲染层基类：只负责把消息模型画出来"""

    kind = 'base'

    def __init__(self, panel):
        self.panel = panel
        self.view = None
        self._theme = panel._theme

    def on_ready(self):
        """渲染层就绪（网页注册完桥）"""

    def added(self, message: Dict[str, Any]):
        raise NotImplementedError

    def updated(self, message: Dict[str, Any]):
        raise NotImplementedError

    def tool(self, message_id: str, tool: Dict[str, Any]):
        raise NotImplementedError

    def reset(self):
        raise NotImplementedError

    def theme(self, theme: str):
        self._theme = theme

    def persona(self, payload: Dict[str, Any]):
        """身份变化（名字 / 角色 / 头像 / 规则）；子类各自处理显示"""


class _WebChatRenderer(_ChatRenderer):
    """QWebEngineView + QWebChannel 渲染（内联 HTML/CSS/JS，离线可用）"""

    kind = 'web'

    def __init__(self, panel, html_path: str):
        super().__init__(panel)
        from PySide6.QtWebChannel import QWebChannel
        from PySide6.QtWebEngineWidgets import QWebEngineView

        self._bridge = panel._bridge
        self._html_path = html_path
        self._ready = False
        self.view = QWebEngineView()
        self.view.setMinimumHeight(160)
        self._channel = QWebChannel()
        self._channel.registerObject('bridge', self._bridge)
        self.view.page().setWebChannel(self._channel)
        self.view.loadFinished.connect(self._on_load_finished)
        self.view.setUrl(QUrl.fromLocalFile(html_path))

    def _on_load_finished(self, ok: bool):
        if not ok:
            logger.warning("对话页加载失败：%s", self._html_path)

    def on_ready(self):
        # 消息模型在 Python 侧，网页就绪后整份重放一次，之前丢掉的推送自然补上
        self._ready = True
        self._bridge.reset_messages.emit(list(self.panel._messages))
        self._bridge.theme_changed.emit(self._theme)
        self._bridge.persona_changed.emit(self.panel._persona_payload())

    def added(self, message: Dict[str, Any]):
        if self._ready:
            self._bridge.message_added.emit(dict(message))

    def updated(self, message: Dict[str, Any]):
        if self._ready:
            self._bridge.message_updated.emit(dict(message))

    def tool(self, message_id: str, tool: Dict[str, Any]):
        if self._ready:
            self._bridge.tool_updated.emit({'message_id': message_id, 'tool': dict(tool)})

    def reset(self):
        if self._ready:
            self._bridge.cleared.emit()

    def theme(self, theme: str):
        self._theme = theme
        if self._ready:
            self._bridge.theme_changed.emit(theme)

    def persona(self, payload: Dict[str, Any]):
        if self._ready:
            self._bridge.persona_changed.emit(dict(payload or {}))


class _TextChatRenderer(_ChatRenderer):
    """QTextBrowser 降级渲染：同一套消息模型，观感简化"""

    kind = 'text'

    def __init__(self, panel):
        super().__init__(panel)
        self.view = QTextBrowser()
        self.view.setOpenLinks(False)
        self.view.setOpenExternalLinks(False)
        self.view.setMinimumHeight(160)
        self.view.anchorClicked.connect(self._on_anchor)

    def _on_anchor(self, url):
        text = url.toString()
        if text.startswith('copy:'):
            self.panel._copy_message(text[len('copy:'):])

    def _palette(self) -> Dict[str, str]:
        return PALETTE[self._theme]

    def _tool_html(self, tool: Dict[str, Any]) -> str:
        palette = self._palette()
        status = tool.get('status') or 'running'
        color = {'ok': palette['ok'], 'error': palette['err']}.get(status, palette['warn'])
        label = {'ok': '成功', 'error': '失败'}.get(status, '运行中')
        parts = [
            '<div style="border:1px solid {border};border-radius:4px;margin:3px 0;'
            'padding:3px 8px;">'.format(border=palette['border']),
            '<span style="color:{color};">🔧 {name}</span> '
            '<span style="color:{color};font-size:11px;">{label}</span> '
            '<span style="color:{dim};font-size:11px;">{cost}ms</span>'.format(
                color=color, name=html_lib.escape(str(tool.get('name') or '?')),
                label=label, dim=palette['dim'], cost=int(tool.get('cost_ms') or 0)),
            '<div style="color:{dim};font-size:11px;">参数</div>'
            '<pre style="margin:2px 0;white-space:pre-wrap;">{args}</pre>'.format(
                dim=palette['dim'], args=html_lib.escape(str(tool.get('args') or '（无）'))),
            '<div style="color:{dim};font-size:11px;">结果</div>'
            '<pre style="margin:2px 0;white-space:pre-wrap;">{result}</pre>'.format(
                dim=palette['dim'],
                result=html_lib.escape(str(tool.get('result') or '（运行中…）'))),
        ]
        if tool.get('truncated'):
            parts.append('<div style="color:{warn};font-size:11px;">（结果过长，已截断）</div>'.format(
                warn=palette['warn']))
        parts.append('</div>')
        return ''.join(parts)

    def _message_html(self, message: Dict[str, Any]) -> str:
        palette = self._palette()
        role = message.get('role') or 'system'
        body = html_lib.escape(message.get('text') or '')
        stamp = html_lib.escape(message.get('time') or '')
        copy = ('<a href="copy:{mid}" style="color:{dim};font-size:11px;">复制</a>'
                .format(mid=html_lib.escape(str(message.get('id') or '')), dim=palette['dim']))

        if role == 'user':
            return (
                '<div style="text-align:right;margin:8px 0;">'
                '<span style="color:{dim};font-size:11px;">你 · {stamp} {copy}</span><br>'
                '<span style="background:{accent};color:#ffffff;padding:4px 10px;'
                'border-radius:6px;white-space:pre-wrap;">{body}</span></div>'
            ).format(dim=palette['dim'], stamp=stamp, copy=copy,
                     accent=palette['accent'], body=body)

        if role == 'assistant':
            tools = ''.join(self._tool_html(tool) for tool in (message.get('tools') or []))
            cursor = '▍' if message.get('streaming') else ''
            return (
                '<div style="margin:8px 0;">'
                '<span style="color:{dim};font-size:11px;">Agent · {stamp} {copy}</span>'
                '<div style="background:{bg};border:1px solid {border};border-radius:6px;'
                'padding:6px 10px;white-space:pre-wrap;">{body}{cursor}</div>{tools}</div>'
            ).format(dim=palette['dim'], stamp=stamp, copy=copy, bg=palette['input_bg'],
                     border=palette['border'], body=body, cursor=cursor, tools=tools)

        color = palette.get(message.get('color') or 'fg', palette['fg'])
        weight = 'font-weight:600;' if message.get('bold') else ''
        return (
            '<div style="text-align:center;color:{color};font-size:12px;margin:4px 0;'
            'white-space:pre-wrap;{weight}">{body}</div>'
        ).format(color=color, weight=weight, body=body)

    def _render_all(self):
        self.view.setHtml(''.join(self._message_html(item) for item in self.panel._messages))
        self.view.moveCursor(QTextCursor.End)

    def added(self, message: Dict[str, Any]):
        self.view.append(self._message_html(message))
        self.view.moveCursor(QTextCursor.End)

    def updated(self, message: Dict[str, Any]):
        self._render_all()

    def tool(self, message_id: str, tool: Dict[str, Any]):
        self._render_all()

    def reset(self):
        self.view.clear()

    def theme(self, theme: str):
        self._theme = theme
        self._render_all()


def create_renderer(panel, force_fallback: bool = False) -> _ChatRenderer:
    """WebEngine 优先，任何一步失败都降级 QTextBrowser，面板构造不抛异常"""
    if not force_fallback:
        try:
            path = chat_html_path()
            if not path:
                raise FileNotFoundError('gui/resources/agent_chat.html 不存在')
            return _WebChatRenderer(panel, path)
        except Exception as exc:  # noqa: BLE001
            logger.warning("对话页 WebEngine 渲染不可用，降级为 QTextBrowser：%s", exc)
    return _TextChatRenderer(panel)


# ---------------------------------------------------------------- 对话面板

class AgentPanel(QWidget):
    """Agent 页签（对话式界面）"""

    def __init__(self, config_manager=None, parent=None, force_fallback: bool = False):
        super().__init__(parent)
        self.config_manager = config_manager
        self.config = load_config()
        self.worker: Optional[AgentWorker] = None
        self._session_path = ''
        self._theme = THEME_DARK
        self._history: List[str] = []
        self._history_index = -1
        self._tool_started: Dict[str, float] = {}
        self._streaming = False
        self.context: Dict[str, Any] = {}   # 面板侧上下文占用（agent 事件回填）
        self._derived_budget = 0
        self._force_fallback = bool(force_fallback)
        self._messages: List[Dict[str, Any]] = []
        self._current_assistant_id: Optional[str] = None
        self._msg_seq = 0
        self._system_batch = False

        self._build_ui()
        self._load_config_into_ui()
        self._apply_theme()
        self._refresh_availability()
        self._banner()
        self._push_persona()   # 启动页：logo + 名字 + 角色（网页 ready 后会再推一次）
        self._update_status()  # 初始就显示 名字 · 模型 · 技能 · 策略，而不是「就绪」


    # ---------------- UI

    def _mono(self, size=10, bold=False) -> QFont:
        font = QFont("Consolas", size)
        font.setStyleHint(QFont.Monospace)
        font.setBold(bold)
        # Consolas 没有中文字形，挂上系统中文等宽/黑体做回退，避免出现方框
        try:
            font.setFamilies(["Consolas", "Cascadia Mono", "Microsoft YaHei UI", "Microsoft YaHei", "SimHei"])
        except AttributeError:  # Qt5 兼容
            pass
        return font

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(4)

        # 顶部工具行：技能 / 步数 / 保存 / MCP（模型与权限放进输入框里，见下）
        config_row = QHBoxLayout()
        config_row.setSpacing(6)

        def label(text: str) -> QLabel:
            widget = QLabel(text)
            widget.setFont(self._mono(9))
            return widget

        self.model_combo = QComboBox()
        self.model_combo.setFont(self._mono(9))
        self.model_combo.setMinimumWidth(140)
        self.model_combo.setMaximumWidth(260)   # 别把输入框底部整条占满
        self.model_combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.model_combo.setToolTip("Agent 使用的模型（来自 models_config.json）")
        self.model_combo.currentIndexChanged.connect(self._on_model_changed)

        self.skill_combo = QComboBox()
        self.skill_combo.setFont(self._mono(9))
        self.skill_combo.setMinimumWidth(140)
        self.skill_combo.setToolTip("Agent 使用的技能（skills/ 目录）")

        self.policy_combo = QComboBox()
        self.policy_combo.setFont(self._mono(9))
        for mode, text in (('readonly', '只读'), ('confirm', '确认'), ('trusted', '信任')):
            self.policy_combo.addItem(text, mode)
        self.policy_combo.setToolTip("readonly=只读；confirm=每次工具调用前询问；trusted=全部放行")

        self.steps_spin = QSpinBox()
        self.steps_spin.setFont(self._mono(9))
        self.steps_spin.setRange(1, 40)
        self.steps_spin.setFixedWidth(58)
        # 顶栏空间小，去掉上下箭头更干净（仍可直接输入数字）
        self.steps_spin.setButtonSymbols(QSpinBox.NoButtons)
        self.steps_spin.setAlignment(Qt.AlignCenter)
        self.steps_spin.setToolTip("单次任务最大步数")

        self.save_button = QPushButton("保存")
        self.save_button.setFont(self._mono(9))
        self.save_button.setFlat(True)
        self.save_button.setToolTip("保存当前模型/技能/策略/步数设置")
        self.save_button.clicked.connect(self.on_save_config)

        self.mcp_button = QPushButton("MCP…")
        self.mcp_button.setFont(self._mono(9))
        self.mcp_button.setFlat(True)
        self.mcp_button.clicked.connect(self.on_edit_mcp)

        self.clear_button = QPushButton("清屏")
        self.clear_button.setFont(self._mono(9))
        self.clear_button.setFlat(True)
        self.clear_button.clicked.connect(self.on_clear)

        self.persona_button = QPushButton("身份…")
        self.persona_button.setFont(self._mono(9))
        self.persona_button.setFlat(True)
        self.persona_button.setToolTip("设置 Agent 的名字、角色、规则要求与头像")
        self.persona_button.clicked.connect(self.on_edit_persona)

        for widget in (self.skill_combo,):
            widget.setMaximumHeight(24)

        config_row.addWidget(label("技能"))
        config_row.addWidget(self.skill_combo, 1)
        config_row.addWidget(label("步数"))
        config_row.addWidget(self.steps_spin)
        config_row.addStretch(1)
        config_row.addWidget(self.clear_button)
        config_row.addWidget(self.persona_button)
        config_row.addWidget(self.save_button)
        config_row.addWidget(self.mcp_button)
        layout.addLayout(config_row)

        # 对话消息流（WebEngine 优先，不可用时降级 QTextBrowser）
        self._bridge = ChatBridge(self)
        self._renderer = create_renderer(self, self._force_fallback)
        self.chat_view = self._renderer.view
        layout.addWidget(self.chat_view, 1)

        # 命令候选条（输入以 / 开头时出现，点击即执行）
        self.command_bar = QWidget()
        self.command_bar_layout = QHBoxLayout(self.command_bar)
        self.command_bar_layout.setContentsMargins(0, 0, 0, 0)
        self.command_bar_layout.setSpacing(4)
        self.command_bar.setVisible(False)
        layout.addWidget(self.command_bar)

        # 输入区：一个圆角卡片，里面是文本框 + 底部工具条（模型 / 权限 / 发送 / 停止）
        self._composer_focused = False
        self.composer = QFrame()
        self.composer.setObjectName("composer")
        composer_layout = QVBoxLayout(self.composer)
        composer_layout.setContentsMargins(12, 6, 8, 5)
        composer_layout.setSpacing(0)

        self.input_edit = QPlainTextEdit()
        self.input_edit.setFont(self._mono(10))
        self.input_edit.setPlaceholderText(
            "输入任务，Enter 发送 / Shift+Enter 换行（敲 / 看命令，↑↓ 翻历史）")
        # 日常就是一两句话，默认一行高；要写长任务时随内容长到最多 4 行左右
        self.input_edit.setMinimumHeight(INPUT_MIN_HEIGHT)
        self.input_edit.setMaximumHeight(INPUT_MIN_HEIGHT)
        self.input_edit.setFrameShape(QFrame.NoFrame)   # 边框交给外层的圆角卡片
        self.input_edit.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.input_edit.installEventFilter(self)
        self.input_edit.textChanged.connect(self._on_input_changed)
        composer_layout.addWidget(self.input_edit, 1)

        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 0, 0)
        footer.setSpacing(6)
        footer.addWidget(self.model_combo)
        footer.addWidget(self.policy_combo)
        footer.addStretch(1)

        self.stop_button = self._icon_button("■", "停止当前任务", self.on_stop)
        self.stop_button.setEnabled(False)   # 没在跑的时候不可点
        footer.addWidget(self.stop_button)

        self.send_button = self._icon_button("➤", "发送（Enter）", self.on_send, primary=True)
        footer.addWidget(self.send_button)
        composer_layout.addLayout(footer)

        layout.addWidget(self.composer)

        # 底部状态行
        self.status_label = QLabel("就绪")
        self.status_label.setFont(self._mono(8))
        layout.addWidget(self.status_label)

        # 技能/策略变化也同步到状态栏（模型变化在 _on_model_changed 里刷新）
        self.skill_combo.currentIndexChanged.connect(lambda *_: self._update_status())
        self.policy_combo.currentIndexChanged.connect(lambda *_: self._update_status())

    def _icon_button(self, glyph: str, tip: str, slot, primary: bool = False) -> QPushButton:
        """圆形图标按钮（发送 / 停止），配色在 _apply_theme 里按主题给"""
        button = QPushButton(glyph)
        button.setFont(self._mono(11, bold=True))
        button.setToolTip(tip)
        button.setFixedSize(24, 24)
        button.setCursor(Qt.PointingHandCursor)
        button.setProperty('primary', primary)
        button.clicked.connect(slot)
        return button

    # ---------------- 事件过滤（发送 / 换行 / 历史命令）

    def eventFilter(self, obj, event):  # noqa: N802
        from PySide6.QtCore import QEvent

        if obj is self.input_edit:
            # 聚焦时给圆角卡片描一圈强调色，看一眼就知道在输入
            if event.type() == QEvent.FocusIn:
                self._set_composer_focus(True)
            elif event.type() == QEvent.FocusOut:
                self._set_composer_focus(False)

        if obj is self.input_edit and event.type() == QEvent.KeyPress:
            key = event.key()
            if key in (Qt.Key_Return, Qt.Key_Enter) and not (event.modifiers() & Qt.ShiftModifier):
                self.on_send()
                return True
            cursor = self.input_edit.textCursor()
            block_count = self.input_edit.document().blockCount()
            if key == Qt.Key_Up and self._history and cursor.blockNumber() == 0:
                self._history_index = max(0, self._history_index - 1) if self._history_index >= 0 else len(self._history) - 1
                self._set_input_text(self._history[self._history_index])
                return True
            if key == Qt.Key_Down and self._history and cursor.blockNumber() == block_count - 1:
                if self._history_index >= 0:
                    self._history_index += 1
                    if self._history_index >= len(self._history):
                        self._history_index = -1
                        self._set_input_text('')
                    else:
                        self._set_input_text(self._history[self._history_index])
                return True
        return super().eventFilter(obj, event)

    def _set_composer_focus(self, focused: bool):
        """输入框聚焦状态变化时刷新圆角卡片边框"""
        if focused == getattr(self, '_composer_focused', False):
            return
        self._composer_focused = focused
        composer = getattr(self, 'composer', None)
        if composer is not None:
            composer.setStyleSheet(self._composer_style(focused))

    def _sync_input_height(self):
        """输入框随内容行数长高，最少一行、最多 4 行左右（默认就是个单行条）"""
        edit = getattr(self, 'input_edit', None)
        if edit is None:
            return
        line = edit.fontMetrics().lineSpacing()
        lines = max(1, edit.document().blockCount())
        height = min(INPUT_MAX_HEIGHT, max(INPUT_MIN_HEIGHT, lines * line + 10))
        if edit.height() != height:
            edit.setMinimumHeight(height)
            edit.setMaximumHeight(height)

    def _set_input_text(self, text: str):
        self.input_edit.setPlainText(text)
        cursor = self.input_edit.textCursor()
        cursor.movePosition(QTextCursor.End)
        self.input_edit.setTextCursor(cursor)

    # ---------------- 消息模型

    def _new_message(self, role: str, text: str = '', **extra) -> Dict[str, Any]:
        self._msg_seq += 1
        message: Dict[str, Any] = {
            'id': f'm{self._msg_seq}',
            'role': role,
            'text': text,
            'streaming': False,
            'tools': [],
            'time': time.strftime('%H:%M:%S'),
        }
        message.update(extra)
        self._messages.append(message)
        if role != 'system':
            self._system_batch = False
        self._renderer.added(message)
        return message

    def _push_updated(self, message: Dict[str, Any]):
        self._renderer.updated(message)

    def _current_assistant(self, create: bool = True) -> Optional[Dict[str, Any]]:
        """当前助手消息（流式增量与工具卡片都挂在它上面）"""
        if self._current_assistant_id:
            for message in reversed(self._messages):
                if message['id'] == self._current_assistant_id:
                    return message
        if not create:
            return None
        message = self._new_message('assistant', '', streaming=True)
        self._current_assistant_id = message['id']
        return message

    def _find_tool(self, call_id: str) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
        for message in reversed(self._messages):
            for tool in message.get('tools') or []:
                if tool.get('call_id') == call_id:
                    return message, tool
        return None

    def _tool_result_text(self, call_id: str) -> str:
        """tool.end 事件不带结果内容，从 harness 已记录的消息里按 call_id 取"""
        app = getattr(self.worker, '_app', None)
        if app is None:
            return ''
        try:
            messages = list(getattr(app, 'messages', []) or [])
        except Exception:  # noqa: BLE001
            return ''
        for message in reversed(messages):
            if message.get('role') == 'tool' and message.get('tool_call_id') == call_id:
                return str(message.get('content') or '')
        return ''

    # ---------------- 终端写入适配层（追加 system 消息）

    def _write(self, text: str, color_key: str = 'fg', bold: bool = False, timestamp: bool = False):
        if timestamp:
            text = time.strftime('[%H:%M:%S] ') + text
        last = self._messages[-1] if self._messages else None
        if last is not None and last.get('role') == 'system' and self._system_batch:
            # 连续的 system 输出并成一条，避免 /tools 这类命令刷出一堆气泡
            last['text'] += text
            last['color'] = color_key
            last['bold'] = bold
            self._push_updated(last)
            return
        self._new_message('system', text, color=color_key, bold=bold)
        self._system_batch = True

    def _writeln(self, text: str, color_key: str = 'fg', bold: bool = False, timestamp: bool = False):
        self._write(text + '\n', color_key, bold, timestamp)

    def _banner(self):
        name = self._agent_name()
        role = (getattr(self.config, 'role', '') or '').strip()
        head = f'{name} 已就绪' + (f' · {role}' if role else '')
        self._writeln(head, 'accent', bold=True)
        # 网页渲染时提示语在启动页里；降级渲染（QTextBrowser）看不到启动页，就写进消息里
        if getattr(getattr(self, '_renderer', None), 'kind', '') != 'web':
            self._writeln(BANNER, 'dim')
        self._writeln(f"模型 {self.model_combo.currentText() or '<未配置>'} · "
                      f"技能 {self.skill_combo.currentData() or '<无>'} · "
                      f"策略 {self.policy_combo.currentText()}", 'dim')
        rules = (getattr(self.config, 'rules', '') or '').strip()
        if rules:
            self._writeln('规则：' + rules.replace('\n', '；'), 'dim')
        self._writeln('─' * 48, 'dim')

    # ---------------- 身份（persona）

    def _agent_name(self) -> str:
        """Agent 显示名（默认 MiniAgent，可在「身份」对话框里改）"""
        return agent_config.display_name(getattr(self, 'config', None))

    def _persona_payload(self) -> Dict[str, Any]:
        return agent_config.persona_payload(getattr(self, 'config', None))

    def _push_persona(self):
        """把名字/角色/头像推给聊天页（启动页上的 logo 与对话里的作者名）"""
        payload = self._persona_payload()
        renderer = getattr(self, '_renderer', None)
        if renderer is not None:
            try:
                renderer.persona(payload)
            except Exception:  # noqa: BLE001
                logger.warning("推送身份信息失败", exc_info=True)
        return payload

    def on_edit_persona(self):
        """配置 Agent 身份：名字 / 角色 / 规则要求 / 头像"""
        dialog = AgentPersonaDialog(self.config, self)
        if dialog.exec() != QDialog.Accepted:
            return
        name, role, rules, logo = dialog.values()
        self.config.display_name = name
        self.config.role = role
        self.config.rules = rules
        self.config.logo_path = logo
        if not save_config(self.config):
            QMessageBox.warning(self, "保存失败", "写入 agent_config.json 失败，请检查目录权限。")
            return
        self._push_persona()
        self._update_status()
        self._writeln(f"已更新身份：{name}"
                      + (f" · 角色 {role}" if role else '')
                      + (f" · 规则 {len(rules.splitlines())} 条" if rules else ''), 'ok',
                      timestamp=True)

    # ---------------- 剪贴板 / 网页回调

    def _copy_to_clipboard(self, text: str):
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text or '')

    def _copy_message(self, message_id: str):
        for message in self._messages:
            if message.get('id') == message_id:
                self._copy_to_clipboard(message.get('text') or '')
                return

    def _on_bridge_ready(self):
        self._renderer.on_ready()

    def _submit_text(self, text: str):
        """网页侧回车/点发送：回到面板同一入口"""
        self._set_input_text(text or '')
        self.on_send()


    # ---------------- 配置装载

    def _model_choices(self) -> List[tuple]:
        """[(显示名, model_ref)]"""
        choices: List[tuple] = []
        try:
            from model_config_manager import ModelConfigManager
            manager = ModelConfigManager()
            for entry in manager.get_all_models():
                # 显示名和模型名相同时不重复写两遍（输入框里位置窄）
                label = entry.name if entry.name == entry.model else f"{entry.name} · {entry.model}"
                choices.append((label, f'config:{entry.id}'))
        except Exception as exc:  # noqa: BLE001
            logger.warning("读取模型清单失败：%s", exc)
        return choices

    def _skill_choices(self) -> List[str]:
        try:
            from agent_api import list_skills
            return list_skills()
        except Exception:  # noqa: BLE001
            folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'skills')
            if not os.path.isdir(folder):
                return []
            return sorted(n for n in os.listdir(folder)
                          if os.path.isfile(os.path.join(folder, n, 'SKILL.md')))

    def _model_label(self) -> str:
        """
        状态栏用「模型显示名」，不是 config:xxxx 这种内部 ref。

        下拉项形如 `doubao-seed-2.0-mini · doubao-seed-2.0-mini`（显示名 · 模型名），取前半段即可。
        """
        label = (self.model_combo.currentText() or '').strip()
        if not label:
            return '<未配置>'
        head = label.split('·')[0].strip()
        return head or label

    def _status_text(self, state: str = '') -> str:
        """统一拼装状态栏：名字 · 模型 · 技能 · 策略 · 上下文 · 状态"""
        parts = [self._agent_name(), f"模型 {self._model_label()}"]
        skill = self.skill_combo.currentData() or ''
        if skill:
            parts.append(f"技能 {skill}")
        policy = self.policy_combo.currentText() or ''
        if policy:
            parts.append(f"策略 {policy}")
        context = self.context or {}
        if context.get('budget'):
            parts.append(f"上下文 {self._format_context(context)}")
        if state:
            parts.append(state)
        return ' · '.join(parts)

    def _update_status(self, state: str = ''):
        self.status_label.setText(self._status_text(state))

    @staticmethod
    def _format_context(context: dict) -> str:
        """把 {used, budget, percent} 变成 `12.3K/128K (10%)`"""
        try:
            used = float(context.get('used') or 0)
            budget = float(context.get('budget') or 0)
        except (TypeError, ValueError):
            return ''
        if not budget:
            return ''
        return f"{used / 1024:.1f}K/{budget / 1024:.0f}K ({context.get('percent', 0)}%)"

    def _print_context(self):
        """显示当前上下文占用与压缩策略"""
        context = self.context or {}
        budget = int(context.get('budget') or 0)
        if not budget:
            self._writeln('还没有上下文数据（先跑一次任务）', 'dim')
            return
        self._writeln(f"上下文占用：{self._format_context(context)}", 'dim')
        self._writeln(f"  预算 {budget} 字节（按 UTF-8 估算，中文 3 字节/字）", 'dim')
        self._writeln(f"  剩余 {max(budget - int(context.get('used') or 0), 0)} 字节", 'dim')
        self._writeln('  超出预算时 MiniAgent 会自动把早期轮次压缩成摘要，只保留最近内容；'
                      '工具输出本身也已限长 8K，正常不会触发', 'dim')

        # 模型自身的上下文上限（模型管理里配置的 context_window）
        try:
            from model_config_manager import ModelConfigManager

            ref = str(self.model_combo.currentData() or '')
            if ref.startswith('config:'):
                model = ModelConfigManager().get_model(ref.split(':', 1)[1])
                window = int(getattr(model, 'context_window', 0) or 0) if model else 0
                if window:
                    self._writeln(f"  模型上下文上限：{window // 1024}K tokens"
                                  f"（{window} tokens，来自模型配置）", 'dim')
        except Exception:  # noqa: BLE001
            pass

    def _print_tools(self):
        """列出 agent 真正能调用的工具（与 agent_bridge 注册表一致）"""
        try:
            from agent_bridge import TOOL_CATALOG
        except Exception as exc:  # noqa: BLE001
            self._writeln(f'读取工具清单失败：{exc}', 'error', timestamp=True)
            return
        self._writeln(f'可用工具 {len(TOOL_CATALOG)} 个：', 'dim')
        for name, description in TOOL_CATALOG:
            self._writeln(f'  {name:<15} {description}', 'dim')

    def _load_config_into_ui(self):
        self.model_combo.clear()
        for label_text, ref in self._model_choices():
            self.model_combo.addItem(label_text, ref)

        current = self.config.model_ref
        if current:
            index = self.model_combo.findData(current)
            if index >= 0:
                self.model_combo.setCurrentIndex(index)
            else:
                self.model_combo.addItem(f'{current}', current)
                self.model_combo.setCurrentIndex(self.model_combo.count() - 1)

        self.skill_combo.clear()
        for name in self._skill_choices():
            self.skill_combo.addItem(name, name)
        index = self.skill_combo.findData(self.config.skill)
        if index >= 0:
            self.skill_combo.setCurrentIndex(index)

        self.policy_combo.setCurrentIndex(max(0, self.policy_combo.findData(self.config.policy)))
        self.steps_spin.setValue(int(self.config.max_iterations or 12))

    def _collect_config(self) -> AgentConfig:
        config = load_config()
        config.model_ref = self.model_combo.currentData() or config.model_ref
        config.skill = self.skill_combo.currentData() or ''
        config.policy = self.policy_combo.currentData() or 'confirm'
        config.max_iterations = int(self.steps_spin.value())
        # 预算跟着模型走：切到小窗口模型时不会被大预算撑爆
        try:
            from agent_config import context_budget_for_model
            config.context_budget = context_budget_for_model(config)
        except Exception:  # noqa: BLE001
            pass
        return config

    def _on_model_changed(self, *_):
        """切换模型时刷新上下文预算提示"""
        try:
            from agent_config import model_context_window
            config = self._collect_config()
            budget = int(config.context_budget or 0)
            window = model_context_window(config)
            self._derived_budget = budget
            window_text = f"{window // 1024}K tokens" if window else "未知"
            self._writeln(
                f"已切换模型：{self.model_combo.currentText()} · 上下文窗口 {window_text}"
                f" · 预算 {budget // 1024}K 字节", 'dim', timestamp=True)
            self._update_status()  # 状态栏同步成新模型的显示名
        except Exception as exc:  # noqa: BLE001
            logger.warning("刷新模型预算失败：%s", exc)

    def _refresh_availability(self):
        if agent_config.is_available():
            self.send_button.setEnabled(True)
            return
        reason = agent_config.unavailable_reason()
        self.send_button.setEnabled(False)
        self._writeln(f"⚠️ MiniAgent 不可用：{reason}", 'err')
        self._writeln('安装：python -m pip install --no-deps <MiniAgent 源码目录> '
                      '&& python -m pip install "any-llm-sdk==1.33.0"', 'dim')

    # ---------------- 交互

    def on_save_config(self):
        config = self._collect_config()
        if save_config(config):
            self.config = config
            self._writeln('配置已保存到 agent_config.json', 'ok', timestamp=True)
        else:
            self._writeln('保存 agent_config.json 失败', 'err', timestamp=True)

    def on_edit_mcp(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("MCP 服务器列表")
        dialog.resize(620, 380)
        layout = QVBoxLayout(dialog)

        hint = QLabel("MCP 只支持 stdio；工具会以 {server}__{tool} 命名。需要安装 mcp 包。")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        list_widget = QListWidget()
        for server in self.config.mcp_servers:
            list_widget.addItem(self._format_server(server))
            list_widget.item(list_widget.count() - 1).setData(Qt.UserRole, server)
        layout.addWidget(list_widget, 1)

        row = QHBoxLayout()
        add_button = QPushButton("添加")
        remove_button = QPushButton("删除")
        row.addWidget(add_button)
        row.addWidget(remove_button)
        row.addStretch()
        layout.addLayout(row)

        def on_add():
            editor = McpServerDialog(dialog)
            if editor.exec() == QDialog.Accepted:
                server = editor.value()
                if not server.get('name') or not server.get('command'):
                    QMessageBox.warning(dialog, "参数不完整", "名称和命令必填")
                    return
                list_widget.addItem(self._format_server(server))
                list_widget.item(list_widget.count() - 1).setData(Qt.UserRole, server)

        def on_remove():
            item = list_widget.currentItem()
            if item is not None:
                list_widget.takeItem(list_widget.row(item))

        add_button.clicked.connect(on_add)
        remove_button.clicked.connect(on_remove)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        layout.addWidget(buttons)

        def on_accept():
            servers = []
            for index in range(list_widget.count()):
                servers.append(list_widget.item(index).data(Qt.UserRole))
            self.config.mcp_servers = servers
            self.on_save_config()
            dialog.accept()

        buttons.accepted.connect(on_accept)
        buttons.rejected.connect(dialog.reject)
        dialog.exec()

    @staticmethod
    def _format_server(server: Dict[str, Any]) -> str:
        args = ' '.join(server.get('args') or [])
        return f"{server.get('name', '?')}: {server.get('command', '')} {args}".strip()

    def on_clear(self):
        self._messages.clear()
        self._current_assistant_id = None
        self._system_batch = False
        self._tool_started.clear()
        self._session_path = ''
        self._renderer.reset()
        self._banner()

    def on_send(self):
        text = self.input_edit.toPlainText().strip()
        if not text:
            return

        # 面板命令
        if text.startswith('/'):
            self._set_input_text('')
            self._handle_command(text)
            return

        if self.worker and self.worker.isRunning():
            self._writeln('上一个任务还在执行，先 /stop 或等待完成', 'warn', timestamp=True)
            return
        if not agent_config.is_available():
            self._refresh_availability()
            return

        self._history.append(text)
        self._history_index = -1
        self._set_input_text('')

        config = self._collect_config()
        save_config(config)
        self.config = config

        from agent_api import new_session_path
        if not self._session_path:
            self._session_path = new_session_path('gui')

        self._new_message('user', text)
        self._current_assistant_id = None
        self._streaming = False

        self.send_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self.input_edit.setReadOnly(True)
        self._update_status('运行中…')

        self.worker = AgentWorker(
            task=text,
            config=config,
            session_path=self._session_path,
            skill=config.skill,
            policy=config.policy,
            max_steps=config.max_iterations,
        )
        self.worker.log_signal.connect(self._on_log)
        self.worker.chunk_signal.connect(self._on_chunk)
        self.worker.event_signal.connect(self._on_agent_event)
        self.worker.approve_signal.connect(self._on_approve_request)
        self.worker.finished_signal.connect(self._on_finished)
        self.worker.start()

    def on_stop(self):
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self._update_status('正在停止…')

    def _on_input_changed(self, *_):
        """输入以 / 开头时在候选条里列出可用命令"""
        self._sync_input_height()
        stripped = self.input_edit.toPlainText().strip()
        if stripped.startswith('/'):
            matched = [cmd for cmd in COMMANDS if cmd.startswith(stripped)] or list(COMMANDS)
            self._show_command_candidates(matched)
            return
        self._hide_command_candidates()
        if self.context.get('budget'):
            self._update_status()

    def _show_command_candidates(self, commands: List[str]):
        while self.command_bar_layout.count():
            item = self.command_bar_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        for command in commands:
            button = QPushButton(command)
            button.setFont(self._mono(9))
            button.setFlat(True)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, cmd=command: self._on_command_completed(cmd))
            self.command_bar_layout.addWidget(button)
        self.command_bar_layout.addStretch()
        self.command_bar.setVisible(True)

    def _hide_command_candidates(self):
        if not self.command_bar.isHidden():
            self.command_bar.setVisible(False)

    def _on_command_completed(self, text: str):
        """从候选条里点中命令后直接执行（命令都不带参数）"""
        self._hide_command_candidates()
        self._set_input_text(text)
        if text in COMMANDS:
            self.on_send()

    def _handle_command(self, text: str):
        command = text.strip().lower()
        if command in ('/help', '/?'):
            self._writeln('可用命令：', 'dim')
            self._writeln('  /help     显示帮助', 'dim')
            self._writeln('  /clear    清屏', 'dim')
            self._writeln('  /stop     停止当前任务', 'dim')
            self._writeln('  /tools    列出 agent 可用工具', 'dim')
            self._writeln('  /context  显示上下文占用与压缩策略', 'dim')
            self._writeln('  /skills   列出技能', 'dim')
            self._writeln('  /session  显示当前会话文件', 'dim')
            self._writeln('  /config   显示当前配置', 'dim')
            self._writeln('  /persona  查看/修改 Agent 名字、角色与规则', 'dim')
        elif command == '/clear':
            self.on_clear()
        elif command == '/stop':
            self.on_stop()
        elif command == '/tools':
            self._print_tools()
        elif command in ('/context', '/ctx'):
            self._print_context()
        elif command == '/skills':
            self._writeln('可用技能: ' + ', '.join(self._skill_choices() or ['<无>']), 'dim')
        elif command == '/session':
            self._writeln(self._session_path or '（尚未创建会话）', 'dim')
        elif command == '/config':
            config = self._collect_config()
            self._writeln(json.dumps(config.to_dict(), ensure_ascii=False, indent=2), 'dim')
        elif command == '/persona':
            role = (self.config.role or '').strip() or '（未设置）'
            rules = (self.config.rules or '').strip() or '（未设置）'
            self._writeln(f'名字：{self._agent_name()}', 'dim')
            self._writeln(f'角色：{role}', 'dim')
            self._writeln('规则：' + rules.replace('\n', '；'), 'dim')
            self.on_edit_persona()
        else:
            self._writeln(f'未知命令：{text}（/help 查看）', 'warn', timestamp=True)

    # ---------------- 信号处理

    def _on_approve_request(self, tool_name: str, arguments_json: str):
        answer = QMessageBox.question(
            self,
            "允许执行工具？",
            f"Agent 想调用工具：{tool_name}\n\n参数：\n{arguments_json}",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if self.worker:
            self.worker.submit_approval(answer == QMessageBox.Yes)

    def _on_agent_event(self, event: str, payload: dict):
        payload = payload or {}
        context = payload.get('context') or {}
        if context.get('budget'):
            # 实时显示上下文占用，不用等任务结束
            self.context = context
            self._update_status()
        if event == 'context.compact':
            self._writeln('⚠️ 上下文超限，已自动压缩（新会话 + 最近核查摘要）后重试', 'warn', timestamp=True)
        elif event == 'tool.start':
            call_id = str(payload.get('call_id') or f'call{len(self._tool_started) + 1}')
            self._tool_started[call_id] = time.time()
            args, truncated = clip_text(format_arguments(payload.get('arguments')))
            message = self._current_assistant()
            tool = {
                'call_id': call_id,
                'name': payload.get('name', '?'),
                'args': args,
                'status': 'running',
                'cost_ms': 0,
                'result': '',
                'truncated': truncated,
            }
            message['tools'].append(tool)
            self._renderer.tool(message['id'], tool)
        elif event == 'tool.end':
            call_id = str(payload.get('call_id') or '')
            started = self._tool_started.pop(call_id, None)
            found = self._find_tool(call_id)
            if found is None:
                message = self._current_assistant()
                tool = {
                    'call_id': call_id,
                    'name': payload.get('name', '?'),
                    'args': '',
                    'status': 'running',
                    'cost_ms': 0,
                    'result': '',
                    'truncated': False,
                }
                message['tools'].append(tool)
            else:
                message, tool = found
            if payload.get('name'):
                tool['name'] = payload['name']
            tool['status'] = 'error' if payload.get('error') else 'ok'
            tool['cost_ms'] = int((time.time() - started) * 1000) if started else 0
            result_text = self._tool_result_text(call_id)
            if not result_text and payload.get('error'):
                result_text = str(payload.get('error'))
            tool['result'], tool['truncated'] = clip_text(result_text)
            self._renderer.tool(message['id'], tool)
        elif event == 'llm.response':
            usage = payload.get('usage') or {}
            if usage.get('total_tokens'):
                self._update_status(f"tokens {usage.get('total_tokens')}")

    def _on_log(self, message: str):
        self._writeln(message, 'dim', timestamp=True)

    def _on_chunk(self, text: str):
        self._streaming = True
        message = self._current_assistant()
        message['text'] += text
        message['streaming'] = True
        self._push_updated(message)

    def _on_finished(self, result: dict):
        self.stop_button.setEnabled(False)
        self.send_button.setEnabled(True)
        self.input_edit.setReadOnly(False)
        self.input_edit.setFocus()

        output = (result.get('output') or '').strip()
        message = self._current_assistant(create=False)
        if output and not self._streaming:
            if message is None:
                message = self._current_assistant()
            message['text'] = (message['text'] + output) if message['text'] else output
        if message is not None:
            message['streaming'] = False
            self._push_updated(message)
        self._current_assistant_id = None
        self._streaming = False

        usage = result.get('usage') or {}
        tokens = usage.get('total_tokens')
        context = result.get('context') or {}
        if result.get('success'):
            self._writeln('─' * 48, 'dim')
            self._writeln(f'✔ 完成{tokens and f" · tokens {tokens}" or ""}'
                          f'{(context and " · 上下文 " + self._format_context(context)) or ""}'
                          f'{self._session_path and " · 会话 " + os.path.basename(self._session_path) or ""}',
                          'ok', timestamp=True)
            self._update_status('完成' + (f' · tokens {tokens}' if tokens else ''))
        else:
            self._writeln(f"✖ {result.get('error') or '未知错误'}", 'err', timestamp=True)
            self._update_status(f"失败：{result.get('error') or ''}")

    # ---------------- 主题

    def set_theme(self, theme: str):
        self._theme = THEME_LIGHT if theme == THEME_LIGHT else THEME_DARK
        self._apply_theme()

    def _composer_style(self, focused: bool = False) -> str:
        """输入卡片：圆角 + 细边框，聚焦时换成强调色"""
        palette = PALETTE[self._theme]
        border = palette['accent'] if focused else palette['border']
        return (f"#composer {{ background: {palette['input_bg']};"
                f" border: 1px solid {border}; border-radius: 12px; }}")

    def _apply_theme(self):
        palette = PALETTE[self._theme]
        self.setObjectName("agentPanel")
        self.setStyleSheet(f"#agentPanel {{ background: {palette['bg']}; }}")
        self.composer.setStyleSheet(self._composer_style(self._composer_focused))
        self.input_edit.setStyleSheet(
            f"QPlainTextEdit {{ background: transparent; color: {palette['fg']};"
            f" border: none; padding: 2px;"
            f" selection-background-color: {palette['accent']}; }}"
        )
        self.command_bar.setStyleSheet(
            f"QPushButton {{ background: {palette['input_bg']}; color: {palette['accent']};"
            f" border: 1px solid {palette['border']}; border-radius: 8px; padding: 2px 8px; }}"
        )
        self.status_label.setStyleSheet(f"color: {palette['dim']};")
        # 输入框里的选择器：小圆角胶囊，跟卡片同一个底色
        for combo in (self.model_combo, self.policy_combo, self.steps_spin, self.skill_combo):
            combo.setStyleSheet(
                f"QComboBox, QSpinBox {{ background: {palette['bg']};"
                f" color: {palette['fg']}; border: 1px solid {palette['border']};"
                f" border-radius: 7px; padding: 1px 6px; }}"
                f"QComboBox:hover, QSpinBox:hover {{ border-color: {palette['accent']}; }}"
                f"QComboBox::drop-down {{ border: none; width: 14px; }}"
                f"QComboBox QAbstractItemView {{ background: {palette['input_bg']};"
                f" color: {palette['fg']}; border: 1px solid {palette['border']}; }}"
            )
        # 顶栏的扁平按钮
        for button in (self.save_button, self.mcp_button, self.clear_button):
            button.setStyleSheet(
                f"QPushButton {{ background: transparent; color: {palette['dim']};"
                f" border: none; border-radius: 6px; padding: 2px 6px; }}"
                f"QPushButton:hover {{ color: {palette['accent']}; }}"
            )
        # 圆形图标按钮：发送=强调色实心，停止=描边
        self.send_button.setStyleSheet(
            f"QPushButton {{ background: {palette['accent']}; color: {palette['input_bg']};"
            f" border: none; border-radius: 12px; padding: 0; font-size: 12px; }}"
            f"QPushButton:hover {{ background: {palette['fg']}; }}"
            f"QPushButton:disabled {{ background: {palette['border']};"
            f" color: {palette['dim']}; }}"
        )
        self.stop_button.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {palette['err']};"
            f" border: 1px solid {palette['border']}; border-radius: 12px; padding: 0;"
            f" font-size: 11px; }}"
            f"QPushButton:hover {{ border-color: {palette['err']}; }}"
            f"QPushButton:disabled {{ color: {palette['dim']};"
            f" border-color: {palette['border']}; }}"
        )
        if getattr(self, '_renderer', None) is not None:
            self._renderer.theme(self._theme)
