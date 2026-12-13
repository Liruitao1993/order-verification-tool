#!/usr/bin/env -S python
# -*- coding: utf-8 -*-

"""
自检：GUI 线程层（gui/threads/）

不连真实服务，用假客户端验证状态机：
- 服务端健康检查（True/False/异常）
- 抓取轮询：queued → running → completed / failed / cancelled / 超时
- 类是否确实来自 gui.threads（B1 迁移目标）

用法：
    python test_gui_threads.py
"""

import os
import sys

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication  # noqa: E402

import gui.threads.crawl_worker_thread as crawl_module  # noqa: E402
from gui.threads import CrawlWorkerThread, ServerCheckThread  # noqa: E402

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


class FakeApi:
    """按预设序列返回状态的假客户端"""

    def __init__(self, statuses, start_result=None):
        self.statuses = list(statuses)
        self.start_result = start_result if start_result is not None else {'task_id': 't1'}
        self.stopped = []

    def start_crawl(self, order_number, login_url='', username='', password=''):
        return self.start_result

    def get_crawl_status(self, task_id):
        if not self.statuses:
            return {'status': 'running', 'result': {}}
        return self.statuses.pop(0)

    def stop_task(self, task_id):
        self.stopped.append(task_id)
        return True


class FakeHealthApi:
    def __init__(self, result=True, raises=False):
        self.result = result
        self.raises = raises

    def health_check(self):
        if self.raises:
            raise RuntimeError('boom')
        return self.result


def run_thread(thread):
    """同步跑一遍 run()（不启动 Qt 事件循环）"""
    thread.run()


def case_module_origin():
    print('\n[1] 类来源（B1 迁移检查）')
    check(CrawlWorkerThread.__module__ == 'gui.threads.crawl_worker_thread',
          'CrawlWorkerThread 来自 gui.threads', CrawlWorkerThread.__module__)
    check(ServerCheckThread.__module__ == 'gui.threads.server_check_thread',
          'ServerCheckThread 来自 gui.threads', ServerCheckThread.__module__)
    check(crawl_module.MAX_POLL_SECONDS == 900, '轮询上限 900s（排队场景）', str(crawl_module.MAX_POLL_SECONDS))


def case_health():
    print('\n[2] 健康检查线程')
    for label, api, expected in (
        ('正常返回 True', FakeHealthApi(True), True),
        ('正常返回 False', FakeHealthApi(False), False),
        ('客户端抛异常 → False', FakeHealthApi(raises=True), False),
    ):
        received = []
        thread = ServerCheckThread(api)
        thread.finished_signal.connect(lambda value: received.append(value))
        run_thread(thread)
        check(received == [expected], label, str(received))


def case_crawl_flow():
    print('\n[3] 抓取轮询状态机')
    api = FakeApi([
        {'status': 'queued'},
        {'status': 'running'},
        {'status': 'completed', 'result': {'html': '<html/>'}},
    ])
    thread = CrawlWorkerThread(api, 'SCXQ1', '', '', '')
    logs, progress, finished = [], [], []
    thread.log_signal.connect(logs.append)
    thread.progress_signal.connect(lambda value, text: progress.append((value, text)))
    thread.finished_signal.connect(lambda ok, msg, data: finished.append((ok, msg, data)))
    thread.msleep = lambda _ms: None

    run_thread(thread)
    check(thread.task_id == 't1', '记录 task_id', str(thread.task_id))
    check(any('排队等待' in text for _, text in progress), '识别 queued 并提示排队', str(progress))
    check(finished and finished[0][0] is True, 'completed → 成功', str(finished))
    check(finished and finished[0][2] == {'html': '<html/>'}, '透传结果数据', str(finished))


def case_crawl_failures():
    print('\n[4] 失败分支')
    for status, keyword in (('failed', '抓取失败'), ('cancelled', '已被取消')):
        api = FakeApi([{'status': status, 'message': 'boom'}])
        thread = CrawlWorkerThread(api, 'SCXQ1', '', '', '')
        finished = []
        thread.finished_signal.connect(lambda ok, msg, data: finished.append((ok, msg)))
        thread.msleep = lambda _ms: None
        run_thread(thread)
        check(finished and finished[0][0] is False and keyword in finished[0][1],
              f'{status} → 失败并提示', str(finished))

    api = FakeApi([], start_result={})
    thread = CrawlWorkerThread(api, 'SCXQ1', '', '', '')
    finished = []
    thread.finished_signal.connect(lambda ok, msg, data: finished.append((ok, msg)))
    run_thread(thread)
    check(finished and not finished[0][0], '启动失败（无 task_id）也报错', str(finished))


def case_timeout_and_stop():
    print('\n[5] 超时与停止')
    original = crawl_module.MAX_POLL_SECONDS
    crawl_module.MAX_POLL_SECONDS = 2
    try:
        api = FakeApi([{'status': 'running'}, {'status': 'running'}, {'status': 'running'}])
        thread = CrawlWorkerThread(api, 'SCXQ1', '', '', '')
        finished = []
        thread.finished_signal.connect(lambda ok, msg, data: finished.append((ok, msg)))
        thread.msleep = lambda _ms: None
        run_thread(thread)
        check(finished and '超时' in finished[0][1], '循环耗尽 → 超时', str(finished))
    finally:
        crawl_module.MAX_POLL_SECONDS = original

    api = FakeApi([{'status': 'running'}])
    thread = CrawlWorkerThread(api, 'SCXQ1', '', '', '')
    finished = []
    thread.finished_signal.connect(lambda ok, msg, data: finished.append((ok, msg)))
    thread.msleep = lambda _ms: None
    thread.task_id = 't1'
    thread.stop()
    check(api.stopped == ['t1'], 'stop() 会请求服务端取消', str(api.stopped))
    run_thread(thread)
    check(finished and '停止' in finished[0][1], '已停止时不继续轮询', str(finished))


def main():
    print('=' * 70)
    print('GUI 线程层自检（gui/threads/）')
    print('=' * 70)

    app = QApplication.instance() or QApplication([])

    case_module_origin()
    case_health()
    case_crawl_flow()
    case_crawl_failures()
    case_timeout_and_stop()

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
