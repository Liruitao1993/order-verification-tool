# API参考

<cite>
**本文引用的文件**
- [app.py](file://app.py)
- [crawler_service.py](file://crawler_service.py)
- [order_crawler.py](file://order_crawler.py)
- [README_SERVER.md](file://README_SERVER.md)
- [config.ini](file://config.ini)
- [result_cache.py](file://result_cache.py)
- [universal_ai_client.py](file://universal_ai_client.py)
- [zhipu_ai.py](file://zhipu_ai.py)
- [api_diagnostic.py](file://api_diagnostic.py)
- [run_crawler.py](file://run_crawler.py)
- [requirements_server.txt](file://requirements_server.txt)
- [test_xiaomi_api.py](file://test_xiaomi_api.py)
</cite>

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖关系分析](#依赖关系分析)
7. [性能与可靠性](#性能与可靠性)
8. [故障排查与安全](#故障排查与安全)
9. [结论](#结论)
10. [附录](#附录)

## 简介
本文件为“订单审核工具”的API参考文档，聚焦于后台爬虫服务的REST API，包括：
- POST /crawl/start：启动爬虫任务
- GET /crawl/status/{task_id}：查询任务状态与结果
- GET /health：健康检查

文档还涵盖：
- 参数与返回值规范
- 错误码与错误处理策略
- 认证与安全建议
- 常见用例、客户端实现与性能优化
- 调试工具与排障指引

## 项目结构
- 后台服务采用FastAPI + Uvicorn，提供REST API与健康检查。
- 爬虫核心基于Playwright异步自动化，负责登录OA系统并抓取订单详情。
- 客户端（Streamlit GUI）通过HTTP调用后台服务，实现“抓取订单信息”流程。

```mermaid
graph TB
subgraph "客户端"
GUI["Streamlit GUI<br/>app.py"]
end
subgraph "后台服务"
SVC["FastAPI 服务<br/>crawler_service.py"]
CRAWL["爬虫引擎<br/>order_crawler.py"]
end
GUI --> SVC
SVC --> CRAWL
```

图表来源
- [app.py](file://app.py#L197-L292)
- [crawler_service.py](file://crawler_service.py#L22-L135)
- [order_crawler.py](file://order_crawler.py#L127-L1837)

章节来源
- [app.py](file://app.py#L197-L292)
- [crawler_service.py](file://crawler_service.py#L22-L135)
- [order_crawler.py](file://order_crawler.py#L127-L1837)

## 核心组件
- 爬虫服务（FastAPI）
  - 提供 /crawl/start、/crawl/status/{task_id}、/health 三个端点
  - 使用内存字典tasks存储任务状态，支持后台异步执行
- 爬虫引擎（Playwright）
  - 登录OA系统、导航至订单报表、抓取详情并生成HTML
  - 支持变更订单与普通订单两类场景
- 客户端（Streamlit）
  - 调用后台服务启动任务并轮询状态，自动加载结果

章节来源
- [crawler_service.py](file://crawler_service.py#L22-L135)
- [order_crawler.py](file://order_crawler.py#L127-L1837)
- [app.py](file://app.py#L197-L292)

## 架构总览
```mermaid
sequenceDiagram
participant Client as "客户端GUI<br/>app.py"
participant API as "爬虫服务<br/>FastAPI"
participant Task as "后台任务<br/>run_crawl_task"
participant Browser as "Playwright浏览器<br/>order_crawler.py"
Client->>API : POST /crawl/start
API->>Task : 启动后台任务
Task->>Browser : 登录OA并抓取订单详情
Browser-->>Task : 返回结果含HTML路径/内容
Task-->>API : 更新任务状态为completed
Client->>API : GET /crawl/status/{task_id}
API-->>Client : 返回任务状态与结果
```

图表来源
- [app.py](file://app.py#L197-L292)
- [crawler_service.py](file://crawler_service.py#L38-L123)
- [order_crawler.py](file://order_crawler.py#L127-L1837)

## 详细组件分析

### 爬虫服务（FastAPI）
- 服务名称：Order Crawler Service
- 版本：1.0.0
- 监听：默认0.0.0.0:8000（可通过uvicorn.run修改）

端点一览
- POST /crawl/start
  - 请求体：CrawlRequest（见下方Schema）
  - 响应：CrawlResponse（见下方Schema）
- GET /crawl/status/{task_id}
  - 路径参数：task_id（字符串）
  - 响应：任务状态对象（含status、result、message等）
- GET /health
  - 响应：{"status": "healthy", "timestamp": float}

数据模型
- CrawlRequest
  - order_number: 订单号（字符串）
  - login_url: OA登录地址（字符串）
  - username: 用户名（字符串，缺省值）
  - password: 密码（字符串，缺省值）
- CrawlResponse
  - task_id: 任务ID（字符串）
  - status: 任务状态（字符串）
  - message: 描述信息（字符串）

错误处理
- /crawl/status/{task_id} 若task_id不存在，返回404（详见源码raise HTTPException）

章节来源
- [crawler_service.py](file://crawler_service.py#L22-L135)

### 爬虫引擎（Playwright）
- 功能：登录OA系统、定位菜单、抓取订单详情并生成HTML
- 支持两类订单：普通订单与变更订单（带版本后缀）
- 关键流程：启动浏览器 -> 登录 -> 导航 -> 抓取 -> 生成HTML -> 返回结果

章节来源
- [order_crawler.py](file://order_crawler.py#L127-L1837)

### 客户端（Streamlit）
- 调用后台服务：
  - POST /crawl/start：提交订单号与OA登录信息
  - GET /crawl/status/{task_id}：轮询任务状态，直到completed或failed
- 自动加载结果：若后台返回html_content，直接渲染；否则从本地HTML文件加载

章节来源
- [app.py](file://app.py#L197-L292)

## 依赖关系分析
```mermaid
graph LR
A["app.py"] --> B["crawler_service.py"]
B --> C["order_crawler.py"]
A --> D["zhipu_ai.py"]
D --> E["universal_ai_client.py"]
A --> F["result_cache.py"]
```

图表来源
- [app.py](file://app.py#L31-L32)
- [crawler_service.py](file://crawler_service.py#L9-L9)
- [order_crawler.py](file://order_crawler.py#L1-L13)
- [zhipu_ai.py](file://zhipu_ai.py#L10-L15)
- [universal_ai_client.py](file://universal_ai_client.py#L9-L12)
- [result_cache.py](file://result_cache.py#L4-L8)

章节来源
- [app.py](file://app.py#L31-L32)
- [crawler_service.py](file://crawler_service.py#L9-L9)
- [order_crawler.py](file://order_crawler.py#L1-L13)
- [zhipu_ai.py](file://zhipu_ai.py#L10-L15)
- [universal_ai_client.py](file://universal_ai_client.py#L9-L12)
- [result_cache.py](file://result_cache.py#L4-L8)

## 性能与可靠性
- 任务并发
  - 当前实现使用内存字典tasks存储任务状态，适合单实例部署
  - 如需高并发，建议替换为Redis等持久化存储
- 超时与重试
  - 客户端对HTTP请求使用重试装饰器（最多3次，间隔2秒）
  - 爬虫服务对任务执行采用异步后台任务，避免阻塞
- 压缩与Worker
  - 可通过uvicorn workers参数提升吞吐（见部署文档）
  - 可添加GZip中间件压缩响应（见部署文档）

章节来源
- [app.py](file://app.py#L14-L29)
- [README_SERVER.md](file://README_SERVER.md#L256-L278)

## 故障排查与安全

### 健康检查
- GET /health：用于确认服务可用性
- 建议在客户端启动时先调用该接口

章节来源
- [crawler_service.py](file://crawler_service.py#L125-L130)
- [README_SERVER.md](file://README_SERVER.md#L77-L84)

### 错误码与错误处理
- /crawl/status/{task_id}
  - 404：任务不存在
- /crawl/start
  - 200：任务已提交，返回task_id与初始状态
  - 其他：启动失败，返回错误信息
- /health
  - 200：服务健康

章节来源
- [crawler_service.py](file://crawler_service.py#L120-L123)

### 安全建议
- 生产环境建议：
  - 限制监听地址与端口
  - 配置防火墙规则
  - 使用反向代理（如Nginx）
  - 添加API认证（JWT或API Key）
  - 启用HTTPS
- 本地开发：
  - 默认监听0.0.0.0:8000，注意网络安全

章节来源
- [README_SERVER.md](file://README_SERVER.md#L333-L343)

### 调试工具与排障
- 服务日志
  - crawler_service.log：服务运行日志
  - 控制台输出：实时日志
- API文档
  - http://localhost:8000/docs：交互式OpenAPI文档
- 连接诊断
  - 使用api_diagnostic.py检查智普AI连接
  - 使用test_xiaomi_api.py检查第三方API连接
- 服务启动
  - 直接运行python crawler_service.py或双击打包后的exe

章节来源
- [README_SERVER.md](file://README_SERVER.md#L186-L212)
- [api_diagnostic.py](file://api_diagnostic.py#L15-L67)
- [test_xiaomi_api.py](file://test_xiaomi_api.py#L16-L68)

## 结论
- 本API设计简洁清晰，满足“启动任务—轮询状态—获取结果”的典型异步任务模式
- 建议在生产环境中增加认证、限流、持久化存储与监控告警
- 客户端与服务端分离，便于扩展与维护

## 附录

### API定义与示例

- POST /crawl/start
  - 请求头
    - Content-Type: application/json
  - 请求体
    - order_number: 订单号（字符串）
    - login_url: OA登录地址（字符串）
    - username: 用户名（字符串，可选）
    - password: 密码（字符串，可选）
  - 成功响应
    - task_id: 任务ID（字符串）
    - status: 任务状态（字符串，如pending）
    - message: 描述信息（字符串）
  - 示例
    - 请求：见README_SERVER.md中的示例
    - 响应：见README_SERVER.md中的示例

- GET /crawl/status/{task_id}
  - 路径参数
    - task_id: 任务ID（字符串）
  - 成功响应
    - status: 任务状态（字符串，如running/completed/failed）
    - result: 任务结果（对象，包含html_content与form_data等）
    - message: 描述信息（字符串，可选）
  - 错误
    - 404：任务不存在

- GET /health
  - 成功响应
    - status: 健康状态（字符串，如healthy）
    - timestamp: 时间戳（浮点数）

章节来源
- [README_SERVER.md](file://README_SERVER.md#L108-L158)
- [crawler_service.py](file://crawler_service.py#L95-L130)

### 参数与返回值规范

- CrawlRequest
  - order_number: 必填，字符串
  - login_url: 必填，字符串
  - username: 可选，字符串
  - password: 可选，字符串

- CrawlResponse
  - task_id: 必填，字符串
  - status: 必填，字符串
  - message: 必填，字符串

- 任务状态对象
  - status: 必填，字符串（pending/running/completed/failed）
  - result: 可选，对象（包含html_content与form_data等）
  - message: 可选，字符串

章节来源
- [crawler_service.py](file://crawler_service.py#L27-L37)
- [crawler_service.py](file://crawler_service.py#L115-L123)

### 常见用例与最佳实践

- 用例：抓取订单详情并自动加载
  - 客户端调用POST /crawl/start提交订单号与OA登录信息
  - 客户端循环调用GET /crawl/status/{task_id}直至completed
  - 客户端解析返回的html_content或从本地HTML文件加载
- 用例：健康检查
  - 客户端启动时先调用GET /health确认服务可用
- 用例：离线/本地回退
  - 若后台服务不可用，客户端可从本地HTML文件加载详情

章节来源
- [app.py](file://app.py#L197-L292)
- [README_SERVER.md](file://README_SERVER.md#L77-L84)

### 客户端实现指南

- 建议
  - 使用重试与指数退避策略处理网络波动
  - 轮询间隔建议1-3秒，最大等待时间根据业务设定
  - 对敏感信息（API Key、密码）进行加密存储与传输
- 依赖
  - 服务器端依赖参见requirements_server.txt

章节来源
- [app.py](file://app.py#L14-L29)
- [requirements_server.txt](file://requirements_server.txt#L1-L13)

### 性能优化技巧

- 服务器端
  - 调整workers数量（CPU核心数）
  - 启用GZip压缩
  - 使用Redis等持久化存储任务状态
- 客户端
  - 合理设置轮询间隔与超时
  - 缓存本地HTML文件，减少重复抓取

章节来源
- [README_SERVER.md](file://README_SERVER.md#L256-L282)

### 调试与运维

- 日志
  - 服务日志：crawler_service.log
  - 控制台输出：实时日志
- 文档
  - http://localhost:8000/docs
- 连接诊断
  - 使用api_diagnostic.py与test_xiaomi_api.py
- 防火墙
  - 开放8000端口或按需配置

章节来源
- [README_SERVER.md](file://README_SERVER.md#L186-L230)
- [api_diagnostic.py](file://api_diagnostic.py#L15-L67)
- [test_xiaomi_api.py](file://test_xiaomi_api.py#L16-L68)

### 与AI服务的集成（可选）
- 项目包含ZhipuAI与通用AI客户端，用于订单内容解析与核查
- 本API文档不涉及AI服务端点，如需对接AI，请参考相应模块

章节来源
- [zhipu_ai.py](file://zhipu_ai.py#L96-L649)
- [universal_ai_client.py](file://universal_ai_client.py#L17-L262)