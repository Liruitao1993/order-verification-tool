<!-- TRELLIS:START -->
# Trellis Instructions

These instructions are for AI assistants working in this project.

This project is managed by Trellis. The working knowledge you need lives under `.trellis/`:

- `.trellis/workflow.md` — development phases, when to create tasks, skill routing
- `.trellis/spec/` — package- and layer-scoped coding guidelines (read before writing code in a given layer)
- `.trellis/workspace/` — per-developer journals and session traces
- `.trellis/tasks/` — active and archived tasks (PRDs, research, jsonl context)

If a Trellis command is available on your platform (e.g. `/trellis:finish-work`, `/trellis:continue`), prefer it over manual steps. Not every platform exposes every command.

If you're using Codex or another agent-capable tool, additional project-scoped helpers may live in:
- `.agents/skills/` — reusable Trellis skills
- `.codex/agents/` — optional custom subagents

Managed by Trellis. Edits outside this block are preserved; edits inside may be overwritten by a future `trellis update`.

<!-- TRELLIS:END -->

# 订单审核工具 — 项目说明（给 AI 与新人）

面向生产订单的核查工具：桌面客户端（PySide6）抓取 OA 订单详情，调用大模型把「订单要求」与「生产配置」比对，输出差异结论。Python 3.13 + Windows 桌面环境，单机使用，无 Web 前端、无数据库服务。

## 常用命令

| 目的 | 命令 | 说明 |
|------|------|------|
| 启动 GUI（开发） | `python main_gui.py` | **唯一可用的 GUI 入口**，主窗口在其中 |
| 启动爬虫服务 | `python start_server.py` | uvicorn 监听 `0.0.0.0:8000` |
| 打包客户端 | `python -m PyInstaller --noconfirm build_exe.spec` | 产物 `dist/订单审核工具.exe` |
| 打包服务端 | `python build_server_exe.py` | 产物 `dist/订单审核服务.exe` |
| 健康检查 | `curl http://127.0.0.1:8000/health` | 服务存活探测 |
| 依赖安装 | `pip install -r requirements.txt`、`python -m playwright install` | Playwright 浏览器需单独安装 |
| 自检：配置压缩包 | `python test_config_archive.py` | 压缩包定位 / 编码 / 异常 / GUI 载入 |
| 自检：爬虫稳定性 | `python test_crawler_stability.py --runs 2` | 同一订单重复抓取，比对结构/文本指纹 |
| 自检：步骤 2 AI | `python test_step2_ai.py --runs 3` | 配置文本 → 10 字段 JSON，含确定性比对 |
| 自检：端到端 | `python test_full_flow.py --order <单号>` | 真实 HTML + 配置跑完三步核查 |
| 自检：登录态复用 | `python test_session_reuse.py --runs 2 [--reset]` | 常驻浏览器 + storage_state，验证只登录 1 次 |
| 自检：服务端会话 | `python test_service_session.py --port 8010` | 串行队列、/session/status、/session/reload |
| 自检：GUI 线程层 | `python test_gui_threads.py` | 线程来源、健康检查、抓取状态机（queued/超时/停止） |
| 自检：GUI 对话框层 | `python test_gui_dialogs.py` | 8 个对话框离屏构造、类来源、main_gui 只剩 import |
| 自检：GUI 面板层 | `python test_gui_panels.py` | 步骤流程条状态机/高度、配置输入框拖放接口 |
| 自检：一键链路+日志订阅 | `python test_auto_pipeline.py` | 订单号识别、拖包自动触发、运行中防重复、日志增量拉取 |
| 自检：备注兜底 | `python test_order_fallback.py [--html <订单html>]` | 备注/网省抽取、南网纠正、不覆盖模型值 |
| 自检：AutoGen 归一化 | `python test_autogen_flow.py [--html <订单html>]` | 多产品选择、10 字段契约、兜底；不依赖 autogen 包 |
| 自检：配置派生字段 | `python test_config_fields.py` | .bin → 产品软件信息、外部版本日期/版本号 → 版本信息、外部厂商/芯片代码、Agent 上下文预算 |

环境已核对：Python 3.13.0、PyInstaller 6.10.0，`PySide6 / requests / fastapi / uvicorn / playwright / zhipuai` 均可导入。

## 入口与目录

```
main_gui.py              # 真入口（约 85 行）：stdout 重定向 / 异常钩子 / 日志 / 调 gui.main_window.main()
crawler_service.py       # FastAPI 爬虫服务（任务表在内存，非持久化）
order_crawler.py         # Playwright 异步爬虫，登录 OA 抓订单详情
oa_session.py            # 浏览器会话管理（登录态持久化 / 常驻复用 / 心跳保活 / 空闲回收）
start_server.py          # 服务启动脚本
verification_thread.py   # 三步核查线程（步骤 1/2 并行 + 步骤 3 比对）
single_step_thread.py    # 单步骤调试（步骤 1/2/3 各自独立线程）
autogen_verification.py  # AutoGen 多智能体核查（三步分模型 + 并行提取 + 归一化/兜底）
verification_thread_autogen.py  # AutoGen 版本线程封装（复用同一系统实例跑完三步）
zhipu_ai.py              # 模型调用统一入口 + JSON 容错解析
universal_ai_client.py   # OpenAI 兼容客户端（小米 Mimo 等第三方）
config_archive.py        # 生产配置压缩包解析（zip 内定位配置文件 + 编码兜底）
config_schema.py         # 步骤 2 的 10 字段输出契约（键名规整 / 南网校验）
config_fields.py         # 配置侧派生字段（.bin → 产品软件信息；信息条目按标签取外部版本/厂商/芯片代码）
order_fallback.py        # 订单 HTML 程序化兜底（备注 / 网省反推 / 南网纠正）
model_config_manager.py  # models_config.json 的增删改查
model_config_dialog.py   # 模型配置 UI
result_cache.py          # SQLite 结果缓存（result_cache.db）
gui/                     # 模块化重构完成：config/ api/ threads/ dialogs/ panels/ + main_window.py；main_gui.py 只剩入口
config.ini               # 运行时配置，被 .gitignore 忽略
models_config.json       # 模型清单（已入库，见「安全」）
logs/  json_error_logs/  # 运行日志 / AI 返回 JSON 解析失败原文
html_cache/  dist/       # 抓取的 HTML 缓存 / 打包产物
```

