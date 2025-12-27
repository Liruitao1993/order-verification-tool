import subprocess
import time
import sys
import os
import signal

def start_services():
    print("==================================================")
    print("订单审核工具 - 全服务启动器")
    print("==================================================")
    
    script_dir = os.path.dirname(os.path.abspath(__file__))
    
    # 1. 启动爬虫 API 服务
    print("\n[1/2] 正在启动爬虫 API 服务 (FastAPI)...")
    crawler_process = subprocess.Popen(
        [sys.executable, "crawler_service.py"],
        cwd=script_dir,
        creationflags=subprocess.CREATE_NEW_CONSOLE if sys.platform == "win32" else 0
    )
    
    # 等待服务启动
    time.sleep(3)
    print("✓ 爬虫服务已在后台启动 (端口 8000)")
    
    # 2. 启动 Streamlit 应用
    print("\n[2/2] 正在启动主应用 (Streamlit)...")
    streamlit_process = subprocess.Popen(
        [sys.executable, "-m", "streamlit", "run", "app.py"],
        cwd=script_dir
    )
    
    print("\n✓ 所有服务已启动!")
    print("- 爬虫服务: http://localhost:8000")
    print("- 主应用: http://localhost:8501 (默认)")
    print("\n按 Ctrl+C 停止所有服务")
    
    try:
        # 保持运行，直到用户中断
        while True:
            time.sleep(1)
            # 检查进程是否还在运行
            if crawler_process.poll() is not None:
                print("\n⚠ 爬虫服务异常停止")
                break
            if streamlit_process.poll() is not None:
                print("\n⚠ Streamlit 应用异常停止")
                break
    except KeyboardInterrupt:
        print("\n正在停止所有服务...")
    finally:
        # 终止所有子进程
        crawler_process.terminate()
        streamlit_process.terminate()
        print("✓ 服务已停止")

if __name__ == "__main__":
    start_services()
