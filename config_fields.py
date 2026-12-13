#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
生产配置的派生字段

有两类信息在配置文本里不是「字段: 值」的写法，但业务上确定对应：

1. 压缩包里的 `.bin` 文件名 —— 就是订单侧的「产品软件信息」（如
   `LDSX_3960B_HSNW698(STD)_AMR(STD)_017F(2M_POE_Z0_2606120925)_B1010.bin`）；
2. 配置文本「信息条目」里的户外码：`外部版本日期` + `外部版本号` 合起来是订单侧的
   「版本信息」，格式 `V<版本号>-<YYMMDD>`（外部版本号 0001 + 外部版本日期 21-04-25
   → `V0001-210425`，订单页原文就是 `V0001-210425`）；`外部厂商代码` / `外部芯片代码`
   就是订单侧的「厂商代码」「芯片代码」。

**按标签取，绝不按「信息条目[0X]」的编号取。** 编号在不同模板里会整体错位：

    SCXQ202609332:  [02] 外部厂商代码  [03] 外部芯片代码  [04] 外部版本日期  [05] 外部版本号
    SCXQ202612044:  [03] 外部厂商代码  [04] 外部芯片代码  [05] 外部版本日期  [06] 外部版本号

写死编号时，第二种配置就会取到「内部厂商代码」甚至取空 —— 这正是曾经的线上问题。