`build_exe.spec` 以 `main_gui.py` 为入口（onefile + windowed，内带 `config.ini`）。
注意：`build_gui.bat`、`build_exe.py`、`build_exe_upx.py` 仍指向**已删除**的 `gui_main.py`，当前不可用，打包请直接走 `build_exe.spec`。
`start_gui.py` → `gui/app.py` → `gui/main_window.py` 是重构半成品，`MainWindow.setup_ui()` 里只有 TODO，**跑起来是空窗口**，不要当成可用入口（重构进度见 `REFACTORING_FINAL_REPORT.md`，约 40%）。

## 架构与数据流

1. GUI 提交订单号 → `APIClient` 调 `POST /crawl/start` → 服务端 `order_crawler.crawl_order_info()`。
2. Playwright 以 `headless=False` 打开浏览器登录 OA（账号取自 `config.ini [OA]`），支持人工登录兜底（最长 5 分钟），抓取详情后落地 `普通订单_<单号>_detail.html`、`_data.json`、`_result.png`，简化版 HTML 进 `html_cache/`。
3. 客户端拿到 HTML 后跑核查三步：
   - 步骤 1：订单 HTML → 订单信息（缓存 id `2`，含 `_raw` 原始响应）
   - 步骤 2：生产配置文本 → 配置信息（缓存 id `3`）
   - 步骤 3：两侧信息比对出结论（缓存 id `4`）

   步骤 1、2 用线程池**并行**执行，步骤 3 依赖前两者结果。
4. 服务端接口：`POST /crawl/start`、`GET /crawl/status/{task_id}`、`POST /crawl/stop/{task_id}`、`GET /crawl/tasks`、`GET /health`、`GET /session/status`、`POST /session/reload`。任务表是进程内 dict，重启即丢。

### 登录态与浏览器复用（oa_session.py）

- 登录态用 Playwright `storage_state` 落盘：`%LOCALAPPDATA%\订单审核工具\sessions\session_<账号>.json`（**不进仓库**）。
  带 state 启动的上下文若仍弹登录表单 → 自动登录；登录成功后退出任务时回写 state；state 文件损坏会被改名 `.broken` 并回退到全新会话。
- 浏览器常驻：`get_session(login_url, username)` 按账号返回同一个 `BrowserSession`，任务只 `new_page()`；`close()` 只关 page，浏览器与 cookie 保留。
- 保活与回收：空闲时每 `heartbeat_seconds`（默认 300s）用 `context.request` 打一次轻量请求；空闲超过 `idle_timeout_minutes`（默认 15 分钟）自动关浏览器，下次按需重建。
- 串行闸门：`crawler_service.SESSION_LOCK` 保证同一浏览器不并发导航，后到任务状态为 `queued`；排队期间可被 `/crawl/stop` 取消。
- 观测：`GET /session/status` 返回 `started / has_state / state_path / login_events / reused_sessions / last_heartbeat`；`POST /session/reload` 清除登录态（文件改名 `.expired`）。
- `config.ini [OA]` 可选键：`state_dir`、`headless`、`idle_timeout_minutes`、`heartbeat_seconds`（缺省即上面的默认值）。
- 代码里**不再有默认 OA 账号密码**：`crawl_order_info` / `query_order` / `CrawlRequest` 留空即从 `config.ini [OA]` 读取。

### 模型选择链路

- `config.ini [AI_MODELS]` 的 `step1_model / step2_model / step3_model` 决定每步用哪个模型，值为 `config:<model_id>`（走 `models_config.json` + `universal_ai_client`，OpenAI 兼容）或 `sdk:<model_name>`（走 `zhipuai` SDK）；当前三步指向同一个 `config:` 条目，具体 id 见 `config.ini`。
- `verification_thread._get_model_config()` 是唯一解析点：无前缀时按旧配置自动补 `sdk:`；取不到就回退默认 `glm-4.6v-flash`（步骤 1/2）与 `glm-4.6v-plus`（步骤 3）。
- 缓存键 = `sha256("step_<id>_<输入>_<参数JSON>")`，默认 TTL 7 天；改提示词会让旧缓存自然失效。
- 模型管理对话框支持「🌐 获取模型列表」：按当前 `base_url` + API Key 调 `GET {base_url}/models`
  （`model_config_manager.fetch_provider_models`），勾选后批量写入 `models_config.json`；
  `context_window`（tokens）优先取供应商返回的 `context_window/n_ctx`，否则按名字推断
  （`guess_context_window`：doubao-seed-2 256K、glm-4.6 200K…），认不出记 0 显示「未知」。
  Agent 面板 `/context` 会一并显示模型上下文上限。

### 生产配置的输入方式

- 配置输入框 `ConfigTextEdit`（`main_gui.py`）支持**直接把文件拖进去**：
  - `.zip` 由 `config_archive.read_from_zip()` 用内置 `zipfile` 在包内按关键词打分定位
    「生产测试架配置参数-单相-…」这类文件（主关键词 `生产测试架配置参数`，辅助词 `单相/三相/南网/双模/3960b/017f…`，`readme/说明/模板/备份` 降权），
    并修复 WinRAR/7-Zip 中文成员名乱码（cp437 → gb18030）；
  - `.rar/.7z/.tar/.gz` 等由 `read_from_foreign_archive()` 调用**系统自带 `tar.exe`（bsdtar/libarchive）**解到临时目录后再按同一套规则挑选（无需安装 WinRAR/7-Zip；Win10 1803+ 自带）；
  - 包内只有下一层压缩包时会**再解一层**（`MAX_NESTING = 1`），如「软件包.rar → 配置.zip → 配置.txt」；
  - 文件名没有命中主关键词时按体积选一个并回 `low_confidence=True`，界面提示「请核对内容是否正确」；
  - 解码顺序固定 `utf-8-sig → utf-8 → gb18030 → big5`，统一换行、去 NUL/BOM、压缩连续空行；拖 `.txt/.csv` 走同一解码逻辑。
