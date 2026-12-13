#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Agent 命令行入口

用法示例：
    python agent_cli.py --list-skills
    python agent_cli.py --task "用 order_html_extractor 抽取 普通订单_SCXQ202609332_detail.html"
    python agent_cli.py --task "..." --skill order_html_extractor --policy readonly --stream
    python agent_cli.py --task "..." --session %LOCALAPPDATA%\\订单审核工具\\agent\\sessions\\x.jsonl
    python agent_cli.py --set-model config:c3e8400e
    python agent_cli.py --show-config

设计原则：
- 默认 policy=readonly（只读），避免 agent 在无人看守时改文件；要写文件需显式 --policy confirm/trusted；
- 失败退出码非 0，方便脚本判断。
"""

import argparse
import json
import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from agent_config import (  # noqa: E402
    AgentConfig,
    is_available,
    load_config,
    resolve_model,
    save_config,
    unavailable_reason,
)


def _print_header(config: AgentConfig, policy: str = '', skill: str = ''):
    info = resolve_model(config) if config.model_ref or True else {}
    print(f"模型      : {info.get('model', '<未配置>')}  ({info.get('label', '')})")
    # 命令行显式传的 policy/skill 优先，这里要显示实际生效值而不是配置文件里的值
    print(f"策略      : {policy or config.policy}")
    print(f"技能      : {skill or config.skill or '<无>'}")
    print(f"最大步数  : {config.max_iterations}")
    print(f"工作目录  : {config.workspace}")
    print(f"MCP 服务  : {len(config.mcp_servers)} 个")


def cmd_list_skills():
    from agent_api import list_skills
    names = list_skills()
    if not names:
        print('（skills/ 下没有可用技能）')
        return 0
    for name in names:
        print(name)
    return 0


def cmd_show_config():
    config = load_config()
    _print_header(config)
    print('\n完整配置：')
    print(json.dumps(config.to_dict(), ensure_ascii=False, indent=2))
    if not is_available():
        print(f'\n⚠️ MiniAgent 不可用：{unavailable_reason()}')
    return 0


def cmd_set(key, value):
    config = load_config()
    if key == 'model':
        config.model_ref = value
    elif key == 'policy':
        if value not in ('readonly', 'confirm', 'trusted'):
            print('policy 只能是 readonly / confirm / trusted')
            return 2
        config.policy = value
    elif key == 'skill':
        config.skill = value
    elif key == 'max-iterations':
        config.max_iterations = int(value)
    elif key == 'workspace':
        config.workspace = value
    elif key == 'enabled':
        config.enabled = value.lower() in ('1', 'true', 'yes', 'on')
    else:
        print(f'未知配置项：{key}')
        return 2

    if not save_config(config):
        return 1
    print(f'已保存：{key} = {value}')
    return 0


def cmd_run(args):
    if not is_available():
        print('❌ MiniAgent 不可用：' + unavailable_reason())
        print('安装：python -m pip install "miniagent[credentials,mcp] @ git+https://github.com/ZhuLinsen/MiniAgent.git"')
        return 2

    from agent_api import new_session_path, run_agent

    config = load_config()
    session_path = args.session or (new_session_path('cli') if args.session_file else None)

    print('=' * 60)
    print(f'任务：{args.task}')
    _print_header(config, args.policy or '', args.skill or '')
    if session_path:
        print(f'会话      : {session_path}')
    print('=' * 60)

    def on_delta(text: str):
        sys.stdout.write(text)
        sys.stdout.flush()

    result = run_agent(
        args.task,
        config=config,
        session_path=session_path,
        skill=args.skill,
        policy=args.policy,
        max_iterations=args.max_steps,
        stream=on_delta if args.stream else None,
    )

    if args.stream:
        print()
    print('\n' + '=' * 60)
    if result['success']:
        print('✅ 完成')
        if not args.stream:
            print(result['output'])
        if result.get('usage'):
            print(f"用量：{result['usage']}")
        return 0

    print('❌ 失败：' + result.get('error', ''))
    return 1


def main(argv=None):
    parser = argparse.ArgumentParser(description='订单审核工具的 Agent 命令行')
    parser.add_argument('--task', help='交给 agent 的任务描述')
    parser.add_argument('--skill', help='技能名（skills/ 下的目录名）')
    parser.add_argument('--policy', choices=('readonly', 'confirm', 'trusted'), help='权限策略')
    parser.add_argument('--session', help='会话 JSONL 路径（续跑用）')
    parser.add_argument('--session-file', action='store_true', help='自动在 agent 目录下新建会话文件')
    parser.add_argument('--max-steps', type=int, help='最大步数')
    parser.add_argument('--stream', action='store_true', help='流式输出')
    parser.add_argument('--list-skills', action='store_true', help='列出可用技能')
    parser.add_argument('--show-config', action='store_true', help='显示当前 agent 配置')
    parser.add_argument('--set-model', help='设置模型，如 config:c3e8400e')
    parser.add_argument('--set-policy', help='设置策略 readonly/confirm/trusted')
    parser.add_argument('--set-skill', help='设置默认技能')
    parser.add_argument('--set-max-iterations', help='设置最大步数')
    args = parser.parse_args(argv)

    if args.list_skills:
        return cmd_list_skills()
    if args.show_config:
        return cmd_show_config()
    if args.set_model:
        return cmd_set('model', args.set_model)
    if args.set_policy:
        return cmd_set('policy', args.set_policy)
    if args.set_skill:
        return cmd_set('skill', args.set_skill)
    if args.set_max_iterations:
        return cmd_set('max-iterations', args.set_max_iterations)
    if args.task:
        return cmd_run(args)

    parser.print_help()
    return 0


if __name__ == '__main__':
    sys.exit(main())
