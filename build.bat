@echo off
chcp 65001 >nul
echo ========================================
echo 订单审核工具 - 打包脚本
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
echo 开始打包...
echo.

python build_exe.py

echo.
echo ========================================
if exist "dist\订单审核工具.exe" (
    echo ✅ 打包成功！
    echo.
    echo 生成的文件位于: dist\订单审核工具.exe
    echo 文件大小:
    dir "dist\订单审核工具.exe" | find "订单审核工具.exe"
) else (
    echo ❌ 打包失败！
    echo 请检查上面的错误信息
)
echo ========================================
echo.
pause