- 步骤 2 的模型输出一律经 `config_schema.normalize_config_info()` 收敛成 10 个标准字段（缺失补 `""`，`"3.产品硬件信息"` → `产品硬件信息`），
  用户输入的序号/产品名称覆盖模型值；`config_schema.check_south_grid()` 用于校验「是否南网订单」判断。

### 配置侧派生字段（config_fields.py）

配置侧有些字段模型经常取错或漏取，但业务上取值是确定的，统一由
`config_fields.enrich_config_info(info, config_text, bin_files, archive_paths)`
（返回 `(info, notes)`，说明以 `🧩` 打进日志）：

| 订单字段 | 来源 | 规则 |
|----------|------|------|
| 产品名称 | 压缩包**第 2 层目录名** | `product_name_from_archive()`：包结构固定为 `<单号软件包目录>/<产品目录>/<文件>`，第 2 层就是产品名（如 `LME3960单相双模模块`）。只有唯一候选时才用，多产品/无目录则保留模型值 |
| 产品软件信息 | 压缩包里的 `.bin` 文件名 | `.bin` 全名就是该字段：`pick_bin_file()` 挑出后**以它为准**（模型若写成版本串会被替换）；单个直接用，多个优先含产品名关键词（≥4 字符英文/数字 token），否则取最长 |
| 版本信息 | 「信息条目」里的 `外部版本日期` + `外部版本号`（**按标签取，不看 `[0X]` 编号**） | `derive_version_info()` 合成 `V<版本号>-<YYMMDD>`（`21-04-25` + `0001` → `V0001-210425`）。**以信息条目为准**：模型只给日期/版本号、或写法顺序不同（`21-04-25 0001`、写两遍 `21-04-25 (0001); 21-04-25 (0001)`）、或给出与原文无关的值，一律改写为推导值并记一条说明（实测模型给过 `2507 (25-07-29)`，配置里根本没有） |
| 厂商代码 / 芯片代码 | 「信息条目」里的 `外部厂商代码` / `外部芯片代码`（**按标签取，不看 `[0X]` 编号**） | `derive_vendor_code` / `derive_chip_code` **以外部码为准**：模型取成「内部厂商代码/内部芯片代码」或别的值时改写，并记「取成了内部厂商代码 X，已按配置改为外部厂商代码 Y」。编号在不同模板里会整体错位（`SCXQ202609332` 外部厂商代码=[02]，`SCXQ202612044`=[03]），**禁止按编号匹配** |
| 白名单开关 | 配置 `白名单开关状态：01(打开)` / 订单备注 `白名单打开` | `derive_whitelist_state()`（配置侧，`enrich_config_info` 写入 `白名单开关`）与 `extract_whitelist_from_remark()`（订单侧，`order_fallback._fill_one` 写入）。归一：`01/打开/开启/启用`=打开，`00/02/关闭/关掉/禁用`=关闭；两侧都有值时必须在 `9.备注` 行判一致，不一致判「否」 |
| 序号 | 配置侧固定单产品 | 留空时补 `1`，避免比对凭空多一条「序号不匹配」 |

- `bin_files` / `archive_paths` 由 `config_archive` 三条路径（zip / 外部压缩包 / 纯文本）带回；
  GUI 从 `config_text.get_bin_files()` / `get_archive_paths()`（选定的配置文件 member）传入；
- 调用点：`verification_thread`（命中缓存与新建结果都 enrich）、`single_step_thread.SingleStep2Thread`、
  `agent_verification.run_pipeline`；
- 自检：`python test_config_fields.py`（日期归一 / 版本推导与统一 / bin 挑选 / 产品名称与目录名 /
  厂商芯片代码 / zip 带出 bin / Harness 预算）。

### 备注与网省信息的程序化兜底（order_fallback）

订单页通常**没有**「省局/网省」字段，只有「产品软件-备注」里的「网省设置：南网标准 60 …」。
模型偶发漏掉这段 → 按提示词规则判「非南网」→ 备注被合法置空 → 步骤 3 报「9.备注 不匹配」（曾真实发生）。

两处步骤 1（`verification_thread._execute_step1` / `single_step_thread.SingleStep1Thread`）在
`normalize_config_info()` 之后统一调用 `order_fallback.apply_order_fallback(result, 原始HTML)`：

- 备注为空 → 从 HTML 的 `<pre>`（缺失退回 `<textarea>`）照抄原文；多产品按出现顺序分配；
- 网省信息为空 → 从备注的「网省设置 xxx」反推省份（「网省设置云南（64）」→云南）；「南网标准 60」不带省份时保持空，**禁止猜测**；
- 备注含「南网」或南网省份 → 「是否南网订单」纠正为「是」。

只填空值、只纠正南网判定，**不覆盖模型已给出的非空值**；每次补齐都会在日志打 `🩹 订单兜底: …`。
对应自检：`python test_order_fallback.py --html <订单html>`。

### 表单字段快照（页面上有、HTML 里没有）

OA 表单大量字段的值是脚本赋给 `input.value` 的，`page.content()` 序列化时**拿不到**
（实测：`<input>` 只有 id、没有 value 属性）。所以爬虫在保存前额外跑一次
`order_crawler.collect_form_snapshot(detail_page)`：遍历页面与所有 iframe，从**运行时 DOM**
按三种方式抽「字段名 → 值」——表格相邻单元格、`label/th/span` 标签+相邻容器、控件 `name/id` 兜底，
再经 `inject_form_snapshot()` 注入成 `data-source="表单字段快照"` 区块。

