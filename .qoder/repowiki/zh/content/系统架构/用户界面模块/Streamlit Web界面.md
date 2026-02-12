# Streamlit Web界面

<cite>
**本文引用的文件**
- [app.py](file://app.py)
- [config.ini](file://config.ini)
- [models_config.json](file://models_config.json)
- [order_crawler.py](file://order_crawler.py)
- [crawler_service.py](file://crawler_service.py)
- [zhipu_ai.py](file://zhipu_ai.py)
- [result_cache.py](file://result_cache.py)
- [universal_ai_client.py](file://universal_ai_client.py)
- [model_config_manager.py](file://model_config_manager.py)
- [main.py](file://main.py)
</cite>

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖关系分析](#依赖关系分析)
7. [性能与并发特性](#性能与并发特性)
8. [故障排查指南](#故障排查指南)
9. [结论](#结论)
10. [附录：使用示例](#附录使用示例)

## 简介
本项目为一个基于 Streamlit 的订单审核工具 Web 界面，提供从订单号输入到结果展示的完整工作流。系统采用“前端 Streamlit + 后端爬虫服务”的分层架构，前端负责页面布局、会话状态管理、用户交互与可视化；后端通过 FastAPI 提供异步爬虫任务的启动与状态查询；AI 能力由智谱 AI SDK 或通用 OpenAI 兼容 API 提供，支持提示词驱动的信息抽取与核查。系统还内置了自定义日志处理器、SQLite 结果缓存、以及两列响应式布局与侧边栏配置面板。

## 项目结构
- 前端入口与界面：app.py（Streamlit 应用）
- 配置中心：config.ini（API、提示词、服务器、主题等）
- 模型配置：models_config.json（多模型配置）
- 爬虫与页面解析：order_crawler.py（Playwright 异步爬取、HTML 清洗、框架内容提取）
- 爬虫服务：crawler_service.py（FastAPI 服务，任务队列、状态轮询）
- AI 能力：zhipu_ai.py（SDK/通用API调用、JSON修复、日志回调）
- 结果缓存：result_cache.py（SQLite 缓存）
- 通用AI客户端：universal_ai_client.py（OpenAI兼容API）
- 模型管理：model_config_manager.py（模型配置持久化与管理）
- 启动器：main.py（启动 Streamlit 应用并监控输出）

```mermaid
graph TB
subgraph "前端"
A["app.py<br/>Streamlit界面"]
end
subgraph "后端服务"
B["crawler_service.py<br/>FastAPI爬虫服务"]
C["order_crawler.py<br/>Playwright爬取与解析"]
end
subgraph "AI能力"
D["zhipu_ai.py<br/>SDK/通用API调用"]
E["universal_ai_client.py<br/>OpenAI兼容客户端"]
F["model_config_manager.py<br/>模型配置管理"]
end
subgraph "数据与配置"
G["config.ini<br/>提示词/服务器/API配置"]
H["models_config.json<br/>模型配置"]
I["result_cache.py<br/>SQLite缓存"]
end
A --> B
B --> C
A --> D
D --> E
D --> F
A --> I
A --> G
A --> H
```

图表来源
- [app.py](file://app.py#L1-L746)
- [crawler_service.py](file://crawler_service.py#L1-L135)
- [order_crawler.py](file://order_crawler.py#L1-L800)
- [zhipu_ai.py](file://zhipu_ai.py#L1-L649)
- [universal_ai_client.py](file://universal_ai_client.py#L1-L288)
- [model_config_manager.py](file://model_config_manager.py#L1-L375)
- [config.ini](file://config.ini#L1-L247)
- [models_config.json](file://models_config.json#L1-L13)
- [result_cache.py](file://result_cache.py#L1-L128)

章节来源
- [app.py](file://app.py#L1-L746)
- [crawler_service.py](file://crawler_service.py#L1-L135)
- [order_crawler.py](file://order_crawler.py#L1-L800)
- [zhipu_ai.py](file://zhipu_ai.py#L1-L649)
- [universal_ai_client.py](file://universal_ai_client.py#L1-L288)
- [model_config_manager.py](file://model_config_manager.py#L1-L375)
- [config.ini](file://config.ini#L1-L247)
- [models_config.json](file://models_config.json#L1-L13)
- [result_cache.py](file://result_cache.py#L1-L128)

## 核心组件
- 页面布局与会话状态
  - 页面配置：宽屏布局、图标与标题
  - 会话状态：订单信息、配置信息、核查结果、过程日志、爬虫任务状态与HTML内容
- 侧边栏配置
  - API Key 输入、模型选择、测试模式、调试模式、重置按钮
  - 调试模式下的单步骤执行与缓存清理
- 主体内容区
  - 左列：订单号输入、OA 登录配置、抓取按钮、结果预览（HTML/JSON）
  - 右列：产品信息输入、生产配置文本输入
  - 主按钮：开始核查
- 结果展示区
  - 三列输出：订单信息、配置信息、核查结果
  - 过程日志文本域
- 日志系统
  - 自定义 StreamlitLogHandler，将日志写入会话状态，实时展示

章节来源
- [app.py](file://app.py#L34-L746)

## 架构总览
前端通过 Streamlit 与后端 FastAPI 爬虫服务交互，爬虫服务异步执行 Playwright 任务，完成后将 HTML 内容注入结果，前端自动轮询任务状态并渲染结果。AI 能力通过智谱 AI SDK 或通用 OpenAI 兼容 API 提供，支持 JSON 修复与日志回调。配置与模型管理通过 ini 与 JSON 文件实现。

```mermaid
sequenceDiagram
participant U as "用户"
participant S as "Streamlit前端(app.py)"
participant API as "爬虫服务(crawler_service.py)"
participant C as "爬虫(order_crawler.py)"
participant AI as "AI(zhipu_ai.py)"
U->>S : 输入订单号/配置
U->>S : 点击“抓取订单信息”
S->>API : POST /crawl/start
API->>C : 异步启动爬取任务
loop 轮询
S->>API : GET /crawl/status/{task_id}
API-->>S : 状态/结果
end
S->>S : 自动加载HTML/JSON并渲染
U->>S : 点击“开始核查”
S->>AI : 调用分析接口(HTML/文本)
AI-->>S : 返回JSON结果
S->>S : 渲染三列输出与过程日志
```

图表来源
- [app.py](file://app.py#L184-L292)
- [crawler_service.py](file://crawler_service.py#L95-L123)
- [order_crawler.py](file://order_crawler.py#L127-L800)
- [zhipu_ai.py](file://zhipu_ai.py#L160-L348)

## 详细组件分析

### 页面布局与会话状态管理
- 页面配置
  - 宽屏布局、页面标题与图标
- 会话状态初始化
  - 订单信息、配置信息、核查结果、过程日志、爬虫结果/状态/HTML、输入模式
- 两列布局
  - 左列：订单号输入、OA 登录配置、抓取按钮、结果预览
  - 右列：产品信息、生产配置文本
- 结果展示
  - 三列输出 + 过程日志文本域

章节来源
- [app.py](file://app.py#L34-L142)
- [app.py](file://app.py#L142-L336)
- [app.py](file://app.py#L337-L742)

### 侧边栏配置功能
- API Key 与模型
  - 从 config.ini 读取默认值，支持环境变量回退
  - 用户可覆盖输入
- 测试模式
  - 不调用真实 AI，使用模拟数据
- 调试模式
  - 单步骤执行开关
  - 清除AI缓存按钮（清空 SQLite 缓存表）
- 重置按钮
  - 清空所有会话状态并刷新

章节来源
- [app.py](file://app.py#L78-L139)
- [config.ini](file://config.ini#L1-L247)
- [result_cache.py](file://result_cache.py#L117-L128)

### 异步爬虫任务处理
- 启动任务
  - 前端调用 /crawl/start，后端生成 task_id 并放入内存任务表
- 状态轮询
  - 前端每秒 GET /crawl/status/{task_id}
  - 支持 pending/running/completed/failed 四种状态
- 结果注入
  - 成功时读取本地 HTML 文件内容注入到结果中
  - 前端自动加载并渲染
- 超时与错误
  - 最大等待时间、异常捕获、错误日志

```mermaid
flowchart TD
Start(["开始抓取"]) --> PostStart["POST /crawl/start"]
PostStart --> Pending["pending"]
Pending --> Running["running"]
Running --> Completed{"完成?"}
Completed --> |是| LoadHTML["读取HTML并注入结果"]
Completed --> |否| Failed["失败/错误"]
LoadHTML --> Render["前端渲染结果"]
Failed --> End(["结束"])
Render --> End
```

图表来源
- [app.py](file://app.py#L184-L292)
- [crawler_service.py](file://crawler_service.py#L95-L123)
- [order_crawler.py](file://order_crawler.py#L127-L800)

章节来源
- [app.py](file://app.py#L184-L292)
- [crawler_service.py](file://crawler_service.py#L38-L94)
- [order_crawler.py](file://order_crawler.py#L127-L800)

### AI 能力与提示词
- 模型选择
  - 支持智谱 AI SDK 模式或通用 OpenAI 兼容 API 模式
  - 通用模式通过 config:xxx 格式指定模型配置 ID
- 提示词来源
  - 从 config.ini 的 [PROMPTS] 读取 order_html_prompt、config_prompt、verification_prompt
- JSON 修复与日志
  - 智谱 AI SDK 返回内容后进行 JSON 边界提取与修复
  - 保存错误 JSON 到日志文件，便于调试
  - 支持日志回调，将 AI 调用过程同步到前端

```mermaid
classDiagram
class ZhipuAI {
+api_key
+model
+analyze_order_content(content, content_type, prompt, model)
-_call_api(messages, model)
-_call_via_sdk(messages, model)
-_call_via_universal_api(messages, model_config)
-_clean_html(html)
-_repair_malformed_json(json_str)
-_repair_truncated_json(json_str)
}
class UniversalAIClient {
+chat(messages, temperature, max_tokens, top_p)
+test_connection()
}
class ModelConfigManager {
+get_model(model_id)
+get_enabled_models()
+add_model(model)
+update_model(id, model)
+delete_model(id)
}
ZhipuAI --> UniversalAIClient : "通用API模式"
ZhipuAI --> ModelConfigManager : "读取模型配置"
```

图表来源
- [zhipu_ai.py](file://zhipu_ai.py#L96-L649)
- [universal_ai_client.py](file://universal_ai_client.py#L17-L288)
- [model_config_manager.py](file://model_config_manager.py#L47-L375)

章节来源
- [zhipu_ai.py](file://zhipu_ai.py#L96-L649)
- [universal_ai_client.py](file://universal_ai_client.py#L17-L288)
- [model_config_manager.py](file://model_config_manager.py#L47-L375)
- [config.ini](file://config.ini#L21-L242)

### 响应式布局与组件动态显示
- 两列布局
  - 左列：订单号输入、OA 配置、抓取按钮、结果预览
  - 右列：产品信息、生产配置文本
- 动态显示逻辑
  - 根据输入自动检测订单类型（普通/变更），并提示
  - 抓取成功后自动展开 HTML 预览与下载按钮
  - 核查完成后三列输出与过程日志同步更新

章节来源
- [app.py](file://app.py#L142-L336)
- [app.py](file://app.py#L337-L742)

### 日志系统集成
- 自定义日志处理器
  - StreamlitLogHandler 将日志追加到 st.session_state.process_logs
- 过程日志展示
  - 文本域实时显示所有日志
- AI 日志回调
  - zhipu_ai.py 提供 set_log_callback，将 AI 调用过程同步到前端

章节来源
- [app.py](file://app.py#L59-L74)
- [zhipu_ai.py](file://zhipu_ai.py#L17-L46)

## 依赖关系分析
- 前端依赖
  - app.py 依赖 config.ini、models_config.json、order_crawler 辅助函数、zhipu_ai、result_cache
- 后端依赖
  - crawler_service.py 依赖 FastAPI、uvicorn、order_crawler
- AI 依赖
  - zhipu_ai.py 依赖 universal_ai_client、model_config_manager
- 数据与配置
  - config.ini 提供提示词与服务器配置
  - models_config.json 提供多模型配置

```mermaid
graph LR
app["app.py"] --> cfg["config.ini"]
app --> mcfg["models_config.json"]
app --> oc["order_crawler.py"]
app --> zp["zhipu_ai.py"]
app --> rc["result_cache.py"]
cs["crawler_service.py"] --> oc
zp --> uac["universal_ai_client.py"]
zp --> mcm["model_config_manager.py"]
```

图表来源
- [app.py](file://app.py#L1-L746)
- [crawler_service.py](file://crawler_service.py#L1-L135)
- [order_crawler.py](file://order_crawler.py#L1-L800)
- [zhipu_ai.py](file://zhipu_ai.py#L1-L649)
- [universal_ai_client.py](file://universal_ai_client.py#L1-L288)
- [model_config_manager.py](file://model_config_manager.py#L1-L375)
- [config.ini](file://config.ini#L1-L247)
- [models_config.json](file://models_config.json#L1-L13)
- [result_cache.py](file://result_cache.py#L1-L128)

章节来源
- [app.py](file://app.py#L1-L746)
- [crawler_service.py](file://crawler_service.py#L1-L135)
- [order_crawler.py](file://order_crawler.py#L1-L800)
- [zhipu_ai.py](file://zhipu_ai.py#L1-L649)
- [universal_ai_client.py](file://universal_ai_client.py#L1-L288)
- [model_config_manager.py](file://model_config_manager.py#L1-L375)
- [config.ini](file://config.ini#L1-L247)
- [models_config.json](file://models_config.json#L1-L13)
- [result_cache.py](file://result_cache.py#L1-L128)

## 性能与并发特性
- 异步爬取
  - 使用 Playwright 异步启动浏览器，提升并发与稳定性
- 任务轮询
  - 前端每秒轮询一次状态，最大等待约 5 分钟，避免阻塞
- 缓存策略
  - SQLite 缓存结果，支持 TTL 过期清理，减少重复调用
- JSON 修复
  - 对 AI 返回的 JSON 进行边界提取与修复，提高鲁棒性
- 日志与诊断
  - 详细的日志记录与错误 JSON 保存，便于定位问题

[本节为通用指导，不直接分析具体文件]

## 故障排查指南
- 爬虫服务未启动
  - 检查 /health 接口是否返回 healthy
  - 确认端口 8000 可用，浏览器访问 http://localhost:8000/health
- 抓取失败
  - 查看过程日志，确认任务状态与错误信息
  - 检查 OA 登录配置与网络连通性
- AI 调用失败
  - 检查 API Key 与模型配置
  - 查看 json_error_logs 中的错误 JSON 文件
- 缓存问题
  - 使用调试模式的“清除AI缓存”按钮
  - 或手动删除 result_cache.db

章节来源
- [crawler_service.py](file://crawler_service.py#L125-L130)
- [app.py](file://app.py#L116-L128)
- [zhipu_ai.py](file://zhipu_ai.py#L47-L93)
- [result_cache.py](file://result_cache.py#L117-L128)

## 结论
该 Streamlit Web 界面通过清晰的前后端分离、完善的会话状态管理与异步任务处理，实现了从订单号输入到结果展示的完整闭环。配合可插拔的 AI 能力与多模型配置，系统具备良好的扩展性与可维护性。建议在生产环境中增加任务持久化、限流与鉴权机制，并持续优化提示词与 JSON 修复策略。

[本节为总结，不直接分析具体文件]

## 附录：使用示例

### 配置参数设置
- 在侧边栏设置智谱 AI API Key 与模型
- 如需使用通用 OpenAI 兼容 API，可在模型配置中添加相应提供商与模型
- 在 config.ini 的 [PROMPTS] 中调整提示词，以适配不同业务场景

章节来源
- [app.py](file://app.py#L78-L139)
- [config.ini](file://config.ini#L21-L242)
- [models_config.json](file://models_config.json#L1-L13)
- [model_config_manager.py](file://model_config_manager.py#L47-L375)

### 订单信息抓取
- 在左侧输入订单号，点击“抓取订单信息”
- 观察状态容器中的进度提示，等待任务完成
- 抓取成功后自动加载 HTML 预览并可下载

章节来源
- [app.py](file://app.py#L184-L292)
- [crawler_service.py](file://crawler_service.py#L95-L123)
- [order_crawler.py](file://order_crawler.py#L127-L800)

### 结果展示与核查
- 在右侧输入产品序号与产品名称（可选覆盖）
- 点击“开始核查”，等待 AI 分析完成
- 查看三列输出与过程日志，必要时启用测试模式快速验证

章节来源
- [app.py](file://app.py#L337-L706)
- [zhipu_ai.py](file://zhipu_ai.py#L160-L348)