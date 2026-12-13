#!/usr/bin/env -S python
# -*- coding: utf-8 -*-

"""
自检：Agent 集成层（配置 / 工具 / 技能 / 依赖状态）

默认只用离线用例（不调模型、不依赖 MiniAgent）；
加 --live 才会真的调模型跑 order_extract，并尝试构造 Harness。

用法：
    python test_agent_bridge.py
    python test_agent_bridge.py --live --html 普通订单_SCXQ202609332_detail.html
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import agent_bridge
import agent_config
from agent_api import AgentUnavailable, ensure_available, list_skills, skill_path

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


def case_dependency():
    print('\n[1] 依赖状态')
    available = agent_config.is_available()
    if available:
        print('  ℹ️  MiniAgent 可用')
    else:
        print(f'  ℹ️  MiniAgent 不可用：{agent_config.unavailable_reason()}')
    check(isinstance(available, bool), '可用性可查询（不作为失败项）')


def case_config_roundtrip():
    print('\n[2] 配置读写')
    import tempfile

    path = os.path.join(tempfile.gettempdir(), 'agent_config_test.json')
    config = agent_config.AgentConfig(enabled=True, model_ref='config:test123', policy='readonly', skill='order_html_extractor')
    check(agent_config.save_config(config, path), '保存成功')
    loaded = agent_config.load_config(path)
    check(loaded.model_ref == 'config:test123', '模型引用回读一致', loaded.model_ref)
    check(loaded.policy == 'readonly', '策略回读一致', loaded.policy)
    check(loaded.enabled is True, '开关回读一致')

    bad = agent_config.AgentConfig(policy='whatever')
    agent_config.save_config(bad, path)
    check(agent_config.load_config(path).policy == 'confirm', '非法策略回退为 confirm')

    with open(path, 'w', encoding='utf-8') as handle:
        handle.write('{ not json')
    check(agent_config.load_config(path).policy == 'confirm', '损坏文件回退默认值')

    os.remove(path)
    check(not os.path.exists(path), '临时配置文件已清理')


def case_model_resolve():
    print('\n[3] 模型解析')
    config = agent_config.load_config()
    info = agent_config.resolve_model(config)
    check(bool(info.get('model')), '解析出模型字符串', str(info.get('model')))
    check(':' in info['model'], '模型字符串带 provider 前缀', info['model'])
    check(bool(info.get('base_url')), '解析出 base_url', info.get('base_url', ''))
    check(bool(info.get('api_key')), '解析出 api_key（不打屏）')
    providers = info.get('providers') or {}
    check(info['provider'] in providers, '自动生成 provider 定义', str(list(providers)))

    runtime = agent_config.prepare_runtime(config)
    check(os.environ.get('MINIAGENT_HOME', '').endswith('agent'), 'MINIAGENT_HOME 已重定向', os.environ.get('MINIAGENT_HOME', ''))
    check(bool(runtime.get('model')), 'prepare_runtime 返回模型信息')


def case_skills():
    print('\n[4] 技能')
    names = list_skills()
    check('order_html_extractor' in names, 'order_html_extractor 已注册', str(names))
    path = skill_path('order_html_extractor')
    check(path is not None and os.path.isfile(os.path.join(path, 'SKILL.md')), 'SKILL.md 存在', str(path))

    if agent_config.is_available():
        from miniagent.skills import read_skill
        skill = read_skill(path)
        check(skill.name == 'order_html_extractor', 'frontmatter name 解析正确', skill.name)
        check(bool(skill.prompt) and len(skill.prompt) > 200, 'prompt 正文非空', str(len(skill.prompt or '')))
        check(skill.max_iterations == 12, 'max-iterations 解析正确', str(skill.max_iterations))
    else:
        print('  ℹ️  MiniAgent 不可用，跳过 read_skill 解析')


def case_tool_guards():
    print('\n[5] 工具路径与错误处理')
    workspace = os.getcwd()
    try:
        agent_bridge._resolve_path(workspace, '../outside.txt')
        check(False, '越过工作目录应被拒绝')
    except ValueError:
        check(True, '越过工作目录被拒绝')

    resolved = agent_bridge._resolve_path(workspace, 'README.md')
    check(os.path.isabs(resolved) and resolved.startswith(os.path.abspath(workspace)), '正常路径解析到工作目录内')

    missing = json.loads(agent_bridge.order_extract(workspace, 'no_such_file.html'))
    check('error' in missing, '文件不存在时返回错误 JSON', str(missing)[:60])

    bad_json = json.loads(agent_bridge.verify_fields('{not json', '{}'))
    check('error' in bad_json, '非法 JSON 被捕获', str(bad_json)[:60])

    empty = json.loads(agent_bridge.config_extract('   '))
    check('error' in empty, '空配置文本被拒绝', str(empty)[:60])

    # 配置侧已改为「按路径读文件」：schema 必须暴露 config_path，
    # 且缺少参数/文件不存在都要给出可读错误（不触发模型调用）
    props = agent_bridge.CONFIG_EXTRACT_SCHEMA['properties']
    check('config_path' in props, 'config_extract 支持 config_path 参数', str(list(props)))
    missing_cfg = json.loads(agent_bridge.config_extract_file(workspace, 'no_such_config.txt'))
    check('error' in missing_cfg, '配置文件不存在时返回错误 JSON', str(missing_cfg)[:60])
    no_arg = json.loads(agent_bridge._accept_config_args(workspace, {}))
    check('error' in no_arg, '缺少配置参数时返回错误 JSON', str(no_arg)[:60])


def case_api_guard():
    print('\n[6] Python API 行为')
    try:
        ensure_available()
        print('  ℹ️  MiniAgent 可用，跳过不可用路径检查')
        check(True, '依赖可用')
    except AgentUnavailable as exc:
        check('MiniAgent' in str(exc), '依赖缺失时抛出可读错误', str(exc)[:60])


def case_live(html_path):
    print(f'\n[7] 真实调用：order_extract({html_path})')
    workspace = os.getcwd()
    raw = agent_bridge.order_extract(workspace, html_path)
    data = json.loads(raw)
    if 'error' in data:
        check(False, 'order_extract 成功返回', str(data)[:120])
        return
    products = data.get('products') or []
    check(len(products) >= 1, '抽到产品', str(len(products)))
    first = products[0]
    check('芯片代码' in first, '包含 10 字段契约', str(list(first)[:4]))
    print(f"     芯片代码={first.get('芯片代码')!r} 厂商代码={first.get('厂商代码')!r}")
    print(f"     网省信息={first.get('网省信息')!r} 是否南网={first.get('是否南网订单')!r}")
    print(f"     兜底说明={data.get('fallback_notes')}")


def case_live_harness():
    print('\n[8] Harness 构造')
    if not agent_config.is_available():
        print('  ℹ️  MiniAgent 不可用，跳过')
        return
    from agent_api import build_harness
    try:
        app = build_harness()
        check(True, 'build_harness 成功', type(app).__name__)
        check('order-review-tools' in app.plugins, '订单核查工具插件已挂载', str(list(app.plugins)))
        check(app.skill is not None, '技能已应用', getattr(app.skill, 'name', 'None'))
    except Exception as exc:  # noqa: BLE001
        check(False, 'build_harness 成功', f'{type(exc).__name__}: {exc}')


def case_file_tools():
    print('\n[10] 文件类工具（列目录 / 读文件 / 搜索 / 找订单）')
    workspace = os.getcwd()

    listing = json.loads(agent_bridge.list_files(workspace, '.', '*.md', False, 50))
    check(listing.get('count', 0) >= 1, 'list_files 列出工作目录文件', str(listing.get('count')))
    check(all(not item['path'].startswith(('.git/', 'logs/')) for item in listing['files']),
          'list_files 跳过依赖/日志目录')

    missing = json.loads(agent_bridge.list_files(workspace, 'no_such_dir'))
    check('error' in missing, 'list_files 路径不存在时报错', str(missing)[:60])

    reading = json.loads(agent_bridge.read_file(workspace, 'AGENTS.md', 1, 3))
    check(reading.get('total_lines', 0) > 3, 'read_file 返回总行数', str(reading.get('total_lines')))
    check(reading.get('range') == '1-3' and reading['content'].count('\n') == 2,
          'read_file 按 offset/limit 切片', str(reading.get('range')))
    check(reading.get('next_offset') == 4, 'read_file 给续读偏移', str(reading.get('next_offset')))

    out_of_range = json.loads(agent_bridge.read_file(workspace, 'AGENTS.md', 99999, 5))
    check('起始行超过' in json.dumps(out_of_range, ensure_ascii=False), 'read_file 越界行号有提示')

    # 大文件保护：单行超长要截断，整体输出要限长，否则单轮就撑爆上下文预算
    import tempfile
    big_dir = tempfile.mkdtemp(prefix='big_line_')
    big_file = os.path.join(big_dir, 'big.json')
    with open(big_file, 'w', encoding='utf-8') as handle:
        handle.write('{"k": "' + 'x' * 300000 + '"}\n')
    big = json.loads(agent_bridge.read_file(big_dir, 'big.json', 1, 5))
    check(len(big['content']) < 2000, 'read_file 单行超长被截断', str(len(big['content'])))
    check('已截断' in big['content'], 'read_file 截断处有提示')

    long_text = 'y' * 50000
    limited = agent_bridge._limit_output(long_text)
    check(len(limited) < 9000 and '输出已截断' in limited, '_limit_output 截断超长工具输出',
          str(len(limited)))
    check(agent_bridge._limit_output('短文本') == '短文本', '短输出原样返回')

    hits = json.loads(agent_bridge.grep_files(workspace, 'order_extract', '.', '*.md', 20))
    check(hits.get('count', 0) >= 1, 'grep_files 搜索到关键字', str(hits.get('count')))
    check(all('line' in item and 'file' in item for item in hits['matches']), 'grep_files 带文件与行号')

    no_hit = json.loads(agent_bridge.grep_files(workspace, 'zzz_not_exist_zzz', '.', '*.md', 5))
    check(no_hit.get('count') == 0, 'grep_files 无命中返回 0')

    orders = json.loads(agent_bridge.list_orders(workspace))
    check(orders.get('count', 0) >= 1, 'list_orders 找到订单文件', str(orders.get('count'))[:60])
    filtered = json.loads(agent_bridge.list_orders(workspace, 'SCXQ202609332'))
    check(filtered['count'] >= 1 and all('SCXQ202609332' in item['path'] for item in filtered['orders']),
          'list_orders 按订单号过滤', str(filtered['count']))


def case_plugin_tools():
    print('\n[11] 插件工具清单')
    if not agent_config.is_available():
        print('  ℹ️  MiniAgent 不可用，跳过')
        return
    import asyncio

    from agent_api import build_harness
    try:
        app = build_harness()

        async def _inspect():
            # 插件在 Harness 进入上下文时才注册工具
            async with app:
                return {name: tool.access for name, tool in app.registry.tools.items()}

        tools = asyncio.run(_inspect())
        expected = {'order_extract', 'config_extract', 'config_key_info', 'verify_fields',
                    'list_files', 'read_file', 'grep_files', 'list_orders',
                    'recent_audits', 'service_health', 'crawl_order', 'extract_archive',
                    'show_result', 'update_skill'}
        check(expected <= set(tools), f'插件注册了 {len(tools)} 个工具', f'{sorted(tools)}')
        check(all(tools.get(name) == 'read' for name in
                  {'list_files', 'read_file', 'grep_files', 'list_orders',
                   'recent_audits', 'service_health'} & set(tools)),
              '文件/查询类工具均为只读', str(tools))
        called = {'crawl_order', 'update_skill'} & set(tools)
        check(all(tools.get(name) != 'read' for name in called),
              '抓取与写技能工具不是只读（需要 confirm/trusted）',
              str({n: tools.get(n) for n in called}))
        # 面板 /tools 显示的是 TOOL_CATALOG，必须与真正注册的一致
        catalog = {name for name, _ in agent_bridge.TOOL_CATALOG}
        check(catalog == set(tools), 'TOOL_CATALOG 与注册表一致',
              f'清单 {sorted(catalog)} vs 注册 {sorted(tools)}')
    except Exception as exc:  # noqa: BLE001
        check(False, '插件工具清单', f'{type(exc).__name__}: {exc}')


def case_memory_and_skill():
    print('\n[12] 审计记忆 / 技能自改 / 爬虫工具')
    import shutil
    import tempfile

    import agent_memory

    workspace = tempfile.mkdtemp(prefix='agent_mem_')
    try:
        agent_memory.record_audit(workspace, 'SCXQ202609332', {
            '10.总体结论': '匹配成功',
            '11.不匹配项': [],
        }, mode='agent')
        agent_memory.record_audit(workspace, 'SCXQ202600001', {
            '10.总体结论': '匹配失败',
            '11.不匹配项': ['2.产品名称', '7.芯片代码'],
        }, mode='normal')

        records = agent_memory.read_audits(workspace, 5)
        check(len(records) == 2, '审计历史写入并回读', str(len(records)))
        check(records[0]['order_number'] == 'SCXQ202600001', '最新的记录在前',
              records[0]['order_number'])
        check(records[0]['conclusion'] == '匹配失败' and len(records[0]['mismatches']) == 2,
              '结论与不匹配项解析正确', str(records[0]))

        filtered = agent_memory.read_audits(workspace, 5, 'SCXQ202609332')
        check(len(filtered) == 1, '可按订单号过滤', str(len(filtered)))

        payload = json.loads(agent_bridge.recent_audits(workspace, 5))
        check(payload['count'] == 2, 'recent_audits 工具可读历史', str(payload['count']))

        empty = json.loads(agent_bridge.recent_audits(os.path.join(workspace, 'none'), 5))
        check(empty['count'] == 0 and 'hint' in empty, '无历史时给出提示')
    finally:
        shutil.rmtree(workspace, ignore_errors=True)

    # 技能自改：在临时 skills 目录里做，别动真仓库
    skills_root = tempfile.mkdtemp(prefix='agent_skills_')
    try:
        skill_dir = os.path.join(skills_root, 'order_html_extractor')
        os.makedirs(skill_dir)
        original = '---\nname: order_html_extractor\n---\n\n正文规则\n'
        with open(os.path.join(skill_dir, 'SKILL.md'), 'w', encoding='utf-8') as handle:
            handle.write(original)

        appended = json.loads(agent_bridge.update_skill(
            'order_html_extractor', '芯片代码在电网市场页签里，别从型号推断',
            reason='订单 SCXQ202609332 曾把 LH 误当型号', skills_dir=skills_root))
        check(appended.get('ok') is True, 'append 写入成功', str(appended)[:80])
        with open(os.path.join(skill_dir, 'SKILL.md'), encoding='utf-8') as handle:
            body = handle.read()
        check('经验沉淀' in body and '别从型号推断' in body, '追加到经验沉淀小节')
        check(os.path.isfile(appended['backup']), '写入前已备份', appended.get('backup', '')[:40])

        bad_name = json.loads(agent_bridge.update_skill('../evil', 'x' * 20, skills_dir=skills_root))
        check('error' in bad_name, '拒绝路径穿越')

        missing = json.loads(agent_bridge.update_skill('no_such_skill', 'x' * 20, skills_dir=skills_root))
        check('error' in missing, '技能不存在时报错')

        short = json.loads(agent_bridge.update_skill(
            'order_html_extractor', '太短', skills_dir=skills_root))
        check('error' in short, '内容过短被拒绝')

        no_yaml = json.loads(agent_bridge.update_skill(
            'order_html_extractor', 'x' * 20, mode='replace', skills_dir=skills_root))
        check('error' in no_yaml, 'replace 必须保留 frontmatter')
    finally:
        shutil.rmtree(skills_root, ignore_errors=True)

    # 爬虫服务没起时必须给可读错误，而不是抛异常
    down = json.loads(asyncio_run(agent_bridge.crawl_order(
        os.getcwd(), 'SCXQ202609332', 'http://127.0.0.1:9')) )
    check('error' in down, '服务不可用时返回错误 JSON', str(down)[:70])
    health = json.loads(agent_bridge.service_health('http://127.0.0.1:9'))
    check(health.get('healthy') is False and 'hint' in health, 'service_health 报告不可用')


def asyncio_run(coroutine):
    import asyncio
    return asyncio.run(coroutine)


def case_prompt_parity():
    print('\n[13] 核对原则一致性（普通模式 vs agent 工具）')
    from gui.config import ConfigManager

    ini_prompt = agent_bridge._read_ini().get('PROMPTS', 'verification_prompt', fallback='')
    gui_prompt = ConfigManager().get_verification_prompt()
    check(bool(ini_prompt), 'config.ini 里有核对提示词', str(len(ini_prompt)))
    check(ini_prompt == gui_prompt, 'agent 的 verify_fields 与普通模式用同一份核对提示词',
          f'{len(ini_prompt)} vs {len(gui_prompt)}')

    order_prompt = agent_bridge._read_ini().get('PROMPTS', 'order_html_prompt', fallback='')
    config_prompt = agent_bridge._read_ini().get('PROMPTS', 'config_prompt', fallback='')
    manager = ConfigManager()
    check(order_prompt == manager.get_order_html_prompt(), '订单抽取提示词同源')
    check(config_prompt == manager.get_config_prompt(), '配置抽取提示词同源')
    check('白名单开关' in gui_prompt, '核对提示词含「白名单开关」规则',
          str(gui_prompt.find('白名单开关')))


def case_verify_normalize():
    print('\n[14] 步骤4 结论结构归一')
    from agent_verification import _find_verify_dict

    flat = {'1.序号': {'是否匹配': '是'}, '10.总体结论': '匹配成功'}
    check(_find_verify_dict(flat) is flat, '顶层就有总体结论时原样返回')

    wrapped = {'核对结果': flat}
    check(_find_verify_dict(wrapped) is flat, '包了一层也能取到结论', str(list(wrapped)))

    listed = {'data': [{'9.是否南网订单': {}}, {'10.总体结论': '匹配失败'}]}
    check(_find_verify_dict(listed) is not None, '列表里也能找到结论')

    check(_find_verify_dict({'无关': 1}) is None, '没有结论字段时返回 None')


def case_config_tools():
    print('\n[15] 配置关键段 / 派生字段（交互式 agent 走这两条）')
    import shutil
    import tempfile

    workspace = tempfile.mkdtemp(prefix='agent_cfg_')
    try:
        text = (
            '生产测试架配置参数\n'
            '信息条目[02]：外部厂商代码 LH\n'
            '信息条目[03]：外部芯片代码 LH\n'
            '信息条目[04]：外部版本日期 21-04-25\n'
            '信息条目[05]：外部版本号 0001\n'
            + '\n'.join(f'填充行 {i}' for i in range(600))
        )
        config_path = os.path.join(workspace, 'config_X.txt')
        with open(config_path, 'w', encoding='utf-8') as handle:
            handle.write(text)

        # 1) 关键段：只回前 200 行 + 关键行，体积必须小
        payload = json.loads(agent_bridge.config_key_info(workspace, 'config_X.txt', 200))
        check(payload['total_lines'] > 600, 'config_key_info 报告总行数', str(payload['total_lines']))
        check(len(payload['head'].splitlines()) <= 200, 'config_key_info 只回前 200 行')
        check(any('外部版本日期' in line for line in payload['key_lines']),
              '关键行包含信息条目')
        check(len(json.dumps(payload, ensure_ascii=False)) < 20000,
              '关键段体积可控（远小于预算）',
              str(len(json.dumps(payload, ensure_ascii=False))))

        missing = json.loads(agent_bridge.config_key_info(workspace, 'nope.txt'))
        check('error' in missing, '关键段工具对缺失文件报错')

        # 2) 旁挂 meta：交互式 config_extract 靠它补产品名称/.bin/版本
        meta_path = os.path.join(workspace, 'config_X.meta.json')
        with open(meta_path, 'w', encoding='utf-8') as handle:
            json.dump({
                'bin_files': ['包/LME3960单相双模模块/LDSX_3960B_X.bin'],
                'archive_paths': ['包/LME3960单相双模模块/生产测试架配置参数.txt'],
            }, handle, ensure_ascii=False)
        meta = agent_bridge._sidecar_meta(config_path)
        check(meta.get('bin_files') and meta.get('archive_paths'), '旁挂 meta 可读出',
              str(meta)[:60])

        # 3) 用假模型验证派生：不真的调 API
        class FakeAI:
            def analyze_order_content(self, *args, **kwargs):
                return {'1.序号': '', '2.产品名称': 'LME3960_DSX_NW&DH_V1.002',
                        '4.产品软件信息': '程序总版本 017F',
                        '5.版本信息': '21-04-25 (0001); 21-04-25 (0001)'}

        original = agent_bridge._make_ai
        agent_bridge._make_ai = lambda cfg: FakeAI()
        try:
            out = json.loads(agent_bridge.config_extract_file(workspace, 'config_X.txt'))
        finally:
            agent_bridge._make_ai = original

        product = out['products'][0]
        check(product['产品名称'] == 'LME3960单相双模模块', '交互式抽取补出产品名称',
              product['产品名称'])
        check(product['产品软件信息'] == 'LDSX_3960B_X.bin', '补出 .bin 文件名',
              product['产品软件信息'])
        check(product['版本信息'] == 'V0001-210425', '补出版本信息', product['版本信息'])
        check(product['厂商代码'] == 'LH' and product['芯片代码'] == 'LH', '补出厂商/芯片代码')
        check(product['序号'] == '1', '序号补 1')
        check(out.get('derived_notes'), '派生说明随结果返回', str(out.get('derived_notes'))[:60])

        # 4) 落盘文件自带头部：压缩包信息写进正文，不依赖旁挂 meta
        from agent_verification import materialize_config

        member = '包/LME3960单相双模模块/生产测试架配置参数.txt'
        rel = materialize_config(
            text, workspace, 'HDR',
            bin_files=['包/LME3960单相双模模块/LDSX_3960B_HDR.bin'],
            archive_paths=[member], source_archive='包.rar', member=member,
            members=['包/LME3960单相双模模块/LDSX_3960B_HDR.bin', member])
        compact_path = os.path.join(workspace, rel)
        with open(compact_path, encoding='utf-8') as handle:
            compact = handle.read()

        check('源压缩包：包.rar' in compact, '头部写入源压缩包')
        check('第 2 层目录（= 产品名称）：LME3960单相双模模块' in compact, '头部写入产品目录')
        check('LDSX_3960B_HDR.bin' in compact, '头部写入 .bin 文件名')
        stripped = agent_bridge._strip_config_header(compact)
        check(len(stripped.splitlines()) <= 202, '正文只保留前 200 行（+截断提示）',
              str(len(stripped.splitlines())))
        check(stripped.startswith('生产测试架配置参数'), '去头部后是配置原文', stripped[:20])
        check(os.path.isfile(os.path.splitext(compact_path)[0] + '.full.txt'),
              '完整原文另存 .full.txt')
        parsed = agent_bridge._parse_config_header(compact)
        check(parsed['bin_files'] == ['LDSX_3960B_HDR.bin'], '从头部解析出 .bin',
              str(parsed['bin_files']))
        check(parsed['product_folder'] == 'LME3960单相双模模块', '从头部解析出产品目录',
              parsed['product_folder'])

        # 5) 删掉旁挂 meta 后，仍能靠头部补出产品名称与软件信息
        meta_file = os.path.splitext(compact_path)[0] + '.meta.json'
        if os.path.isfile(meta_file):
            os.remove(meta_file)
        agent_bridge._make_ai = lambda cfg: FakeAI()
        try:
            header_only = json.loads(agent_bridge.config_extract_file(workspace, rel))
        finally:
            agent_bridge._make_ai = original
        only = header_only['products'][0]
        check(only['产品名称'] == 'LME3960单相双模模块', '仅靠文件头部也能补产品名称',
              only['产品名称'])
        check(only['产品软件信息'] == 'LDSX_3960B_HDR.bin', '仅靠文件头部也能补 .bin',
              only['产品软件信息'])
    finally:
        shutil.rmtree(workspace, ignore_errors=True)


def case_model_list():
    print('\n[16] 供应商模型列表与上下文窗口')
    import model_config_manager as mcm

    check(mcm.guess_context_window('doubao-seed-2.0-mini') >= 131072, 'doubao 上下文可推断',
          str(mcm.guess_context_window('doubao-seed-2.0-mini')))
    check(mcm.guess_context_window('glm-4.6') >= 131072, 'glm 上下文可推断',
          str(mcm.guess_context_window('glm-4.6')))
    check(mcm.guess_context_window('some-unknown-model') == 0, '认不出时返回 0（不瞎猜）')

    bad = mcm.fetch_provider_models('', '')
    check(bad['ok'] is False and 'base_url' in bad['error'], '缺 base_url 时报错')

    down = mcm.fetch_provider_models('http://127.0.0.1:9/v1', 'x', timeout=3)
    check(down['ok'] is False and down['error'], '连不上时返回错误而不是抛异常',
          str(down['error'])[:50])

    config = mcm.ModelConfig(id='t1', name='n', provider='p', api_key='k',
                             base_url='u', model='m', context_window=262144)
    check(config.to_dict().get('context_window') == 262144, 'context_window 写入配置')
    empty = mcm.ModelConfig(id='t2', name='n', provider='p', api_key='k', base_url='u', model='m')
    check('context_window' not in empty.to_dict(), '未知时不写该字段（保持旧格式）')


def case_archive_and_ui():
    print('\n[17] 解压落盘工具 / 结果展示联动')
    import shutil
    import tempfile
    import zipfile

    workspace = tempfile.mkdtemp(prefix='agent_arc_')
    try:
        zip_path = os.path.join(workspace, 'SCXQ202600001软件包.zip')
        config_body = ('生产测试架配置参数\n'
                       '信息条目[02]：外部厂商代码 LH\n'
                       '信息条目[03]：外部芯片代码 LH\n'
                       '信息条目[04]：外部版本日期 21-04-25\n'
                       '信息条目[05]：外部版本号 0001\n')
        with zipfile.ZipFile(zip_path, 'w') as zf:
            zf.writestr('SCXQ202600001软件包/LME3960单相双模模块/生产测试架配置参数-单相.txt', config_body)
            zf.writestr('SCXQ202600001软件包/LME3960单相双模模块/LDSX_3960B_ARC.bin', b'\x00')
            zf.writestr('SCXQ202600001软件包/LME3960单相双模模块/说明.txt', 'readme')

        out = json.loads(agent_bridge.extract_archive(workspace, order_number='SCXQ202600001'))
        check(out.get('ok') is True, 'extract_archive 成功', str(out)[:80])
        check(out['product_folder'] == 'LME3960单相双模模块', '识别第 2 层目录',
              out.get('product_folder'))
        check(out['bin_files'] == ['LDSX_3960B_ARC.bin'], '识别包内 .bin', str(out['bin_files']))
        check(os.path.isfile(os.path.join(workspace, out['config_path'])), '配置已落盘')
        with open(os.path.join(workspace, out['config_path']), encoding='utf-8') as handle:
            landed = handle.read()
        check('第 2 层目录（= 产品名称）：LME3960单相双模模块' in landed, '落盘文件头部含产品目录')
        check('LDSX_3960B_ARC.bin' in landed, '落盘文件头部含 .bin')

        missing = json.loads(agent_bridge.extract_archive(workspace, 'no_such.rar'))
        check('error' in missing, '压缩包不存在时报错', str(missing)[:60])
    finally:
        shutil.rmtree(workspace, ignore_errors=True)

    # show_result：没有 GUI 时返回未展示，而不是报错
    agent_bridge.set_ui_sink(None)
    no_gui = json.loads(agent_bridge.show_result('{"10.总体结论": "匹配成功"}'))
    check(no_gui.get('ok') is False and 'GUI' in no_gui.get('reason', ''), '无 GUI 时给出说明',
          str(no_gui)[:60])

    captured = {}

    def fake_sink(action, payload):
        captured['action'] = action
        captured['payload'] = payload
        return True

    agent_bridge.set_ui_sink(fake_sink)
    try:
        shown = json.loads(agent_bridge.show_result(
            '{"10.总体结论": "匹配失败", "11.不匹配项": ["2.产品名称"]}'))
    finally:
        agent_bridge.set_ui_sink(None)
    check(shown.get('ok') is True, '有 GUI 时展示成功', str(shown)[:60])
    check(captured.get('action') == 'show_result', '触发 show_result 动作')
    check(captured['payload']['result']['10.总体结论'] == '匹配失败', '结论原样传给界面')

    bad = json.loads(agent_bridge.show_result('不是 JSON'))
    check('error' in bad, '非法 JSON 被拒绝')


def case_skill_create_and_budget():
    print('\n[18] 技能自动创建 / 模型切换预算 / 输出限长')
    import shutil
    import tempfile

    skills_root = tempfile.mkdtemp(prefix='agent_newskill_')
    try:
        created = json.loads(agent_bridge.create_skill(
            'order_pdf_extractor', '从订单 PDF 附件里抽取字段',
            '## 输入\n订单 PDF 路径\n\n## 输出\nJSON 字段\n\n## 规则\n缺字段留空，不要编造',
            skills_dir=skills_root))
        check(created.get('ok') is True, 'create_skill 成功', str(created)[:70])
        skill_file = os.path.join(skills_root, 'order_pdf_extractor', 'SKILL.md')
        check(os.path.isfile(skill_file), '技能文件已创建')
        with open(skill_file, encoding='utf-8') as handle:
            body = handle.read()
        check('name: order_pdf_extractor' in body and 'allowed-tools' in body,
              'frontmatter 已写入', body[:60])

        dup = json.loads(agent_bridge.create_skill(
            'order_pdf_extractor', 'x', 'y' * 40, skills_dir=skills_root))
        check('error' in dup, '同名技能拒绝覆盖')

        bad = json.loads(agent_bridge.create_skill(
            'Bad Name!', 'x', 'y' * 40, skills_dir=skills_root))
        check('error' in bad, '非法技能名被拒绝')

        short = json.loads(agent_bridge.create_skill(
            'short_body', 'x', '太短', skills_dir=skills_root))
        check('error' in short, '正文过短被拒绝')
    finally:
        shutil.rmtree(skills_root, ignore_errors=True)

    # 模型切换 → 预算跟着换
    import agent_config

    class FakeEntry:
        def __init__(self, window):
            self.context_window = window

    class FakeManager:
        def __init__(self, window):
            self.window = window

        def get_model(self, _id):
            return FakeEntry(self.window)

    original = agent_config._model_manager
    try:
        config = agent_config.AgentConfig(model_ref='config:test', context_budget=131072)
        agent_config._model_manager = lambda: FakeManager(8192)
        small = agent_config.context_budget_for_model(config)
        check(small == agent_config.MIN_CONTEXT_BUDGET, '8K 小窗口收敛到预算下限', str(small))

        agent_config._model_manager = lambda: FakeManager(262144)
        big = agent_config.context_budget_for_model(config)
        check(big == min(262144 * agent_config.BYTES_PER_TOKEN, agent_config.MAX_CONTEXT_BUDGET),
              '256K 大模型按窗口换算预算', str(big))

        agent_config._model_manager = lambda: FakeManager(0)
        unknown = agent_config.context_budget_for_model(config)
        check(unknown == 131072, '模型窗口未知时沿用配置值', str(unknown))
    finally:
        agent_config._model_manager = original

    # 工具输出上限可随预算收紧/放宽
    original_limit = agent_bridge.MAX_TOOL_OUTPUT_CHARS
    try:
        check(agent_bridge.set_output_limit(20000) == 8000, '上限不超过 8000')
        check(agent_bridge.set_output_limit(2000) == 2000, '小预算可收紧到 2000')
        text = 'x' * 5000
        check(len(agent_bridge._limit_output(text)) <= 2100, '收紧后按新上限截断',
              str(len(agent_bridge._limit_output(text))))
    finally:
        agent_bridge.set_output_limit(original_limit)


def case_text_tool_call():
    print('\n[9] 文本工具调用解析')
    from agent_llm import parse_text_tool_calls

    text = (
        '我来读取文件。\n<seed:tool_call>\n<function>order_extract</function>\n'
        '<parameter name="html_path">普通订单_SCXQ202609332_detail.html</parameter>\n'
        '</seed:tool_call>'
    )
    calls, cleaned = parse_text_tool_calls(text)
    check(len(calls) == 1, '解析出 1 个工具调用', str(len(calls)))
    check(calls[0]['function']['name'] == 'order_extract', '函数名正确', calls[0]['function']['name'])
    args = json.loads(calls[0]['function']['arguments'])
    check(args.get('html_path', '').endswith('.html'), '参数解析为 JSON', str(args))
    check('seed:tool_call' not in cleaned, '正文里的标记已移除', cleaned[:40])
    check(calls[0]['id'].startswith('call_'), '生成调用 ID', calls[0]['id'])

    plain = '这是普通回答，没有工具调用。'
    empty, same = parse_text_tool_calls(plain)
    check(empty == [] and same == plain, '普通文本原样返回')

    two = (
        '<seed:tool_call><function>read</function><parameter name="file_name">a</parameter></seed:tool_call>'
        '<seed:tool_call><function>grep</function><parameter name="pattern">芯片代码</parameter></seed:tool_call>'
    )
    calls, _ = parse_text_tool_calls(two)
    check(len(calls) == 2, '多个调用都能解析', str(len(calls)))
    check(len({c['id'] for c in calls}) == 2, '调用 ID 不重复')

    # 火山方舟另一族标记
    fcall = '<|FunctionCallBegin|>[{"name":"order_extract","parameters":{"file":"a.html"}}]<|FunctionCallEnd|>'
    calls, cleaned = parse_text_tool_calls(fcall)
    check(len(calls) == 1, 'FunctionCallBegin 形式已解析', str(len(calls)))
    if calls:
        check(json.loads(calls[0]['function']['arguments']).get('file') == 'a.html', 'JSON 参数保留', calls[0]['function']['arguments'])
        check(calls[0]['function']['name'] == 'order_extract', '函数名取到', calls[0]['function']['name'])
    check('FunctionCallBegin' not in cleaned, '标记已从正文移除', cleaned[:30])


def case_write_and_command_tools():
    print('\n[17] 写文件 / 改文件 / 执行命令')
    import tempfile

    sandbox = tempfile.mkdtemp(prefix='agent_write_')

    # 1) 新建文件：UTF-8、自动建目录
    created = json.loads(agent_bridge.write_file(sandbox, 'out/report.txt', '第一行\n第二行\n'))
    check(created.get('ok') and created.get('created'), 'write_file 新建文件', str(created)[:80])
    check(created.get('lines') == 3, 'write_file 返回行数', str(created.get('lines')))

    # 2) 已有文件沿用编码与换行（GBK + CRLF 的配置文本不能被改坏）
    gbk_path = os.path.join(sandbox, 'cfg.txt')
    with open(gbk_path, 'wb') as handle:
        handle.write('白名单开关状态：01(打开)\r\n厂商代码：017f\r\n'.encode('gb18030'))
    appended = json.loads(agent_bridge.write_file(sandbox, 'cfg.txt', '追加行\n', True, 'auto'))
    check(appended.get('encoding') == 'gb18030', 'write_file 沿用原编码', str(appended.get('encoding')))
    check(appended.get('newline') == 'CRLF', 'write_file 沿用原换行', str(appended.get('newline')))
    raw = open(gbk_path, 'rb').read()
    check(raw.decode('gb18030').endswith('追加行\r\n'), 'write_file 追加内容编码正确',
          raw[-20:].decode('gb18030', errors='replace'))
    check('\r\n' in raw.decode('gb18030'), 'write_file 没有把 CRLF 改成 LF')

    # 3) 精确替换
    edited = json.loads(agent_bridge.edit_file(
        sandbox, 'cfg.txt', '厂商代码：017f', '厂商代码：0180'))
    check(edited.get('ok') and edited.get('replacements') == 1, 'edit_file 替换一处',
          str(edited)[:80])
    check('0180' in open(gbk_path, encoding='gb18030').read(), 'edit_file 内容已落盘')

    missing = json.loads(agent_bridge.edit_file(sandbox, 'cfg.txt', '不存在的原文', 'x'))
    check('没有出现' in json.dumps(missing, ensure_ascii=False), 'edit_file 找不到原文时报错',
          str(missing)[:60])

    # 多处命中且没开 replace_all → 报错并给行号
    agent_bridge.write_file(sandbox, 'dup.txt', 'aa\nbb\naa\n')
    dup = json.loads(agent_bridge.edit_file(sandbox, 'dup.txt', 'aa', 'cc'))
    check('命中 2 处' in json.dumps(dup, ensure_ascii=False), 'edit_file 多处命中要求唯一',
          str(dup)[:80])
    all_hit = json.loads(agent_bridge.edit_file(sandbox, 'dup.txt', 'aa', 'cc', True))
    check(all_hit.get('replacements') == 2, 'edit_file replace_all 全替换',
          str(all_hit.get('replacements')))

    # 4) 越界路径被拒
    try:
        agent_bridge.write_file(sandbox, '../escape.txt', 'x')
        check(False, 'write_file 禁止跳出工作目录')
    except ValueError:
        check(True, 'write_file 禁止跳出工作目录')

    # 5) 命令执行
    result = json.loads(agent_bridge.run_command(sandbox, 'Write-Output "你好 agent"'))
    check(result.get('exit_code') == 0, 'run_command 执行成功', str(result.get('stderr'))[:80])
    check('你好 agent' in result.get('stdout', ''), 'run_command 中文输出不乱码',
          result.get('stdout', '')[:40])

    bad = json.loads(agent_bridge.run_command(sandbox, 'exit 3'))
    check(bad.get('exit_code') == 3, 'run_command 返回退出码', str(bad.get('exit_code')))

    slow = json.loads(agent_bridge.run_command(sandbox, 'Start-Sleep -Seconds 30', '', 2))
    check(slow.get('timed_out') is True, 'run_command 超时被中断', str(slow)[:80])

    blocked = json.loads(agent_bridge.run_command(sandbox, 'format c: /q'))
    check('已拒绝执行' in json.dumps(blocked, ensure_ascii=False), 'run_command 拦危险命令',
          str(blocked)[:60])

    outside = json.loads(agent_bridge.run_command(sandbox, 'Write-Output x', '../..'))
    check('error' in outside, 'run_command 的 cwd 不能跳出工作目录', str(outside)[:60])

    # 6) access 分层：写/执行工具不是只读
    check(agent_bridge._blocked_reason('Remove-Item -Recurse -Force C:\\Windows') != '',
          '危险命令黑名单命中删系统目录')
    check(agent_bridge._blocked_reason('Get-ChildItem .') == '', '普通命令不被拦截')


def case_persona():
    print('\n[18] Agent 身份（名字 / 角色 / 规则 → 系统提示）')
    import tempfile

    import agent_config as ac

    # 1) 配置字段读写成环（老配置文件没有这三项也能读出来）
    path = os.path.join(tempfile.gettempdir(), 'agent_persona_test.json')
    with open(path, 'w', encoding='utf-8') as handle:
        json.dump({'policy': 'confirm', 'skill': 'order_config_audit'}, handle)
    old = ac.load_config(path)
    check(old.display_name == ac.DEFAULT_DISPLAY_NAME, '老配置补默认名字', old.display_name)
    check(old.role == '' and old.rules == '', '老配置角色/规则默认空')

    config = ac.AgentConfig(display_name='订单审查员',
                            role='负责订单要求与生产配置的一致性核查',
                            rules='页面没有的字段留空\n结论必须给证据')
    check(ac.save_config(config, path), '身份字段能存盘')
    loaded = ac.load_config(path)
    check(loaded.display_name == '订单审查员', '名字回读一致', loaded.display_name)
    check(loaded.role.startswith('负责订单'), '角色回读一致', loaded.role)
    check(loaded.rules.count('\n') == 1, '规则回读保持多行', repr(loaded.rules))

    # 2) 清洗：空名字回落、超长截断、不存在的头像路径清掉
    messy = ac.AgentConfig(display_name='   ', role='x' * 400, rules='y' * 5000,
                           logo_path='Z:/no/such/logo.png')
    with open(path, 'w', encoding='utf-8') as handle:
        json.dump(messy.to_dict(), handle, ensure_ascii=False)
    cleaned = ac.load_config(path)
    check(cleaned.display_name == ac.DEFAULT_DISPLAY_NAME, '空名字回落 MiniAgent')
    check(len(cleaned.role) <= 300, '角色超长被截断', str(len(cleaned.role)))
    check(len(cleaned.rules) <= 4000, '规则超长被截断', str(len(cleaned.rules)))
    check(cleaned.logo_path == '', '不存在的头像路径被清掉')

    # 3) 提示词：名字 / 角色 / 规则都要进去，并且可被 build_harness 用上
    prompt = ac.persona_prompt(config)
    check('订单审查员' in prompt, '提示词含名字', prompt[:60])
    check('一致性核查' in prompt, '提示词含角色')
    check('页面没有的字段留空' in prompt and '结论必须给证据' in prompt, '提示词含规则条目')
    check(ac.persona_prompt(ac.AgentConfig()) != '', '只给默认名字也有一段身份说明')
    check(ac.persona_payload(config)['name'] == '订单审查员', 'payload 名字一致')

    # 4) build_harness 的系统提示以身份开头
    if agent_config.is_available():
        from agent_api import build_harness
        app = build_harness(config=config)
        check(app._base_prompt.startswith('你的名字是「订单审查员」'),
              '系统提示以身份开头', app._base_prompt[:40])
        check('页面没有的字段留空' in app._base_prompt, '规则进了系统提示')

    # 5) 聊天页 HTML 带启动页与身份通道
    from agent_panel import chat_html_path
    html = open(chat_html_path(), encoding='utf-8').read()
    check('class="empty hero"' in html or "empty hero" in html, '聊天页有启动页容器')
    check('LOGO_SVG' in html and '<svg' in html, '启动页内置 logo（内联 SVG）')
    check('persona_changed' in html, '聊天页监听身份变化')
    check('bridge.persona_changed.connect' in html and 'applyPersona' in html,
          '身份变化会重画启动页与作者名')


def main():
    parser = argparse.ArgumentParser(description='Agent 集成层自检')
    parser.add_argument('--live', action='store_true', help='真实调用模型与 Harness')
    parser.add_argument('--html', default='普通订单_SCXQ202609332_detail.html', help='live 用的订单 HTML')
    args = parser.parse_args()

    print('=' * 70)
    print('Agent 集成层自检')
    print('=' * 70)

    case_dependency()
    case_config_roundtrip()
    case_model_resolve()
    case_skills()
    case_tool_guards()
    case_api_guard()
    case_file_tools()
    case_plugin_tools()
    case_memory_and_skill()
    case_prompt_parity()
    case_verify_normalize()
    case_config_tools()
    case_model_list()
    case_archive_and_ui()
    case_skill_create_and_budget()
    case_text_tool_call()
    case_write_and_command_tools()
    case_persona()
    if args.live:
        case_live(args.html)
        case_live_harness()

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