- 注入同样在 `simplify_html()` 之后；`order_data['form_snapshot']` 一并落盘便于排查；
- `order_fallback.extract_form_snapshot_fields()` 解析该区块，用于补 `厂商代码` / `芯片代码` / `省局`→南网判定（只填空值）；
- 浏览器实测（`tmp_crawl_test/probe_snapshot.py`）：脚本赋值的 4 个字段全部抓到，而 `page.content()` 里没有 value 属性。

**关键：基本参数在另一个页签里。** 详情页有「物联网市场生产需求单-2」和「电网市场生产需求单」两个页签，
芯片代码/厂商代码/工作频段/软件协议/产品类型/工艺助理/批次/配合设备**只在「电网市场生产需求单」页签**的表单里。
所以保存前调 `collect_form_snapshot_with_tabs()`：**逐个页签点击 → 每点一次立刻抓一次快照 → 合并**。
不能「先把页签都点一遍再抓」——第二次点击会切回另一个页签，快照就抓空了（实测踩过）。

### 报表列表行（详情页缺失的字段）

订单详情表单里没有「省局」「芯片ID」等字段，这些值只出现在「市场生产需求单报表」的列表行里。
爬虫在点击进入详情**之前**先用 `order_crawler.extract_report_row()` 把该行抽成 `{列名: 值}`
（先找 `thead`，再找同表上方列数一致的行，再找文档里像表头的行/容器），简化 HTML 之后注入：

```html
<section data-source="报表列表行" data-order="SCXQ...">
  <h3>报表列表行…</h3><table><tr><th>省局</th><td>南网</td></tr>…</table>
</section>
```

- 注入位置在 `<body>` 之后、详情内容之前；`simplify_html()` 会删掉 `data-*` 属性，所以必须**在 simplify 之后**注入；
- 模型侧：提示词说明该区块的用途（详情没有的字段从这里取，两边都有以表单为准）；
- 程序侧：`order_fallback.extract_report_row_fields()` 解析该区块——`省局` 为「南网」或南网省份时把
  「是否南网订单」纠正为「是」；`省局` 是具体省份且网省信息为空时补省份；「南网」本身不是省份，不写进网省信息；
- 同时把 `report_row` 写进 `*_data.json`，便于排查；
- 「芯片代码」「厂商代码」在**详情页和列表里都没有**（只在市场需求单 PDF 附件里），
  提示词已要求此时留空，禁止用「芯片型号」（如 LME3960B）或硬件信息串推断。

### AutoGen 多智能体模式（GUI 勾选「🤖 AutoGen模式」）

走 `verification_thread_autogen.VerificationWorkerThreadAutoGen` → `autogen_verification.AutoGenVerificationSystem`：

- **三步各用自己的模型客户端**：`step_models = {'order'/'config'/'verify'}` 分别取 `config.ini [AI_MODELS]` 的 `step1/2/3_model`；订单与配置两个提取器用 `asyncio.gather` **真正并行**发起请求。
- **输出契约与正式链路一致**：结果统一经 `normalize_order_result()` / `normalize_config_result()`（挑产品 → 10 标准字段 → `order_fallback` 兜底），再进步骤 3，避免 `"1.序号"` 与 `序号` 混用导致比对错位。
- **缓存共用**：键与正式链路相同（`html + "_raw"` / `text + "_raw"`），两个模式互相命中；缓存里存模型原始响应，归一化与兜底每次读取时执行。
- `model_info` **必须含 `family`**（AutoGen 0.4.7+ 强制校验，缺失直接 ValueError）。
- 输出预算：起始 `zhipu_ai.DEFAULT_MAX_TOKENS`，正文为空/JSON 解析失败时抬到 `MAX_OUTPUT_TOKENS` 重建客户端重试一次；`timeout` 取 `UNIVERSAL_API_TIMEOUT`。
- 依赖不可用时（`opentelemetry-api` 的 dist-info 缺 `entry_points.txt`，表现为 `import opentelemetry.context` 抛 `StopIteration`）模块不会导入即崩，而是 `AUTOGEN_AVAILABLE=False` + `autogen_unavailable_reason()`，GUI 点「开始核查」会弹窗提示修复命令，可退回普通模式继续用。
- 对应自检：`python test_autogen_flow.py --html <订单html>`（归一化/多产品/兜底，不依赖 autogen 包）。

#### Agent 核查模式（主流程接入）

GUI 底部「🧠 Agent核查」勾选框（与「AutoGen模式」二选一）走 `AgentVerificationThread` →
`agent_verification.run_pipeline()`：

```
步骤2 分析HTML（skill=order_html_extractor，工具 order_extract）─┐
                                                              ├─ asyncio.gather 并行
步骤3 分析配置（skill=config_extractor，工具 config_extract）  ─┘
                                    ↓ 两者输出
步骤4 智能比对（skill=verification_reviewer，工具 verify_fields）
```

- 每个步骤是**独立 Harness**：独立会话文件（`agent_home()/sessions/pipeline_<skill>_*.jsonl`）、
  独立技能、`policy=readonly`；
- 订单 HTML 与配置文本都先**落盘**：`workspace/tmp_agent_workspace/order_<单号>.html`、
  `config_<单号>.txt`（工具只接受路径），该目录已 gitignore；
- **配置落盘文件是自包含的**（`materialize_config()`）：头部写压缩包信息
  （源包/配置成员/**第 2 层目录 = 产品名称**/包内 `.bin` 列表/文件清单），正文只留**原文前 200 行**
  （真正有用的字段都在这 200 行里），完整原文另存 `config_<单号>.full.txt`。
  交互式对话里 `config_extract` 优先读 `.full.txt` 抽取，并从头部/`<同名>.meta.json` 取
  bin 列表与产品目录做派生——只给一个 txt 路径也不会再丢产品名称与 `.bin`；
- **配置文本务必按路径传，别内联进任务**：正文常有十万字，内联会让模型被迫把正文原样回填成
  `config_text` 工具参数，输出被截断（`finish_reason=length`）→ MiniAgent 抛
  `RuntimeError: Incomplete LLM response; no tools executed`。落盘后 agent 只传 `config_path`，
  正文由 `config_extract_file()` 自己读（`_accept_config_args` 仍兼容 `config_text/text/content` 与注入的 `path`）；
