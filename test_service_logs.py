#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
服务端日志链路自检

覆盖「GUI 日志页签看不到抓取过程」这类问题：
- 日志文件必须是 UTF-8（老版本被 GBK handler 写过，GUI 读到乱码）
- order_crawler / oa_session 里大量 print 必须转成日志行落盘（否则 /logs/tail 永远只有任务级几行）
- /logs/tail 只吃完整行，慢速写入时不会把半行（甚至半个汉字）读走
- 老 GBK 日志文件仍能读出来

用法：python test_service_logs.py
"""

import asyncio
import logging
import os
import sys
import tempfile
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

PASSED = 0
FAILED = []


def check(condition, name, detail=''):
    global PASSED
    if condition:
        PASSED += 1
        print(f'  ✅ {name}')
    else:
        FAILED.append(name)
        print(f'  ❌ {name}' + (f'：{detail}' if detail else ''))


def _drop_file_handlers():
    """清掉 root 上的文件 handler，避免测试期间的日志写进真实 logs/"""
    root = logging.getLogger()
    for handler in list(root.handlers):
        if hasattr(handler, 'baseFilename'):
            root.removeHandler(handler)
            try:
                handler.close()
            except Exception:  # noqa: BLE001
                pass


def _file_handlers():
    return [h for h in logging.getLogger().handlers if hasattr(h, 'baseFilename')]


def case_setup_logging():
    print('\n[1] 日志文件（UTF-8 + 不重复装 handler）')
    import crawler_service as cs

    tmp = tempfile.mkdtemp(prefix='svc_log_')
    path = os.path.join(tmp, 'crawler_service.log')
    _drop_file_handlers()
    cs.LOG_PATH = path
    cs._setup_logging()

    handlers = _file_handlers()
    check(len(handlers) == 1, '装了 1 个文件 handler', str(len(handlers)))
    logging.getLogger('CaseTest').info('中文日志测试：白名单开关状态 01')
    raw = open(path, 'rb').read()
    try:
        text = raw.decode('utf-8')
        decoded = True
    except UnicodeDecodeError:
        text, decoded = '', False
    check(decoded, '日志文件是合法 UTF-8（不是 GBK 乱码）')
    check('中文日志测试' in text, '中文写入正常', text[:60])

    # 重复初始化不应该叠加 handler（否则每行日志写两遍）
    cs._setup_logging()
    check(len(_file_handlers()) == 1, '重复初始化不重复加 handler',
          str(len(_file_handlers())))

    # 老 GBK handler 抢占同一路径时会被摘掉重装
    _drop_file_handlers()
    legacy = logging.FileHandler(path, encoding='gbk')
    logging.getLogger().addHandler(legacy)
    cs._setup_logging()
    encodings = [(getattr(h, 'encoding', '') or '').lower() for h in _file_handlers()]
    check(all('g' not in enc for enc in encodings), '旧的 GBK handler 被替换掉', str(encodings))


def case_tail_complete_lines():
    print('\n[2] /logs/tail 只取完整行')
    import crawler_service as cs

    tmp = tempfile.mkdtemp(prefix='svc_tail_')
    path = os.path.join(tmp, 'crawler_service.log')
    cs.LOG_PATH = path

    with open(path, 'wb') as handle:
        handle.write('第一行\n第二行\n半'.encode('utf-8'))   # 最后一行故意没写完
    data = asyncio.run(cs.logs_tail(offset=0, limit=400))
    check(data['lines'] == ['第一行', '第二行'], '半行不返回', str(data['lines']))
    check(data['offset'] == len('第一行\n第二行\n'.encode('utf-8')), 'offset 停在最后一个换行',
          str(data['offset']))

    # 那一行写完之后，从上次 offset 接着读能完整拿到
    with open(path, 'ab') as handle:
        handle.write('个汉字\n'.encode('utf-8'))
    data2 = asyncio.run(cs.logs_tail(offset=data['offset'], limit=400))
    check(data2['lines'] == ['半' + '个汉字'], '续读拼回完整行（中文没被截断）', str(data2['lines']))

    # 没有新内容时不重复返回
    data3 = asyncio.run(cs.logs_tail(offset=data2['offset'], limit=400))
    check(data3['lines'] == [] and data3['offset'] == data2['offset'], '无新增返回空',
          str(data3))


def case_tail_encoding_and_limit():
    print('\n[3] 老 GBK 日志与 limit')
    import crawler_service as cs

    tmp = tempfile.mkdtemp(prefix='svc_gbk_')
    path = os.path.join(tmp, 'crawler_service.log')
    cs.LOG_PATH = path
    with open(path, 'wb') as handle:
        handle.write('登录态已保存\n抓取完成\n'.encode('gb18030'))
    data = asyncio.run(cs.logs_tail(offset=0, limit=400))
    check(data['lines'] == ['登录态已保存', '抓取完成'], 'GBK 老日志能正确解码', str(data['lines']))

    # 同一文件里前半段 GBK、后半段 UTF-8（老版本写的 + 新版本追加）：逐行解码都要对
    with open(path, 'wb') as handle:
        handle.write('旧行：浏览器已启动\n'.encode('gb18030'))
        handle.write('新行：报表列表行已抓取\n'.encode('utf-8'))
    data = asyncio.run(cs.logs_tail(offset=0, limit=400))
    check(data['lines'] == ['旧行：浏览器已启动', '新行：报表列表行已抓取'],
          'GBK/UTF-8 混排文件逐行解码都不花', str(data['lines']))

    with open(path, 'wb') as handle:
        for index in range(50):
            handle.write(f'行{index}\n'.encode('utf-8'))
    data = asyncio.run(cs.logs_tail(offset=0, limit=10))
    check(len(data['lines']) == 10 and data['lines'][-1] == '行49', 'limit 只留最后 N 行',
          str(data['lines'][-2:]))

    # 文件被清空/轮转后 offset 超界要能自愈
    with open(path, 'wb') as handle:
        handle.write('新的一行\n'.encode('utf-8'))
    data = asyncio.run(cs.logs_tail(offset=999999, limit=10))
    check(data['lines'] == ['新的一行'], '日志被截断后自动从头读', str(data['lines']))


def case_rotate_legacy_log():
    print('\n[3b] 旧的 GBK 日志自动归档')
    import crawler_service as cs

    tmp = tempfile.mkdtemp(prefix='svc_rotate_')
    path = os.path.join(tmp, 'crawler_service.log')
    with open(path, 'wb') as handle:
        handle.write('老的 GBK 内容\n'.encode('gb18030'))

    _drop_file_handlers()
    old_log_dir = cs.LOG_DIR
    cs.LOG_DIR, cs.LOG_PATH = tmp, path
    try:
        cs._setup_logging()
        logging.getLogger('CaseTest').info('归档后新写的一行')
        encodings = [(getattr(h, 'encoding', '') or '').lower() for h in _file_handlers()]
        check(all('g' not in enc for enc in encodings), '归档后只剩 utf-8 handler', str(encodings))
        content = open(path, 'rb').read()
        try:
            text, ok = content.decode('utf-8'), True
        except UnicodeDecodeError:
            text, ok = '', False
        check(ok and '归档后新写的一行' in text, '新日志文件是干净 UTF-8', text[:80])
        legacy = [name for name in os.listdir(tmp) if name.startswith('crawler_service_legacy_')]
        check(len(legacy) == 1, '旧文件已改名归档', str(os.listdir(tmp)))
        if legacy:
            old = open(os.path.join(tmp, legacy[0]), 'rb').read()
            check(old.decode('gb18030').startswith('老的 GBK 内容'), '归档文件内容没丢')
    finally:
        cs.LOG_DIR, cs.LOG_PATH = old_log_dir, os.path.join(old_log_dir, 'crawler_service.log')


def case_print_bridge():
    print('\n[4] print → 日志（爬虫模块用 print 写进度）')
    import crawler_service as cs

    tmp = tempfile.mkdtemp(prefix='svc_bridge_')
    path = os.path.join(tmp, 'crawler_service.log')
    _drop_file_handlers()
    cs.LOG_PATH = path
    cs._setup_logging()

    original_out, original_err = sys.stdout, sys.stderr
    try:
        cs.install_output_bridge()
        check(sys.stdout is not original_out, 'stdout 已被桥接')
        print('✓ 报表列表行已抓取：5 个字段（省局=南网）')
        print('  ✓ 切换到页签：电网市场生产需求单')
        sys.stdout.flush()
    finally:
        sys.stdout, sys.stderr = original_out, original_err

    text = open(path, encoding='utf-8').read()
    check('报表列表行已抓取' in text, 'print 内容进了日志文件', text[-120:])
    check('电网市场生产需求单' in text, '连续 print 行都保留')
    check('crawler' in text, '日志里标了来源', text[-80:])

    data = asyncio.run(cs.logs_tail(offset=0, limit=400))
    check(any('报表列表行' in line for line in data['lines']), '/logs/tail 能读到 print 行',
          str(data['lines'][-2:]))


def main():
    print('=' * 70)
    print('服务端日志链路自检')
    print('=' * 70)

    for case in (case_setup_logging, case_tail_complete_lines,
                 case_tail_encoding_and_limit, case_rotate_legacy_log, case_print_bridge):
        try:
            case()
        except Exception as exc:  # noqa: BLE001
            check(False, f'{case.__name__} 抛异常', f'{type(exc).__name__}: {exc}')
            traceback.print_exc()

    _drop_file_handlers()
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
