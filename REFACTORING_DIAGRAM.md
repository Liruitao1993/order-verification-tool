# main_gui.py 重构架构图

## 重构前后对比

```infographic
infographic compare-binary-horizontal-simple-fold
data
  title 4702行单文件 vs 模块化架构
  items
    - label 重构前
      desc main_gui.py (4702行)
        - 15个类混在一起
        - 难以定位和维护
        - 修改影响范围大
        - 缺乏清晰的职责划分
      icon mdi:file-alert
    - label 重构后
      desc gui/ 模块化目录
        - 6个独立模块
        - 职责清晰
        - 易于测试和扩展
        - 支持增量开发
      icon mdi:folder-multiple
```

---

## 模块化架构图

```infographic
infographic hierarchy-tree-curved-line-rounded-rect-node
data
  title gui/ 模块化架构
  items
    - label gui/
      children
        - label __init__.py
        - label app.py
        - label main_window.py
        - label config/
          children
            - label __init__.py
            - label theme_manager.py
            - label config_manager.py
        - label api/
          children
            - label __init__.py
            - label api_client.py
        - label threads/
          children
            - label __init__.py
            - label server_check_thread.py
            - label crawl_worker_thread.py
        - label dialogs/
          children
            - label __init__.py
            - label base_dialog.py
        - label widgets/
          children
            - label __init__.py
```

---

## 迁移进度

```infographic
infographic sequence-timeline-simple
data
  title 重构进度时间线
  items
    - label 阶段1: 核心基础 (已完成)
      desc 创建目录结构、提取核心类、建立基础设施
    - label 阶段2: 对话框迁移 (进行中)
      desc 从main_gui.py提取8个对话框类
    - label 阶段3: 控件迁移 (待开始)
      desc 提取StepFlowWidget等自定义控件
    - label 阶段4: 主窗口完善 (待开始)
      desc 提取完整的MainWindow类
    - label 阶段5: 测试与清理 (待开始)
      desc 全面测试、文档完善、清理旧代码
```

---

## 类迁移清单

```infographic
infographic list-grid-badge-card
data
  title 类迁移状态
  items
    - label ThemeManager
      desc 主题管理器
      icon mdi:check-circle
    - label ConfigManager
      desc 配置管理器
      icon mdi:check-circle
    - label APIClient
      desc API客户端
      icon mdi:check-circle
    - label ServerCheckThread
      desc 服务器检查线程
      icon mdi:check-circle
    - label CrawlWorkerThread
      desc 爬虫工作线程
      icon mdi:check-circle
    - label AIModelConfigDialog
      desc AI模型配置对话框
      icon mdi:clock-outline
    - label ServerConfigDialog
      desc 服务器配置对话框
      icon mdi:clock-outline
    - label CrawlerTaskManagerDialog
      desc 任务管理对话框
      icon mdi:clock-outline
    - label OAConfigDialog
      desc OA配置对话框
      icon mdi:clock-outline
    - label PromptEditorDialog
      desc 提示词编辑对话框
      icon mdi:clock-outline
    - label AIConfigDialog
      desc AI配置对话框
      icon mdi:clock-outline
    - label VerificationResultDialog
      desc 核查结果对话框
      icon mdi:clock-outline
    - label CacheDetailDialog
      desc 缓存详情对话框
      icon mdi:clock-outline
    - label StepFlowWidget
      desc 步骤流显示组件
      icon mdi:clock-outline
    - label MainWindow
      desc 主窗口
      icon mdi:clock-outline
```

---

## 文件结构对比

### 重构前
```
订单审核工具5/
├── main_gui.py (4702行)
└── start_gui.py
```

