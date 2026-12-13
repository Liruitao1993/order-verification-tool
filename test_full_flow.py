#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
端到端联调脚本：真实订单 HTML + 生产配置 -> 三步核查

链路与现实运行完全一致：
    VerificationWorkerThread（步骤 1、2 并行，步骤 3 比对）
    -> config_archive 解析压缩包/文本得到配置
    -> config_schema 规整成 10 个标准字段
    -> 步骤 3 输出「总体结论 / 不匹配项」

用法：
    python test_full_flow.py                                     # 用已抓取的 HTML + 内置构造配置
    python test_full_flow.py --zip "生产配置.zip"                 # 用真实下发压缩包
    python test_full_flow.py --html tmp_crawl_test/xxx_run1.html
    python test_full_flow.py --order SCXQ202609332 --crawl        # 没有 HTML 时先抓一次

退出码：0 表示链路跑通且结构合规；1 表示失败。
"""

import argparse
import json
import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

FAILED = []


def check(condition, message):
    if condition:
        print(f'[OK] {message}')
    else:
        print(f'[FAIL] {message}')
        FAILED.append(message)


def load_config():
    import configparser
    cfg = configparser.ConfigParser()
    cfg.read(os.path.join(BASE_DIR, 'config.ini'), encoding='utf-8')
    prompts = {
        'order_html_prompt': cfg['PROMPTS'].get('order_html_prompt', ''),
        'config_prompt': cfg['PROMPTS'].get('config_prompt', ''),
        'verification_prompt': cfg['PROMPTS'].get('verification_prompt', ''),
    }
    return cfg, prompts


def resolve_html(args):
    if args.html:
        path = args.html if os.path.isabs(args.html) else os.path.join(BASE_DIR, args.html)
        if not os.path.exists(path):
            raise SystemExit(f'HTML 文件不存在: {path}')
        return path

    default = os.path.join(BASE_DIR, 'tmp_crawl_test', f'{args.order}_run1.html')
    if os.path.exists(default):
        return default

    if args.crawl:
        print('本地没有该订单 HTML，先抓取一次 ...')
        import test_crawler_stability as crawler
        cfg = load_config()[0]
        base_url = cfg['SERVER'].get('base_url', 'http://localhost:8000').rstrip('/')
        oa = {'login_url': cfg['OA']['login_url'], 'username': cfg['OA']['username'],
              'password': cfg['OA']['password']}
        proc = crawler.ensure_service(base_url)
        try:
            task_id, _ = crawler.start_crawl(base_url, args.order, oa)
            status = crawler.wait_task(base_url, task_id, args.wait)
            if status.get('status') != 'completed':
                raise SystemExit(f"抓取失败: {status.get('status')} {status.get('message', '')}")
            html = (status.get('result') or {}).get('html_content', '')
        finally:
            if proc and proc.poll() is None:
                proc.terminate()
        os.makedirs(os.path.join(BASE_DIR, 'tmp_crawl_test'), exist_ok=True)
        with open(default, 'w', encoding='utf-8') as fp:
            fp.write(html)
        return default

    raise SystemExit(f'找不到 HTML：{default}（先跑 test_crawler_stability.py，或加 --crawl）')


def resolve_config_text(args):
    if args.zip or args.file:
        from config_archive import read_config_text
        path = args.zip or args.file
        path = path if os.path.isabs(path) else os.path.join(BASE_DIR, path)
        result = read_config_text(path)
        print(f"配置来源: {result['member']}（{result['encoding']}，{len(result['text'])} 字）")
        return result['text']

    from test_step2_ai import SAMPLE_CONFIG
    print('配置来源: 内置构造样例（结构与真实下发件一致，非生产数据）')
    return SAMPLE_CONFIG


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--order', default='SCXQ202609332')
    parser.add_argument('--html')
    parser.add_argument('--zip')
    parser.add_argument('--file')
    parser.add_argument('--serial', default='', help='用户指定产品序号（可空）')
    parser.add_argument('--name', default='', help='用户指定产品名称（可空）')
    parser.add_argument('--crawl', action='store_true', help='没有本地 HTML 时先抓取')
    parser.add_argument('--wait', type=int, default=360)
    parser.add_argument('--timeout', type=int, default=900, help='整体超时（秒）')
    args = parser.parse_args()

    cfg, prompts = load_config()
    for name, text in prompts.items():
        check(bool(text.strip()), f'提示词已加载: {name}（{len(text)} 字）')

    html_path = resolve_html(args)
    with open(html_path, 'r', encoding='utf-8', errors='replace') as fp:
        html = fp.read()
    print(f'订单 HTML: {os.path.basename(html_path)}（{len(html)} 字符）')
    check(len(html) > 10000, '订单 HTML 长度合理')
    check(args.order in html, f'HTML 含订单号 {args.order}')

    config_text = resolve_config_text(args)

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from zhipu_ai import ZhipuAI
    from verification_thread import VerificationWorkerThread

    app = QApplication.instance() or QApplication([])
    ai = ZhipuAI(
        api_key=cfg['API'].get('zhipu_api_key', ''),
        model=cfg['API'].get('zhipu_model', 'glm-4.6v'),
        config=cfg,
    )

    state = {'finished': None, 'order_info': None, 'config_info': None, 'steps': [], 'logs': []}

    thread = VerificationWorkerThread(
        ai, html, config_text, args.serial, args.name, prompts,
        config=cfg, force_refresh=True,
    )

    def on_step(step_id, status, cached, model_name):
        state['steps'].append((step_id, status, cached, model_name))
        print(f'  步骤{step_id}: {status}{"（缓存）" if cached else ""} [{model_name}]')

    def on_finished(ok, message, data):
        state['finished'] = (ok, message)
        state['result'] = data
        app.quit()

    thread.log_signal.connect(lambda msg: state['logs'].append(msg))
    thread.step_status_signal.connect(on_step)
    thread.order_extracted_signal.connect(lambda d: state.update(order_info=d))
    thread.config_extracted_signal.connect(lambda d: state.update(config_info=d))
    thread.finished_signal.connect(on_finished)

    QTimer.singleShot(args.timeout * 1000, app.quit)
    print('\n开始三步核查 ...')
    thread.start()
    app.exec()
    thread.wait(10000)

    print('\n' + '=' * 62)
    ok, message = state['finished'] or (False, '超时未返回结果')
    check(bool(ok), f'三步流程完成（{message}）')

    order_info = state.get('order_info')
    check(bool(order_info), f'步骤 1 返回订单信息（{type(order_info).__name__}）')

    config_info = state.get('config_info')
    if config_info:
        from config_schema import STEP2_LABELS, missing_fields
        missing = [label for label in STEP2_LABELS if label not in config_info]
        check(not missing, f'步骤 2 输出含 10 个标准字段（缺 {missing}）')
        lacks = missing_fields(config_info)
        check(not lacks, f'步骤 2 关键字段非空（空 {lacks}）')
        print('  配置提取结果:')
        for label in STEP2_LABELS:
            value = str(config_info.get(label, ''))
            print(f'    {label}: {value[:60]}')
    else:
        check(False, '步骤 2 未返回配置信息')

    result = state.get('result') or {}
    conclusion = next((v for k, v in result.items() if '总体结论' in str(k)), None)
    mismatches = next((v for k, v in result.items() if '不匹配项' in str(k)), None)
    check(bool(result), '步骤 3 返回比对结果')
    check(conclusion is not None, f'结论字段存在（{conclusion}）')
    check(isinstance(mismatches, list), f'不匹配项是列表（{len(mismatches) if isinstance(mismatches, list) else mismatches} 项）')

    out_path = os.path.join(BASE_DIR, 'tmp_crawl_test', 'full_flow_result.json')
    with open(out_path, 'w', encoding='utf-8') as fp:
        json.dump({
            'order': args.order,
            'order_info': order_info,
            'config_info': config_info,
            'verification': result,
            'steps': state['steps'],
            'finished': state['finished'],
        }, fp, ensure_ascii=False, indent=2)
    print(f'\n完整结果已保存: {out_path}')

    if FAILED:
        print(f'\n联调失败 {len(FAILED)} 项：')
        for item in FAILED:
            print(f'  - {item}')
        print('\n最后 20 条日志:')
        for line in state['logs'][-20:]:
            print(f'  {line}')
        return 1
    print('\n端到端联调通过')
    return 0


if __name__ == '__main__':
    sys.exit(main())
