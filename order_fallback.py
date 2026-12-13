#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
订单 HTML 的程序化兜底抽取

背景：步骤 1 依赖模型从订单 HTML 里读「产品软件-备注」，并据此判断是否南网订单。
实测模型偶尔会把「网省信息」漏掉（该订单页面根本没有「省局/网省」字段，只有备注里的
「网省设置：南网标准 60」），一旦漏了就按提示词规则把「是否南网订单」判为「否」，
备注随即被合法地置空，导致步骤 3 把「9.备注」判成不匹配。

本模块不依赖模型，直接从 HTML 抓「产品软件-备注」的原始文本，用于：
- 模型返回的备注为空时补齐；
- 模型返回的网省信息为空时从备注里反推省份；
- 备注表明是南网标准/南网省份时，纠正「否」的判定。

只做补齐与纠正，绝不覆盖模型已给出的非空值。
"""

import html as html_lib
import logging
import re

logger = logging.getLogger("OrderFallback")

# 订单页「产品软件-备注」的标签文字（含 <pre> 与 <textarea> 两种呈现）
REMARK_LABEL = '产品软件-备注'

# 报表列表行区块（order_crawler.inject_report_row 注入）：省局等字段只在列表里出现
REPORT_ROW_SOURCE = '报表列表行'
_REPORT_ROW_SECTION = re.compile(
    r'<section[^>]*data-source="' + REPORT_ROW_SOURCE + r'"[^>]*>([\s\S]*?)</section>',
    re.IGNORECASE,
)
# 表单字段快照区块（order_crawler.inject_form_snapshot 注入）：
# 页面上由脚本赋值、序列化 HTML 里拿不到的字段（芯片代码/厂商代码等）在这里
FORM_SNAPSHOT_SOURCE = '表单字段快照'
_FORM_SNAPSHOT_SECTION = re.compile(
    r'<section[^>]*data-source="' + FORM_SNAPSHOT_SOURCE + r'"[^>]*>([\s\S]*?)</section>',
    re.IGNORECASE,
)
_REPORT_ROW_ITEM = re.compile(r'<th>(.*?)</th>\s*<td>(.*?)</td>', re.IGNORECASE | re.DOTALL)

# 南网覆盖省份（与 config_schema.SOUTH_GRID_PROVINCES 保持一致）
SOUTH_GRID_PROVINCES = ('广东', '广西', '云南', '贵州', '海南')

# 全国省级行政区简称，用于从备注里认出「网省设置云南（64）」这类写法
PROVINCES = (
    '北京', '天津', '河北', '山西', '内蒙古', '辽宁', '吉林', '黑龙江',
    '上海', '江苏', '浙江', '安徽', '福建', '江西', '山东', '河南',
    '湖北', '湖南', '广东', '广西', '海南', '重庆', '四川', '贵州',
    '云南', '西藏', '陕西', '甘肃', '青海', '宁夏', '新疆',
    '香港', '澳门', '台湾',
)

# 备注里「网省设置：xxx」的写法（全角/半角冒号、后接空格或括号）
_PROVINCE_SETTING = re.compile(r'网省设置\s*[:：]\s*([^\s<]{1,20})')

_TAG_RE = re.compile(r'<[^>]+>')


def _clean_text(text: str) -> str:
    """去标签、反转义实体、压缩空白"""
    if not text:
        return ''
    text = _TAG_RE.sub(' ', text)
    text = html_lib.unescape(text)
    return re.sub(r'\s+', ' ', text).strip()


def extract_remarks(html: str):
    """
    抓取订单 HTML 里所有「产品软件-备注」的正文。

    Returns:
        list[str]: 按出现顺序去重后的备注文本（无内容的不计入，全无则返回 []）
    """
    if not html:
        return []

    remarks = []
    for match in re.finditer(re.escape(REMARK_LABEL), html):
        tail = html[match.end():match.end() + 2000]
        # 备注正文优先取 <pre>（OA 表格的只读呈现），退而取 <textarea>
        block = re.search(r'<pre[^>]*>([\s\S]*?)</pre>', tail, re.I)
        if not block:
            block = re.search(r'<textarea[^>]*>([\s\S]*?)</textarea>', tail, re.I)
        if not block:
            continue
        text = _clean_text(block.group(1))
        if text and text not in remarks:
            remarks.append(text)

    return remarks


def extract_report_row_fields(html: str) -> dict:
    """
    解析 order_crawler 注入的「报表列表行」区块。

    订单详情表单里没有「省局」这类字段，值只出现在报表列表行；注入格式为
    <section data-source="报表列表行"><table><tr><th>列名</th><td>值</td></tr>…</table></section>

    Returns:
        dict: 列名 -> 值（无该区块时返回空字典）
    """
    return _parse_marked_section(_REPORT_ROW_SECTION, html)


def extract_form_snapshot_fields(html: str) -> dict:
    """
    解析「表单字段快照」区块（运行时 DOM 读出来的字段值）。

    这一块解决的是「页面上有、HTML 里没有」：OA 表单大量字段的值是脚本赋给
    input.value 的，`page.content()` 序列化时拿不到，只有运行时 DOM 才有。

    Returns:
        dict: 字段名 -> 值（无该区块时返回空字典）
    """
    return _parse_marked_section(_FORM_SNAPSHOT_SECTION, html)


def _parse_marked_section(section_pattern, html: str) -> dict:
    """把带标记区块里的 <th>/<td> 对解析成字典"""
    if not html:
        return {}

    section = section_pattern.search(html)
    if not section:
        return {}

    fields = {}
    for label, value in _REPORT_ROW_ITEM.findall(section.group(1)):
        key = _clean_text(label)
        if key and key not in fields:
            fields[key] = _clean_text(value)
    return fields



def extract_province(remark: str) -> str:
    """
    从备注文本反推省份简称。

    支持「网省设置：南网标准 60」（无省份，返回空）、「网省设置云南（64）」（返回云南）、
    「网省设置：广东」等写法；否则在整段文本里找省级名称。
    """
    if not remark:
        return ''

    setting = _PROVINCE_SETTING.search(remark)
    if setting:
        token = setting.group(1)
        for province in PROVINCES:
            if token.startswith(province) or province in token:
                return province

    for province in PROVINCES:
        if province in remark:
            return province

    return ''


def is_south_remark(remark: str) -> bool:
    """备注是否指向南网订单：出现「南网」字样，或出现南网覆盖省份"""
    if not remark:
        return False
    if '南网' in remark:
        return True
    return any(province in remark for province in SOUTH_GRID_PROVINCES)


def _target_index(target, targets) -> int:
    """在 _all_products 里定位 result 对应的下标（按产品名称+序号匹配）"""
    name = str(target.get('产品名称', '')).strip()
    serial = str(target.get('序号', '')).strip()
    for index, item in enumerate(targets):
        if item is target:
            return index
        if name and str(item.get('产品名称', '')).strip() == name:
            if not serial or str(item.get('序号', '')).strip() == serial:
                return index
    return 0


def _remark_for(index: int, remarks) -> str:
    """按产品序号取备注：条目多于产品时按序取，不足时复用最后一条"""
    if not remarks:
        return ''
    if index < len(remarks):
        return remarks[index]
    return remarks[-1]


def _fill_one(target: dict, remark: str, notes: list, prefix: str):
    """给单个产品补齐备注 / 网省信息 / 是否南网订单，只填空值与错误判定"""
    if not isinstance(target, dict):
        return

    if remark and not str(target.get('备注', '')).strip():
        target['备注'] = remark
        notes.append(f"{prefix}备注为空，已从 HTML 补齐（{len(remark)} 字符）")

    source_remark = str(target.get('备注', '')).strip()

    if not str(target.get('网省信息', '')).strip():
        province = extract_province(source_remark)
        if province:
            target['网省信息'] = province
            notes.append(f"{prefix}网省信息为空，已从备注反推为「{province}」")

    if is_south_remark(source_remark) and str(target.get('是否南网订单', '')).strip() != '是':
        original = str(target.get('是否南网订单', '')).strip() or '空'
        target['是否南网订单'] = '是'
        notes.append(f"{prefix}备注含南网特征，是否南网订单由「{original}」修正为「是」")

    # 白名单开关写在「产品软件信息-备注」里（如「白名单打开」），
    # 单独取出来，步骤3 才能和配置的「白名单开关状态：01(打开)」直接比对
    try:
        from config_fields import extract_whitelist_from_remark

        whitelist = extract_whitelist_from_remark(source_remark)
        if whitelist and str(target.get('白名单开关', '')).strip() != whitelist:
            target['白名单开关'] = whitelist
            notes.append(f"{prefix}白名单开关：{whitelist}（取自备注）")
    except Exception:  # noqa: BLE001
        logger.debug("白名单开关提取失败（忽略）", exc_info=True)


def _normalize_province_field(target: dict, notes: list, prefix: str):
    """
    网省信息只保留省份名。

    模型有时会把列表行的「省局=南网」直接写进网省信息，但「南网」不是省份，
    和配置侧的「广东」比对必然不匹配。能认出省份就归一成省份，认不出就清空。
    """
    if not isinstance(target, dict):
        return

    raw = str(target.get('网省信息', '')).strip()
    if not raw:
        return

    province = ''
    for candidate in PROVINCES:
        if candidate in raw:
            province = candidate
            break

    if province and province != raw:
        target['网省信息'] = province
        notes.append(f"{prefix}网省信息「{raw}」归一为「{province}」")
    elif not province:
        target['网省信息'] = ''
        notes.append(f"{prefix}网省信息「{raw}」不是省份，已清空（南网只用于判断是否南网订单）")


def _validate_province_evidence(target: dict, html: str, notes: list, prefix: str):
    """
    网省信息必须能在订单 HTML 里找到出处。

    模型偶尔会「按经验」填一个省份（实测把「南网标准 60」猜成云南），页面里根本没有这个字，
    这种值在步骤 3 只会造成假差异，直接清掉。
    """
    if not isinstance(target, dict) or not html:
        return

    value = str(target.get('网省信息', '')).strip()
    if not value:
        return

    province = ''
    for candidate in PROVINCES:
        if candidate in value:
            province = candidate
            break
    if not province:
        return

    if province in html:
        return

    target['网省信息'] = ''
    notes.append(f"{prefix}网省信息「{value}」在订单页面里找不到出处，已清空（疑似模型臆造）")


def _apply_report_row(targets, row: dict, notes: list, prefix: str = '报表列表行'):
    """
    用报表列表行的「省局」等字段补齐订单级信息。

    省局的值可能是「南网」（只说明是南网订单、没有具体省份），也可能是「广东」这类省份。
    """
    if not row:
        return

    branch = str(row.get('省局', '')).strip()
    if not branch:
        return

    province = ''
    for candidate in PROVINCES:
        if candidate in branch:
            province = candidate
            break

    is_south = ('南网' in branch) or bool(province and province in SOUTH_GRID_PROVINCES)

    for target in targets:
        if not isinstance(target, dict):
            continue
        # 只在订单侧没有省份时补；「南网」不是省份，不写进网省信息
        if province and not str(target.get('网省信息', '')).strip():
            target['网省信息'] = province
            notes.append(f"{prefix}省局=「{branch}」，网省信息补齐为「{province}」")
        if is_south and str(target.get('是否南网订单', '')).strip() != '是':
            original = str(target.get('是否南网订单', '')).strip() or '空'
            target['是否南网订单'] = '是'
            notes.append(f"{prefix}省局=「{branch}」，是否南网订单由「{original}」修正为「是」")


def _apply_form_snapshot(targets, snapshot: dict, notes: list, prefix: str = '表单字段快照'):
    """
    用运行时 DOM 快照补齐「页面上有、HTML 里没有」的字段。

    只补标准字段里可以确定归属的：厂商代码 / 芯片代码 / 网省信息（省局），
    以及据此判断是否南网订单。产品级字段（硬件信息等）不在这里补，避免多产品错配。
    """
    if not snapshot:
        return

    code_map = {'厂商代码': '厂商代码', '芯片代码': '芯片代码'}
    for field_name, snapshot_key in code_map.items():
        value = str(snapshot.get(snapshot_key, '')).strip()
        if not value:
            continue
        for target in targets:
            if not isinstance(target, dict):
                continue
            if str(target.get(field_name, '')).strip():
                continue
            target[field_name] = value
            notes.append(f"{prefix}{field_name}为空，已从运行时 DOM 补齐为「{value}」")

    # 省局同样可能只在快照里
    _apply_report_row(targets, snapshot, notes, prefix=f'{prefix}省局')


def apply_order_fallback(result: dict, html: str, notes: list = None):
    """
    对步骤 1 的结果做程序化兜底。

    Args:
        result: 步骤 1 归一化后的订单信息（可含 _all_products）
        html: 原始订单 HTML（缓存里的 html_content）
        notes: 可选，外部收集说明的列表；不传则内部新建

    Returns:
        list[str]: 本次实际做的补齐说明（为空表示无需兜底）
    """
    if not isinstance(result, dict) or not result or not html:
        return []

    sink = [] if notes is None else notes
    start = len(sink)

    all_products = result.get('_all_products')
    if not isinstance(all_products, list):
        all_products = []

    remarks = extract_remarks(html)
    if remarks:
        # result 可能是 _all_products 里某一个的副本，按产品名称/序号定位下标
        index = _target_index(result, all_products) if all_products else 0
        _fill_one(result, _remark_for(index, remarks), sink, '订单信息')

        for position, item in enumerate(all_products):
            if item is result:
                continue
            _fill_one(item, _remark_for(position, remarks), sink, f'产品{position + 1}')

    # 列表行是订单级信息（省局等），对所有产品生效
    row = extract_report_row_fields(html)
    targets = [result] + [item for item in all_products if item is not result]
    if row:
        _apply_report_row(targets, row, sink)

    # 运行时 DOM 快照：补「页面上有、HTML 里没有」的字段（厂商代码/芯片代码等）
    snapshot = extract_form_snapshot_fields(html)
    if snapshot:
        _apply_form_snapshot(targets, snapshot, sink)

    # 网省信息必须是省份名：「南网」这类值清空，带多余文字的归一成省份
    for position, target in enumerate(targets):
        prefix = '订单信息' if position == 0 else f'产品{position}'
        _normalize_province_field(target, sink, prefix)
        # 再校验出处：页面里找不到这个省份就清空（防止模型臆造）
        _validate_province_evidence(target, html, sink, prefix)

    added = sink[start:]
    for note in added:
        logger.info("订单兜底：%s", note)
    return added

