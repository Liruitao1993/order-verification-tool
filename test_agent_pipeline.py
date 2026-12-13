#!/usr/bin/env -S python
# -*- coding: utf-8 -*-

"""
自检：Agent 核查流水线（直连 / agent 循环）

全程打桩，不调模型、不联网：

- 直连路径（默认 use_agent=False）：order_extract / config_extract / verify_fields 各调用一次，
  不构造 Harness、不进 agent 循环；
- use_agent=True：抽取步骤仍然直连，只有步骤4 交给 _run_agent（verification_reviewer）复核；
- 工具返回 {'error': ...} 时判该步失败并给出可读错误；
- 系统提示词里的工具清单跟着技能白名单走；
- 默认技能是全工具白名单的 order_config_audit，坏技能名回落到默认。

用法：
    python test_agent_pipeline.py
"""

import asyncio
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import agent_bridge  # noqa: E402
import agent_config  # noqa: E402
import agent_verification  # noqa: E402
from agent_api import build_system_prompt  # noqa: E402

FAILED = []
PASSED = 0

ORDER_FIELDS = {
    '1.序号': '1',
    '2.产品名称': 'LME3960单相双模模块',
    '3.产品硬件信息': 'LME3960B-DSX-01',
    '4.产品软件信息': 'LDSX_3960B_X.bin',
    '5.版本信息': 'V0001-210425',
    '6.厂商代码': 'LH',
    '7.芯片代码': 'LH',
    '8.网省信息': '云南',
    '9.是否南网订单': '是',
    '10.备注': '网省设置：云南（64）',
}

CONFIG_FIELDS = {
    '1.序号': '1',
    '2.产品名称': 'LME3960单相双模模块',
    '3.产品硬件信息': 'LME3960B-DSX-01',
    '4.产品软件信息': 'LDSX_3960B_X.bin',
    '5.版本信息': 'V0001-210425',
    '6.厂商代码': 'LH',
    '7.芯片代码': 'LH',
    '8.网省信息': '云南',
    '9.是否南网订单': '是',
    '10.备注': '网省设置：云南（64）',
}

VERIFY_RESULT = {
    '1.序号': {'是否匹配': '是'},
    '10.总体结论': '匹配成功',
    '11.不匹配项': [],
}

ORDER_HTML = (
    '<html><body>'
    '<table><tr><td>产品名称</td><td>LME3960单相双模模块</td></tr></table>'
    '<div>产品软件-备注</div><pre>网省设置：云南（64）</pre>'
    '</body></html>'
)

CONFIG_TEXT = (
    '生产测试架配置参数\n'
    '信息条目[02]：外部厂商代码 LH\n'
    '信息条目[03]：外部芯片代码 LH\n'
    '信息条目[04]：外部版本日期 21-04-25\n'
    '信息条目[05]：外部版本号 0001\n'
)


class FakeAI:
    """假模型：按内容类型返回固定结构，不发任何请求"""

    def __init__(self):
        self.calls = []

    def analyze_order_content(self, content, content_type='text', prompt='', model='', **kwargs):
        self.calls.append((content_type, model))
        if content_type == 'html':
            return dict(ORDER_FIELDS)
        if str(content).startswith('订单关键信息'):
            return dict(VERIFY_RESULT)
        return dict(CONFIG_FIELDS)


def check(condition, name, detail=''):
    global PASSED
    if condition:
        PASSED += 1
        print(f'  ✅ {name}')
    else:
        FAILED.append(name)
        print(f'  ❌ {name}' + (f'   （{detail}）' if detail else ''))


