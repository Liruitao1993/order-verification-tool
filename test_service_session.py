#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
P1 服务端自检：常驻会话 + 串行队列 + 会话状态接口

验证点：
    1. 服务启动后 /session/status 可用，初始无登录态；
    2. 并发提交两个任务时，第二个进入 queued（不并发导航浏览器）；
    3. 两个任务都完成，且整轮只真正登录 1 次（第二个任务复用登录态）；
    4. /session/reload 能清除登录态（文件改名为 .expired）。

用法：
    python test_service_session.py                # 默认订单 SCXQ202609332
    python test_service_session.py --order SCXQ202609332 --port 8010
"""

import argparse
import json
import os
import subprocess
import sys
import time

import requests

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(BASE_DIR, 'tmp_crawl_test', 'service_session.log')

FAILED = []


def check(condition, message):
    if condition:
        print(f'[OK] {message}')
    else:
        print(f'[FAIL] {message}')
        FAILED.append(message)


def wait_health(base_url, timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if requests.get(f'{base_url}/health', timeout=2).status_code == 200:
                return True
        except Exception:
            pass
        time.sleep(1)
    return False


def start_service(port):
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    log_file = open(LOG_PATH, 'ab')
    env = dict(os.environ, CRAWLER_PORT=str(port))
    proc = subprocess.Popen(
        [sys.executable, 'start_server.py'],
        cwd=BASE_DIR,
        stdout=log_file,
        stderr=subprocess.STDOUT,
        env=env,
        creationflags=getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0),
    )
    return proc


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--order', default='SCXQ202609332')
    parser.add_argument('--port', type=int, default=8010)
    parser.add_argument('--wait', type=int, default=300)
    args = parser.parse_args()

    base_url = f'http://127.0.0.1:{args.port}'
    proc = start_service(args.port)
    try:
        check(wait_health(base_url), f'服务已就绪：{base_url}')

        status = requests.get(f'{base_url}/session/status', timeout=10).json()
        print('初始会话状态:', json.dumps(status, ensure_ascii=False))
        check('has_state' in status and 'state_path' in status, '会话状态接口字段齐全')

        # 并发提交两个任务，验证串行排队
        first = requests.post(f'{base_url}/crawl/start',
                              json={'order_number': args.order}, timeout=10).json()
        second = requests.post(f'{base_url}/crawl/start',
                               json={'order_number': args.order}, timeout=10).json()
        print('任务:', first['task_id'], second['task_id'])

        time.sleep(3)
        snapshot = requests.get(f'{base_url}/crawl/tasks', timeout=10).json()
        by_id = {t['task_id']: t['status'] for t in snapshot['tasks']}
        print('提交 3 秒后的状态:', by_id)
        queued_seen = any(v == 'queued' for v in by_id.values())
        check(queued_seen, '第二个任务进入排队（串行闸门生效）')

        deadline = time.time() + args.wait * 2
        results = {}
        while time.time() < deadline and len(results) < 2:
            for task_id in (first['task_id'], second['task_id']):
                if task_id in results:
                    continue
                data = requests.get(f'{base_url}/crawl/status/{task_id}', timeout=10).json()
                if data.get('status') in ('completed', 'failed', 'cancelled'):
                    results[task_id] = data
            time.sleep(2)

        for task_id, data in results.items():
            status_text = data.get('status')
            started = data.get('start_time', 0)
            elapsed = round(time.time() - started, 1) if started else None
            print(f'任务 {task_id}: {status_text}，result_html={bool((data.get("result") or {}).get("html_content"))}')
            check(status_text == 'completed', f'{task_id} 完成（{status_text}）')
            check(bool((data.get('result') or {}).get('html_content')),
                  f'{task_id} 返回订单 HTML')

        status = requests.get(f'{base_url}/session/status', timeout=10).json()
        print('结束时会话状态:', json.dumps(status, ensure_ascii=False))
        check(status.get('started') is True, '浏览器会话常驻（未随任务关闭）')
        check(status.get('has_state') is True, '登录态已落盘')
        check(status.get('login_events', 0) <= 1, f"整轮真正登录 {status.get('login_events')} 次")
        check(status.get('reused_sessions', 0) >= 1,
              f"第 2 个任务复用登录态 {status.get('reused_sessions')} 次")

        reload_resp = requests.post(f'{base_url}/session/reload', timeout=20).json()
        print('reload:', reload_resp)
        check(reload_resp.get('status') == 'ok', '/session/reload 调用成功')
        state_path = status.get('state_path', '')
        check(not os.path.isfile(state_path), f'登录态文件已清除：{state_path}')
        check(os.path.isfile(state_path + '.expired'), '旧登录态已改名为 .expired 备份')
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except Exception:
            proc.kill()

    print('=' * 60)
    if FAILED:
        print(f'服务端自检失败 {len(FAILED)} 项：')
        for item in FAILED:
            print(f'  - {item}')
        return 1
    print('P1 服务端自检通过')
    return 0


if __name__ == '__main__':
    sys.exit(main())
