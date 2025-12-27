@echo off
chcp 65001 >nul
echo ========================================
echo 订单审核工具 - 打包脚本（优化版）
echo ========================================
echo.

cd /d "%~dp0"

echo 检查 Python 环境...
python --version
if errorlevel 1 (
    echo 错误: 未找到 Python！
    echo 请先安装 Python 3.9 或更高版本
    pause
    exit /b 1
)

echo.
echo 检查 PyInstaller...
python -c "import PyInstaller; print('PyInstaller 版本:', PyInstaller.__version__)"
if errorlevel 1 (
    echo 警告: PyInstaller 未安装
    echo 正在安装 PyInstaller...
    pip install pyinstaller
)

echo.
echo 检查 UPX...
upx --version >nul 2>&1
if errorlevel 1 (
    echo ⚠ UPX 未安装，将不使用压缩
    echo   EXE 文件会较大（约 200-300MB）
    echo.
    echo 安装 UPX 可以减小 50-60%% 的文件体积
    echo 下载地址: https://github.com/upx/upx/releases
    echo.
) else (
    echo ✓ UPX 已安装，将使用压缩减小文件体积
)

echo.
echo 开始打包...
echo.

python build_exe_upx.py

echo.
echo ========================================
if exist "dist\订单审核工具.exe" (
    echo ✅ 打包成功！
    echo.

    for %%A in ("dist\订单审核工具.exe") do (
        set SIZE=%%~zA
    )
    set /a SIZE_MB=%SIZE%/1048576

    echo 生成的文件: dist\订单审核工具.exe
    echo 文件大小: %SIZE_MB% MB
    echo.

    echo 使用说明:
    echo 1. 将 dist 文件夹复制到目标计算机
    echo 2. 双击 '订单审核工具.exe' 启动程序
    echo 3. 确保已安装 Visual C++ Redistributable
) else (
    echo ❌ 打包失败！
    echo 请检查上面的错误信息
)
echo ========================================
echo.
pause
