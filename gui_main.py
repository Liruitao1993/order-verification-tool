#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
订单审核工具 - PySide6 桌面客户端
用于从服务器获取订单信息并进行智能核查
"""

import sys
import logging
import os
import configparser
import requests
import json
from typing import Optional, Dict, Any
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QGroupBox, QLabel, QLineEdit, QTextEdit, QPushButton, QProgressBar,
    QTabWidget, QSplitter, QCheckBox, QMessageBox, QFileDialog,
    QGridLayout, QFrame
)
from PySide6.QtCore import Qt, QThread, Signal, QTimer, QTime, QSize, QUrl
from PySide6.QtGui import QFont, QIcon, QPalette, QColor
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEngineSettings
from verification_thread import VerificationWorkerThread

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("gui_client.log", encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger("GUI_Main")


class ConfigManager:
    """配置管理器，从 config.ini 加载配置"""

    def __init__(self, config_file: str = "config.ini"):
        self.config_file = config_file
        # 禁用插值，避免 % 字符被解释为插值字符
        self.config = configparser.ConfigParser(interpolation=None)
        self.load_config()

    def load_config(self):
        """加载配置文件"""
        if not os.path.exists(self.config_file):
            logger.error(f"配置文件不存在: {self.config_file}")
            raise FileNotFoundError(f"配置文件不存在: {self.config_file}")

        try:
            self.config.read(self.config_file, encoding='utf-8')
            logger.info(f"配置文件加载成功: {self.config_file}")
        except Exception as e:
            logger.error(f"加载配置文件失败: {e}")
            raise

    def get_zhipu_api_key(self) -> str:
        """获取智普AI API Key"""
        return self.config.get('API', 'zhipu_api_key', fallback='')

    def get_zhipu_model(self) -> str:
        """获取智普AI模型"""
        return self.config.get('API', 'zhipu_model', fallback='glm-4.6v')

    def get_oa_login_url(self) -> str:
        """获取OA登录地址"""
        return self.config.get('OA', 'login_url', fallback='')

    def get_oa_username(self) -> str:
        """获取OA用户名"""
        return self.config.get('OA', 'username', fallback='')

    def get_oa_password(self) -> str:
        """获取OA密码"""
        return self.config.get('OA', 'password', fallback='')

    def get_server_base_url(self) -> str:
        """获取服务器地址"""
        return self.config.get('SERVER', 'base_url', fallback='http://localhost:8000')

    def get_order_html_prompt(self) -> str:
        """获取订单HTML分析提示词"""
        return self.config.get('PROMPTS', 'order_html_prompt', fallback='')

    def get_config_prompt(self) -> str:
        """获取配置分析提示词"""
        return self.config.get('PROMPTS', 'config_prompt', fallback='')

    def get_verification_prompt(self) -> str:
        """获取核查比对提示词"""
        return self.config.get('PROMPTS', 'verification_prompt', fallback='')


class APIClient:
    """API 客户端类，用于与服务器通信"""

    def __init__(self, base_url: str = "http://localhost:8000"):
        self.base_url = base_url
        self.session = requests.Session()
        logger.info(f"API 客户端初始化: {base_url}")

    def start_crawl(self, order_number: str, login_url: str,
                    username: str, password: str) -> Optional[Dict]:
        """启动爬虫任务"""
        try:
            response = self.session.post(
                f"{self.base_url}/crawl/start",
                json={
                    "order_number": order_number,
                    "login_url": login_url,
                    "username": username,
                    "password": password
                },
                timeout=10
            )
            if response.status_code == 200:
                return response.json()
            else:
                logger.error(f"启动爬虫失败: {response.status_code} - {response.text}")
                return None
        except Exception as e:
            logger.error(f"启动爬虫异常: {e}")
            return None

    def get_crawl_status(self, task_id: str) -> Optional[Dict]:
        """获取爬虫任务状态"""
        try:
            response = self.session.get(
                f"{self.base_url}/crawl/status/{task_id}",
                timeout=5
            )
            if response.status_code == 200:
                return response.json()
            else:
                logger.error(f"获取状态失败: {response.status_code}")
                return None
        except Exception as e:
            logger.error(f"获取状态异常: {e}")
            return None

    def health_check(self) -> bool:
        """健康检查"""
        try:
            response = self.session.get(f"{self.base_url}/health", timeout=3)
            return response.status_code == 200
        except:
            return False


class CrawlWorkerThread(QThread):
    """爬虫任务工作线程"""
    log_signal = Signal(str)
    progress_signal = Signal(int, str)  # 进度, 状态描述
    finished_signal = Signal(bool, str, dict)  # 成功, 消息, 结果数据

    def __init__(self, api_client: APIClient, order_number: str,
                 login_url: str, username: str, password: str):
        super().__init__()
        self.api_client = api_client
        self.order_number = order_number
        self.login_url = login_url
        self.username = username
        self.password = password
        self.task_id = None

    def run(self):
        """执行爬虫任务"""
        try:
            # 启动任务
            self.log_signal.emit(f"正在启动爬虫任务: {self.order_number}")
            result = self.api_client.start_crawl(
                self.order_number,
                self.login_url,
                self.username,
                self.password
            )

            if not result or 'task_id' not in result:
                self.finished_signal.emit(False, "启动爬虫任务失败", {})
                return

            self.task_id = result['task_id']
            self.log_signal.emit(f"任务已启动，Task ID: {self.task_id}")
            self.progress_signal.emit(10, "任务已启动，等待爬虫工作...")

            # 轮询任务状态
            max_retries = 300  # 最多等待 5 分钟
            for i in range(max_retries):
                status_data = self.api_client.get_crawl_status(self.task_id)

                if not status_data:
                    self.log_signal.emit(f"轮询 {i+1} 次: 无法获取状态")
                else:
                    status = status_data.get('status')
                    self.log_signal.emit(f"轮询 {i+1} 次: 状态={status}")

                    if status == 'completed':
                        self.progress_signal.emit(100, "订单抓取完成！")
                        result_data = status_data.get('result', {})
                        self.finished_signal.emit(True, "订单抓取成功", result_data)
                        return

                    elif status == 'failed':
                        error_msg = status_data.get('message', '未知错误')
                        self.finished_signal.emit(False, f"抓取失败: {error_msg}", {})
                        return

                    elif status == 'running':
                        progress = 10 + int((i + 1) / max_retries * 80)
                        self.progress_signal.emit(progress, f"爬虫正在运行中... ({i+1}s)")

                self.msleep(1000)  # 等待 1 秒

            # 超时
            self.finished_signal.emit(False, "任务超时", {})

        except Exception as e:
            logger.error(f"爬虫线程异常: {e}")
            self.finished_signal.emit(False, f"发生异常: {str(e)}", {})


class MainWindow(QMainWindow):
    """主窗口"""

    def __init__(self):
        super().__init__()
        # 加载配置
        try:
            self.config_manager = ConfigManager()
            self.api_client = APIClient(self.config_manager.get_server_base_url())
            self.zhipu_ai = None
            self.crawler_thread = None
            self.verification_thread = None
            self.order_html_content = None
            self.crawler_result = None
            self.order_info = None
            self.config_info = None
            self.verification_result = None
            self.browser_view = None  # HTML 浏览器控件

            # 初始化 HTML 缓存目录
            self.cache_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "html_cache")
            if not os.path.exists(self.cache_dir):
                os.makedirs(self.cache_dir)
                logger.info(f"创建缓存目录: {self.cache_dir}")

            # 初始化时间统计变量
            self.crawl_start_time = None
            self.crawl_end_time = None
            self.verify_start_time = None
            self.verify_end_time = None
            self.total_start_time = None
            self.total_end_time = None

            self.init_ui()
            self.check_server_connection()
            self.init_zhipu_ai()

            # 设置定时器，每30秒检查一次服务器连接状态
            self.server_check_timer = QTimer()
            self.server_check_timer.timeout.connect(self.check_server_connection)
            self.server_check_timer.start(30000)  # 30秒
        except FileNotFoundError as e:
            QMessageBox.critical(self, "错误", f"配置文件加载失败:\n{str(e)}\n\n请确保 config.ini 文件存在。")
            sys.exit(1)
        except Exception as e:
            QMessageBox.critical(self, "错误", f"初始化失败:\n{str(e)}")
            sys.exit(1)

    def init_ui(self):
        """初始化 UI"""
        self.setWindowTitle("订单审核工具 v2.0")
        self.setMinimumSize(1400, 900)

        # 创建状态栏
        self.statusBar = self.statusBar()
        self.statusBar.setSizeGripEnabled(False)
        self.statusBar.setStyleSheet("QStatusBar { border-top: 1px solid #ccc; }")

        # 左侧配置信息
        self.config_info_label = QLabel(
            f"📡 {self.config_manager.get_server_base_url()} | "
            f"🤖 {self.config_manager.get_zhipu_model()} | "
            f"🔑 OA: 已加载"
        )
        self.config_info_label.setStyleSheet("font-size: 11px; padding: 2px 10px; color: #666;")
        self.statusBar.addWidget(self.config_info_label)

        # 添加分隔符
        separator = QLabel("|")
        separator.setStyleSheet("color: #ccc; margin: 0 5px;")
        self.statusBar.addWidget(separator)

        # 右侧服务器状态标签
        self.server_status_label = QLabel("❓ 检查中...")
        self.server_status_label.setStyleSheet("font-size: 12px; padding: 2px 10px;")
        self.statusBar.addPermanentWidget(self.server_status_label)

        # 创建中心部件
        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        # 主布局
        main_layout = QVBoxLayout(central_widget)
        main_layout.setSpacing(10)
        main_layout.setContentsMargins(15, 15, 15, 15)

        # 总体结论显示区域（醒目的大图标）
        self.overall_conclusion_label = QLabel("⏳ 等待核查")
        self.overall_conclusion_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # 设置较小的字体
        conclusion_font = QFont()
        conclusion_font.setPointSize(14)
        conclusion_font.setBold(True)
        self.overall_conclusion_label.setFont(conclusion_font)
        # 初始样式 - 减小 padding，添加文字颜色
        self.overall_conclusion_label.setStyleSheet(
            "QLabel { padding: 8px; background-color: #f0f0f0; border-radius: 6px; margin: 3px 0px; color: #333333; }"
        )
        # 设置最大高度，避免占用太多空间
        self.overall_conclusion_label.setMaximumHeight(60)
        main_layout.addWidget(self.overall_conclusion_label)

        # 创建分割器：左侧和右侧
        splitter = QSplitter(Qt.Horizontal)
        main_layout.addWidget(splitter, 1)

        # 左侧：订单输入区域
        left_widget = self.create_order_input_widget()
        splitter.addWidget(left_widget)

        # 右侧：配置输入区域
        right_widget = self.create_config_input_widget()
        splitter.addWidget(right_widget)

        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)

        # 功能按钮区
        button_layout = QHBoxLayout()
        main_layout.addLayout(button_layout)

        self.crawl_button = QPushButton("🔍 抓取订单信息")
        self.crawl_button.setMinimumHeight(40)
        self.crawl_button.clicked.connect(self.on_crawl_button_clicked)
        button_layout.addWidget(self.crawl_button)

        self.verify_button = QPushButton("🚀 开始核查")
        self.verify_button.setMinimumHeight(40)
        self.verify_button.clicked.connect(self.on_verify_button_clicked)
        button_layout.addWidget(self.verify_button)

        self.stop_verify_button = QPushButton("⏹️ 停止核查")
        self.stop_verify_button.setMinimumHeight(40)
        self.stop_verify_button.setEnabled(False)  # 初始禁用
        self.stop_verify_button.clicked.connect(self.on_stop_verify_button_clicked)
        button_layout.addWidget(self.stop_verify_button)

        self.reset_button = QPushButton("🔄 重置")
        self.reset_button.setMinimumHeight(40)
        self.reset_button.clicked.connect(self.on_reset_button_clicked)
        button_layout.addWidget(self.reset_button)

        # 进度条
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        main_layout.addWidget(self.progress_bar)

        self.status_label = QLabel("就绪")
        main_layout.addWidget(self.status_label)

        # 结果展示区域
        result_tabs = self.create_result_tabs()
        main_layout.addWidget(result_tabs, 1)

    def init_zhipu_ai(self):
        """初始化智普AI"""
        try:
            from zhipu_ai import ZhipuAI, set_log_callback
            # 设置日志回调，将 AI 的打印输出重定向到 GUI 日志
            set_log_callback(self.append_log)

            api_key = self.config_manager.get_zhipu_api_key()
            model = self.config_manager.get_zhipu_model()
            self.zhipu_ai = ZhipuAI(api_key, model)
            self.append_log(f"智普AI初始化成功 (模型: {model})")
        except Exception as e:
            error_msg = f"智普AI初始化失败: {str(e)}"
            self.append_log(error_msg)
            QMessageBox.warning(self, "警告", error_msg)

    def create_order_input_widget(self) -> QWidget:
        """创建订单输入区域"""
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # 订单输入组
        order_group = QGroupBox("📋 订单号输入")
        order_layout = QVBoxLayout()

        self.order_number_input = QLineEdit()
        self.order_number_input.setPlaceholderText("请输入订单号，如：SCXQ202511059 或 SCXQ202511059-1.0")
        self.order_number_input.textChanged.connect(self.on_order_number_changed)
        order_layout.addWidget(QLabel("订单号："))
        order_layout.addWidget(self.order_number_input)

        self.order_type_label = QLabel()
        self.order_type_label.setWordWrap(True)
        order_layout.addWidget(self.order_type_label)

        order_group.setLayout(order_layout)
        layout.addWidget(order_group)

        # 产品信息组
        product_group = QGroupBox("📦 产品信息")
        product_layout = QVBoxLayout()

        product_layout.addWidget(QLabel("产品序号："))
        self.product_serial = QLineEdit()
        self.product_serial.setPlaceholderText("如：SN123456789")
        product_layout.addWidget(self.product_serial)

        product_layout.addWidget(QLabel("产品名称："))
        self.product_name = QLineEdit()
        self.product_name.setPlaceholderText("如：单相通信模块")
        product_layout.addWidget(self.product_name)

        product_group.setLayout(product_layout)
        layout.addWidget(product_group)

        # 时间统计组
        time_stats_group = QGroupBox("⏱️ 时间统计")
        time_stats_layout = QVBoxLayout()

        self.crawl_time_label = QLabel("爬虫耗时：-- 秒")
        self.crawl_time_label.setStyleSheet("color: #666; font-size: 12px;")
        time_stats_layout.addWidget(self.crawl_time_label)

        self.verify_time_label = QLabel("核查耗时：-- 秒")
        self.verify_time_label.setStyleSheet("color: #666; font-size: 12px;")
        time_stats_layout.addWidget(self.verify_time_label)

        self.total_time_label = QLabel("总体耗时：-- 秒")
        self.total_time_label.setStyleSheet("color: #333; font-weight: bold; font-size: 13px;")
        time_stats_layout.addWidget(self.total_time_label)

        time_stats_group.setLayout(time_stats_layout)
        layout.addWidget(time_stats_group)

        layout.addStretch()
        return widget

    def create_config_input_widget(self) -> QWidget:
        """创建配置输入区域和浏览器预览"""
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # 创建标签页用于切换配置输入和浏览器预览
        right_tabs = QTabWidget()

        # 标签页1: 生产配置输入
        config_tab = QWidget()
        config_layout = QVBoxLayout(config_tab)

        config_group = QGroupBox("⚙️ 生产配置信息")
        config_group_layout = QVBoxLayout()

        config_group_layout.addWidget(QLabel("请输入生产配置信息："))
        self.config_text = QTextEdit()
        self.config_text.setPlaceholderText("在此粘贴生产配置信息...")
        config_group_layout.addWidget(self.config_text)

        config_group.setLayout(config_group_layout)
        config_layout.addWidget(config_group)
        right_tabs.addTab(config_tab, "⚙️ 配置输入")

        # 标签页2: HTML 浏览器预览
        browser_tab = QWidget()
        browser_layout = QVBoxLayout(browser_tab)

        # 创建浏览器控件
        self.browser_view = QWebEngineView()

        # 配置浏览器设置，启用 JavaScript
        browser_settings = self.browser_view.settings()
        browser_settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        browser_settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        browser_settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)

        self.browser_view.setUrl(QUrl("about:blank"))  # 初始显示空白页

        # 添加刷新和加载按钮
        browser_toolbar = QHBoxLayout()
        refresh_btn = QPushButton("🔄 刷新预览")
        refresh_btn.clicked.connect(self.refresh_browser_preview)
        browser_toolbar.addWidget(refresh_btn)
        browser_toolbar.addStretch()

        browser_layout.addLayout(browser_toolbar)
        browser_layout.addWidget(self.browser_view, 1)  # 浏览器占据剩余空间
        right_tabs.addTab(browser_tab, "🌐 HTML预览")

        layout.addWidget(right_tabs, 1)
        return widget

    def create_result_tabs(self) -> QTabWidget:
        """创建结果展示标签页"""
        tabs = QTabWidget()

        # 订单信息页
        self.order_info_text = QTextEdit()
        self.order_info_text.setReadOnly(True)
        tabs.addTab(self.order_info_text, "📋 订单信息")

        # 配置信息页
        self.config_info_text = QTextEdit()
        self.config_info_text.setReadOnly(True)
        tabs.addTab(self.config_info_text, "⚙️ 配置信息")

        # 核查结果页
        self.verification_result_text = QTextEdit()
        self.verification_result_text.setReadOnly(True)
        tabs.addTab(self.verification_result_text, "🔍 核查结果")

        # HTML 源码页（纯文本）
        self.html_source_text = QTextEdit()
        self.html_source_text.setReadOnly(True)
        # 设置等宽字体
        font = QFont("Consolas", 9)
        font.setStyleHint(QFont.Monospace)
        self.html_source_text.setFont(font)
        tabs.addTab(self.html_source_text, "📄 HTML源码")

        # 日志页
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        # 移除高度限制，让其自动填充整个 tab 页面
        # 设置等宽字体，便于查看日志
        font = QFont("Consolas", 10)
        font.setStyleHint(QFont.Monospace)
        self.log_text.setFont(font)
        # 设置为深色背景
        self.log_text.setStyleSheet("QTextEdit { background-color: #1e1e1e; color: #d4d4d4; }")
        tabs.addTab(self.log_text, "📝 日志")

        return tabs

    def check_server_connection(self):
        """检查服务器连接"""
        is_connected = self.api_client.health_check()

        if is_connected:
            self.server_status_label.setText("✅ 连接正常")
            self.server_status_label.setStyleSheet("font-size: 12px; padding: 2px 10px; color: green; font-weight: bold;")
        else:
            self.server_status_label.setText("❌ 连接失败")
            self.server_status_label.setStyleSheet("font-size: 12px; padding: 2px 10px; color: red; font-weight: bold;")
        return is_connected

    def on_order_number_changed(self, text):
        """订单号改变"""
        if not text:
            self.order_type_label.clear()
            return

        from order_crawler import is_change_order, get_order_type

        if is_change_order(text):
            order_type = get_order_type(text)
            self.order_type_label.setText(f"🔄 检测到变更订单: {order_type}")
            self.order_type_label.setStyleSheet("color: orange;")
        else:
            order_type = get_order_type(text)
            self.order_type_label.setText(f"📋 检测到普通订单: {order_type}")
            self.order_type_label.setStyleSheet("color: blue;")

    def format_dict_to_string(self, data: dict, indent: int = 0) -> str:
        """将字典格式化为易读的字符串，保持原始顺序"""
        lines = []
        prefix = "  " * indent

        try:
            for key, value in data.items():
                if isinstance(value, dict):
                    lines.append(f"{prefix}{key}:")
                    # 递归处理嵌套字典
                    nested_str = self.format_dict_to_string(value, indent + 1)
                    if nested_str:
                        lines.append(nested_str)
                elif isinstance(value, list):
                    # 处理列表
                    if value and isinstance(value[0], dict):
                        # 列表包含字典对象
                        lines.append(f"{prefix}{key}:")
                        for i, item in enumerate(value):
                            if isinstance(item, dict):
                                lines.append(f"{prefix}  [{i}]:")
                                nested_str = self.format_dict_to_string(item, indent + 2)
                                if nested_str:
                                    lines.append(nested_str)
                            else:
                                lines.append(f"{prefix}  [{i}]: {item}")
                    else:
                        lines.append(f"{prefix}{key}: {value}")
                else:
                    lines.append(f"{prefix}{key}: {value}")

            return "\n".join(lines)
        except Exception:
            # 如果格式化失败，使用 json.dumps 作为后备方案
            # 不要在这里调用 self.append_log，因为可能不在主线程
            try:
                import json
                return json.dumps(data, ensure_ascii=False, indent=2)
            except:
                # 最后的后备方案：返回字符串表示
                return str(data)

    def get_cache_file_path(self, order_number: str) -> str:
        """获取订单缓存文件路径"""
        # 使用订单号作为文件名，.json 扩展名
        return os.path.join(self.cache_dir, f"{order_number}.json")

    def check_cache(self, order_number: str) -> Optional[dict]:
        """检查订单缓存是否存在并返回缓存数据"""
        cache_file = self.get_cache_file_path(order_number)
        if os.path.exists(cache_file):
            try:
                with open(cache_file, 'r', encoding='utf-8') as f:
                    cache_data = json.load(f)
                self.append_log(f"✅ 找到本地缓存: {order_number}")
                return cache_data
            except Exception as e:
                logger.error(f"读取缓存文件失败: {e}")
                return None
        return None

    def save_cache(self, order_number: str, data: dict):
        """保存订单数据到缓存"""
        cache_file = self.get_cache_file_path(order_number)
        try:
            with open(cache_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            self.append_log(f"💾 已保存缓存: {order_number}")
        except Exception as e:
            logger.error(f"保存缓存文件失败: {e}")

    def load_cached_data(self, cache_data: dict):
        """从缓存加载数据到界面"""
        self.crawler_result = cache_data

        # 提取 HTML 内容
        if 'html_content' in cache_data:
            self.order_html_content = cache_data['html_content']
            self.html_source_text.setPlainText(self.order_html_content)
            self.refresh_browser_preview()
            self.append_log(f"✅ 从缓存加载 HTML，长度: {len(self.order_html_content)} 字符")
        else:
            self.order_html_content = None

        # 提取订单信息
        if 'form_data' in cache_data:
            form_data = cache_data['form_data']
            extracted_info = {}
            if 'fields' in form_data:
                for field in form_data['fields']:
                    label = field.get('label', '')
                    value = field.get('value', '')
                    if label and value:
                        extracted_info[label] = value
            self.order_info = extracted_info
            self.order_info_text.setPlainText(self.format_dict_to_string(extracted_info))
            self.append_log(f"✅ 从缓存加载订单信息: {len(extracted_info)} 个字段")

    def format_time(self, seconds: float) -> str:
        """格式化时间显示"""
        if seconds < 1:
            return f"{seconds*1000:.0f} 毫秒"
        elif seconds < 60:
            return f"{seconds:.2f} 秒"
        else:
            minutes = int(seconds // 60)
            secs = seconds % 60
            return f"{minutes} 分 {secs:.1f} 秒"

    def update_time_stats(self):
        """更新时间统计显示"""
        # 爬虫耗时
        if self.crawl_start_time and self.crawl_end_time:
            crawl_time = self.crawl_end_time - self.crawl_start_time
            self.crawl_time_label.setText(f"爬虫耗时：{self.format_time(crawl_time)}")

        # 核查耗时
        if self.verify_start_time and self.verify_end_time:
            verify_time = self.verify_end_time - self.verify_start_time
            self.verify_time_label.setText(f"核查耗时：{self.format_time(verify_time)}")

        # 总体耗时
        if self.total_start_time and self.total_end_time:
            total_time = self.total_end_time - self.total_start_time
            self.total_time_label.setText(f"总体耗时：{self.format_time(total_time)}")

    def append_log(self, message: str):
        """添加日志"""
        current_time = QTime.currentTime().toString("HH:mm:ss")
        self.log_text.append(f"[{current_time}] {message}")
        logger.info(message)

    def on_crawl_button_clicked(self):
        """抓取订单按钮点击"""
        import time
        order_number = self.order_number_input.text().strip()
        if not order_number:
            QMessageBox.warning(self, "警告", "请先输入订单号！")
            return

        # 先检查本地缓存
        cache_data = self.check_cache(order_number)
        if cache_data:
            # 找到缓存，询问用户是否使用缓存
            reply = QMessageBox.question(
                self, "发现缓存",
                f"订单 {order_number} 存在本地缓存，是否直接使用缓存？\n\n选择「是」使用缓存（速度更快），选择「否」重新抓取。",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            if reply == QMessageBox.StandardButton.Yes:
                # 使用缓存数据 - 记录时间
                cache_start = time.time()
                self.load_cached_data(cache_data)
                cache_end = time.time()

                # 从缓存加载也计入爬虫耗时
                self.crawl_start_time = cache_start
                self.crawl_end_time = cache_end
                self.update_time_stats()

                QMessageBox.information(self, "成功", f"✅ 已从缓存加载订单 {order_number} 的数据")
                self.verify_button.setEnabled(True)
                return

        # 没有缓存或用户选择重新抓取，检查服务器连接
        if not self.check_server_connection():
            QMessageBox.critical(self, "错误", "无法连接到爬虫服务器，请检查服务器地址和服务状态！")
            return

        # 禁用按钮
        self.crawl_button.setEnabled(False)
        self.verify_button.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        self.status_label.setText("正在启动爬虫...")

        # 记录开始时间
        self.crawl_start_time = time.time()
        if self.total_start_time is None:
            self.total_start_time = time.time()

        # 从配置文件获取 OA 登录信息
        oa_login_url = self.config_manager.get_oa_login_url()
        oa_username = self.config_manager.get_oa_username()
        oa_password = self.config_manager.get_oa_password()

        # 启动爬虫工作线程
        self.crawler_thread = CrawlWorkerThread(
            self.api_client,
            order_number,
            oa_login_url,
            oa_username,
            oa_password
        )
        self.crawler_thread.log_signal.connect(self.append_log)
        self.crawler_thread.progress_signal.connect(self.on_crawl_progress)
        self.crawler_thread.finished_signal.connect(self.on_crawl_finished)
        self.crawler_thread.start()

    def on_crawl_progress(self, progress: int, status: str):
        """爬虫进度更新"""
        self.progress_bar.setValue(progress)
        self.status_label.setText(status)

    def on_crawl_finished(self, success: bool, message: str, result: dict):
        """爬虫完成"""
        import time
        # 记录爬虫结束时间
        self.crawl_end_time = time.time()

        self.crawl_button.setEnabled(True)
        self.verify_button.setEnabled(True)
        self.progress_bar.setVisible(False)

        if success:
            self.crawler_result = result

            # 调试信息：打印返回结果的键
            self.append_log(f"📦 爬虫返回的数据键: {list(result.keys())}")
            if 'html_content' in result:
                self.append_log(f"✅ HTML内容长度: {len(result['html_content'])} 字符")
            else:
                self.append_log(f"⚠️ 返回结果中没有 html_content 字段")
                if 'detail_html' in result:
                    self.append_log(f"📄 detail_html 字段存在: {result['detail_html']}")
                if 'detail_html_saved' in result:
                    self.append_log(f"📄 detail_html_saved: {result['detail_html_saved']}")

            # 保存到缓存
            order_number = self.order_number_input.text().strip()
            self.save_cache(order_number, result)

            # 更新时间统计
            self.update_time_stats()

            QMessageBox.information(self, "成功", f"✅ {message}")

            # 提取 HTML 内容
            if 'html_content' in result:
                self.order_html_content = result['html_content']
                # 更新 HTML 源码文本框
                self.html_source_text.setPlainText(self.order_html_content)

                # 自动更新浏览器预览
                self.refresh_browser_preview()
            else:
                self.append_log("⚠️ 未找到 html_content，浏览器预览将无法显示")
                self.order_html_content = None

            # 提取订单信息
            if 'form_data' in result:
                form_data = result['form_data']
                extracted_info = {}
                if 'fields' in form_data:
                    for field in form_data['fields']:
                        label = field.get('label', '')
                        value = field.get('value', '')
                        if label and value:
                            extracted_info[label] = value
                self.order_info = extracted_info
                self.order_info_text.setPlainText(self.format_dict_to_string(extracted_info))

        else:
            QMessageBox.critical(self, "失败", f"❌ {message}")

        self.status_label.setText(message)

    def refresh_browser_preview(self):
        """刷新浏览器预览（右侧配置区域的浏览器）"""
        if self.order_html_content and self.browser_view:
            try:
                # 使用 setHtml 直接加载 HTML 内容
                self.browser_view.setHtml(self.order_html_content)
                self.append_log("✅ 右侧浏览器预览已更新 (使用 setHtml)")
            except Exception as e:
                self.append_log(f"❌ 加载右侧浏览器预览失败: {str(e)}")

    def on_verify_button_clicked(self):
        """核查按钮点击"""
        import time
        # 检查输入
        if not self.config_text.toPlainText().strip():
            QMessageBox.warning(self, "警告", "请先输入生产配置信息！")
            return

        if not self.order_number_input.text().strip():
            QMessageBox.warning(self, "警告", "请先输入订单号！")
            return

        # 检查是否已抓取订单
        if not self.order_html_content and not self.order_info:
            QMessageBox.warning(self, "警告", "请先抓取订单信息！")
            return

        # 检查 AI 是否已初始化
        if not self.zhipu_ai:
            QMessageBox.critical(self, "错误", "智普AI未初始化，请检查配置文件中的 API Key！")
            return

        # 记录核查开始时间
        self.verify_start_time = time.time()
        if self.total_start_time is None:
            self.total_start_time = time.time()

        # 禁用按钮
        self.verify_button.setEnabled(False)
        self.crawl_button.setEnabled(False)
        self.stop_verify_button.setEnabled(True)  # 启用停止按钮
        self.reset_button.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        self.status_label.setText("正在准备核查...")

        # 获取用户输入的产品序号和名称
        user_serial = self.product_serial.text().strip()
        user_name = self.product_name.text().strip()

        # 从配置文件加载提示词
        prompts = {
            'order_html_prompt': self.config_manager.get_order_html_prompt(),
            'config_prompt': self.config_manager.get_config_prompt(),
            'verification_prompt': self.config_manager.get_verification_prompt()
        }

        # 启动核查工作线程（传递完整参数）
        self.verification_thread = VerificationWorkerThread(
            self.zhipu_ai,
            self.order_html_content,
            self.config_text.toPlainText(),
            user_serial,
            user_name,
            prompts
        )
        self.verification_thread.log_signal.connect(self.append_log)
        self.verification_thread.progress_signal.connect(self.on_verification_progress)
        self.verification_thread.finished_signal.connect(self.on_verification_finished)
        self.verification_thread.order_extracted_signal.connect(self.on_order_info_extracted)
        self.verification_thread.config_extracted_signal.connect(self.on_config_info_extracted)
        self.verification_thread.start()

    def on_stop_verify_button_clicked(self):
        """停止核查按钮点击"""
        if self.verification_thread and self.verification_thread.isRunning():
            reply = QMessageBox.question(self, "确认", "确定要停止核查吗？",
                                       QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if reply == QMessageBox.StandardButton.Yes:
                self.append_log("⚠️ 用户请求停止核查...")
                self.verification_thread.stop()
                self.stop_verify_button.setEnabled(False)  # 禁用停止按钮
                # 等待线程真正停止
                self.verification_thread.wait(3000)  # 等待最多3秒
                if self.verification_thread.isRunning():
                    self.append_log("⚠️ 线程正在停止，请稍候...")
                else:
                    self.append_log("✅ 核查已停止")
                    # 恢复按钮状态
                    self.verify_button.setEnabled(True)
                    self.crawl_button.setEnabled(True)
                    self.reset_button.setEnabled(True)
                    self.progress_bar.setVisible(False)
                    self.status_label.setText("核查已停止")

    def on_verification_progress(self, progress: int, status: str):
        """核查进度更新"""
        self.progress_bar.setValue(progress)
        self.status_label.setText(status)

    def on_order_info_extracted(self, order_info: dict):
        """订单信息提取完成"""
        try:
            self.order_info = order_info
            # 显示提取的订单信息
            formatted = self.format_dict_to_string(order_info)
            self.order_info_text.setPlainText(formatted)
            self.append_log(f"✅ 订单信息提取完成: {len(order_info)} 个字段")
        except Exception as e:
            self.append_log(f"⚠️ 显示订单信息失败: {e}")
            import traceback
            traceback.print_exc()

    def on_config_info_extracted(self, config_info: dict):
        """配置信息提取完成"""
        try:
            self.config_info = config_info
            # 显示提取的配置信息
            formatted = self.format_dict_to_string(config_info)
            self.config_info_text.setPlainText(formatted)
            self.append_log(f"✅ 配置信息提取完成: {len(config_info)} 个字段")
        except Exception as e:
            self.append_log(f"⚠️ 显示配置信息失败: {e}")
            import traceback
            traceback.print_exc()

    def on_verification_finished(self, success: bool, message: str, result: dict):
        """核查完成"""
        try:
            import time
            # 记录核查结束时间
            self.verify_end_time = time.time()
            # 记录总体结束时间
            self.total_end_time = time.time()

            self.verify_button.setEnabled(True)
            self.crawl_button.setEnabled(True)
            self.stop_verify_button.setEnabled(False)  # 禁用停止按钮
            self.reset_button.setEnabled(True)
            self.progress_bar.setVisible(False)

            if success:
                self.verification_result = result
                try:
                    formatted_result = self.format_dict_to_string(result)
                    self.verification_result_text.setPlainText(formatted_result)
                except Exception as format_err:
                    self.append_log(f"⚠️ 格式化核查结果失败: {format_err}")
                    # 使用简单的 json.dumps 作为后备
                    import json
                    self.verification_result_text.setPlainText(json.dumps(result, ensure_ascii=False, indent=2))

                # 更新总体结论显示
                try:
                    self.update_overall_conclusion(result)
                except Exception as conclusion_err:
                    self.append_log(f"⚠️ 更新总体结论失败: {conclusion_err}")
                    import traceback
                    traceback.print_exc()

                # 更新时间统计
                self.update_time_stats()
                QMessageBox.information(self, "成功", f"✅ {message}")
            else:
                # 核查失败，显示未知状态
                try:
                    self.update_overall_conclusion(None)
                except Exception as conclusion_err:
                    self.append_log(f"⚠️ 更新总体结论失败: {conclusion_err}")

                QMessageBox.critical(self, "失败", f"❌ {message}")

            self.status_label.setText(message)
        except Exception as e:
            self.append_log(f"❌ 处理核查完成时发生错误: {e}")
            import traceback
            traceback.print_exc()
            # 确保界面状态恢复
            self.verify_button.setEnabled(True)
            self.crawl_button.setEnabled(True)
            self.stop_verify_button.setEnabled(False)
            self.reset_button.setEnabled(True)
            self.progress_bar.setVisible(False)

    def update_overall_conclusion(self, result: Optional[Dict[str, Any]]):
        """更新总体结论显示"""
        if not result:
            # 未知结论
            self.overall_conclusion_label.setText("❓ 未知结论")
            self.overall_conclusion_label.setStyleSheet(
                "QLabel { padding: 8px; background-color: #fff3cd; border-radius: 6px; color: #856404; }"
            )
            return

        conclusion = result.get("总体结论", "")

        if not conclusion:
            # 未找到总体结论
            self.overall_conclusion_label.setText("❓ 未找到结论")
            self.overall_conclusion_label.setStyleSheet(
                "QLabel { padding: 8px; background-color: #fff3cd; border-radius: 6px; color: #856404; }"
            )
            return

        # 判断结论类型
        conclusion_lower = conclusion.lower()
        if any(keyword in conclusion_lower for keyword in ["通过", "成功", "匹配", "正确", "ok", "pass"]):
            # 通过
            self.overall_conclusion_label.setText(f"✅ 核查通过 {conclusion}")
            self.overall_conclusion_label.setStyleSheet(
                "QLabel { padding: 8px; background-color: #d4edda; border-radius: 6px; color: #155724; }"
            )
        elif any(keyword in conclusion_lower for keyword in ["失败", "错误", "不匹配", "异常", "fail", "error"]):
            # 失败
            self.overall_conclusion_label.setText(f"❌ 核查失败 {conclusion}")
            self.overall_conclusion_label.setStyleSheet(
                "QLabel { padding: 8px; background-color: #f8d7da; border-radius: 6px; color: #721c24; }"
            )
        else:
            # 其他结论（警告/部分匹配等）
            self.overall_conclusion_label.setText(f"⚠️ {conclusion}")
            self.overall_conclusion_label.setStyleSheet(
                "QLabel { padding: 8px; background-color: #fff3cd; border-radius: 6px; color: #856404; }"
            )

    def on_reset_button_clicked(self):
        """重置按钮点击"""
        reply = QMessageBox.question(self, "确认", "确定要重置所有数据吗？",
                                   QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            self.order_number_input.clear()
            self.product_serial.clear()
            self.product_name.clear()
            self.config_text.clear()
            self.order_info_text.clear()
            self.config_info_text.clear()
            self.verification_result_text.clear()
            self.html_source_text.clear()
            self.log_text.clear()

            # 清除浏览器内容
            if hasattr(self, 'browser_view'):
                self.browser_view.setUrl(QUrl("about:blank"))

            self.order_html_content = None
            self.crawler_result = None
            self.order_info = None
            self.config_info = None
            self.verification_result = None

            # 重置总体结论显示
            self.overall_conclusion_label.setText("等待核查...")
            self.overall_conclusion_label.setStyleSheet("QLabel { padding: 8px; background-color: #f0f0f0; border-radius: 6px; color: #333333; }")

            # 重置时间统计
            self.crawl_start_time = None
            self.crawl_end_time = None
            self.verify_start_time = None
            self.verify_end_time = None
            self.total_start_time = None
            self.total_end_time = None
            self.crawl_time_label.setText("爬虫耗时：-- 秒")
            self.verify_time_label.setText("核查耗时：-- 秒")
            self.total_time_label.setText("总体耗时：-- 秒")

            self.append_log("所有数据已重置")
            QMessageBox.information(self, "完成", "✅ 所有数据已重置")


def main():
    """主函数"""
    app = QApplication(sys.argv)

    # 设置应用样式
    app.setStyle("Fusion")

    # 设置暗色主题
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor(53, 53, 53))
    palette.setColor(QPalette.WindowText, Qt.white)
    palette.setColor(QPalette.Base, QColor(25, 25, 25))
    palette.setColor(QPalette.AlternateBase, QColor(53, 53, 53))
    palette.setColor(QPalette.ToolTipBase, Qt.white)
    palette.setColor(QPalette.ToolTipText, Qt.white)
    palette.setColor(QPalette.Text, Qt.white)
    palette.setColor(QPalette.Button, QColor(53, 53, 53))
    palette.setColor(QPalette.ButtonText, Qt.white)
    palette.setColor(QPalette.BrightText, Qt.red)
    palette.setColor(QPalette.Link, QColor(42, 130, 218))
    palette.setColor(QPalette.Highlight, QColor(42, 130, 218))
    palette.setColor(QPalette.HighlightedText, Qt.black)
    app.setPalette(palette)

    # 创建主窗口
    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
