#!/usr/bin/env -S python
# -*- coding: utf-8 -*-

"""
自检：GUI 面板层（gui/panels/）

- 类来源是否在 gui.panels（B3 迁移目标）
- 步骤流程条：状态切换、高度（改小后 ≤ 60px）
- 配置输入框：setPlainText / 拖放接口存在

用法：
    python test_gui_panels.py
"""

import os
import sys

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication  # noqa: E402

from gui.panels import ConfigTextEdit, StepFlowWidget  # noqa: E402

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


def case_modules():
    print('\n[1] 类来源（B3 迁移检查）')
    check(StepFlowWidget.__module__ == 'gui.panels.step_flow',
          'StepFlowWidget 来自 gui.panels', StepFlowWidget.__module__)
    check(ConfigTextEdit.__module__ == 'gui.panels.config_text_edit',
          'ConfigTextEdit 来自 gui.panels', ConfigTextEdit.__module__)


def case_step_flow():
    print('\n[2] 步骤流程条')
    widget = StepFlowWidget()
    check(widget.maximumHeight() <= 60, '高度已压小（≤60px）', str(widget.maximumHeight()))
    check(len(widget.steps) == 4, '四个步骤', str(list(widget.steps)))

    widget.set_step_status(2, StepFlowWidget.STATUS_RUNNING, model_name='doubao')
    check(widget.steps[2]['status'] == 'running', '状态可切换为 running')
    check(widget.steps[2]['model'] == 'doubao', '记录模型名')
    widget.set_step_status(2, StepFlowWidget.STATUS_SUCCESS, is_cached=True)
    check(widget.steps[2]['is_cached'] is True, '缓存标记生效')

    widget.reset()
    check(all(step['status'] == StepFlowWidget.STATUS_PENDING for step in widget.steps.values()),
          'reset 全部回到 pending')
    widget.resize(900, 52)
    widget.grab()  # 触发一次 paintEvent，确认绘制不抛异常
    check(True, 'paintEvent 不抛异常')


def case_config_edit():
    print('\n[3] 配置输入框')
    editor = ConfigTextEdit()
    editor.setPlainText('生产测试架配置参数\n厂商代码：LH')
    check('LH' in editor.toPlainText(), '文本写入/读取正常')
    check(hasattr(editor, 'drop_result_signal'), '拖放信号存在')
    check(hasattr(editor, 'on_config_dropped') or hasattr(editor, 'dropEvent'),
          '拖放处理存在')


_AGENT_PANEL = None


def _agent_panel():
    """整个自检共用一个 AgentPanel：两个 QWebEngineView 同时存在会在退出时崩"""
    global _AGENT_PANEL
    if _AGENT_PANEL is None:
        from agent_panel import AgentPanel
        _AGENT_PANEL = AgentPanel()
    return _AGENT_PANEL


def case_agent_status():
    print('\n[4] Agent 面板状态栏')
    panel = _agent_panel()
    status = panel.status_label.text()
    check(status.startswith(panel._agent_name()), '状态栏以 Agent 名字开头', status)
    check('模型 ' in status, '含模型', status)
    check('config:' not in status, '不显示内部 ref（config:xxx）', status)
    check('技能' in status and '策略' in status, '含技能与策略', status)

    panel.context = {'used': 24576, 'budget': 131072, 'percent': 18.8}
    panel._update_status('完成')
    text = panel.status_label.text()
    check('上下文 24.0K/128K' in text, '含上下文占用', text)
    check(text.endswith('完成'), '状态追加在末尾', text)

    if panel.skill_combo.count() > 1:
        panel.skill_combo.setCurrentIndex(1)
        check('技能 ' + panel.skill_combo.currentData() in panel.status_label.text(),
              '切技能后状态栏同步', panel.status_label.text())

    panel.policy_combo.setCurrentIndex(0)
    check('策略 ' + panel.policy_combo.currentText() in panel.status_label.text(),
          '切策略后状态栏同步', panel.status_label.text())


