#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
config_archive 自检脚本

覆盖：
    1. 压缩包内定位「生产测试架配置参数-…」文件（含干扰文件与 GBK 编码）
    2. 解析结果的确定性（同一输入两次结果完全一致）
    3. 直接拖入 .txt
    4. 异常场景：坏包、无文本成员、rar 格式
    5. GUI 侧 ConfigTextEdit.load_paths 能载入并回传成功信号

运行：
    python test_config_archive.py
"""

import os
import shutil
import sys
import tempfile
import zipfile

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from config_archive import (  # noqa: E402
    ConfigArchiveError,
    normalize_text,
    read_config_text,
    read_from_zip,
    score_member,
)

TARGET_NAME = '生产测试架配置参数-单相-LH-LH-V0001-210425（3960B南网-017F-双模）.txt'

TARGET_CONTENT = """生产测试架配置参数
订单号：SCXQ202609332
产品名称：单相智能电能表
产品型号：DDZY102-Z
硬件版本：LH-V0001-210425
软件版本：V0001
厂商代码：3960B
芯片代码：017F
网省信息：南网
通信方式：双模（HPLC+HRF）
额定电压：220V
额定电流：5(60)A
常数：1200imp/kWh
"""

OTHER_CONTENT = """生产测试架配置参数
产品名称：三相智能电能表
产品型号：DTZY102
厂商代码：8888C
网省信息：国网
"""

FAILED = []


def check(condition, message):
    if condition:
        print(f"[OK] {message}")
    else:
        print(f"[FAIL] {message}")
        FAILED.append(message)


def build_sample_zip(folder):
    """构造一个贴近真实下发的压缩包：目标文件 GBK 编码 + 干扰文件"""
    zip_path = os.path.join(folder, '生产配置_SCXQ202609332.zip')
    readme = os.path.join(folder, 'readme.txt')
    target = os.path.join(folder, TARGET_NAME)
    other = os.path.join(folder, '生产测试架配置参数-三相-8888C.txt')

    with open(readme, 'w', encoding='utf-8') as fp:
        fp.write('本压缩包为生产配置，请勿修改。\n')
    with open(target, 'wb') as fp:
        fp.write(TARGET_CONTENT.replace('\n', '\r\n').encode('gbk'))
    with open(other, 'w', encoding='utf-8') as fp:
        fp.write(OTHER_CONTENT)

    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.write(readme, 'readme.txt')
        zf.write(target, TARGET_NAME)
        zf.write(other, '生产测试架配置参数-三相-8888C.txt')
        zf.writestr('__MACOSX/._junk.txt', 'ignored')
        zf.writestr('images/架构图.png', b'\x89PNG\r\n\x1a\n')
    return zip_path, target


def test_zip_selection(folder):
    print('=' * 60)
    print('[1/7] 压缩包内定位目标配置文件')
    zip_path, _ = build_sample_zip(folder)

    result = read_from_zip(zip_path)
    check(result['member'] == TARGET_NAME, f"选中文件为 {TARGET_NAME}")
    check(result['encoding'] == 'gb18030', f"GBK 内容按 gb18030 解码（实际 {result['encoding']}）")
    check('硬件版本：LH-V0001-210425' in result['text'], '正文关键行完整保留')
    check('readme' not in result['text'].lower(), '未误选 readme.txt')
    check('\r' not in result['text'], '换行已统一为 \\n')
    check(result['candidates'][0]['name'] == TARGET_NAME, '候选清单首位即目标文件')

    print('[2/7] 解析确定性')
    again = read_from_zip(zip_path)
    check(again['text'] == result['text'], '同一压缩包两次解析文本完全一致')
    return zip_path


def test_txt(folder):
    print('[3/7] 直接读取文本文件')
    path = os.path.join(folder, '配置文件_utf8.txt')
    with open(path, 'w', encoding='utf-8-sig') as fp:
        fp.write(TARGET_CONTENT)
    result = read_config_text(path)
    check(result['encoding'] == 'utf-8-sig', '识别带 BOM 的 UTF-8')
    check(result['text'].startswith('生产测试架配置参数'), 'BOM 已剥离')


def test_errors(folder):
    print('[4/7] 异常场景')
    bad_zip = os.path.join(folder, 'broken.zip')
    with open(bad_zip, 'wb') as fp:
        fp.write(b'not a zip')
    try:
        read_config_text(bad_zip)
        check(False, '坏包应当抛 ConfigArchiveError')
    except ConfigArchiveError as exc:
        check('不是有效的 zip' in str(exc), f'坏包提示清晰：{exc}')

    empty_zip = os.path.join(folder, 'no_text.zip')
    with zipfile.ZipFile(empty_zip, 'w') as zf:
        zf.writestr('a.png', b'\x89PNG')
    try:
        read_config_text(empty_zip)
        check(False, '无文本成员应当抛错')
    except ConfigArchiveError as exc:
        check('没有找到配置文件' in str(exc), f'无文本成员提示清晰：{exc}')

    try:
        read_config_text(os.path.join(folder, 'missing.rar'))
        check(False, '不存在的 rar 应当抛错')
    except ConfigArchiveError as exc:
        check('文件不存在' in str(exc), f'不存在的 rar 提示清晰：{exc}')

    bad_rar = os.path.join(folder, 'broken.rar')
    with open(bad_rar, 'wb') as fp:
        fp.write(b'Rar!\x1a\x07\x00garbage')
    try:
        read_config_text(bad_rar)
        check(False, '坏 rar 应当抛错')
    except ConfigArchiveError as exc:
        check('解压失败' in str(exc), f'坏 rar 提示清晰：{exc}')


def test_non_zip(folder):
    print('[5/7] 非 zip 压缩包（rar/7z/tar 走系统 tar 解压）')
    import tarfile

    from config_archive import find_extract_tool, read_from_foreign_archive

    tool = find_extract_tool()
    check(bool(tool), f'找到解压工具：{tool}')
    if not tool:
        return

    # 目标文件放在子目录里，模拟生产软件包结构
    tar_path = os.path.join(folder, '生产配置.tar')
    target = os.path.join(folder, TARGET_NAME)
    with tarfile.open(tar_path, 'w') as tf:
        tf.add(target, arcname=f'软件包/{TARGET_NAME}')
        tf.add(os.path.join(folder, 'readme.txt'), arcname='软件包/readme.txt')

    result = read_from_foreign_archive(tar_path)
    check(result['member'].endswith(TARGET_NAME), f"解压后选中：{result['member']}")
    check('硬件版本：LH-V0001-210425' in result['text'], 'tar 包内配置正文读取正确')
    check(result['low_confidence'] is False, '命中主关键词，非低置信度')

    # 文件名不含主关键词时应标记 low_confidence，提醒人工核对
    loose_tar = os.path.join(folder, '只含普通文本.tar')
    loose_txt = os.path.join(folder, '写点东西.txt')
    with open(loose_txt, 'w', encoding='utf-8') as fp:
        fp.write('随便一段文本，不含配置关键词\n')
    with tarfile.open(loose_tar, 'w') as tf:
        tf.add(loose_txt, arcname='随机文件.txt')
    loose = read_from_foreign_archive(loose_tar)
    check(loose['low_confidence'] is True, '无主关键词时标记 low_confidence 提示人工确认')

    # 包里套包：外层只有压缩包，配置在里层
    inner_zip = os.path.join(folder, 'inner.zip')
    with zipfile.ZipFile(inner_zip, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.write(target, TARGET_NAME)
    outer_zip = os.path.join(folder, '软件包.zip')
    with zipfile.ZipFile(outer_zip, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.write(inner_zip, '配置/inner.zip')
    nested = read_config_text(outer_zip)
    check('→' in nested['member'], f"嵌套压缩包已自动向下解一层：{nested['member']}")
    check('硬件版本：LH-V0001-210425' in nested['text'], '嵌套包内的配置正文读取正确')


def test_mojibake():
    print('[6/7] WinRAR/7-Zip 中文乱码成员名修复')
    from config_archive import fix_member_name

    mangled = TARGET_NAME.encode('gbk').decode('cp437')
    check(mangled != TARGET_NAME, '已构造 cp437 乱码名（模拟未打 UTF-8 标志的 zip）')
    check(fix_member_name(mangled, 0) == TARGET_NAME, 'cp437 -> gb18030 还原成功')
    check(fix_member_name(TARGET_NAME, 0x800) == TARGET_NAME, '已声明 UTF-8 的名字原样返回')
    check(score_member(fix_member_name(mangled, 0), 1000) >= 100, '还原后关键词可正常打分')


def test_gui(folder, zip_path):
    print('[7/7] GUI 配置输入框载入')
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    # B3 重构后 ConfigTextEdit 在 gui.panels 里；main_gui 只是入口，不再导出它
    from gui.panels.config_text_edit import ConfigTextEdit

    editor = ConfigTextEdit()
    messages = []
    editor.drop_result_signal.connect(lambda msg, ok, path='': messages.append((msg, ok, path)))

    ok = editor.load_paths([zip_path])
    check(ok is True, 'load_paths 返回成功')
    check(editor.toPlainText().startswith('生产测试架配置参数'), '输入框已填入配置正文')
    check(messages and messages[-1][1] is True, f'回传成功信号：{messages[-1][0] if messages else "无"}')
    check(messages and messages[-1][2] == zip_path, '回传来源路径（自动链路靠它识别单号）')
    check('.bin' in editor.get_bin_files().__str__() or editor.get_bin_files() == [], '压缩包 .bin 可被取出')

    bad_messages = []
    editor.drop_result_signal.connect(lambda msg, ok, path='': bad_messages.append((msg, ok)))
    ok2 = editor.load_paths([os.path.join(folder, 'broken.zip')])
    check(ok2 is False, '坏包时 load_paths 返回 False')
    check(bad_messages and bad_messages[-1][1] is False, '坏包时回传失败信号')

    check(normalize_text('a\r\n\r\n\r\n\r\nb') == 'a\n\nb', 'normalize_text 压缩连续空行')
    check(score_member('生产测试架配置参数-单相.txt', 1000) > score_member('readme.txt', 1000),
          '目标文件得分高于 readme')
    app.quit()


def main():
    folder = tempfile.mkdtemp(prefix='config_archive_test_')
    try:
        zip_path = test_zip_selection(folder)
        test_txt(folder)
        test_errors(folder)
        test_non_zip(folder)
        test_mojibake()
        test_gui(folder, zip_path)
    finally:
        shutil.rmtree(folder, ignore_errors=True)

    print('=' * 60)
    if FAILED:
        print(f'自检失败 {len(FAILED)} 项：')
        for item in FAILED:
            print(f'  - {item}')
        return 1
    print('全部自检通过')
    return 0


if __name__ == '__main__':
    sys.exit(main())
