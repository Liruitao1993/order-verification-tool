#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
P0 + P1 自检：登录态持久化 + 常驻浏览器复用

验证点：
    1. 首次抓取后生成本地登录态文件（storage_state）；
    2. 第二次抓取复用同一浏览器会话，不再执行登录（login_events 不增加）；
    3. 第二次明显快于第一次；
    4. 两次都能拿到订单 HTML；
    5. /session/status 语义字段齐全（由服务端测试覆盖）。

用法：
    python test_session_reuse.py                       # 默认订单 SCXQ202609332
    python test_session_reuse.py --order SCXQ202609332 --reset
    python test_session_reuse.py --runs 3
"""

import argparse
import asyncio
import os
import sys
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

FAILED = []


def check(condition, message):
    if condition:
        print(f'[OK] {message}')
    else:
        print(f'[FAIL] {message}')
        FAILED.append(message)


async def run_once(session, order):
    started = time.time()
    result = await _crawl(session, order)
    return time.time() - started, result


async def _crawl(session, order):
    from order_crawler import crawl_order_info
    return await crawl_order_info(order, session=session)


async def main_async(args):
    from oa_session import get_session, read_oa_config, shutdown

    # 纯逻辑检查（不启动浏览器）
    import tempfile
    from oa_session import BrowserSession, default_state_dir

    tmp_dir = tempfile.mkdtemp(prefix='session_test_')
    try:
        probe = BrowserSession(username='a/b:c', state_dir=tmp_dir)
        check(probe.state_path.endswith('session_a_b_c.json'), '账号名中的非法字符被替换')
        check(probe.has_state() is False, '空目录下没有登录态')
        check(default_state_dir().lower().startswith(os.environ.get('LOCALAPPDATA', '').lower()),
              '默认登录态目录在 %LOCALAPPDATA% 下，不进仓库')
        status = await probe.status()
        check({'started', 'has_state', 'login_events', 'reused_sessions'} <= set(status), '会话状态字段齐全')
        check(status['started'] is False, '未启动时 started=False')
    finally:
        import shutil
        shutil.rmtree(tmp_dir, ignore_errors=True)

    cfg = read_oa_config()
    check(bool(cfg.get('username')), 'config.ini [OA] 已配置账号')
    session = get_session(cfg['login_url'], cfg['username'])
    print(f"登录态文件: {session.state_path}")
    print(f"已有登录态: {session.has_state()}")

    if args.reset:
        await session.clear_state()
        print('已清除登录态，强制走一次完整登录')

    timings = []
    results = []
    html_sizes = []
    for index in range(1, args.runs + 1):
        logins_before = session.login_events
        reused_before = session.reused_sessions
        elapsed, result = await run_once(session, args.order)
        timings.append(elapsed)
        results.append(result)
        html_len = _result_html_size(result)
        html_sizes.append(html_len)
        print(f'第 {index} 次: {elapsed:.1f}s，实际登录 +{session.login_events - logins_before}，'
              f'复用登录态 +{session.reused_sessions - reused_before}，HTML {html_len} 字符，'
              f'{("成功" if result else "失败")}')

    check(all(results), '每次抓取都返回结果')
    check(all(size > 10000 for size in html_sizes), f'每次都拿到完整 HTML：{html_sizes}')
    check(session.has_state(), f'登录态文件已生成：{session.state_path}')
    check(os.path.isfile(session.state_path), '登录态文件存在磁盘上')
    check(session.login_events <= 1, f'整轮只真正登录 {session.login_events} 次')
    if args.runs > 1:
        check(session.reused_sessions >= 1, f'第 2 次起复用登录态 {session.reused_sessions} 次')

    if len(timings) >= 2:
        first, second = timings[0], timings[1]
        saved = first - second
        check(second < first, f'第二次更快：{first:.1f}s -> {second:.1f}s（省 {saved:.1f}s）')
        p50 = sorted(timings[1:])[len(timings[1:]) // 2]
        print(f'复用后单次中位数：{p50:.1f}s')

    await shutdown()
    return 0 if not FAILED else 1


def _result_html_size(result) -> int:
    """从抓取结果里取详情 HTML 的字符数（结果只给文件名，内容需读文件）"""
    if not result:
        return 0
    if result.get('html_content'):
        return len(result['html_content'])
    path = result.get('detail_html')
    if path and os.path.isfile(path):
        with open(path, 'r', encoding='utf-8', errors='replace') as fp:
            return len(fp.read())
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--order', default='SCXQ202609332')
    parser.add_argument('--runs', type=int, default=2)
    parser.add_argument('--reset', action='store_true', help='先清除登录态，验证首次登录')
    args = parser.parse_args()

    code = asyncio.run(main_async(args))
    print('=' * 60)
    if FAILED:
        print(f'自检失败 {len(FAILED)} 项：')
        for item in FAILED:
            print(f'  - {item}')
    else:
        print('P0/P1 自检通过')
    return code


if __name__ == '__main__':
    sys.exit(main())
