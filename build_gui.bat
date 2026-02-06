@echo off
chcp 65001 > nul
echo ========================================
echo 开始打包订单审核工具...
echo ========================================
echo.

pyinstaller --name=订单审核工具 --onefile --windowed --add-data="config.ini;." --add-data="models_config.json;." --hidden-import=PySide6.QtWebEngineWidgets --hidden-import=PySide6.QtWebEngineCore --hidden-import=zhipuai --hidden-import=playwright --hidden-import=verification_thread --hidden-import=single_step_thread --hidden-import=model_config_manager --hidden-import=model_config_dialog --hidden-import=universal_ai_client --hidden-import=result_cache --hidden-import=zhipu_ai --hidden-import=requests --hidden-import=sqlite3 --collect-all=playwright --collect-all=zhipuai --noupx --clean --noconfirm gui_main.py

echo.
echo ========================================
if %ERRORLEVEL% EQU 0 (
    echo 打包成功！
    echo 生成的 EXE 文件位于: dist\订单审核工具.exe
) else (
    echo 打包失败！错误代码: %ERRORLEVEL%
)
echo ========================================
pause