本模块只做这几类推导，不改模型已经给出的其它字段。
"""

import logging
import os
import re
import unicodedata
from typing import Dict, Iterable, List, Optional, Tuple

logger = logging.getLogger("ConfigFields")


def _entry_remainder(config_text: str, label: str) -> str:
    """
    取「信息条目」里某一行的标签后半段原文（只看标签，不看 [0X] 编号）。

    Returns:
        str: 标签之后的内容（已去首尾空白）；没有这个标签返回空串
    """
    if not config_text or not label:
        return ''
    for raw_line in str(config_text).splitlines():
        position = raw_line.find(label)
        if position < 0:
            continue
        return raw_line[position + len(label):].strip()
    return ''


def _code_after(config_text: str, label: str) -> str:
    """标签后面的第一个字母数字串（如 CT / LH / 90）"""
    remainder = _entry_remainder(config_text, label)
    match = re.match(r'[（(\["\'\s]*([A-Za-z0-9]+)', remainder)
    return match.group(1) if match else ''


def _date_after(config_text: str, label: str) -> str:
    """标签后面的日期原文（如 21-04-25 / 2021/4/25）"""
    remainder = _entry_remainder(config_text, label)
    match = re.search(r'(\d{2,4}\s*[-/.]\s*\d{1,2}\s*[-/.]\s*\d{1,2})', remainder)
    return match.group(1) if match else ''


def _version_after(config_text: str, label: str) -> str:
    """标签后面的版本号（如 0001 / 2603）"""
    remainder = _entry_remainder(config_text, label)
    match = re.search(r'([A-Za-z0-9]+(?:[.\-][A-Za-z0-9]+)*)', remainder)
    return match.group(1) if match else ''

# 白名单开关状态：01(打开) / 00(关闭) / 02(关闭)
_WHITELIST_PATTERN = re.compile(
    r'白名单\s*(?:开关)?\s*状态\s*[:：]?\s*([0-9A-Za-z]{1,4})?\s*[（(]?\s*'
    r'(打开|开启|启用|关闭|关掉|禁用|开|关)?'
)

WHITELIST_OPEN_WORDS = ('打开', '开启', '启用', '开')
WHITELIST_CLOSE_WORDS = ('关闭', '关掉', '禁用', '关')
# 开关状态码：01=打开；00/02=关闭（南网配置里 02 也是关）
WHITELIST_OPEN_CODES = ('01', '1')
WHITELIST_CLOSE_CODES = ('00', '02', '2', '0')


def normalize_date(raw: str) -> str:
    """
    把 21-04-25 / 2021-04-25 / 21/4/25 统一成 YYMMDD。

    Returns:
        str: 6 位日期；解析失败返回空字符串
    """
    if not raw:
        return ''
    parts = re.split(r'[-/.\s]+', raw.strip())
    parts = [part for part in parts if part]
    if len(parts) != 3:
        return ''
    try:
        year, month, day = int(parts[0]), int(parts[1]), int(parts[2])
    except ValueError:
        return ''

    if year > 99:  # 2021 → 21
        year %= 100
    return f'{year:02d}{month:02d}{day:02d}'


def derive_version_info(config_text: str) -> str:
    """
    从配置「外部版本号」+「外部版本日期」推导「版本信息」（V<版本号>-<YYMMDD>）。

    Returns:
        str: 如 V0001-210425；缺任一项返回空字符串
    """
    if not config_text:
        return ''

    version = _version_after(config_text, '外部版本号')
    date = normalize_date(_date_after(config_text, '外部版本日期'))
    if not version or not date:
        return ''
    return f'V{version}-{date}'


def derive_vendor_code(config_text: str) -> str:
    """取配置里的「外部厂商代码」（如 CT）；不是「内部厂商代码」"""
    return _code_after(config_text, '外部厂商代码')


def derive_chip_code(config_text: str) -> str:
    """取配置里的「外部芯片代码」（如 90）；不是「内部芯片代码」"""
    return _code_after(config_text, '外部芯片代码')


def derive_inner_vendor_code(config_text: str) -> str:
    """「内部厂商代码」——只用来诊断「模型是不是取错成内部码」，不参与输出"""
    return _code_after(config_text, '内部厂商代码')


def derive_inner_chip_code(config_text: str) -> str:
    """「内部芯片代码」——同上，仅诊断用"""
    return _code_after(config_text, '内部芯片代码')


def derive_whitelist_state(config_text: str) -> Tuple[str, str]:
    """
    从配置文本取「白名单开关状态」。

    配置里写成 `白名单开关状态：01(打开)`，状态码与文字都可能出现其中一种，
    统一归成「打开 / 关闭」。

    Returns:
        (状态, 原始片段)；识别不出返回 ('', '')
    """
    match = _WHITELIST_PATTERN.search(config_text or '')
    if not match:
        return '', ''
    code = (match.group(1) or '').strip()
    word = (match.group(2) or '').strip()

    if word:
        if any(word.startswith(item) for item in WHITELIST_OPEN_WORDS):
            return '打开', match.group(0).strip()
        if any(word.startswith(item) for item in WHITELIST_CLOSE_WORDS):
            return '关闭', match.group(0).strip()
    if code in WHITELIST_OPEN_CODES:
        return '打开', match.group(0).strip()
    if code in WHITELIST_CLOSE_CODES:
        return '关闭', match.group(0).strip()
    return '', match.group(0).strip()


def extract_whitelist_from_remark(remark: str) -> str:
    """
    从订单「产品软件信息-备注」里取白名单要求（如「白名单打开」）。

    Returns:
        '打开' / '关闭' / ''
    """
    text = str(remark or '')
    if '白名单' not in text:
        return ''
    match = re.search(r'白名单\s*(?:开关)?\s*[:：]?\s*(打开|开启|启用|关闭|关掉|禁用|开|关)', text)
    if not match:
        return ''
    word = match.group(1)
    if any(word.startswith(item) for item in WHITELIST_CLOSE_WORDS):
        return '关闭'
    if any(word.startswith(item) for item in WHITELIST_OPEN_WORDS):
        return '打开'
    return ''


def product_name_from_archive(paths: Optional[Iterable[str]]) -> str:
    """
    从压缩包内的相对路径推出「产品名称」——压缩包**第 2 层目录名**。

    压缩包结构固定为：`<单号软件包目录>/<产品目录>/<配置文件或 .bin>`，
    其中第 2 层目录名就是订单侧的「产品名称」（如 `LME3960单相双模模块`）。
    只有一个产品目录时才返回，否则（多产品/无目录）返回空字符串，交给模型值。

    Args:
        paths: 包内相对路径列表（配置文件 member 和/或 .bin 文件路径）
    """
    candidates = set()
    for path in paths or []:
        segments = [seg for seg in re.split(r'[\\/]+', str(path or '').strip()) if seg]
        if not segments:
            continue
        directories = segments[:-1]  # 去掉文件名
        if not directories:
            continue
        # 包内有两级目录时取第 2 层；只有一层目录时（包内直接是产品目录）就用这一层
        candidates.add(directories[1] if len(directories) >= 2 else directories[0])

    if len(candidates) != 1:
        return ''
    name = candidates.pop().strip()
    if not name or not _looks_like_product_folder(name):
        return ''
    return name


def product_names_from_archive(paths: Optional[Iterable[str]]) -> list:
    """
    返回压缩包里所有像「产品目录」的候选名称（按出现顺序去重）。

    与 :func:`product_name_from_archive` 的区别：那个只在唯一时给出答案，
    这个把全部候选都给出来，供 GUI 按「订单侧产品名称」做模糊匹配
    （多产品压缩包 / 不知哪一个时才用得上）。
    """
    names = []
    for path in paths or []:
        segments = [seg for seg in re.split(r'[\\/]+', str(path or '').strip()) if seg]
        directories = segments[:-1]  # 去掉文件名
        if not directories:
            continue
        candidate = (directories[1] if len(directories) >= 2 else directories[0]).strip()
        if candidate and candidate not in names and _looks_like_product_folder(candidate):
            names.append(candidate)
    return names


def normalize_product_key(name: str) -> str:
    """产品名归一（去空白/标点、全角转半角、小写），用于两侧模糊匹配"""
    text = unicodedata.normalize('NFKC', str(name or '')).lower()
    return re.sub(r'[^0-9a-z\u4e00-\u9fff]+', '', text)


def match_archive_product(archive_names: Optional[Iterable[str]],
                          order_names: Optional[Iterable[str]]) -> tuple:
    """
    用压缩包里的产品目录名去匹配订单侧产品名称。

    只做了三层：整体相等 → 互相包含（较长一方 ≥ 4 字符）→ 英文/数字 token 重合（≥ 4 字符）。
    任何一层有多个候选命中就不猜，返回空，交给人工选。

    Returns:
        (压缩包里的产品名, 命中的订单产品名)；匹配不上返回 ('', '')。
    """
    archive_candidates = [str(name).strip() for name in (archive_names or []) if str(name).strip()]
    order_candidates = [str(name).strip() for name in (order_names or []) if str(name).strip()]
    if not archive_candidates or not order_candidates:
        return '', ''

    archive_keys = {name: normalize_product_key(name) for name in archive_candidates}

    for order_name in order_candidates:
        order_key = normalize_product_key(order_name)
        if not order_key:
            continue
        hits = [name for name, key in archive_keys.items() if key and key == order_key]
        if len(hits) == 1:
            return hits[0], order_name

    for order_name in order_candidates:
        order_key = normalize_product_key(order_name)
        if not order_key:
            continue
        hits = [name for name, key in archive_keys.items()
                if key and (key in order_key or order_key in key)
                and min(len(key), len(order_key)) >= 4]
        if len(hits) == 1:
            return hits[0], order_name

    for order_name in order_candidates:
        order_tokens = {token for token in re.split(r'[^0-9A-Za-z]+', order_name) if len(token) >= 4}
        if not order_tokens:
            continue
        hits = [name for name in archive_candidates
                if any(token.lower() in name.lower() for token in order_tokens)]
        if len(hits) == 1:
            return hits[0], order_name

    # 最后一层：汉字字符集重叠（如包内「LME3960单相双模模块」对订单「单相双模模块(南网)」）
    for order_name in order_candidates:
        order_key = normalize_product_key(order_name)
        if len(order_key) < 4:
            continue
        order_chars = set(order_key)
        scored = []
        for name, key in archive_keys.items():
            if len(key) < 4:
                continue
            common = len(order_chars & set(key))
            # 以较短一方为分母：包内多了 LME3960 前缀、订单多了「(南网)」都能对上
            ratio = common / min(len(order_chars), len(key))
            if common >= 4 and ratio >= 0.7:
                scored.append((ratio, name))
        if scored:
            scored.sort(reverse=True)
            # 两个候选得分接近就不猜（如单相/三相都能对上时宁可让员工选）
            if len(scored) == 1 or (scored[0][0] - scored[1][0]) >= 0.1:
                return scored[0][1], order_name

    return '', ''


def _looks_like_product_folder(name: str) -> bool:
    """排除明显不是产品名的目录（配置目录、说明目录、版本目录等）"""
    lowered = name.lower()
    if lowered.endswith(('.txt', '.bin', '.ini', '.csv', '.log', '.pdf')):
        return False
    if any(word in name for word in ('生产测试架', '说明', '模板', '备份', 'readme', '文档')):
        return False
    # 第 1 层是「<单号>软件包」这类订单级目录，不是产品名
    if '软件包' in name or re.match(r'^[A-Z]{2,5}\d{8,12}', name):
        return False
    # 形如 LME3960_xxx_V1.002 的工装/脚本标识不是目录名
    return not re.match(r'^[A-Za-z0-9_&\-\.]+_V\d', name)


def pick_bin_file(bin_files: Optional[Iterable[str]], product_name: str = '') -> str:
    """
    在压缩包的 .bin 文件里挑出对应该产品的那个。

    只有一就返回它；多个时优先名称里含产品名关键词的，其次取最长（信息最全）的。
    """
    names = [os.path.basename(str(name)) for name in (bin_files or []) if str(name).strip()]
    if not names:
        return ''
    if len(names) == 1:
        return names[0]

    tokens = [token for token in re.split(r'[^0-9A-Za-z]+', product_name or '') if len(token) >= 4]
    for name in names:
        if any(token.lower() in name.lower() for token in tokens):
            return name

    return max(names, key=len)


def _digits(value: str) -> str:
    """只留数字，用于比较不同写法的同一版本（V0001-210425 / 0001 (21-04-25)）"""
    return re.sub(r'\D', '', value or '')


def is_partial_version(current: str, derived: str) -> bool:
    """
    模型给的「版本信息」是否只是推导值的一部分。

    最常见的情况是模型只抄了日期（`21-04-25`），漏掉外部版本号；
    此时数字串是推导值数字串的子串，应改用完整推导值。
    """
    current_digits = _digits(current)
    derived_digits = _digits(derived)
    return (
        bool(current_digits)
        and len(derived_digits) > len(current_digits)
        and current_digits in derived_digits
    )


def same_version_content(current: str, derived: str) -> bool:
    """
    两个版本串是否只是写法/顺序不同（如 `21-04-25 0001` 与 `V0001-210425`）。

    比数字多重集：日期与版本号的数字完全相同、只是排列或分隔符不同 → 视为同一个版本；
    模型把同一版本写了两遍（`21-04-25 (0001); 21-04-25 (0001)`）也算同内容。
    """
    current_digits = _digits(current)
    derived_digits = _digits(derived)
    if not current_digits or not derived_digits:
        return False
    if sorted(current_digits) == sorted(derived_digits):
        return True
    residue = current_digits
    while derived_digits and derived_digits in residue:
        residue = residue.replace(derived_digits, '', 1)
    if residue == '':
        return True
    # 写两遍时剩下的那半可能只是顺序不同（210425 + 0001）
    return sorted(residue) == sorted(derived_digits)


def enrich_config_info(
    info: Dict[str, str],
    config_text: str,
    bin_files: Optional[Iterable[str]] = None,
    archive_paths: Optional[Iterable[str]] = None,
) -> Tuple[Dict[str, str], List[str]]:
    """
    给配置侧抽取结果补上派生的「产品名称」「产品软件信息」与「版本信息」。

    Args:
        info: 已归一化的 10 字段
        config_text: 配置原文
        bin_files: 压缩包内的 .bin 文件名列表（也能当目录名依据）
        archive_paths: 包内其它相对路径（选定配置文件的 member 等），用于取第 2 层目录名

    Returns:
        (补齐后的字典, 说明列表)
    """
    notes: List[str] = []
    if not isinstance(info, dict):
        return info, notes

    product_name = str(info.get('产品名称', ''))

    # 压缩包第 2 层目录名就是产品名称：比模型从正文里猜的可靠得多
    folder_name = product_name_from_archive(
        list(bin_files or []) + list(archive_paths or [])
    )
    if folder_name:
        current = str(info.get('产品名称', '')).strip()
        if current != folder_name:
            info['产品名称'] = folder_name
            notes.append(
                f"产品名称取压缩包第 2 层目录名：{folder_name}"
                + (f"（原值：{current}）" if current else "（原值：空）")
            )
        product_name = folder_name

    if not str(info.get('序号', '')).strip():
        # 配置侧就是单个产品，序号固定为 1（否则比对会凭空多一条「序号不匹配」）
        info['序号'] = '1'

    # .bin 文件名就是「产品软件信息」：模型有时会写成版本串，这里以压缩包为准
    bin_name = pick_bin_file(bin_files, product_name)
    if bin_name:
        current = str(info.get('产品软件信息', '')).strip()
        if current != bin_name:
            info['产品软件信息'] = bin_name
            notes.append(
                f"产品软件信息取压缩包内 .bin 文件名：{bin_name}"
                + (f"（原值：{current}）" if current else "（原值：空）")
            )

    derived = derive_version_info(config_text)
    if derived:
        current = str(info.get('版本信息', '')).strip()
        if not current:
            info['版本信息'] = derived
            notes.append(f"版本信息为空，由「外部版本号+外部版本日期」推导为 {derived}")
        elif current.replace(' ', '').upper() == derived.upper():
            pass  # 模型已给出同样的版本，保持原样
        elif is_partial_version(current, derived) or same_version_content(current, derived):
            # 只给了日期、或只是写法/顺序不同 → 统一成 V<版本号>-<YYMMDD>
            info['版本信息'] = derived
            notes.append(f"版本信息由「外部版本号+外部版本日期」统一为 {derived}"
                         f"（模型给出：{current}）")
        else:
            # 配置里的信息条目是唯一权威来源（实测模型会给出与原文无关的值）
            info['版本信息'] = derived
            notes.append(f"版本信息以配置「外部版本号+外部版本日期」为准：{derived}"
                         f"（模型给出：{current}）")

    # 厂商代码 / 芯片代码：只认「外部厂商代码」「外部芯片代码」，模型取成内部码要改回来。
    # 顺序固定：先外部，再内部；内部码只用来在日志里说清楚「为什么被覆盖」。
    code_rules = (
        ('厂商代码', '外部厂商代码', '内部厂商代码',
         derive_vendor_code, derive_inner_vendor_code),
        ('芯片代码', '外部芯片代码', '内部芯片代码',
         derive_chip_code, derive_inner_chip_code),
    )
    for field, outer_label, inner_label, outer_func, inner_func in code_rules:
        derived_code = outer_func(config_text)
        if not derived_code:
            continue
        current = str(info.get(field, '')).strip()
        if current == derived_code:
            continue
        info[field] = derived_code
        if not current:
            notes.append(f"{field}从配置「{outer_label}」补齐：{derived_code}")
        elif current == inner_func(config_text):
            notes.append(f"{field}取成了「{inner_label}」{current}，"
                         f"已按配置改为「{outer_label}」：{derived_code}")
        else:
            notes.append(f"{field}以配置「{outer_label}」为准：{derived_code}"
                         f"（模型给出：{current}）")

    # 白名单开关：配置里写「白名单开关状态：01(打开)」，订单侧写在备注里，比对时直接对这两个值
    whitelist, raw = derive_whitelist_state(config_text)
    if whitelist:
        current = str(info.get('白名单开关', '')).strip()
        if current != whitelist:
            info['白名单开关'] = whitelist
            notes.append(f"白名单开关状态：{whitelist}（配置原文「{raw}」"
                         + (f"，原值：{current}）" if current else "）"))

    for note in notes:
        logger.info("配置派生字段：%s", note)
    return info, notes
