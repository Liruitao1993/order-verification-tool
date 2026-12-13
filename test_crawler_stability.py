#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
爬虫稳定性探测脚本

用途：
    对同一个订单号连续抓取 N 次，逐次记录「原始 HTML」的长度、结构指纹、可见文本指纹
    与关键字段命中情况，用来判断爬虫抓取是否稳定、同一订单是否能拿到一致内容。

运行前提：
    本机 8000 端口上的爬虫服务可用（脚本会自动检测，未启动则拉起 start_server.py）；
    爬虫是 headless=False，运行时会弹出浏览器，必要时需人工登录。

用法：
    python test_crawler_stability.py                       # 默认订单 SCXQ202609332，跑 2 次
    python test_crawler_stability.py --runs 3
    python test_crawler_stability.py --order SCXQ202609332 --wait 420
"""

import argparse
import hashlib
import html as html_lib
import json
import os
import re
import subprocess
import sys
import time
import unicodedata

import requests

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(BASE_DIR, 'tmp_crawl_test')
LOG_DIR = os.path.join(BASE_DIR, 'logs')

# 判定「内容已完整落盘」的必备字段（订单详情页固定存在）
REQUIRED_MARKERS = ('生产需求单', '产品名称')


# ---------------------------------------------------------------- 服务管理

def health(base_url: str) -> bool:
    try:
        resp = requests.get(f'{base_url}/health', timeout=3)
        return resp.status_code == 200
    except Exception:
        return False


def ensure_service(base_url: str) -> subprocess.Popen:
    """服务没起就拉起来；返回启动的进程（没启动则 None）"""
    if health(base_url):
        print('服务已在运行，直接复用')
        return None

    print('服务未启动，正在拉起 start_server.py ...')
    os.makedirs(LOG_DIR, exist_ok=True)
    log_file = open(os.path.join(LOG_DIR, 'crawl_probe_server.log'), 'a', encoding='utf-8')
    proc = subprocess.Popen(
        [sys.executable, 'start_server.py'],
        cwd=BASE_DIR,
        stdout=log_file,
        stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0),
    )
    deadline = time.time() + 40
    while time.time() < deadline:
        if health(base_url):
            print('服务已就绪')
            return proc
        if proc.poll() is not None:
            raise SystemExit('服务启动失败，详见 logs/crawl_probe_server.log')
        time.sleep(1)
    raise SystemExit('服务 40 秒内未就绪，请手动执行 python start_server.py 后重试')


# ---------------------------------------------------------------- 抓取

def start_crawl(base_url: str, order: str, oa: dict) -> str:
    resp = requests.post(
        f'{base_url}/crawl/start',
        json={
            'order_number': order,
            'login_url': oa['login_url'],
            'username': oa['username'],
            'password': oa['password'],
        },
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()
    return data['task_id'], data.get('message', '')


def wait_task(base_url: str, task_id: str, wait_seconds: int = 360) -> dict:
    deadline = time.time() + wait_seconds
    last_status = None
    while time.time() < deadline:
        try:
            resp = requests.get(f'{base_url}/crawl/status/{task_id}', timeout=10)
            data = resp.json() if resp.status_code == 200 else {}
        except Exception as exc:
            data = {'status': 'polling-error', 'message': str(exc)}

        status = data.get('status')
        if status != last_status:
            print(f'  状态: {status}')
            last_status = status
        if status in ('completed', 'failed', 'cancelled', 'not_found'):
            return data
        time.sleep(3)
    return {'status': 'timeout', 'message': f'超过 {wait_seconds} 秒未完成'}


# ---------------------------------------------------------------- 分析

def _read_config():
    import configparser
    cfg = configparser.ConfigParser()
    cfg.read(os.path.join(BASE_DIR, 'config.ini'), encoding='utf-8')
    return cfg


def visible_text(html: str) -> str:
    """抽取可见文本：去脚本/样式/SVG，去标签，实体反转义，空白归一"""
    s = re.sub(r'<script[\s\S]*?</script>', ' ', html, flags=re.I)
    s = re.sub(r'<style[\s\S]*?</style>', ' ', s, flags=re.I)
    s = re.sub(r'<svg[\s\S]*?</svg>', ' ', s, flags=re.I)
    s = re.sub(r'<!--[\s\S]*?-->', ' ', s)
    s = re.sub(r'<[^>]+>', ' ', s)
    s = html_lib.unescape(s)
    s = unicodedata.normalize('NFKC', s)
    return re.sub(r'\s+', ' ', s).strip()


def structure_digest(html: str):
    """结构指纹：抹掉 SVG 路径、长 ID、内联样式等易变部分后取哈希"""
    s = re.sub(r'<xml[\s\S]*?</xml>', ' ', html, flags=re.I)
    s = re.sub(r'<svg[\s\S]*?</svg>', '<svg/>', s, flags=re.I)
    s = re.sub(r'\sd="[^"]*"', ' d="D"', s)
    s = re.sub(r'\b[0-9a-fA-F]{16,}\b', 'ID', s)
    s = re.sub(r'\b\d{10,}\b', 'NUM', s)
    s = re.sub(r'\s+', ' ', s).strip()
    return hashlib.sha256(s.encode('utf-8')).hexdigest()[:16]


def analyze(html: str, order: str) -> dict:
    text = visible_text(html)
    return {
        'html_len': len(html),
        'text_len': len(text),
        'struct_digest': structure_digest(html),
        'text_digest': hashlib.sha256(text.encode('utf-8')).hexdigest()[:16],
        'order_hits': html.count(order),
        'missing_markers': [m for m in REQUIRED_MARKERS if m not in text],
        'text': text,
    }


def diff_text(a: str, b: str, limit: int = 5):
    """粗略定位两次可见文本的差异片段"""
    if a == b:
        return []
    sa, sb = set(a.split(' ')), set(b.split(' '))
    only_a = [t for t in a.split(' ') if t not in sb][:limit]
    only_b = [t for t in b.split(' ') if t not in sa][:limit]
    return only_a, only_b


# ---------------------------------------------------------------- 主流程

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--order', default='SCXQ202609332', help='订单号')
    parser.add_argument('--runs', type=int, default=2, help='抓取次数（用于稳定性对比）')
    parser.add_argument('--wait', type=int, default=360, help='每次抓取最长等待秒数')
    args = parser.parse_args()

    cfg = _read_config()
    base_url = cfg['SERVER'].get('base_url', 'http://localhost:8000').rstrip('/')
    oa = {
        'login_url': cfg['OA']['login_url'],
        'username': cfg['OA']['username'],
        'password': cfg['OA']['password'],
    }

    os.makedirs(OUT_DIR, exist_ok=True)
    proc = ensure_service(base_url)

    runs = []
    try:
        for index in range(1, args.runs + 1):
            print(f'\n===== 第 {index}/{args.runs} 次抓取 {args.order} =====')
            started = time.time()
            task_id, message = start_crawl(base_url, args.order, oa)
            print(f'  任务已创建: {task_id} ({message})')

            status = wait_task(base_url, task_id, args.wait)
            elapsed = time.time() - started
            print(f'  终态: {status.get("status")}，耗时 {elapsed:.1f}s')

            if status.get('status') != 'completed':
                runs.append({
                    'run': index, 'status': status.get('status'),
                    'message': status.get('message', ''), 'elapsed': elapsed,
                })
                continue

            result = status.get('result') or {}
            html = result.get('html_content') or ''
            if not html:
                html_path = result.get('detail_html') or ''
                if html_path and os.path.exists(html_path):
                    with open(html_path, 'r', encoding='utf-8', errors='replace') as fp:
                        html = fp.read()

            if not html:
                runs.append({'run': index, 'status': 'empty-html', 'elapsed': elapsed})
                continue

            artifact = os.path.join(OUT_DIR, f'{args.order}_run{index}.html')
            with open(artifact, 'w', encoding='utf-8') as fp:
                fp.write(html)

            metrics = analyze(html, args.order)
            metrics.update({'run': index, 'status': 'completed', 'elapsed': round(elapsed, 1),
                            'artifact': artifact})
            runs.append(metrics)
            print(f"  HTML {metrics['html_len']} 字符 / 可见文本 {metrics['text_len']} 字符")
            print(f"  结构指纹 {metrics['struct_digest']} / 文本指纹 {metrics['text_digest']}")
            if metrics['missing_markers']:
                print(f"  ⚠ 缺少字段: {metrics['missing_markers']}")

        # ---------- 汇总 ----------
        print('\n' + '=' * 62)
        print('抓取汇总')
        print('=' * 62)
        ok = [r for r in runs if r.get('status') == 'completed']
        for r in runs:
            if r.get('status') == 'completed':
                print(f"第{r['run']}次 OK  {r['elapsed']:>6}s  html={r['html_len']:>7}  "
                      f"text={r['text_len']:>6}  结构={r['struct_digest']}  文本={r['text_digest']}")
            else:
                print(f"第{r['run']}次 {r.get('status')}  {r.get('message', '')}")

        stable = True
        if len(ok) >= 2:
            struct_same = len({r['struct_digest'] for r in ok}) == 1
            text_same = len({r['text_digest'] for r in ok}) == 1
            print(f"\n结构一致: {'是' if struct_same else '否'}")
            print(f"文本一致: {'是' if text_same else '否'}")
            if not text_same:
                for i in range(1, len(ok)):
                    only_a, only_b = diff_text(ok[0]['text'], ok[i]['text'])
                    print(f"  第1次 vs 第{ok[i]['run']}次 差异样例:")
                    print(f"    仅第1次有: {only_a}")
                    print(f"    仅第{ok[i]['run']}次有: {only_b}")
            stable = struct_same and text_same
        elif len(ok) < len(runs):
            stable = False

        summary_path = os.path.join(OUT_DIR, f'{args.order}_summary.json')
        with open(summary_path, 'w', encoding='utf-8') as fp:
            json.dump([{k: v for k, v in r.items() if k != 'text'} for r in runs],
                      fp, ensure_ascii=False, indent=2)
        print(f'\n明细已保存: {summary_path}')
        print('结论: ' + ('抓取稳定（多次结果一致）' if stable else '抓取不稳定或未全部成功，见上方明细'))
        return 0 if stable else 1
    finally:
        if proc and proc.poll() is None:
            print('关闭探测脚本拉起的服务进程')
            proc.terminate()


if __name__ == '__main__':
    sys.exit(main())