class Patched:
    """打桩上下文：假模型 + 工具调用计数 + Harness/agent 循环哨兵"""

    def __init__(self, order_error: str = ''):
        self.order_error = order_error
        self.counts = {'order_extract': 0, 'config_extract': 0, 'verify_fields': 0}
        self.harness_calls = 0
        self.agent_calls = []
        self.steps = []
        self.logs = []
        self._originals = {}

    def _wrap(self, name):
        original = getattr(agent_bridge, name)

        def wrapper(*args, **kwargs):
            self.counts[name] += 1
            if name == 'order_extract' and self.order_error:
                return json.dumps({'error': self.order_error}, ensure_ascii=False)
            return original(*args, **kwargs)

        return wrapper

    def __enter__(self):
        self._originals = {
            name: getattr(agent_bridge, name)
            for name in ('order_extract', 'config_extract', 'verify_fields', '_make_ai')
        }
        self._originals['build_harness'] = agent_verification.build_harness
        self._originals['_run_agent'] = agent_verification._run_agent

        for name in ('order_extract', 'config_extract', 'verify_fields'):
            setattr(agent_bridge, name, self._wrap(name))
        agent_bridge._make_ai = lambda cfg: FakeAI()

        def _no_harness(*args, **kwargs):
            self.harness_calls += 1
            raise AssertionError('直连路径不应构造 Harness')

        agent_verification.build_harness = _no_harness

        async def _fake_agent(skill, task, config, on_event=None, policy='readonly'):
            self.agent_calls.append(skill)
            if skill == 'order_html_extractor':
                return json.dumps(ORDER_FIELDS, ensure_ascii=False)
            if skill == 'config_extractor':
                return json.dumps(CONFIG_FIELDS, ensure_ascii=False)
            return json.dumps(VERIFY_RESULT, ensure_ascii=False)

        agent_verification._run_agent = _fake_agent
        return self

    def __exit__(self, *exc_info):
        for name, original in self._originals.items():
            if name in ('build_harness', '_run_agent'):
                setattr(agent_verification, name, original)
            else:
                setattr(agent_bridge, name, original)
        return False

    def on_log(self, message):
        self.logs.append(message)

    def on_step(self, number, status, model=''):
        self.steps.append((number, status))


def make_config(workspace: str) -> agent_config.AgentConfig:
    return agent_config.AgentConfig(
        enabled=True,
        model_ref='config:test',
        policy='readonly',
        skill='order_config_audit',
        workspace=workspace,
    )


def run_pipeline(config, patched, **kwargs):
    return asyncio.run(agent_verification.run_pipeline(
        order_html=ORDER_HTML,
        config_text=CONFIG_TEXT,
        order_number='SCXQ202600001',
        agent_config=config,
        on_log=patched.on_log,
        on_step=patched.on_step,
        **kwargs,
    ))


def case_direct(workspace):
    print('\n[1] 直连路径（默认）：三个工具各一次，不构造 Harness')
    with Patched() as patched:
        result = run_pipeline(make_config(workspace), patched)

    check(patched.counts == {'order_extract': 1, 'config_extract': 1, 'verify_fields': 1},
          'order_extract / config_extract / verify_fields 各调用一次', str(patched.counts))
    check(patched.harness_calls == 0, '未构造 Harness', str(patched.harness_calls))
    check(not patched.agent_calls, '未进入 agent 循环', str(patched.agent_calls))
    check(result['success'] is True, '流水线成功', str(result.get('error')))

    order_info = result.get('order_info') or {}
    config_info = result.get('config_info') or {}
    verify_info = result.get('verification_result') or {}
    check(len(order_info) == 10, '订单侧 10 个标准字段', str(len(order_info)))
    check(len(config_info) == 10, '配置侧 10 个标准字段', str(len(config_info)))
    check(order_info.get('芯片代码') == 'LH' and config_info.get('芯片代码') == 'LH',
          '字段值来自模型输出', str(order_info.get('芯片代码')))
    check('10.总体结论' in verify_info, '结论含总体结论', str(list(verify_info))[:60])

    html_path = result.get('html_path') or ''
    check(bool(html_path) and os.path.isfile(os.path.join(workspace, html_path)),
          '订单 HTML 已落盘', html_path)
    check(any('落盘' in line for line in patched.logs), '日志写出了落盘路径')
    check([s for s in patched.steps if s == (2, 'success')] and
          [s for s in patched.steps if s == (3, 'success')] and
          [s for s in patched.steps if s == (4, 'success')],
          '步骤 2/3/4 都回报成功', str(patched.steps))


def case_direct_user_override(workspace):
    print('\n[2] 直连路径：用户指定的序号/产品名称优先')
    with Patched() as patched:
        result = run_pipeline(make_config(workspace), patched,
                              user_serial='2', user_name='手工指定名称')
    order_info = result.get('order_info') or {}
    check(order_info.get('序号') == '2', '序号被用户值覆盖', str(order_info.get('序号')))
    check(order_info.get('产品名称') == '手工指定名称', '产品名称被用户值覆盖',
          str(order_info.get('产品名称')))