- 想看原文细节用 `config_key_info(config_path)`：只回前 200 行 + 关键行（约 6 KB），
  **不要用 `read_file` 整读十万字正文**；
- 上下文预算按 **UTF-8 字节**计（中文 3 字节/字）：流水线落盘路径下 `65536` 够用，
  落盘失败降级内联时才按 `len(text.encode())*2 + 65536` 抬高；**交互式 Agent 页签默认 131072**，
  因为一个回合常连调十来个工具（实测 64K 在读大 JSON 后直接报
  `ValueError: Current turn exceeds context budget`）；
- 每个工具的输出统一过 `_limit_output()`（上限 8000 字符），`read_file` 还把单行截到 400 字符；
  截断处会告诉模型用 `offset/limit/pattern` 继续读——不设限的话单轮就能把预算撑爆；
- 线程信号与 `VerificationWorkerThread` **完全一致**（log/progress/finished/order_extracted/config_extracted/step_status），
  GUI 只换 worker 类；
- 比直接调模型慢（实测整条流水线约 56s，单次抽取约 10s），失败时由调用方决定是否回退普通模式；
- 工具事件（`tool.start/tool.end`）会转成日志行，能在主界面日志里看到 `▶ order_extract …`。

对应技能：`skills/order_html_extractor`、`skills/config_extractor`、`skills/verification_reviewer`。

### Agent 能力（MiniAgent 集成）