### 重构后
```
订单审核工具5/
├── gui/                          # GUI模块根目录
│   ├── __init__.py
│   ├── app.py                    # 应用主入口
│   ├── main_window.py            # 主窗口（框架）
│   ├── config/                   # 配置管理模块 ✅
│   │   ├── __init__.py
│   │   ├── theme_manager.py      # 171行
│   │   └── config_manager.py     # 240行
│   ├── api/                      # API客户端模块 ✅
│   │   ├── __init__.py
│   │   └── api_client.py         # 99行
│   ├── threads/                  # 工作线程模块 ✅
│   │   ├── __init__.py
│   │   ├── server_check_thread.py    # 23行
│   │   └── crawl_worker_thread.py     # 129行
│   ├── dialogs/                  # 对话框模块 ⏳
│   │   ├── __init__.py
│   │   ├── base_dialog.py        # 36行
│   │   └── (待添加8个对话框类)
│   └── widgets/                  # 自定义控件模块 ⏳
│       ├── __init__.py
│       └── (待添加StepFlowWidget)
├── start_gui.py                  # 更新后的启动脚本 ✅
├── start_gui_refactored.py       # 新启动脚本 ✅
├── test_gui_modules.py           # 模块测试脚本 ✅
├── GUI_REFACTORING_GUIDE.md      # 重构指南 ✅
└── main_gui.py                   # 原文件（保留）
```

---

## 代码统计

```infographic
infographic chart-bar-plain-text
data
  title 已提取模块代码行数
  items
    - label theme_manager.py
      value 171
    - label config_manager.py
      value 240
    - label api_client.py
      value 99
    - label server_check_thread.py
      value 23
    - label crawl_worker_thread.py
      value 129
    - label base_dialog.py
      value 36
```

---

## 重构优势

```infographic
infographic list-column-done-list
data
  title 重构带来的优势
  items
    - label 可维护性
      desc 模块职责清晰，易于理解和修改
    - label 可测试性
      desc 独立模块易于编写单元测试
    - label 可扩展性
      desc 新增功能只需添加新模块
    - label 代码复用
      desc 模块可在其他项目中复用
    - label 团队协作
      desc 不同开发者可并行工作
    - label 版本控制
      desc 小文件变更历史更清晰
```

---

## 使用方式对比

### 重构前
```python
from main_gui import MainWindow, ConfigManager, ThemeManager
```

### 重构后
```python
# 方式1: 从gui模块导入
from gui import MainWindow, ThemeManager, ConfigManager

# 方式2: 从子模块导入
from gui.config import ThemeManager, ConfigManager
from gui.main_window import MainWindow

# 方式3: 更细粒度的导入
from gui.api import APIClient
from gui.threads import CrawlWorkerThread
```

---

## 测试结果

```
============================================================
GUI模块导入测试
============================================================

[1/6] 测试配置管理模块...
[OK] ThemeManager 导入成功
[OK] ConfigManager 导入成功
  - DARK_THEME: dark
  - LIGHT_THEME: light

[2/6] 测试API客户端模块...
[OK] APIClient 导入成功

[3/6] 测试工作线程模块...
[OK] ServerCheckThread 导入成功
[OK] CrawlWorkerThread 导入成功

[4/6] 测试对话框基类...
[OK] BaseDialog 导入成功

[5/6] 测试主窗口模块...
[OK] MainWindow 导入成功

[6/6] 测试配置管理器实例化...
[OK] ConfigManager 实例化成功
  - 主题: dark
  - 服务器地址: http://localhost:8000

============================================================
模块导入测试完成！
============================================================
```

---

## 下一步计划

```infographic
infographic list-grid-compact-card
data
  title 立即行动项
  items
    - label 提取对话框类
      desc 从main_gui.py提取8个对话框类
      icon mdi:export
    - label 提取StepFlowWidget
      desc 提取步骤流显示组件
      icon mdi:export
    - label 完善MainWindow
      desc 提取完整的主窗口类
      icon mdi:file-document-edit
    - label 全面测试
      desc 测试所有功能确保正常
      icon mdi:test-tube
```

---

**创建日期**: 2026-02-13
**状态**: 核心基础完成，持续进行中
