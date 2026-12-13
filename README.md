# 订单审核工具

本仓库为订单审核工具，包含GUI客户端（PySide6）和爬虫服务（FastAPI），用于从 OA 系统抓取订单详情并与生产配置信息进行智能核查。

## 项目结构

```
订单审核工具/
├── main_gui.py              # GUI客户端主程序
├── crawler_service.py       # 爬虫服务主程序
├── start_gui.py            # GUI客户端启动脚本
├── start_server.py         # 爬虫服务启动脚本
├── order_crawler.py        # 订单爬虫核心逻辑
├── verification_thread.py  # 核查线程
├── single_step_thread.py   # 单步骤线程
├── zhipu_ai.py            # 智谱AI客户端
├── universal_ai_client.py  # 通用AI客户端
├── model_config_manager.py # AI模型配置管理
├── model_config_dialog.py  # 模型配置对话框
├── result_cache.py        # 结果缓存管理
├── config.ini             # 配置文件
├── models_config.json     # AI模型配置
├── logs/                  # 日志目录
├── dist/                  # 打包输出目录
└── build/                 # 打包临时目录
```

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

## 打包说明

详见以下文档：
- [BUILD_GUIDE.md](BUILD_GUIDE.md) - 打包指南
- [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md) - 部署指南
- [MODEL_CONFIG_GUIDE.md](MODEL_CONFIG_GUIDE.md) - 模型配置指南
- [UPX_GUIDE.md](UPX_GUIDE.md) - UPX压缩指南

## 安全注意事项

- 不要将真实 API Key 硬编码在代码中
- 已将示例 Key 移至环境变量读取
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
