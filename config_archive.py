#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
生产配置压缩包解析模块

用途：
    生产配置信息通常以 zip 压缩包形式下发，包内是一批纯文本配置文件，
    文件名形如：
        生产测试架配置参数-单相-LH-LH-V0001-210425（3960B南网-017F-双模）.txt
    本模块负责：打开压缩包 -> 在包内定位该配置文件 -> 解码为稳定文本，
    供 GUI 直接填入「生产配置信息」输入框、再交给步骤 2 的 AI 提取。

设计原则：
    1. 纯逻辑、无 Qt 依赖，可独立测试；
    2. 解码顺序固定（utf-8-sig -> utf-8 -> gb18030 -> big5），同一输入永远得到同一文本；
    3. 定位失败时给出候选清单，不静默返回空串。
"""

import io
import logging
import os
import re
import shutil
import subprocess
import tempfile
import zipfile

logger = logging.getLogger("ConfigArchive")

# 可当作「配置文本」处理的扩展名（压缩包内命名大小写不定，统一小写比较）
TEXT_EXTENSIONS = ('.txt', '.text', '.csv', '.log', '.ini', '.cfg', '.dat', '.conf')

# 主关键词：文件名里出现即高度可能是目标文件
PRIMARY_KEYWORDS = ('生产测试架配置参数', '生产配置参数', '配置参数', '测试架配置')

# 辅助关键词：用于在多个候选间打分（产品形态/厂商/版本特征）
SECONDARY_KEYWORDS = (
    '单相', '三相', 'lh', 'hh', 'v0001', '南网', '国网', '双模', '单模',
    '3960b', '017f', '模组', '载波',
)

# 明显不是配置正文的文件名特征，命中即降权
NEGATIVE_KEYWORDS = ('readme', '说明', '模板', 'template', 'sample', '示例', 'old', '旧版', '备份', 'bak')

# 单个成员解压上限，防止误拖入超大包
MAX_MEMBER_BYTES = 8 * 1024 * 1024

# 非 zip 压缩包（rar/7z/tar 等）解压后最多接受的文件数，防止误拖入超大包
MAX_ARCHIVE_FILES = 3000

# 可解压非 zip 格式的外部工具（Windows 10 1803+ 自带 tar.exe，即 bsdtar/libarchive）
EXTRACT_TOOL_CANDIDATES = ('tar', 'bsdtar')
WINDOWS_TAR = r'C:\Windows\System32\tar.exe'

# 候选清单最多回传条数（用于界面/日志提示）
MAX_CANDIDATES = 10

# 包内文件清单最多回传条数（写进配置落盘文件的头部，供 agent 判断目录与 .bin）
MAX_MEMBERS = 200

# 嵌套压缩包（包里套包）最多再往下解一层，避免无限递归
MAX_NESTING = 1

ARCHIVE_EXTENSIONS = ('.zip', '.jar', '.rar', '.7z', '.tar', '.gz', '.tgz', '.bz2', '.xz')


class ConfigArchiveError(Exception):
    """压缩包/文本解析失败（携带可直接展示给用户的中文原因）"""


def _decode_bytes(data: bytes):
    """按固定顺序尝试解码，返回 (文本, 编码名)。全部失败则抛 ConfigArchiveError。"""
    if not data:
        return '', 'utf-8'

    tried = []
    for encoding in ('utf-8-sig', 'utf-8', 'gb18030', 'big5'):
        try:
            return data.decode(encoding), encoding
        except (UnicodeDecodeError, LookupError) as exc:
            tried.append(f"{encoding}({exc.__class__.__name__})")

    raise ConfigArchiveError("无法识别配置文件编码，已尝试：" + "、".join(tried))


def normalize_text(text: str) -> str:
    """统一换行与空白，保证同一文件每次得到完全一致的文本。"""
    if not text:
        return ''
    # 去掉 NUL 与零宽字符，统一换行
    text = text.replace('\x00', '').replace('\ufeff', '')
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    # 去掉行尾空白（含全角空格），保留行首缩进语义
    text = '\n'.join(line.rstrip() for line in text.split('\n'))
    # 压缩连续空行，避免 AI 输入出现大段空白影响稳定性
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def is_text_member(name: str) -> bool:
    """压缩包成员是否可能是配置文本"""
    lower = name.lower()
    return lower.endswith(TEXT_EXTENSIONS)


def fix_member_name(name: str, flag_bits: int = 0) -> str:
    """
    修复中文压缩包的成员名乱码。

    WinRAR / 7-Zip 在中文 Windows 上默认按 GBK 存文件名字节，且不打 UTF-8 标志位
    （zipfile 的 flag_bits & 0x800 为 0），Python 会按 cp437 解码成乱码，
    导致「生产测试架配置参数…」这类关键词匹配全部失配。这里按 cp437 -> gb18030 还原。
    """
    if not name:
        return name
    if flag_bits & 0x800:  # 已声明 UTF-8，无需处理
        return name
    try:
        raw = name.encode('cp437')
    except UnicodeEncodeError:
        return name  # 含 cp437 之外的字符，说明本来就是正常 Unicode
    for encoding in ('gb18030', 'utf-8'):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return name


def score_member(name: str, size: int = 0) -> int:
    """
    给压缩包成员打分，分数越高越可能是目标配置文件。
    返回 -1 表示不参与候选（非文本文件、目录、隐藏文件）。
    """
    if not name or name.endswith('/'):
        return -1
    base = os.path.basename(name)
    if not is_text_member(base):
        return -1
    # 跳过 macOS 打包残留与隐藏文件
    if name.startswith('__MACOSX/') or base.startswith('.'):
        return -1

    lower = base.lower()
    if base.startswith('~$'):
        return -1

    score = 0
    for keyword in PRIMARY_KEYWORDS:
        if keyword in base:
            score += 100
            break
    for keyword in SECONDARY_KEYWORDS:
        if keyword in lower:
            score += 10
    for keyword in NEGATIVE_KEYWORDS:
        if keyword in lower:
            score -= 60
    if lower.endswith('.txt'):
        score += 5
    # 同一主关键词下，体积更大的通常是正文而非占位文件（最多加 5 分）
    score += min(size // 2048, 5)
    return score


def list_candidates(zip_path: str):
    """列出压缩包内所有可作配置文本的成员，按分数从高到低排序。"""
    if not os.path.isfile(zip_path):
        raise ConfigArchiveError(f"文件不存在：{zip_path}")

    try:
        with zipfile.ZipFile(zip_path) as zf:
            infos = zf.infolist()
    except zipfile.BadZipFile:
        raise ConfigArchiveError("不是有效的 zip 压缩包（可能已损坏或为 rar/7z 格式，请改用 zip）")
    except Exception as exc:
        raise ConfigArchiveError(f"读取压缩包失败：{exc}")

    scored = []
    for info in infos:
        display_name = fix_member_name(info.filename, info.flag_bits)
        score = score_member(display_name, info.file_size)
        if score >= 0:
            scored.append({
                'name': display_name,
                'raw_name': info.filename,
                'size': info.file_size,
                'score': score,
            })

    scored.sort(key=lambda item: (-item['score'], -item['size'], item['name']))
    return scored


def _read_member(zf, info):
    """读取单个成员（带体积上限）"""
    if info.file_size > MAX_MEMBER_BYTES:
        raise ConfigArchiveError(
            f"配置文件过大（{info.file_size} 字节），已超过 {MAX_MEMBER_BYTES} 字节上限：{info.filename}"
        )
    with zf.open(info) as fp:
        return fp.read(MAX_MEMBER_BYTES + 1)


def _summarize_tool_error(completed) -> str:
    """把解压工具的多行报错压成一句可读提示"""
    raw = completed.stderr or completed.stdout or b''
    if not raw:
        return f'退出码 {completed.returncode}'
    text, _ = _decode_bytes(raw)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    # bsdtar 会补一句没信息量的汇总行，过滤掉
    meaningful = [line for line in lines if 'error exit delayed' not in line.lower()]
    detail = '；'.join((meaningful or lines)[-2:])
    return detail[:200] or f'退出码 {completed.returncode}'


def _nested_archives(names):
    """从成员名里挑出嵌套的压缩包（按扩展名）"""
    found = []
    for name in names:
        base = os.path.basename(name)
        if base.startswith('.'):
            continue
        if os.path.splitext(base)[1].lower() in ARCHIVE_EXTENSIONS:
            found.append(name)
    return found


def _extract_member_to_temp(zip_path, member_name, suffix=''):
    """把 zip 内的一个成员解到临时文件，返回路径（调用方负责删除）"""
    with zipfile.ZipFile(zip_path) as zf:
        info = zf.getinfo(member_name)
        if info.file_size > MAX_MEMBER_BYTES * 8:
            raise ConfigArchiveError(f"嵌套压缩包过大：{member_name}")
        data = zf.read(info)
    fd, temp_path = tempfile.mkstemp(prefix='nested_', suffix=suffix or os.path.splitext(member_name)[1])
    with os.fdopen(fd, 'wb') as fp:
        fp.write(data)
    return temp_path


def read_from_zip(zip_path: str, member_name: str = None, depth: int = 0):
    """
    从压缩包中提取配置文本。

    Args:
        zip_path: 压缩包路径
        member_name: 指定成员名（None 则自动挑选得分最高的）
        depth: 内部递归深度（包内再套包时使用）

    Returns:
        dict: text / member / encoding / candidates / size
    """
    candidates = list_candidates(zip_path)
    if not candidates:
        # 包里没有文本文件：如果套了下一层压缩包，再解一层（默认最多一层）
        if depth < MAX_NESTING:
            with zipfile.ZipFile(zip_path) as zf:
                nested = _nested_archives([info.filename for info in zf.infolist()])
            if nested:
                nested.sort(key=lambda name: -score_member(os.path.basename(name)))
                temp_path = _extract_member_to_temp(zip_path, nested[0])
                try:
                    logger.info(f"压缩包内未找到配置文本，转为解析嵌套包：{nested[0]}")
                    result = read_config_text(temp_path, depth=depth + 1)
                    result['member'] = f"{nested[0]} → {result['member']}"
                    return result
                finally:
                    try:
                        os.remove(temp_path)
                    except OSError:
                        pass
        raise ConfigArchiveError(
            "压缩包里没有找到配置文件（支持 " + "、".join(TEXT_EXTENSIONS) + "），请确认包内容"
        )

    chosen = candidates[0]
    if member_name:
        normalized = member_name.replace('\\', '/').lower()
        for item in candidates:
            if normalized in (item['name'].replace('\\', '/').lower(),
                              item['raw_name'].replace('\\', '/').lower()):
                chosen = item
                break
        else:
            raise ConfigArchiveError(f"压缩包内找不到文件：{member_name}")

    target_raw = chosen['raw_name']
    target_name = chosen['name']

    try:
        with zipfile.ZipFile(zip_path) as zf:
            try:
                info = zf.getinfo(target_raw)
            except KeyError:
                # 成员名大小写/路径写法不一致时做一次宽松匹配
                matched = [i for i in zf.infolist()
                           if i.filename.replace('\\', '/').lower() == target_raw.replace('\\', '/').lower()]
                if not matched:
                    raise ConfigArchiveError(f"压缩包内找不到文件：{target_name}")
                info = matched[0]
            raw = _read_member(zf, info)
    except ConfigArchiveError:
        raise
    except Exception as exc:
        raise ConfigArchiveError(f"读取压缩包成员失败：{exc}")

    text, encoding = _decode_bytes(raw)
    text = normalize_text(text)
    if not text:
        raise ConfigArchiveError(f"配置文件内容为空：{target_name}")

    logger.info(f"已从压缩包提取配置：{os.path.basename(zip_path)} -> {target_name}（{encoding}，{len(text)} 字）")
    with zipfile.ZipFile(zip_path) as zf:
        members = [fix_member_name(info.filename, info.flag_bits) for info in zf.infolist()]
        bin_files = [
            fix_member_name(info.filename, info.flag_bits)
            for info in zf.infolist()
            if info.filename.lower().endswith('.bin')
        ]
    return {
        'text': text,
        'member': target_name,
        'encoding': encoding,
        'size': len(raw),
        'candidates': candidates[:MAX_CANDIDATES],
        'bin_files': bin_files,
        'members': [name for name in members if not name.endswith('/')][:MAX_MEMBERS],
        'archive': os.path.basename(zip_path),
    }


def read_text_file(file_path: str):
    """直接读取文本配置文件（拖入 .txt 的场景）"""
    if not os.path.isfile(file_path):
        raise ConfigArchiveError(f"文件不存在：{file_path}")

    try:
        with open(file_path, 'rb') as fp:
            raw = fp.read(MAX_MEMBER_BYTES + 1)
    except OSError as exc:
        raise ConfigArchiveError(f"读取文件失败：{exc}")

    if len(raw) > MAX_MEMBER_BYTES:
        raise ConfigArchiveError(f"文件过大（超过 {MAX_MEMBER_BYTES} 字节）：{file_path}")

    text, encoding = _decode_bytes(raw)
    text = normalize_text(text)
    if not text:
        raise ConfigArchiveError(f"文件内容为空：{file_path}")

    # 同一目录下的 .bin 也是有效信息（.bin 文件名 = 产品软件信息）
    folder = os.path.dirname(os.path.abspath(file_path))
    try:
        bin_files = [name for name in os.listdir(folder) if name.lower().endswith('.bin')]
    except OSError:
        bin_files = []

    return {
        'text': text,
        'member': os.path.basename(file_path),
        'encoding': encoding,
        'size': len(raw),
        'candidates': [],
        'low_confidence': False,
        'bin_files': bin_files,
        'members': [os.path.basename(file_path)] + bin_files,
        'archive': '',
    }


# ---------------------------------------------------------------- 非 zip 压缩包（rar / 7z / tar …）

def find_extract_tool():
    """找一个能解 rar/7z 的外部解压工具；找不到返回 None"""
    for name in EXTRACT_TOOL_CANDIDATES:
        path = shutil.which(name)
        if path:
            return path
    if os.path.exists(WINDOWS_TAR):
        return WINDOWS_TAR
    return None


def _score_extracted(rel_path: str, size: int):
    """按相对路径给解压出来的文件打分（复用 zip 的规则）"""
    normalized = rel_path.replace('\\', '/')
    return score_member(normalized, size)


def read_from_foreign_archive(archive_path: str, depth: int = 0):
    """
    用外部解压工具（Windows 自带 tar/bsdtar）解开 rar/7z/tar 等，
    在解压目录里复用同一套关键词打分挑出配置文件。

    实现要点：
        - 解压到临时目录，读完即删；
        - 只读取临时目录内的文件（防路径穿越）；
        - 没有文本文件时，若包内还套了压缩包，再解一层（最多 MAX_NESTING 层）；
        - 文件名不含主关键词时标记 low_confidence，由界面提示人工确认。
    """
    tool = find_extract_tool()
    if not tool:
        raise ConfigArchiveError(
            "解压 rar/7z 需要系统自带 tar（Windows 10 1803+ 具备）或已安装 7-Zip/WinRAR。"
            "当前未找到可用工具，请先手动解压后拖入 .txt"
        )

    if not os.path.isfile(archive_path):
        raise ConfigArchiveError(f"文件不存在：{archive_path}")

    temp_dir = tempfile.mkdtemp(prefix='config_archive_')
    try:
        try:
            completed = subprocess.run(
                [tool, '-xf', archive_path, '-C', temp_dir],
                capture_output=True,
                timeout=180,
            )
        except subprocess.TimeoutExpired:
            raise ConfigArchiveError("解压超时（超过 180 秒），请检查压缩包是否过大或已损坏")
        except OSError as exc:
            raise ConfigArchiveError(f"调用解压工具失败：{exc}")

        if completed.returncode != 0:
            raise ConfigArchiveError(
                f"解压失败：{_summarize_tool_error(completed)}"
                "（加密压缩包请先解密，或手动解压后拖入 .txt）"
            )

        root = os.path.realpath(temp_dir)
        collected = []
        nested_files = []
        bin_files = []
        for current, _dirs, files in os.walk(temp_dir):
            for name in files:
                full = os.path.join(current, name)
                real = os.path.realpath(full)
                if not real.startswith(root + os.sep) and real != root:
                    continue  # 防路径穿越
                rel = os.path.relpath(full, temp_dir)
                if name.lower().endswith('.bin'):
                    # .bin 文件名就是产品软件信息（订单侧「产品软件信息」全称）
                    bin_files.append(rel.replace('\\', '/'))
                try:
                    size = os.path.getsize(full)
                except OSError:
                    continue
                score = _score_extracted(rel, size)
                if score >= 0:
                    collected.append({
                        'name': rel.replace('\\', '/'),
                        'size': size,
                        'score': score,
                        'full_path': full,
                    })
                elif os.path.splitext(name)[1].lower() in ARCHIVE_EXTENSIONS:
                    nested_files.append(full)
                if len(collected) > MAX_ARCHIVE_FILES:
                    raise ConfigArchiveError(
                        f"压缩包内文本文件超过 {MAX_ARCHIVE_FILES} 个，请先手动解压后拖入目标 .txt"
                    )

        if not collected:
            # 生产「软件包」常常是包里套包：再往下一层找
            if nested_files and depth < MAX_NESTING:
                nested_files.sort(key=lambda p: -score_member(os.path.basename(p)))
                logger.info(f"包内没有文本配置，转为解析嵌套包：{os.path.basename(nested_files[0])}")
                result = read_config_text(nested_files[0], depth=depth + 1)
                result['member'] = f"{os.path.basename(nested_files[0])} → {result['member']}"
                return result
            raise ConfigArchiveError(
                "压缩包里没有找到可读的配置文件（支持 "
                + "、".join(TEXT_EXTENSIONS) + "），请确认包内容或手动解压后拖入 .txt"
            )

        collected.sort(key=lambda item: (-item['score'], -item['size'], item['name']))
        best = collected[0]
        if best['size'] > MAX_MEMBER_BYTES:
            raise ConfigArchiveError(
                f"配置文件过大（{best['size']} 字节）：{best['name']}"
            )

        result = read_text_file(best['full_path'])
        result['member'] = best['name']
        result['candidates'] = [
            {'name': item['name'], 'size': item['size'], 'score': item['score']}
            for item in collected[:MAX_CANDIDATES]
        ]
        if bin_files:
            result['bin_files'] = bin_files
        # 包内文件清单（写进配置落盘文件头部，agent 才能看到目录结构与 .bin）
        result['members'] = sorted(
            os.path.relpath(os.path.join(current, name), temp_dir).replace('\\', '/')
            for current, _dirs, files in os.walk(temp_dir)
            for name in files
        )[:MAX_MEMBERS]
        result['archive'] = os.path.basename(archive_path)
        # 没有命中「生产测试架配置参数」等主关键词时，提示人工确认
        result['low_confidence'] = best['score'] < 100
        result['tool'] = os.path.basename(tool)
        logger.info(
            f"已从 {os.path.basename(archive_path)} 解压并提取配置：{best['name']}（{result['encoding']}）"
        )
        return result
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def read_config_text(path: str, depth: int = 0):
    """
    统一入口：按扩展名分派，返回 {'text', 'member', 'encoding', 'size', 'candidates'}。
    .zip/.jar 走内置 zipfile；.rar/.7z/.tar 等走外部解压工具；其余按文本读取。
    depth 仅内部递归使用（包内套包）。
    """
    if not path:
        raise ConfigArchiveError("未提供文件路径")

    ext = os.path.splitext(path)[1].lower()
    if ext in ('.zip', '.jar'):
        return read_from_zip(path, depth=depth)
    if ext in ('.rar', '.7z', '.tar', '.gz', '.tgz', '.bz2', '.xz'):
        return read_from_foreign_archive(path, depth=depth)
    return read_text_file(path)


def describe_candidates(candidates) -> str:
    """把候选清单转成一行提示文本（用于日志/界面）"""
    if not candidates:
        return ''
    parts = [f"{item['name']}（{item['size']} B）" for item in candidates[:3]]
    return "候选文件：" + "、".join(parts)
