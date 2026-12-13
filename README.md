# 订单审核工具

本仓库为订单审核工具，包含GUI客户端（PySide6）和爬虫服务（FastAPI），用于从 OA 系统抓取订单详情并与生产配置信息进行智能核查。

## 项目结构

```
订单审核工具/
├── main_gui.py              # ⚠️唯一可用入口：GUI 客户端（实际逻辑在 gui/ 下）
├── gui/                     # 模块化 GUI：config/ api/ threads/ dialogs/ panels/
├── crawler_service.py       # 爬虫服务（FastAPI，任务表在内存）
├── start_server.py          # 爬虫服务启动脚本
├── oa_session.py            # OA 登录态持久化 / 浏览器常驻复用
├── order_crawler.py         # Playwright 抓取订单详情 + 表单快照
├── verification_thread.py   # 三步核查线程（步骤 1/2 并行）
├── config_archive.py        # 生产配置压缩包解析（zip / rar / 7z）
├── config_fields.py         # 配置侧派生字段（产品名 / .bin / 版本 / 厂商芯片代码）
├── order_fallback.py        # 订单侧程序兜底（备注 / 网省 / 南网判定）
├── zhipu_ai.py              # 模型调用统一入口 + JSON 容错
├── universal_ai_client.py   # OpenAI 兼容客户端
├── model_config_manager.py  # models_config.json 增删改查
├── result_cache.py          # SQLite 结果缓存（result_cache.db，不入库）
├── agent_*.py               # MiniAgent 集成（工具 / 面板 / 流水线）
├── skills/                  # Agent 技能（SKILL.md）
├── config.ini               # 运行时配置（不入库，由首次运行生成）
├── models_config.json       # 模型清单（不入库，含 API Key；模板见 .example）
└── 员工操作手册.md          # 面向使用者的操作手册（含提示词优化指南）
```

> `start_gui.py` / `gui/app.py` 是早期重构的半成品，界面为空，**不是可用入口**。

## 快速开始（Windows）

### 1. 创建并激活虚拟环境

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 2. 安装依赖

```powershell
# 安装所有依赖
pip install -r requirements.txt

# 或分别安装客户端/服务端依赖
pip install -r requirements_client.txt  # GUI客户端
pip install -r requirements_server.txt  # 爬虫服务

# 安装 Playwright 浏览器
python -m playwright install
```

### 3. 配置环境变量

推荐将智谱AI的 API Key 放入环境变量 `ZHIPU_API_KEY`：

```powershell
$env:ZHIPU_API_KEY = "your_api_key_here"
```

或在 Windows 系统环境变量中永久设置。

### 4. 启动应用

**方式一：分别启动（推荐用于开发）**

```powershell
# 启动爬虫服务（后端）
python start_server.py

# 启动GUI客户端（前端）
python start_gui.py
```

**方式二：使用打包后的exe（推荐用于生产）**

先运行打包脚本生成exe文件：
```powershell
.\build_gui.bat      # 打包GUI客户端
.\build_server.bat   # 打包爬虫服务
```

然后到 `dist/` 目录运行生成的exe文件。

## 开发指南

### 主要模块说明

- **main_gui.py**: PySide6 桌面客户端，提供用户界面
- **crawler_service.py**: FastAPI 后端服务，提供爬虫API接口
- **order_crawler.py**: 使用 Playwright 抓取OA订单信息
- **verification_thread.py**: 使用AI模型核查订单信息
- **zhipu_ai.py**: 智谱AI集成（支持多种模型）
- **universal_ai_client.py**: 通用AI客户端（支持OpenAI/智谱等）

### 日志文件

所有日志文件存储在 `logs/` 目录下：
- `logs/gui_client.log` - GUI客户端日志
- `logs/crawler_service.log` - 爬虫服务日志

### 配置文件

- **config.ini**: 主配置文件，包含OA登录信息、服务器地址等
- **models_config.json**: AI模型配置，支持多种模型切换

## 首次运行必须配置模型（新克隆必做）

仓库里**不包含** `models_config.json`（它保存明文 API Key，已在 `.gitignore` 中排除），只提供脱敏模板：

```powershell
# 1. 复制模板
Copy-Item models_config.example.json models_config.json

# 2. 填 API Key：可直接改 JSON，也可在软件里点「🔧 模型配置」→「测试连接 / 保存」
#    （界面保存会写回同一个 models_config.json，无需手改）

# 3. 确认 config.ini 的 [AI_MODELS] 指向可用条目（值为 config:<模型id> 或 sdk:<模型名>）
```

缺 `models_config.json` 时程序不会崩，会以空模型列表启动，核查会提示无可用模型。

## 打包说明

详见以下文档：
- [BUILD_GUIDE.md](BUILD_GUIDE.md) - 打包指南
- [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md) - 部署指南
- [MODEL_CONFIG_GUIDE.md](MODEL_CONFIG_GUIDE.md) - 模型配置指南
- [UPX_GUIDE.md](UPX_GUIDE.md) - UPX压缩指南

## 安全注意事项

- `models_config.json` 含明文 API Key，**已移出版本库**，只保留脱敏的 `models_config.example.json`；不要把它加回 git
- `config.ini` 同样不入库（含 OA 账号与内网地址），随发布包单独分发
- 订单抓取产物（`html_cache/`、`普通订单_*.html`、`*_data.json`）与 `result_cache.db` 含客户数据，均已在 `.gitignore` 中排除
- 若历史提交里已泄露过 Key，请在模型控制台**轮换**该 Key，仅仅删除文件不足以消除历史记录
- Playwright 运行时会打开浏览器窗口，请在操作时保持窗口打开直至爬虫完成

## 技术栈

- **前端**: PySide6 (Qt for Python)
- **后端**: FastAPI + Uvicorn
- **爬虫**: Playwright
- **AI**: 智谱AI (GLM-4 系列) / OpenAI
- **数据库**: SQLite (结果缓存)
- **打包**: PyInstaller

---

如有问题，请查看相关文档或提交 Issue。
