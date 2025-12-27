# 订单审核工具 - PySide6 桌面客户端

基于 PySide6 的桌面客户端，用于订单信息智能核查。

## 架构说明

```
┌─────────────────┐     HTTP API      ┌─────────────────┐
│   客户端 EXE    │ ◄────────────────► │  服务器后端     │
│  (PySide6)      │                   │  (FastAPI)      │
│                 │                   │                 │
│ - 订单输入      │                   │ - 爬虫服务      │
│ - 配置输入      │                   │ - AI 分析       │
│ - 结果展示      │                   │ - 任务队列      │
└─────────────────┘                   └─────────────────┘
```

## 快速开始

### 1. 安装依赖

**客户端开发依赖：**
```powershell
pip install -r requirements_client.txt
```

**服务器依赖：**
```powershell
pip install -r requirements_server.txt
python -m playwright install
```

**全部依赖（包含打包工具）：**
```powershell
pip install -r requirements.txt
```

### 2. 启动服务器

在服务器端启动爬虫服务：

```powershell
python crawler_service.py
```

服务将在 `http://localhost:8000` 启动。

### 3. 运行客户端

**方式一：直接运行 Python 脚本**
```powershell
python start_gui.py
```

**方式二：运行主模块**
```powershell
python gui_main.py
```

### 4. 打包成 EXE

```powershell
python build_exe.py
```

打包完成后，EXE 文件位于 `dist/订单审核工具.exe`

## 功能特性

### 客户端功能

- ✅ 订单号输入和自动类型检测
- ✅ OA 登录配置管理
- ✅ 产品信息输入（序号、名称）
- ✅ 生产配置信息输入
- ✅ 一键抓取订单信息
- ✅ AI 智能核查
- ✅ 实时进度显示
- ✅ 结果多标签页展示
- ✅ 测试模式支持
- ✅ 服务器连接状态检测
- ✅ 日志记录

### 服务器功能

- ✅ FastAPI RESTful API
- ✅ 异步爬虫任务处理
- ✅ 任务状态轮询
- ✅ HTML 内容自动读取
- ✅ 健康检查接口

## 使用说明

1. **配置服务器地址**
   - 在右侧 "API 配置" 中输入服务器地址（默认：`http://localhost:8000`）
   - 等待状态显示 "✅ 服务器连接正常"

2. **输入订单信息**
   - 在左侧输入订单号（如：`SCXQ202511059`）
   - 确认 OA 登录配置正确
   - 可选：填写产品序号和名称

3. **抓取订单信息**
   - 点击 "🔍 抓取订单信息" 按钮
   - 等待爬虫完成（会自动轮询状态）
   - 查看抓取结果（HTML 预览和提取的数据）

4. **输入生产配置**
   - 在右侧粘贴生产配置信息
   - 输入智普AI API Key
   - 选择 AI 模型（默认：`glm-4.6v`）

5. **开始核查**
   - 点击 "🚀 开始核查" 按钮
   - 查看 AI 比对结果
   - 结果会显示匹配/不匹配项及差异说明

6. **测试模式**
   - 勾选 "🧪 测试模式" 可以使用模拟数据进行测试
   - 无需真实 API Key 和订单数据

## API 接口说明

### 启动爬虫任务
```
POST /crawl/start
{
  "order_number": "SCXQ202511059",
  "login_url": "http://...",
  "username": "lirt",
  "password": "***"
}
```

### 查询任务状态
```
GET /crawl/status/{task_id}
```

### 健康检查
```
GET /health
```

## 部署建议

### 客户端部署

1. 使用 PyInstaller 打包成 EXE
2. 分发给最终用户
3. 无需 Python 环境

### 服务器部署

1. **内网部署**（推荐）
   - 在公司内部服务器部署
   - 客户端直接访问内网地址

2. **公网部署**
   - 需要添加 API 认证（API Key / JWT）
   - 使用 HTTPS 加密传输
   - 配置防火墙规则

3. **Docker 部署**（可选）
   ```dockerfile
   FROM python:3.11-slim
   WORKDIR /app
   COPY requirements_server.txt .
   RUN pip install -r requirements_server.txt
   RUN python -m playwright install --with-deps
   COPY . .
   CMD ["python", "crawler_service.py"]
   ```

## 文件说明

| 文件 | 说明 |
|------|------|
| `gui_main.py` | PySide6 客户端主程序 |
| `start_gui.py` | 客户端启动脚本 |
| `build_exe.py` | 打包脚本 |
| `crawler_service.py` | FastAPI 服务器 |
| `order_crawler.py` | 爬虫模块 |
| `zhipu_ai.py` | 智普 AI 集成 |
| `requirements_client.txt` | 客户端依赖 |
| `requirements_server.txt` | 服务器依赖 |
| `app.py` | Streamlit 版本（旧版） |

## 常见问题

**Q: 客户端无法连接服务器？**
- 检查服务器是否启动
- 检查防火墙设置
- 确认服务器地址正确

**Q: 爬虫任务超时？**
- 检查网络连接
- 检查 OA 系统是否可访问
- 查看服务器日志

**Q: AI 核查失败？**
- 确认 API Key 正确
- 检查网络连接
- 查看日志了解详细错误

## 许可证

内部使用项目