def case_direct_error(workspace):
    print('\n[3] 直连路径：工具返回 error 时判该步失败')
    with Patched(order_error='模型没有返回可解析的 JSON') as patched:
        result = run_pipeline(make_config(workspace), patched)

    check(result['success'] is False, '整体判失败')
    check('步骤2失败' in result['error'] and '模型没有返回可解析的 JSON' in result['error'],
          '错误信息可读', result['error'])
    check((2, 'error') in patched.steps, '步骤2 回报 error', str(patched.steps))
    check(patched.counts['verify_fields'] == 0, '失败后不再往下跑步骤4',
          str(patched.counts))


def case_agent_branch(workspace):
    print('\n[4] use_agent=True：抽取仍直连，只有步骤4 交给 agent')
    with Patched() as patched:
        result = run_pipeline(make_config(workspace), patched, use_agent=True)

    check(patched.agent_calls == ['verification_reviewer'],
          '只有步骤4 走 _run_agent', str(patched.agent_calls))
    check(patched.counts == {'order_extract': 1, 'config_extract': 1, 'verify_fields': 0},
          '抽取步骤始终直连，比对不调 verify_fields', str(patched.counts))
    check(result['success'] is True, 'agent 复核分支成功', str(result.get('error')))
    verify_info = result.get('verification_result') or {}
    check('10.总体结论' in verify_info, '结论结构一致', str(list(verify_info))[:60])


def case_prompt_matches_skill():
    print('\n[5] 系统提示词跟着技能白名单走')
    catalog = {name for name, _ in agent_bridge.TOOL_CATALOG}
    full = build_system_prompt(catalog)
    check(all(f'- {name}(' in full for name in catalog),
          '全工具技能列出全部工具', str(sorted(catalog))[:80])
    check('标准核查流程' in full and 'verify_fields' in full, '标准核查流程包含比对步骤')

    limited = build_system_prompt({'config_extract', 'config_key_info', 'list_files', 'read_file'})
    leaked = [name for name in ('crawl_order', 'order_extract', 'verify_fields', 'run_command')
              if name in limited]
    check(not leaked, '受限技能不出现不可用工具名', str(leaked))
    check('标准核查流程：config_extract。' in limited, '流程只写可见步骤', limited[-40:])

    if agent_config.is_available():
        from agent_api import build_harness
        restricted = build_harness(config=agent_config.load_config(), skill='config_extractor')
        leaked_live = [name for name in ('crawl_order', 'order_extract', 'verify_fields')
                       if name in restricted.system_prompt]
        check(not leaked_live, 'config_extractor 技能的 Harness 提示词不含不可用工具',
              str(leaked_live))
        audit = build_harness(config=agent_config.load_config(), skill='order_config_audit')
        check('crawl_order' in audit.system_prompt, 'order_config_audit 技能的提示词含 crawl_order')
    else:
        print('  ℹ️  MiniAgent 不可用，跳过 Harness 提示词检查')


def case_default_skill():
    print('\n[6] 默认技能')
    check(agent_config.DEFAULT_SKILL == 'order_config_audit', '默认技能为 order_config_audit',
          agent_config.DEFAULT_SKILL)
    check(agent_config.skill_exists(agent_config.DEFAULT_SKILL), '默认技能存在')

    path = os.path.join(tempfile.gettempdir(), 'agent_config_pipeline_test.json')
    try:
        agent_config.save_config(agent_config.AgentConfig(skill='no_such_skill'), path)
        loaded = agent_config.load_config(path)
        check(loaded.skill == agent_config.DEFAULT_SKILL, '坏技能名回落到默认技能', loaded.skill)
    finally:
        if os.path.exists(path):
            os.remove(path)


def main():
    print('=' * 70)
    print('Agent 核查流水线自检（打桩，不调模型）')
    print('=' * 70)

    workspace = tempfile.mkdtemp(prefix='agent_pipeline_')
    try:
        case_direct(workspace)
        case_direct_user_override(workspace)
        case_direct_error(workspace)
        case_agent_branch(workspace)
        case_prompt_matches_skill()
        case_default_skill()
    finally:
        shutil.rmtree(workspace, ignore_errors=True)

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
