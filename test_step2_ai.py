#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
步骤 2（生产配置 -> 结构化信息）AI 链路自检脚本

用途：
    1. 用 config.ini 现成的步骤 2 提示词与模型配置调用 AI，验证返回能否稳定解析成
       10 个字段的 JSON（序号 / 产品名称 / 硬件 / 软件 / 版本 / 厂商 / 芯片 / 网省 /
       是否南网 / 备注）。
    2. 多次调用比对字段是否一致，作为「输出稳定性」的量化依据。
    3. 可直接吃真实配置：`--zip <压缩包>` 或 `--file <txt>`，走与 GUI 拖放完全相同的
       config_archive 解析路径。

用法：
    python test_step2_ai.py                       # 内置构造样例，跑 2 次对比
    python test_step2_ai.py --runs 3
    python test_step2_ai.py --zip "生产配置.zip"
    python test_step2_ai.py --file "生产测试架配置参数-单相-....txt"
"""

import argparse
import json
import os
import sys
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

# 与真实下发件同构的样例（南网 + 双模 + 版本信息块），仅用于自检链路，不是生产数据
SAMPLE_CONFIG = """生产测试架配置参数
单号：SCXQ202609332
产品名称：单相双模通信模块
硬件型号：PLC390B-BM021D-61
程序总版本：C422
信息条目[05]：外部版本日期 25-07-29
信息条目[06]：外部版本号 2507
外部厂商代码：LH
外部芯片代码：90
网省信息：广东
备注：
Bootloader版本号 = 01
硬件版本号(模块) = 0001
硬件发布日期(模块) = 21-04-25
软件版本号(芯片) = 0001
软件发布日期(芯片) = 21-04-25
硬件版本号(芯片)= 0001
硬件发布日期(芯片) = 21-04-25
应用程序版本号 = 0011
"""

# 期望字段：键名关键字 -> (是否必须非空, 期望包含的片段)
EXPECTATIONS = {
    '序号': (False, None),
    '产品名称': (False, None),
    '产品硬件信息': (True, ['PLC390B']),
    '产品软件信息': (False, None),
    '版本信息': (False, ['2507']),
    '厂商代码': (True, ['LH']),
    '芯片代码': (True, ['90']),
    '网省信息': (True, ['广东']),
    '是否南网订单': (True, ['是']),
    '备注': (True, ['Bootloader版本号']),
}

KEY_LABELS = [
    '序号', '产品名称', '产品硬件信息', '产品软件信息', '版本信息',
    '厂商代码', '芯片代码', '网省信息', '是否南网订单', '备注',
]

FAILED = []
WARNINGS = []


def check(condition, message):
    if condition:
        print(f'[OK] {message}')
    else:
        print(f'[FAIL] {message}')
        FAILED.append(message)


def warn(condition, message):
    if not condition:
        print(f'[WARN] {message}')
        WARNINGS.append(message)


def pick(data: dict, keyword: str):
    """按关键字匹配键名（模型可能返回 "3.产品硬件信息" 这种带序号的键）"""
    if not isinstance(data, dict):
        return None
    for key, value in data.items():
        if keyword in str(key):
            return value
    return None


def normalize(data: dict) -> dict:
    """走生产链路同一个规整函数，保证测试与实际运行口径一致"""
    from config_schema import normalize_config_info
    return normalize_config_info(data, user_serial='1', user_name='单相双模通信模块')


def load_prompt_and_model():
    import configparser
    cfg = configparser.ConfigParser()
    cfg.read(os.path.join(BASE_DIR, 'config.ini'), encoding='utf-8')
    prompt = cfg['PROMPTS'].get('config_prompt', '')
    model = cfg['AI_MODELS'].get('step2_model', 'sdk:glm-4.6v-flash')
    api_key = cfg['API'].get('zhipu_api_key', '')
    default_model = cfg['API'].get('zhipu_model', 'glm-4.6v')
    return cfg, prompt, model, api_key, default_model


def load_content(args):
    if args.zip or args.file:
        from config_archive import read_config_text
        path = args.zip or args.file
        result = read_config_text(path)
        print(f"配置来源: {os.path.basename(path)} -> {result['member']}（{result['encoding']}，"
              f"{len(result['text'])} 字）")
        return result['text']
    print('配置来源: 内置构造样例（与真实下发件同构，非生产数据）')
    return SAMPLE_CONFIG


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--runs', type=int, default=2, help='调用次数（用于稳定性对比）')
    parser.add_argument('--zip', help='真实配置压缩包路径')
    parser.add_argument('--file', help='真实配置文本文件路径')
    parser.add_argument('--show-raw', action='store_true', help='打印模型原始返回')
    args = parser.parse_args()

    cfg, prompt, model, api_key, default_model = load_prompt_and_model()
    check(bool(prompt.strip()), f'已加载步骤 2 提示词（{len(prompt)} 字）')
    check(model.startswith('config:') or model.startswith('sdk:'), f'模型标识合法: {model}')

    content = load_content(args)

    from zhipu_ai import ZhipuAI
    ai = ZhipuAI(api_key=api_key, model=default_model, config=cfg)

    results = []
    for index in range(1, args.runs + 1):
        print('\n' + '=' * 62)
        print(f'第 {index}/{args.runs} 次调用（模型 {model}）')
        started = time.time()
        data = ai.analyze_order_content(content, content_type='text', prompt=prompt, model=model)
        elapsed = time.time() - started
        print(f'耗时 {elapsed:.1f}s')

        if not isinstance(data, dict):
            check(False, f'第 {index} 次返回不是 JSON 对象: {type(data).__name__}')
            results.append(None)
            continue

        normalized = normalize(data)
        results.append(normalized)
        print('提取结果:')
        for label in KEY_LABELS:
            value = str(normalized.get(label, ''))
            if label == '备注' and len(value) > 90:
                value = value[:90] + '…'
            print(f'  {label}: {value}')

    check(bool(results) and results[0] is not None, '至少一次返回可解析的 JSON')

    if results and results[0]:
        first = results[0]
        for label, (required, fragments) in EXPECTATIONS.items():
            value = str(first.get(label, '')).strip()
            if required:
                check(bool(value), f'{label} 非空')
            if value and fragments:
                check(any(frag in value for frag in fragments),
                      f'{label} 含期望片段 {fragments}（实际 {value[:40]}）')
            elif fragments and not value:
                warn(False, f'{label} 为空，期望含 {fragments}')

        check(first.get('是否南网订单') == '是', '南网判定为「是」')
        check('Bootloader版本号' in str(first.get('备注', '')), '备注已包含版本信息块')
        warn('25-07-29' in str(first.get('版本信息', '')),
             '版本信息未包含外部版本日期（提示词要求组合为 2507 (25-07-29)）')

        # 输出契约：固定 10 个标准字段、无 "1.序号" 这类重复变体
        from config_schema import STEP2_LABELS, check_south_grid, missing_fields
        missing_keys = [label for label in STEP2_LABELS if label not in first]
        check(not missing_keys, f'规整后包含全部 10 个标准字段（缺 {missing_keys}）')
        dup_keys = [k for k in first if any(k != label and label in str(k) for label in STEP2_LABELS)]
        check(not dup_keys, f'无重复字段变体（多余: {dup_keys}）')
        lacks = missing_fields(first)
        check(not lacks, f'关键字段均非空（空: {lacks}）')
        consistent, detail = check_south_grid(first)
        check(consistent, f'南网判定与规则一致（{detail}）')

        if len(results) >= 2 and all(results):
            same = all(r == results[0] for r in results[1:])
            check(same, f'{len(results)} 次调用字段完全一致')
            if not same:
                for i, r in enumerate(results[1:], start=2):
                    diff = {k: (results[0].get(k), r.get(k)) for k in KEY_LABELS
                            if results[0].get(k) != r.get(k)}
                    print(f'  第1次 vs 第{i}次 差异: {json.dumps(diff, ensure_ascii=False)[:600]}')

        out_path = os.path.join(BASE_DIR, 'tmp_crawl_test', 'step2_ai_result.json')
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, 'w', encoding='utf-8') as fp:
            json.dump({'model': model, 'runs': results}, fp, ensure_ascii=False, indent=2)
        print(f'\n结果已保存: {out_path}')

    print('\n' + '=' * 62)
    if FAILED:
        print(f'自检失败 {len(FAILED)} 项：')
        for item in FAILED:
            print(f'  - {item}')
        return 1
    print(f'全部自检通过{"（有 %d 条警告）" % len(WARNINGS) if WARNINGS else ""}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