在工具里嵌入 [MiniAgent](https://github.com/ZhuLinsen/MiniAgent)（轻量 Python Agent Harness，Apache-2.0，0.3.0a1 Alpha），
让软件具备工具调用、会话记忆（JSONL 会话 + 上下文压缩 + 续跑）、Skills、MCP(stdio) 能力。

| 文件 | 职责 |
|------|------|
| `agent_config.py` | `agent_config.json` 读写；模型/策略/技能/MCP；`MINIAGENT_HOME` 重定向到 `%LOCALAPPDATA%\订单审核工具\agent` |
| `agent_memory.py` | 跨会话核查历史 `tmp_agent_workspace/audit_history.jsonl`（写/读，供 `recent_audits`） |
| `agent_bridge.py` | 把本项目能力注册成 agent 工具（15 个，见下表），并导出 `TOOL_CATALOG` 供面板 `/tools` 展示 |
| `agent_llm.py` | 兼容层：把模型正文里的文本工具调用标记转成原生 `tool_calls` |
| `agent_api.py` | Python API：`run_agent(...)`、`build_harness(...)`、`list_skills()` |
| `agent_cli.py` | 命令行：`--task/--skill/--policy/--session/--show-config/--list-skills` |
| `agent_panel.py` | GUI「🤖 Agent」页签：模型/Skill/MCP 配置、对话、工具调用可视化、confirm 授权弹窗、`/tools` |
| `skills/order_html_extractor/SKILL.md` | 订单 HTML 抽取技能（10 字段契约 + 禁猜规则 + 已知坑） |

#### agent 工具清单（`agent_bridge.build_plugin` 注册的唯一来源）

| 工具 | 参数 | 作用 |
|------|------|------|
| `list_files` | `path/pattern/recursive/limit` | 列工作目录里的文件，跳过 `.git`/`logs`/`node_modules` 等 |
| `read_file` | `path/offset/limit` | 按行读文本（带行号，给 `next_offset` 续读） |
| `grep_files` | `pattern/path/glob/limit` | 文本文件里搜关键字/正则，返回文件+行号 |
| `write_file` | `path/content/append/encoding` | 写文件（覆盖/追加）；沿用已有文件的编码与换行（GBK+CRLF 不会被改坏），目录自动建（`access="write"`） |
| `edit_file` | `path/old_string/new_string/replace_all` | 精确文本替换；`old_string` 命中多处且没开 `replace_all` 就报错并给行号（`access="write"`） |
| `run_command` | `command/cwd/timeout` | 在工作目录里跑 PowerShell（`pwsh` 优先），回 `exit_code/stdout/stderr`；超时杀进程树、输出限长、危险命令直接拒（`access="external"`） |
| `list_orders` | `order_number` | 列出已抓取/缓存的订单（`普通订单_*.html`、`html_cache/SCXQ*.json`…） |
| `recent_audits` | `limit/order_number` | 读跨会话的核查历史（`tmp_agent_workspace/audit_history.jsonl`） |
| `service_health` | `server` | 爬虫服务存活、OA 登录态、排队任务数 |
| `crawl_order` | `order_number/server/timeout` | 输入订单号调爬虫服务，返回 HTML 路径（`access="external"`，内部阻塞等待 ≤timeout，无需轮询） |
| `extract_archive` | `archive_path/order_number` | 解压压缩包 → 配置关键信息落盘（头部带包结构），返回 `config_path`（`access="write"`） |
| `order_extract` | `html_path` | 订单 HTML → 10 字段（含兜底） |
| `config_extract` | `config_path` 或 `config_text` | 配置 → 10 字段（**含派生**：目录名/`.bin`/信息条目） |
| `config_key_info` | `config_path/max_lines` | 配置关键信息段（前 200 行 + 信息条目），只回几 KB |
| `verify_fields` | `order_json/config_json` | 两侧字段 → 比对结论 |
| `show_result` | `result_json/open_dialog` | 把结论展示到主窗口（结论栏 + 结果窗，非模态；CLI 下返回未展示） |
| `update_skill` | `skill/content/mode/reason` | 把规则漏洞写回 `SKILL.md`（`access="write"`，带 `.bak` 备份） |
| `create_skill` | `name/description/content/allowed_tools` | 新建技能 `skills/<name>/SKILL.md`（`access="write"`），agent 自己扩展能力 |

- 文件/查询类是 `access="read"`：只读工作目录，不跑 shell、不改文件（MiniAgent 自带 `coding_tools()` 含
  `write/edit/bash`，本项目不用它，自己实现 `write_file`/`edit_file`/`run_command`：能挂输出限长、
  能沿用原编码/换行、能拦危险命令、cwd 被锁在工作目录内）；
- `write_file`/`edit_file`/`run_command` 是动手工具：`readonly` 策略下被拒，`confirm` 逐次弹窗授权，
  只有 `trusted` 直接执行。默认技能 `order_html_extractor` 的 `allowed-tools` 已包含这三个，
  否则会先被 `Skill disallows tool` 拦掉（新增工具时 `SKILL.md` 的 `allowed-tools` 必须同步）；
- `crawl_order` 是 `external`、`update_skill`/`extract_archive` 是 `write`：`readonly` 策略下会被拒，
  `confirm` 要弹窗批准，只有 `trusted` 直接放行——需要 agent 自己抓单/解包/改技能时把策略切到「信任」；
- **结果回主窗口**：`show_result` 调 `agent_bridge.emit_ui('show_result', …)` → `MainWindow.agent_ui_signal`
  → 主线程 `_apply_agent_ui` 渲染到「核查结果」页并弹出非模态结果窗（agent 在子线程，绝不能直接碰控件）；
- **步数上限**：`max_iterations` 默认 **40**（老配置的 12 会被自动升级）。抓单要等 1~2 分钟，
  一个回合还会连调多个工具，12 步常没走完就报 `Agent reached max_steps`；`crawl_order` 内部已阻塞等待，
  提示词也明确要求**不要轮询状态**；
- **核对原则与普通模式同源**：`verify_fields` 读的就是 `config.ini [PROMPTS] verification_prompt`，
  与 `ConfigManager.get_verification_prompt()` 完全一致（`test_agent_bridge.py` 有断言）；
- **跨会话记忆**：核查结束会往 `tmp_agent_workspace/audit_history.jsonl` 追加一条
  （单号/结论/不匹配项/mode），agent 用 `recent_audits` 读，所以「刚才那个订单怎么样」答得出来；
  Agent 流水线自己记 `mode=agent`，GUI 只记 `normal/autogen`，避免重复；
- **拖包后配置对 Agent 可见**：`on_config_dropped` → `_sync_config_for_agent()` 把配置正文落到
  `tmp_agent_workspace/config_<单号>.txt`，**并写同名 `.meta.json`**（bin_files / archive_paths）；
  交互式对话里 `config_extract` 读这个旁挂文件才能补出产品名称/.bin/版本等派生字段
  （否则比对会出现大量假差异——实测 14 项）；
- **身份（persona）**：`agent_config.json` 的 `display_name`（默认 `MiniAgent`，可改成「订单审查员」）、
  `role`、`rules`、`logo_path` 四项；`agent_config.persona_prompt()` 把名字/角色/规则写进系统提示**最前面**
  （`build_harness` 里 `_base_prompt = persona + DEFAULT_SYSTEM_PROMPT + 工具守则`），
  `persona_payload()` 把名字/角色/规则/头像推给聊天页。启动页（`gui/resources/agent_chat.html` 的
  `.hero`：内置内联 SVG logo + 名字 + 角色 + 提示 + 规则框）在还没有人机对话时显示，顶部 `#brand`
  品牌条常驻，每条助手回复的作者名就是这个名字；改动入口是顶栏「身份…」按钮或 `/persona` 命令。
- **输入区**：一个圆角卡片（`QFrame#composer`，聚焦时边框换强调色），里面是文本框 + 底部工具条；
  模型选择与权限策略在卡片内部（`composer.isAncestorOf(model_combo)`），发送/停止是 26×26 圆形图标按钮
  （`➤` / `■`，配色在 `_apply_theme`），技能/步数/清屏/保存/MCP 留在顶部工具行；
- **上下文用量可见**：面板状态栏与 `✔ 完成` 行显示 `上下文 12.3K/128K (10%)`（`agent_api.context_usage`），
  `/context` 看预算/剩余/压缩说明；超预算时 MiniAgent 自动把早期轮次压成摘要，只留最近内容；
- **预算跟着模型走**：`agent_config.context_budget_for_model()` 按模型的 `context_window` 换算
  （`BYTES_PER_TOKEN=3`，下限 `MIN_CONTEXT_BUDGET=24576`，上限 1 MB），面板切换模型即刷新；
  `build_harness` 取「配置值 与 模型换算值」的较小者，小窗口模型不会被大预算撑爆。
  同时 `agent_bridge.set_output_limit(budget // 10)` 按预算收紧单次工具输出；
- **超预算自动压缩**：`AgentWorker` 捕获 `Current turn exceeds context budget` 时，
  自动开新会话 + 带上最近核查摘要重试一次（`_auto_compacted` 只重试一次）；
- **`/` 命令实时补全**：输入框挂了 `QCompleter`（`COMMANDS` 常量），敲 `/` 直接列出全部命令、
  输入 `/to` 只剩 `/tools`，状态栏同步提示；补全里选中命令即执行；
- 面板 `/tools` 打印 `TOOL_CATALOG`；`test_agent_bridge.py` 断言它与真正注册的工具集合一致（防漂移）；
- 新增工具时三处要同步：`agent_bridge`（注册 + `TOOL_CATALOG`）、`agent_api.SYSTEM_PROMPT_EXTRA`、
  `skills/*/SKILL.md` 的 `allowed-tools`（否则报 `Skill disallows tool`）。

- **安装**：`python -m pip install --no-deps <MiniAgent 源码目录>`，再 `pip install "any-llm-sdk==1.33.0"`（见 `requirements-agent.txt`）。
  官方 `pip install git+...` 在本机会卡在按需拉取 blob（仓库含大量演示 GIF），按文件下载源码更快。
- **模型**：默认取 `models_config.json` 里的 `config:<id>`（未配置时用 `config.ini [AI_MODELS] step3_model`），
  转成 `provider:model` + `providers={"<provider>":{"type":"openai-compatible","base_url":...,"api_key_env":...}}`。
- **文本工具调用兼容（必须保留）**：火山方舟 doubao 不返回 `tool_calls`，而是正文里的
  `<seed:tool_call><function>…</function><parameter name="k">v</parameter></seed:tool_call>`
  或 `<|FunctionCallBegin|>[{"name":…,"parameters":{…}}]<|FunctionCallEnd|>`。
  `agent_llm.parse_text_tool_calls()` 把两种都转成原生调用，否则模型"想调工具"会被当成普通回答直接结束。
- **技能白名单**：`SKILL.md` 的 `allowed-tools` 必须包含自定义工具名，否则执行会报 `Skill disallows tool`。
- **参数别名**：`order_extract` 接受 `html_path/file/file_name`，`config_extract` 接受
  `config_path/config_file/file/file_name` 与 `config_text/text/content`
  （模型不一定会照抄参数名），schema 用 `anyOf` 放宽。
- **限制**：MiniAgent 0.3 无长期记忆（只有会话记忆/续跑），MCP 仅 stdio；Alpha 版本 API 可能变，升级要重跑自检。
- **安全**：默认 `policy=confirm`，CLI 若要无人值守需显式 `--policy trusted`；`readonly` 下所有工具必须 `access="read"`。
- 对应自检：`python test_agent_bridge.py [--live]`（配置/模型解析/技能/工具守卫/文本调用解析；`--live` 会真调模型与构造 Harness）。

#### 拖包一键链路（拖入配置 → 抓取 → 核查 → 结论）

勾选底部「⚡ 拖包自动核查」（默认开）后，往配置输入框拖入压缩包会走完整自动流程：

1. `ConfigTextEdit.load_paths()` 载入配置，`drop_result_signal(消息, 是否成功, 来源路径)` 把**文件路径**一并发出；
2. `MainWindow.on_config_dropped()` 用 `_detect_order_number()` 从**文件名优先、其次配置文本前 4000 字**识别单号
   （`SCXQ\d{8,10}` 为主，变更单 `SCXQ…-1.0` 也支持；不能用 `\b` 做边界，Python 的 `\w` 含中文）；
3. 识别到单号 → `start_auto_pipeline()` 填单号并 `on_crawl_button_clicked(auto=True)`：自动模式下**跳过缓存询问与成功/失败弹窗**；
4. 抓取完成 → `_auto_start_verification()`：MiniAgent 可用则自动勾选「🧠 Agent核查」，否则退回普通模式，然后直接开始核查；
5. 核查完成 → `on_verification_finished()` 在日志写 `🎯 自动链路完成：<结论>；不匹配 N 项` 并复位标志。

抓取中/核查中再次拖包会被拒绝（日志提示），避免并发；`show_product_selection_dialog` 在自动模式下不弹出。

#### 服务端日志集成

服务端新增 `GET /logs/tail?offset=&limit=`（增量读 `logs/crawler_service.log`），
GUI 用 `gui/threads/service_log_thread.py` 每秒按偏移量拉取，新行以 `🖥` 前缀写进「日志」页签
（超过 5000 行自动清屏一次）。服务未启动时静默重试，不弹窗；改服务端地址会重置偏移。
`closeEvent` 会停止日志订阅、健康检查、抓取与核查线程，避免 `QThread: Destroyed while thread is still running`。

#### GUI「🤖 Agent」页签（agent_panel.py，终端风格）

`main_gui.create_config_input_widget()` 在「配置输入 / HTML预览」之后追加第三个页签；`agent_panel` 导入失败时退化为一个错误提示页，不影响主流程。

界面按**终端**思路做：

- **输出区**：等宽字体只读 `QPlainTextEdit`，按行着色——用户输入 `>`（蓝）/ 工具开始 `▶`（黄）/ 工具结束 `✔`（绿）/ 错误 `✖`（红）/ 系统与用量（灰）；
- **输入区**：单行 `>` 提示符，Enter 发送，↑/↓ 翻历史，支持命令 `/help /clear /stop /skills /session /config`；
- **顶部一行配置**：模型（`models_config.json` 全部条目，值为 `config:<id>`）、技能（`skills/` 目录）、策略（只读/确认/信任）、步数、保存、MCP…；
- **底部状态行**：`model · skill · tokens`；
- **MCP 编辑**：只支持 stdio；条目为 `{name, command, args[], env{}}`，写入 `agent_config.json` 的 `mcp_servers`；
- **工具调用可视化**：订阅 `tool.start / tool.end / llm.response`（经 `agent_bridge.build_plugin(on_event=...)` 转成 Qt Signal），打印成终端日志行并带耗时；
- **confirm 授权**：`Policy(approve=...)` 在工作线程里等待；主线程弹 `QMessageBox` 后把结果写回 `threading.Event`，超时（180s）按拒绝处理；
- **线程安全**：`AgentWorker(QThread)` 里跑 MiniAgent 的 asyncio 事件循环，所有控件更新只经 `Signal`；停止按钮用 `loop.call_soon_threadsafe(task.cancel)`；
- **字体**：Consolas 等宽 + 中文回退（Microsoft YaHei UI / SimHei），避免中文显示成方框；
- 会话落在 `%LOCALAPPDATA%\订单审核工具\agent\sessions\gui_<时间戳>.jsonl`，同一次运行内继续用同一文件，`清屏` 才换新会话。

### 推理模型的输出预算

当前渠道（火山引擎 `deepseek-v4.1-flash`）是**推理模型**：响应里 `reasoning_content`（思维链）与 `content`（正文）共用 `max_tokens`。
预算不足时 `finish_reason=length` 且正文为空，表现为「AI 无返回」。实测：步骤 1（清理后 185 KB HTML）需 16K 预算、步骤 3 比对也会把 8K 吃满。因此：

- `zhipu_ai.DEFAULT_MAX_TOKENS = 16384`（默认上限，不是花费），正文仍为空时按 **16384 → 32768** 自动抬升重试（`MAX_OUTPUT_TOKENS = 32768`、`MAX_BUDGET_ATTEMPTS = 3`）。
- `models_config.json` 的模型条目可选 `max_tokens` 字段直接指定起始预算（0/缺省 = 用默认值）。
- `UniversalAIClient.chat()` 负责传输层重试（空正文 / `finish_reason=length` 截断 / 429 / 5xx），业务链路用 `reject_truncated=True` 把截断当失败；业务层仍由 `_call_ai_with_retry()` 兜底；升预算与关思考由 `zhipu_ai._call_via_universal_api()` 负责，两层不重复放大。
- 三方渠道单次请求超时 `UNIVERSAL_API_TIMEOUT = 300s`（原 120s 会在 16K 预算下被掐断，实测步骤 1 约 110s）。
- 模型条目还支持 `"thinking": "disabled" | "enabled"`：实测同一提示词「关闭思考」为 3s / 0 推理 token，「默认思考」为 21s / 5k-9k 推理 token 且更易触顶；留空＝用渠道默认。即使不配置，正文为空时也会自动降级为「关闭思考」再试一次。
- 界面入口：模型管理对话框（`model_config_dialog.py`）右侧表单有「关闭思考链（推理模型提速、输出更稳定）」勾选框，保存即写入该字段；「测试连接」也会带上开关状态。

## 编码约定（照现有代码写）

- **语言**：注释、docstring、日志、提交信息用中文；标识符用英文。
- **日志**：模块级 `logger = logging.getLogger("模块名")`；GUI 侧同时用 `log_signal.emit()` 打到界面。文件日志固定 `logs/gui_client.log`、`logs/crawler_service.log`。
- **线程**：耗时的爬虫/AI 调用一律放 `QThread` 子类，用 `Signal`（`log_signal` / `progress_signal` / `step_status_signal`）回主线程更新 UI，禁止在子线程直接操作控件。
- **AI 调用**：统一走 `zhipu_ai.analyze_order_content()`；业务重试集中在 `_call_ai_with_retry()`（默认 3 次、间隔 1 秒），传输层空正文/429/5xx 的重试在 `UniversalAIClient.chat()`，别在业务代码里再写第三套。
- **JSON 容错**：模型返回先剥 ```json 代码块，再按 `{}` / `[]` 边界截取，失败后由 `_repair_truncated_json` / `_repair_malformed_json` 兜底，仍失败则原文落 `json_error_logs/`。
- **配置读写**：用 `configparser`，写入保持分节（`[API] [AI_MODELS] [OA] [SERVER] [PROMPTS] [SETTINGS]`）；新增键先加 `ConfigManager` 的 getter/setter。
- **打包**：`--onefile --windowed --noupx`；`gui/app.py` 已处理打包态 `sys.stdout is None`。
- **提交**：Conventional Commits + 中文 scope，例如 `fix(gui): 忽略键盘中断异常防止程序异常退出`。

## 坑与注意事项

- 不要用 `start_gui.py` 验证功能——它进的是骨架窗口；排障先确认跑的是 `main_gui.py`。
- 爬虫 `headless=False`，无显示环境（远程/CI）会失败；登录态失效时会停在人工登录等待。
- 任务状态只在内存，重启服务后 `/crawl/status` 查不到旧任务，客户端需允许重建任务。
- `result_cache.db`、`models_config.json` 已被 git 跟踪，改动会出现在 diff 里，别误提交测试数据。
- OA 地址/账号属现场信息，只写 `config.ini`（本地忽略），不要写进代码或文档。
- 项目无自动化测试套件，`test_gui_modules.py` 只是导入自检。改动后至少做一次导入校验：`$env:QT_QPA_PLATFORM='offscreen'; python -c "import main_gui"`，或实机启动。
- 拖 rar 依赖系统 `tar.exe`：Win10 1803 之前没有，会提示「未找到可用工具」；带密码头的 rar 解压会失败并提示先解密。
- 爬虫任务在服务端**串行执行**（`SESSION_LOCK`），同一账号只应跑一个服务实例：两个实例会同时写 `session_<账号>.json`，互相覆盖登录态。
- 登录态文件在 `%LOCALAPPDATA%\订单审核工具\sessions\`，删掉即等于「退出登录」；调试登录问题时先看 `/session/status` 的 `login_events / reused_sessions / last_heartbeat`。
- 打包服务的 exe：2026-12-14 实测 `dist/订单审核服务.exe` **已含 oa_session**（早前“不含 oa_session”的记录已过期）。但该文件常被**运行中的服务进程锁定**，重打会报 `PermissionError: [WinError 5] 拒绝访问`（`build_server_exe.py` 的清理步骤也会提示无法删除）。此时不要杀正在用的服务，而是输出到独立目录：`python -m PyInstaller crawler_service.py --name=订单审核服务 --onefile --add-data=config.ini;. ... --distpath dist_server --workpath build_server`（完整 hidden-import 列表见 `build_server_exe.py`）。
- 服务端 exe **不包含** `config_fields.py` / `order_fallback.py`（它们在客户端核查侧使用），因此用二进制里搜不到这两个模块名属正常现象，不能当“打包不完整”的依据。

## 安全

- `models_config.json` 内有明文 API Key 且已入库：新增模型时不要把密钥提交上去，建议迁到环境变量/本地未跟踪文件，并轮换旧 Key。
- `crawler_service.CrawlRequest` 与 `order_crawler.crawl_order_info()` 内置了默认 OA 账号密码（真实值），生产应改为从 `config.ini [OA]` 注入并清空代码内默认值。
- `config.ini`、`.env`、`dist/`、`build/`、抓取产物文件名模式已在 `.gitignore` 中排除。

## 与 Trellis 的配合

- 写码前先看 `.trellis/spec/backend/index.md` 的 Pre-Development Checklist；细则按需读 `.trellis/spec/backend/*.md`。
- 任务流程：`python ./.trellis/scripts/task.py create "<标题>"` → `start` → 实现 → `finish`，完成后 `archive <name>`。
- 新发现的约定或坑，回写到 `.trellis/spec/`，不要只留在对话里。
