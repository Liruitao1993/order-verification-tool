# 订单审核工具 - 客户端打包指南

本文档说明如何将 `gui_main.py` 打包成独立的 Windows EXE 可执行文件。

## 前置要求

### 1. 安装 Python

确保已安装 Python 3.9 或更高版本：
```bash
python --version
```

### 2. 安装依赖

```bash
# 安装客户端完整依赖（包含打包工具）
pip install -r requirements_client_full.txt
```

或者分别安装：
```bash
pip install PySide6 requests zhipuai pyinstaller
```

## 打包方法

### 方法1：使用打包脚本（推荐）

直接运行打包脚本：
```bash
python build_exe.py
```

脚本会自动：
- 清理旧的构建文件
- 执行 PyInstaller 打包
- 复制必要的配置文件到输出目录
- 生成独立的 EXE 文件

### 方法2：使用 PyInstaller 直接打包

```bash
pyinstaller --name=订单审核工具 ^
    --onefile ^
    --windowed ^
    --add-data="config.ini;." ^
    --hidden-import=PySide6.QtWebEngineWidgets ^
    --hidden-import=zhipuai ^
    --collect-all=playwright ^
    --noupx ^
    --clean ^
    gui_main.py
```

### 方法3：使用 Spec 文件

```bash
pyinstaller build_exe.spec
```

## 打包参数说明

| 参数 | 说明 |
|------|------|
| `--onefile` | 打包成单个 EXE 文件 |
| `--windowed` | 无控制台窗口（GUI 程序） |
| `--add-data` | 包含配置文件到 EXE 内部 |
| `--hidden-import` | 显式导入模块（避免遗漏） |
| `--collect-all` | 收集包的所有数据和依赖 |
| `--noupx` | 不使用 UPX 压缩（避免杀软误报） |
| `--clean` | 清理缓存重新构建 |
| `--noconfirm` | 覆盖输出目录不询问 |

## 输出文件

打包完成后，在 `dist` 目录下会生成：

```
dist/
├── 订单审核工具.exe    # 主程序
├── config.ini          # 配置文件
└── README_GUI.md       # 使用说明
```

## 使用说明

### 1. 分发

将整个 `dist` 文件夹复制到目标计算机即可。

### 2. 首次运行

双击 `订单审核工具.exe` 启动程序：
- 首次运行会自动加载 `config.ini` 配置文件
- 确保配置文件和 EXE 在同一目录

### 3. 系统要求

- Windows 10/11 (64位)
- Visual C++ Redistributable（通常已预装）

## 常见问题

### Q1: 打包后 EXE 文件很大（>200MB）

**原因**: PySide6 和 WebEngine 模块较大

**解决方案**:
- 使用 `--onefile` 会更大，但分发方便
- 可以考虑使用虚拟环境减小体积

### Q2: 运行时提示缺少 DLL

**原因**: Visual C++ Redistributable 未安装

**解决方案**:
- 下载安装 [VC++ Redistributable](https://aka.ms/vs/17/release/vc_redist.x64.exe)

### Q3: 杀毒软件报毒

**原因**: PyInstaller 打包的程序可能被误报

**解决方案**:
- 使用 `--noupx` 参数（已包含）
- 添加到杀毒软件白名单
- 代码签名（需要证书）

### Q4: 浏览器预览功能不可用

**原因**: WebEngine 模块未正确打包

**解决方案**:
- 确保使用了 `--hidden-import=PySide6.QtWebEngineWidgets`
- 或在 spec 文件中添加到 `hiddenimports`

## 优化建议

### 1. 减小体积

如果需要更小的 EXE 文件，可以：

```bash
# 排除不需要的模块
pyinstaller --onefile --windowed ^
    --exclude-module=tkinter ^
    --exclude-module=matplotlib ^
    --exclude-module=numpy ^
    --exclude-module=pandas ^
    gui_main.py
```

### 2. 添加图标

准备一个 `icon.ico` 文件放在 `assets` 目录：

```bash
pyinstaller --onefile --windowed ^
    --icon=assets/icon.ico ^
    gui_main.py
```

### 3. 版本信息

创建 `version.txt` 文件添加版本信息，或修改 spec 文件。

## 开发环境

如果只需要开发和测试，不需要打包：

```bash
# 安装开发依赖
pip install -r requirements_client.txt

# 直接运行
python gui_main.py
```

## 自动化打包

可以将打包脚本集成到 CI/CD：

```yaml
# .github/workflows/build.yml
name: Build EXE
on: [push]
jobs:
  build:
    runs-on: windows-latest
    steps:
      - uses: actions/checkout@v2
      - uses: actions/setup-python@v2
        with:
          python-version: '3.11'
      - run: pip install -r requirements_client_full.txt
      - run: python build_exe.py
      - uses: actions/upload-artifact@v2
        with:
          name: 订单审核工具
          path: dist/
```

## 更新日志

- **v2.0** (2025-01): 添加浏览器预览功能
- **v1.0** (2024-12): 初始版本，基础 GUI 功能

## 技术支持

如遇到问题，请检查：
1. Python 版本是否符合要求
2. 所有依赖是否正确安装
3. PyInstaller 版本是否过旧
4. 查看构建日志中的错误信息
