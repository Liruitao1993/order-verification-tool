#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
订单审核工具主程序
启动Streamlit应用并提供终端日志输出功能
"""

import subprocess
import sys
import os
import logging
import threading
import time
from datetime import datetime
import locale

# 设置控制台编码
if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('app_debug.log', encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)

logger = logging.getLogger(__name__)

class OrderReviewAppManager:
    def __init__(self):
        self.streamlit_process = None
        self.app_file = "app.py"
        
    def start_streamlit_app(self):
        """启动Streamlit应用"""
        try:
            logger.info("正在启动Streamlit应用...")
            
            # 构建启动命令
            cmd = [
                sys.executable, 
                "-m", 
                "streamlit", 
                "run", 
                self.app_file,
                "--server.port=8510",
                "--browser.gatherUsageStats=false"
            ]
            
            # 设置环境变量确保子进程使用UTF-8
            env = os.environ.copy()
            env['PYTHONIOENCODING'] = 'utf-8'
            env['PYTHONUTF8'] = '1'

            # 启动Streamlit进程
            self.streamlit_process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                universal_newlines=False,  # 改为False以处理二进制数据
                bufsize=1,
                env=env
            )
            
            logger.info(f"Streamlit应用已启动，PID: {self.streamlit_process.pid}")
            logger.info("应用将在浏览器中打开，请稍候...")
            
            return True
            
        except Exception as e:
            logger.error(f"启动Streamlit应用失败: {e}")
            return False
    
    def monitor_streamlit_output(self):
        """监控Streamlit应用的输出"""
        if not self.streamlit_process:
            return
            
        try:
            # 实时读取并输出Streamlit进程的日志
            while True:
                line = self.streamlit_process.stdout.readline()
                if not line:
                    break
                try:
                    # 尝试用UTF-8解码
                    line = line.decode('utf-8').rstrip('\n')
                except UnicodeDecodeError:
                    try:
                        # 如果UTF-8失败，尝试系统默认编码
                        system_encoding = locale.getpreferredencoding()
                        line = line.decode(system_encoding).rstrip('\n')
                    except UnicodeDecodeError:
                        try:
                            # 再尝试GBK解码
                            line = line.decode('gbk').rstrip('\n')
                        except UnicodeDecodeError:
                            # 如果都失败，使用错误处理
                            line = line.decode('utf-8', errors='replace').rstrip('\n')
                
                timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                print(f"[{timestamp}] {line}")
            
            # 等待进程结束
            self.streamlit_process.wait()
            
        except Exception as e:
            logger.error(f"监控Streamlit输出时发生错误: {e}")
    
    def stop_streamlit_app(self):
        """停止Streamlit应用"""
        if self.streamlit_process and self.streamlit_process.poll() is None:
            logger.info("正在停止Streamlit应用...")
            self.streamlit_process.terminate()
            try:
                self.streamlit_process.wait(timeout=10)
                logger.info("Streamlit应用已停止")
            except subprocess.TimeoutExpired:
                logger.warning("应用停止超时，强制终止...")
                self.streamlit_process.kill()
    
    def run(self):
        """运行主程序"""
        try:
            # 启动Streamlit应用
            if not self.start_streamlit_app():
                return False
                
            # 在单独的线程中监控输出
            monitor_thread = threading.Thread(target=self.monitor_streamlit_output)
            monitor_thread.daemon = True
            monitor_thread.start()
            
            logger.info("订单审核工具已启动!")
            logger.info("请在浏览器中访问应用，或查看终端输出进行调试")
            logger.info("按 Ctrl+C 停止应用")
            
            # 保持主线程运行
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                logger.info("收到停止信号...")
                
        except Exception as e:
            logger.error(f"运行主程序时发生错误: {e}")
        finally:
            # 清理资源
            self.stop_streamlit_app()

def setup_console_encoding():
    """设置控制台编码以支持中文显示"""
    try:
        # Windows下设置控制台编码
        if os.name == 'nt':
            import ctypes
            kernel32 = ctypes.windll.kernel32
            # 设置控制台输出编码为UTF-8
            kernel32.SetConsoleOutputCP(65001)
            kernel32.SetConsoleCP(65001)
    except Exception:
        pass

def main():
    """主函数"""
    # 设置控制台编码
    setup_console_encoding()

    logger.info("=" * 50)
    logger.info("订单审核工具启动器")
    logger.info("=" * 50)
    
    # 检查app.py是否存在
    if not os.path.exists("app.py"):
        logger.error("未找到app.py文件，请确保在正确的目录中运行此程序")
        return
    
    # 创建应用管理器并运行
    app_manager = OrderReviewAppManager()
    app_manager.run()
    
    logger.info("订单审核工具已退出")

if __name__ == "__main__":
    main()