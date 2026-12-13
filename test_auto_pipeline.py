#!/usr/bin/env -S python
# -*- coding: utf-8 -*-

"""
自检：拖包一键链路 + 服务端日志订阅

离线部分（默认）：
- 订单号识别（文件名 / 配置文本 / 无 / 多个）
- 自动开关：拖包成功后是否自动启动链路
- 链路状态：抓取中/核查中时不重复启动
- ServiceLogThread 的增量拉取（用桩 HTTP 服务）

用法：
    python test_auto_pipeline.py
"""

import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtCore import QCoreApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import gui.main_window as mw_module  # noqa: E402
from gui.threads import ServiceLogThread  # noqa: E402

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


def case_detect():
    print('\n[1] 订单号识别')
    window = mw_module.MainWindow()

    cases = [
        ('SCXQ202609332软件包-WW26090211.rar', '', 'SCXQ202609332'),
        ('', '订单编号：SCXQ202609331 客户：xx', 'SCXQ202609331'),
        ('配置包.zip', '厂商代码：LH', ''),
        ('SCXQ202609332_变更-1.0.rar', '', 'SCXQ202609332-1.0'),
    ]
    for path, text, expected in cases:
        got = window._detect_order_number(path, text)
        check(got == expected, f'{path or "文本"} → {expected or "空"}', got)

    # 文件名优先于文本
    got = window._detect_order_number('SCXQ202609335.rar', '里面有 SCXQ202609336')
    check(got == 'SCXQ202609335', '文件名优先', got)
    window.close()


def case_auto_trigger():
    print('\n[2] 拖包自动触发')
    window = mw_module.MainWindow()
    start_calls = []

    window.start_auto_pipeline = lambda order: start_calls.append(order)
    window.auto_pipeline_checkbox.setChecked(True)
    window.on_config_dropped('✅ 已载入配置：x.txt', True, 'SCXQ202609332软件包.rar')
    check(start_calls == ['SCXQ202609332'], '勾选时自动启动链路', str(start_calls))

    start_calls.clear()
    window.auto_pipeline_checkbox.setChecked(False)
    window.on_config_dropped('✅ 已载入配置：x.txt', True, 'SCXQ202609332软件包.rar')
    check(start_calls == [], '未勾选时不启动', str(start_calls))

    start_calls.clear()
    window.auto_pipeline_checkbox.setChecked(True)
    window.on_config_dropped('✅ 已载入配置：x.txt', True, 'config.zip')
    check(start_calls == [], '识别不到单号时只提示不启动', str(start_calls))
    window.close()


def case_guard_running():
    print('\n[3] 运行中不重复启动')
    window = mw_module.MainWindow()

    class FakeThread:
        def isRunning(self):
            return True

    window.crawler_thread = FakeThread()
    started = []
    window.on_crawl_button_clicked = lambda auto=False: started.append(auto)
    window.start_auto_pipeline('SCXQ202609332')
    check(started == [], '抓取中时跳过自动链路', str(started))
    window.crawler_thread = None
    window.close()


def case_service_log_thread():
    print('\n[4] 服务端日志增量订阅')
    payloads = [
        {'offset': 10, 'lines': ['line-1', 'line-2'], 'size': 10},
        {'offset': 20, 'lines': ['line-3'], 'size': 20},
    ]

    class Handler(BaseHTTPRequestHandler):
        index = 0

        def do_GET(self):  # noqa: N802
            body = payloads[min(Handler.index, len(payloads) - 1)]
            Handler.index += 1
            data = __import__('json').dumps(body).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = HTTPServer(('127.0.0.1', 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    received = []
    app = QCoreApplication.instance()
    worker = ServiceLogThread(f'http://127.0.0.1:{port}', interval_ms=200)
    worker.lines_signal.connect(lambda lines: received.extend(lines))
    worker.start()

    import time
    deadline = time.time() + 5
    while time.time() < deadline and len(received) < 3:
        app.processEvents()
        time.sleep(0.05)

    worker.stop()
    worker.wait(2000)
    server.shutdown()

    check(received[:3] == ['line-1', 'line-2', 'line-3'], '按偏移量拿到增量日志', str(received))


def main():
    print('=' * 70)
    print('自检：拖包一键链路 + 服务端日志订阅')
    print('=' * 70)

    app = QApplication.instance() or QApplication([])

    case_detect()
    case_auto_trigger()
    case_guard_running()
    case_service_log_thread()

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