def case_agent_composer():
    print('\n[5] Agent 输入区（圆角卡片 + 图标按钮）')
    from PySide6.QtWidgets import QFrame

    from agent_panel import THEME_LIGHT

    panel = _agent_panel()
    panel.resize(860, 520)

    composer = panel.composer
    check(isinstance(composer, QFrame) and composer.objectName() == 'composer',
          '输入区是一个命名卡片', composer.objectName())
    check('border-radius' in panel._composer_style(), '卡片有圆角样式',
          panel._composer_style()[:60])
    check(composer.isAncestorOf(panel.input_edit), '文本框在卡片里面')
    check(composer.isAncestorOf(panel.model_combo), '模型选择在输入框里面')
    check(composer.isAncestorOf(panel.policy_combo), '权限控制在输入框里面')
    check('border: none' in panel.input_edit.styleSheet(), '文本框无独立边框（边框交给卡片）')

    # 发送 / 停止是图标按钮：单个字形 + 固定圆形尺寸 + 有提示
    check(len(panel.send_button.text()) == 1 and panel.send_button.text().strip() != '',
          '发送按钮是图标', panel.send_button.text())
    check(len(panel.stop_button.text()) == 1 and panel.stop_button.text().strip() != '',
          '停止按钮是图标', panel.stop_button.text())
    check(panel.send_button.size().width() == panel.send_button.size().height() <= 26,
          '图标按钮是正圆尺寸（≤26px，紧凑）', str(panel.send_button.size()))
    check(bool(panel.send_button.toolTip()) and bool(panel.stop_button.toolTip()),
          '图标按钮带提示', panel.send_button.toolTip())
    check(not panel.stop_button.isEnabled(), '未运行时停止按钮不可点')
    # 默认就是一行高，不占地方
    check(panel.input_edit.height() <= 30, '空输入时是一行高', str(panel.input_edit.height()))
    panel._set_input_text('第一行\n第二行')
    check(panel.input_edit.height() > 30, '内容多了自动长高', str(panel.input_edit.height()))
    panel._set_input_text('很长' * 200)
    check(panel.input_edit.height() <= 84, '最多长到 4 行左右', str(panel.input_edit.height()))
    panel.input_edit.clear()
    panel._sync_input_height()

    # 聚焦时卡片边框换成强调色
    normal = panel._composer_style(False)
    focused = panel._composer_style(True)
    check(normal != focused and 'border-radius' in focused, '聚焦时卡片换描边色')
    panel._set_composer_focus(True)
    check(panel.composer.styleSheet() == focused, '聚焦样式已应用到卡片')
    panel._set_composer_focus(False)

    # 切浅色主题后依然带圆角，且不残留深色底
    panel.set_theme(THEME_LIGHT)
    style = panel.composer.styleSheet()
    check('#f6f8fa' not in style and 'border-radius' in style, '浅色主题下卡片样式更新', style[:60])

    panel.grab()   # 离屏绘制一次，确认不抛异常
    check(True, '输入区可正常绘制')


def case_agent_persona():
    print('\n[6] Agent 身份（名字 / 角色 / 规则 / logo）')
    import copy

    from agent_config import AgentConfig
    from agent_panel import AgentPersonaDialog

    panel = _agent_panel()
    original = copy.deepcopy(panel.config)

    try:
        dialog = AgentPersonaDialog(AgentConfig(display_name='订单审查员',
                                                role='负责订单与配置一致性核查',
                                                rules='没有的字段留空\n结论必须给证据'))
        name, role, rules, logo = dialog.values()
        check(name == '订单审查员', '对话框回填名字', name)
        check(role.startswith('负责订单'), '对话框回填角色', role)
        check(rules.count('\n') == 1, '对话框回填规则（多行）', rules)
        check(logo == '', '头像默认留空（用内置标识）')
        dialog.deleteLater()

        # 面板按配置显示名字与启动横幅
        panel.config = AgentConfig(display_name='订单审查员',
                                   role='负责订单与配置一致性核查',
                                   rules='没有的字段留空')
        payload = panel._persona_payload()
        check(payload['name'] == '订单审查员', '身份 payload 带名字', str(payload))
        check(payload['role'].startswith('负责订单'), '身份 payload 带角色')
        check(payload['logo'] == '', '没配头像时 logo 为空（网页用内置 SVG）')
        panel._update_status()
        check(panel.status_label.text().startswith('订单审查员'), '状态栏用配置的名字',
              panel.status_label.text())
        panel._banner()
        check(any('订单审查员' in (m.get('text') or '') for m in panel._messages),
              '启动横幅显示名字')

        # 名字为空时回落 MiniAgent；规则行数统计正确
        panel.config = AgentConfig(display_name='  ', role='', rules='')
        check(panel._agent_name() == 'MiniAgent', '空名字回落 MiniAgent', panel._agent_name())
        panel.config = AgentConfig(rules='a\nb\nc')
        check(panel._persona_payload()['name'] == 'MiniAgent', '默认名字是 MiniAgent')
    finally:
        panel.config = original
        panel._update_status()


def main():
    print('=' * 70)
    print('GUI 面板层自检（gui/panels/）')
    print('=' * 70)

    app = QApplication.instance() or QApplication([])

    case_modules()
    case_step_flow()
    case_config_edit()
    case_agent_status()
    case_agent_composer()
    case_agent_persona()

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
