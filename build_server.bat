@echo off
chcp 65001 >nul
echo ========================================
echo 订单审核服务 - 打包脚本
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
echo 检查依赖...
python -c "import fastapi, uvicorn, playwright"
if errorlevel 1 (
    echo 警告: 缺少必要的依赖
    echo 正在安装依赖...
    pip install fastapi uvicorn playwright[all]
    echo.
    echo 安装 Playwright 浏览器...
    playwright install chromium
)

echo.
echo 开始打包后台服务...
echo.

python build_server_exe.py

echo.
echo ========================================
if exist "dist\订单审核服务.exe" (
    echo ✅ 打包成功！
    echo.
    echo 生成的文件位于: dist\订单审核服务.exe
    echo 文件大小:
    dir "dist\订单审核服务.exe" | find "订单审核服务.exe"
    echo.
    echo ========================================
    echo 重要提示：
    echo 1. 将 dist 文件夹复制到目标服务器
    echo 2. 在目标服务器上首次运行前执行:
    echo    playwright install chromium
    echo 3. 双击 "订单审核服务.exe" 启动服务
    echo 4. 服务将在 http://0.0.0.0:8000 启动
    echo ========================================
) else (
    echo ❌ 打包失败！
    echo 请检查上面的错误信息
)
echo.
pause
