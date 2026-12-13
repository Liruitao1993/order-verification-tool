---
name: order_config_audit
description: 同时完成订单 HTML 抽取、生产配置抽取与 10 字段比对的端到端核查技能
allowed-tools: ["order_extract", "config_extract", "config_key_info", "extract_archive", "verify_fields", "show_result", "crawl_order", "service_health", "list_files", "read_file", "grep_files", "list_orders", "recent_audits", "update_skill", "create_skill", "write_file", "edit_file", "run_command"]
max-iterations: 20
---

# 订单 + 配置端到端核查

## 输入

- 订单号（用于定位已抓取的 `普通订单_<单号>_detail.html` 或 `html_cache/<单号>.json`）
- 压缩包/配置文件（`extract_archive` 返回的 `config_path`，如 `tmp_agent_workspace/config_<单号>.txt`）

## 输出契约

1. 订单侧 10 字段 JSON（顺序固定）：序号、产品名称、产品硬件信息、产品软件信息、版本信息、厂商代码、芯片代码、网省信息、是否南网订单、备注。
2. 配置侧 10 字段 JSON（同上顺序）。
3. 比对结果 JSON：含 `10.总体结论`（匹配成功/部分匹配/匹配失败）与 `11.不匹配项` 数组，每项写明字段名、订单值、配置值、证据（文件名 + 字段名/行号 + 原文片段）。

## 硬性规则

1. 订单字段只用 `order_extract(html_path)` 抽取；配置字段只用 `config_extract(config_path)` 抽取，禁止把整份正文塞进 `config_text`。
2. 页面/配置里没有的字段一律留空字符串，禁止用型号、物料编码、文件夹名推断。
3. 「厂商代码」「芯片代码」只取同名字段原文（如 `LH（力合微）` → `LH`）；禁止把「芯片ID=不设置」当成芯片代码。
4. 「网省信息」只写省份名；「南网」不是省份；配置信息条目[01] 为「未知」时写「未知」并保留原文证据。
5. 「是否南网订单」：配置成员名/目录含「南网」或订单省局为「南网」即「是」。
6. 「备注」原样照抄，保留 `=`、空格、换行，不重排；配置备注取 Bootloader/硬件/软件版本块整段。
7. 比对前先人工复核一次两侧 JSON，发现工具抖动（备注为空、南网判定不一致）必须按原文行纠正后再落盘。
8. 结论必须带证据：文件名 + 字段名/行号 + 原文片段。

## 工作流程

1. `list_orders(order_number)` 找订单 HTML，`order_extract(html_path)` 抽订单 10 字段；
2. `extract_archive(archive_path, order_number)` 解压，`config_extract(config_path)` 抽配置 10 字段；
3. `config_key_info(config_path)` 复核信息条目（**按标签**：外部厂商代码 / 外部芯片代码 / 外部版本日期 / 外部版本号，别看 `[0X]` 编号）与版本块原文；
4. `verify_fields(order_json, config_json)` 比对；
5. `show_result(result_json, open_dialog=true)` 展示结论与不匹配项；
6. 把本次发现的规则漏洞用 `update_skill` 追加到对应技能。
