# 模型配置功能使用说明

## 功能概述

本次更新为订单审核工具添加了完整的模型配置管理系统，支持：

1. **多模型管理**：可以配置多个AI模型，支持所有OpenAI兼容的API提供商
2. **混合调用方式**：保留原有的智谱SDK调用方式，同时支持通用OpenAI API
3. **可视化配置界面**：类似CherryStudio的模型管理界面，支持添加、编辑、删除、测试模型
4. **灵活的模型选择**：三个核查步骤可以分别使用不同的模型

## 支持的AI提供商

系统预配置了以下AI提供商：

- **OpenAI**：GPT-4o, GPT-4o Mini, GPT-4 Turbo, GPT-3.5 Turbo
- **智谱AI**：GLM-4 Plus, GLM-4 Flash, GLM-4.6v, GLM-4.7
- **DeepSeek**：DeepSeek Chat, DeepSeek Coder
- **百川智能**：Baichuan4, Baichuan3 Turbo
- **月之暗面**：Moonshot v1 (8K/32K/128K)
- **通义千问**：Qwen Max/Plus/Turbo/Long

## 使用步骤

### 1. 配置模型（首次使用）

1. 打开主程序，点击菜单 `工具` → `模型配置管理` (快捷键: Ctrl+Shift+M)
2. 点击 `➕ 添加` 按钮
3. 填写模型配置信息：
   - **模型名称**：自定义名称，如"智谱GLM-4 Flash"
   - **提供商**：从下拉列表选择或手动输入
   - **API Key**：输入您的API密钥
   - **API Base URL**：提供商的API地址（会自动填充）
   - **Model ID**：具体的模型ID（如 glm-4-flash）
4. 点击 `💾 保存配置`
5. 点击 `🔍 测试连接` 验证API是否可用

### 2. 选择模型（三个步骤）

1. 点击菜单 `工具` → `AI 模型选择` (快捷键: Ctrl+M)
2. 为三个核查步骤分别选择模型：
   - **步骤1**：分析订单HTML（推荐轻量级模型）
   - **步骤2**：分析配置信息（推荐轻量级模型）
   - **步骤3**：智能比对核查（推荐高级模型）
3. 点击 `💾 保存`

### 3. 执行核查

正常使用订单审核工具，系统会自动使用您配置的模型。

## 模型标识符说明

系统使用以下格式标识模型：

- `config:model_id` - 使用已配置的模型（通用OpenAI API）
- `sdk:model_name` - 使用智谱SDK（需要安装zhipuai库）
- `model_name` - 兼容旧配置，自动使用SDK模式

## 配置文件说明

### models_config.json
存储所有模型配置：
```json
[
  {
    "id": "abc123",
    "name": "智谱GLM-4 Flash",
    "provider": "智谱AI",
    "api_key": "your_api_key",
    "base_url": "https://open.bigmodel.cn/api/paas/v4",
    "model": "glm-4-flash",
    "enabled": true,
    "created_at": "2025-01-08 12:00:00",
    "last_used": ""
  }
]
```

### config.ini
存储三个步骤的模型选择：
```ini
[AI_MODELS]
step1_model = config:abc123
step2_model = config:abc123
step3_model = sdk:glm-4.6v-plus
```

## 常见问题

### Q: 如何切换回使用智谱SDK？
A: 在"AI模型选择"中，选择带"(智谱SDK)"后缀的模型即可。

### Q: 测试连接失败怎么办？
A: 检查以下几点：
1. API Key是否正确
2. API Base URL是否正确
3. 网络连接是否正常
4. API账户是否有余额

### Q: 如何使用其他未预配置的AI提供商？
A:
1. 在"提供商"下拉框中选择"自定义"或手动输入提供商名称
2. 手动填写API Base URL和Model ID
3. 大部分支持OpenAI API格式的提供商都可以使用

### Q: 三个步骤可以使用不同提供商的模型吗？
A: 可以！每个步骤都可以独立选择任意已配置的模型。

## 技术实现

### 新增文件

1. **universal_ai_client.py** - 通用AI客户端，支持OpenAI兼容API
2. **model_config_manager.py** - 模型配置管理器
3. **model_config_dialog.py** - 模型配置管理对话框
4. **test_simple.py** - 集成测试脚本

### 修改文件

1. **gui_main.py** - 添加模型配置菜单，更新AI模型选择对话框
2. **zhipu_ai.py** - 支持混合调用（SDK + 通用API）
3. **verification_thread.py** - 更新模型配置解析和显示逻辑

## 安全注意事项

1. API Key会以明文形式存储在配置文件中，请确保文件安全
2. 不要将包含真实API Key的配置文件分享给他人
3. 建议使用有使用限额的API Key进行测试

## 更新日志

**v2.1 (2025-01-08)**
- ✨ 新增模型配置管理系统
- ✨ 支持多种AI提供商（OpenAI、DeepSeek等）
- ✨ 可视化模型管理界面
- ✨ 连接测试功能
- ✨ 三个步骤可使用不同模型
- 🐛 修复模型配置保存问题
- 🐛 优化模型名称显示

---

如有问题或建议，请联系开发者。
