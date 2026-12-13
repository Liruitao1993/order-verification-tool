# -*- coding: utf-8 -*-
"""
主窗口（B3 从 main_gui.py 迁出）

装配各面板：订单输入 / 配置输入+预览+Agent / 步骤流程条 / 结果 Dock。
入口仍是 main_gui.py。
"""

import sys
import logging
import os
import json
import subprocess
import time
from typing import Optional, Dict, Any
from collections import OrderedDict

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QGroupBox, QLabel, QLineEdit, QTextEdit, QPushButton, QProgressBar,
    QTabWidget, QSplitter, QCheckBox, QMessageBox, QFileDialog,
    QGridLayout, QFrame, QDialog, QMenuBar, QComboBox, QToolBar,
    QTableWidget, QTableWidgetItem, QHeaderView, QRadioButton, QDockWidget,
    QSizePolicy
)
from PySide6.QtCore import Qt, QThread, Signal, QTimer, QTime, QSize, QUrl, Slot
from PySide6.QtGui import QFont, QIcon, QPalette, QColor, QAction, QBrush
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEngineSettings

from gui.api import APIClient
from gui.config import ConfigManager, ThemeManager
from gui.dialogs import (
    AIConfigDialog,
    AIModelConfigDialog,
    CacheDetailDialog,
    CrawlerTaskManagerDialog,
    OAConfigDialog,
    PromptEditorDialog,
    ServerConfigDialog,
    VerificationResultDialog,
)
from gui.panels import ConfigTextEdit, StepFlowWidget
from gui.threads import (
    AgentVerificationThread,
    CrawlWorkerThread,
    ServerCheckThread,
    ServiceLogThread,
    Step2PreheatThread,
    VerificationWorkerThread,
    VerificationWorkerThreadAutoGen,
)
from autogen_visualization_dialog import AutoGenVisualizationDialog
from model_config_manager import ModelConfigManager, ModelConfig
from config_archive import read_config_text, describe_candidates, ConfigArchiveError

logger = logging.getLogger("GUI_Main")


class MainWindow(QMainWindow):
    """主窗口"""

    # agent 工具（子线程）→ 主窗口的界面动作（show_result/log）
    agent_ui_signal = Signal(str, dict)

    def __init__(self):
        super().__init__()
        # 加载配置
        try:
            self.config_manager = ConfigManager()
            self.api_client = APIClient(self.config_manager.get_server_base_url())
            self.zhipu_ai = None
            self.crawler_thread = None
            self.verification_thread = None
            self.service_log_thread = None
            self._service_log_lines = 0
            self._auto_pipeline = False
            self._auto_retry_done = False
            self._developer_mode = False
            self._last_config_path = ''
            # 拖包预热（步骤2）线程与它的结果说明
            self.preheat_thread = None
            self._preheat_done = False
            self._preheat_product = ''
            # 压缩包解析信息（订单号/产品名称/包内文件清单）
            self._archive_info = {}
            # 订单侧多产品候选（爬虫抓完后填）与已自动选中的产品
            self._order_product_names = []
            self._auto_selected_product = ''
            self.order_html_content = None
            self.crawler_result = None
            self.order_info = None
            self.config_info = None
            self.verification_result = None
            self.browser_view = None  # HTML 浏览器控件

            # agent 工具的界面动作走 Qt 信号回主线程（worker 在子线程里不能碰控件）
            self.agent_ui_signal.connect(self._apply_agent_ui)
            try:
                from agent_bridge import set_ui_sink

                set_ui_sink(lambda action, payload: self._agent_ui_sink(action, payload))
            except Exception as exc:  # noqa: BLE001
                logger.warning("注册 agent 界面联动失败（忽略）：%s", exc)

            # 初始化 HTML 缓存目录
            # 获取程序所在目录（兼容打包后的 EXE 和 Python 脚本）
            if getattr(sys, 'frozen', False):
                # 打包后的 EXE，使用 EXE 所在目录
                program_dir = os.path.dirname(sys.executable)
            else:
                # Python 脚本，使用脚本所在目录
                program_dir = os.path.dirname(os.path.abspath(__file__))
            self.cache_dir = os.path.join(program_dir, "html_cache")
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
            # 每步耗时：步骤1 取爬虫计时，步骤2-4 由 on_step_status_changed 记录
            self._step_timings = {}

            self.init_ui()
            self.init_zhipu_ai()
            self.start_service_log_tail()

            # 初始化服务端进程变量
            self.server_process = None
            
            # 初始化 AutoGen 可视化对话框
            self.autogen_dialog = None

            # 尝试自动启动服务端（如果配置了）
            self.try_auto_start_server()

            # 设置定时器，每5分钟检查一次服务器连接状态（优化：30秒太频繁会导致卡顿）
            self.server_check_timer = QTimer()
            self.server_check_timer.timeout.connect(self.check_server_connection_async)
            self.server_check_timer.start(300000)  # 5分钟
        except FileNotFoundError as e:
            QMessageBox.critical(self, "错误", f"配置文件加载失败:\n{str(e)}\n\n请确保 config.ini 文件存在。")
            sys.exit(1)
        except Exception as e:
            QMessageBox.critical(self, "错误", f"初始化失败:\n{str(e)}")
            sys.exit(1)

    def _step_models_text(self) -> str:
        """状态栏用：流水线三步各自实际使用的模型（config:<id> 解析成显示名）"""
        try:
            cfg = self.config_manager.config
            manager = None
            try:
                from model_config_manager import ModelConfigManager
                manager = ModelConfigManager()
            except Exception:  # noqa: BLE001
                manager = None

            parts = []
            for label, key in (('订单', 'step1_model'), ('配置', 'step2_model'), ('比对', 'step3_model')):
                ref = (cfg.get('AI_MODELS', key, fallback='') or '').strip()
                name = ref
                if ref.startswith('config:') and manager is not None:
                    entry = manager.get_model(ref.split(':', 1)[1])
                    if entry is not None:
                        name = (getattr(entry, 'name', '') or getattr(entry, 'model', '') or ref).strip()
                elif ref.startswith('sdk:'):
                    name = ref.split(':', 1)[1]
                parts.append(f"{label} {name or '<未配置>'}")
            return ' · '.join(parts)
        except Exception as exc:  # noqa: BLE001
            logger.warning("读取步骤模型失败：%s", exc)
            return "<模型未配置>"

    def init_ui(self):
        """初始化 UI"""
        self.setWindowTitle("订单审核工具 v2.0")
        self.setMinimumSize(1400, 900)

        # 创建工具栏（包含主题切换按钮）
        self.create_toolbar()

        # 创建菜单栏
        self.create_menu_bar()

        # 创建状态栏
        self.statusBar = self.statusBar()
        self.statusBar.setSizeGripEnabled(False)
        self.statusBar.setStyleSheet("QStatusBar { border-top: 1px solid #ccc; }")

        # 左侧配置信息
        self.config_info_label = QLabel(
            f"📡 {self.config_manager.get_server_base_url()} | "
            f"🤖 {self._step_models_text()} | "
            f"🔑 OA: 已加载"
        )
        self.config_info_label.setStyleSheet("font-size: 11px; padding: 2px 10px; color: #666;")
        self.statusBar.addWidget(self.config_info_label)

        # 添加分隔符
        self.status_separator = QLabel("|")
        self.status_separator.setStyleSheet("color: #ccc; margin: 0 5px;")
        self.statusBar.addWidget(self.status_separator)

        # 右侧服务器状态标签
        self.server_status_label = QLabel("⚫ 未连接")
        self.server_status_label.setStyleSheet("font-size: 12px; padding: 2px 10px; color: orange; font-weight: bold;")
        self.statusBar.addPermanentWidget(self.server_status_label)

        # 添加手动连接服务器按钮
        self.connect_server_btn = QPushButton("🔌 连接服务器")
        self.connect_server_btn.setStyleSheet("font-size: 11px; padding: 3px 10px; background-color: #4CAF50; color: white; border: none; border-radius: 3px;")
        self.connect_server_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.connect_server_btn.clicked.connect(self.manual_check_server_connection)
        self.statusBar.addPermanentWidget(self.connect_server_btn)

        # 模式徽标：点击与 Ctrl+Shift+D 等价
        self.dev_mode_badge = QPushButton("👤 简洁模式")
        self.dev_mode_badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self.dev_mode_badge.setToolTip("点击切换开发者模式（Ctrl+Shift+D）")
        self.dev_mode_badge.clicked.connect(self.toggle_developer_mode)
        self.statusBar.addPermanentWidget(self.dev_mode_badge)

        # 创建中心部件
        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        # 主布局
        main_layout = QVBoxLayout(central_widget)
        main_layout.setSpacing(10)
        main_layout.setContentsMargins(15, 15, 15, 15)

        # 创建流程图和状态合并控件（水平布局）
        flow_status_widget = QWidget()
        flow_status_layout = QHBoxLayout(flow_status_widget)
        flow_status_layout.setContentsMargins(0, 0, 0, 0)
        flow_status_layout.setSpacing(15)

        # 四步核查流程图（增加爬虫步骤）
        self.step_flow_widget = StepFlowWidget()
        self.step_flow_widget.setMinimumHeight(80)
        self.step_flow_widget.setMaximumHeight(80)
        flow_status_layout.addWidget(self.step_flow_widget, 2)

        # 总体结论显示区域（醒目的大图标）
        self.overall_conclusion_label = QLabel("⏳ 等待核查")
        self.overall_conclusion_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # 设置较小的字体
        conclusion_font = QFont()
        conclusion_font.setPointSize(14)
        conclusion_font.setBold(True)
        self.overall_conclusion_label.setFont(conclusion_font)
        # 初始样式 - 透明背景，与软件主题一致
        self.overall_conclusion_label.setStyleSheet(
            "QLabel { padding: 8px; border-radius: 6px; margin: 3px 0px; color: #28a745; }"
        )
        # 设置最大高度，避免占用太多空间
        self.overall_conclusion_label.setMaximumHeight(60)
        flow_status_layout.addWidget(self.overall_conclusion_label, 1)

        main_layout.addWidget(flow_status_widget)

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

        # 功能按钮区 - 修改为统一单行布局
        button_layout = QHBoxLayout()
        button_layout.setSpacing(10)
        main_layout.addLayout(button_layout)

        # 1. 抓取按钮
        self.crawl_button = QPushButton("🔍 抓取订单")
        self.crawl_button.setMinimumHeight(40)
        self.crawl_button.clicked.connect(self.on_crawl_button_clicked)
        button_layout.addWidget(self.crawl_button)

        # 2. 三步骤按钮
        self.step1_button = QPushButton("① 提取订单")
        self.step1_button.setMinimumHeight(40)
        self.step1_button.setToolTip("步骤1: 从HTML中提取订单信息")
        self.step1_button.clicked.connect(self.on_step1_button_clicked)
        button_layout.addWidget(self.step1_button)

        self.step2_button = QPushButton("② 提取配置")
        self.step2_button.setMinimumHeight(40)
        self.step2_button.setToolTip("步骤2: 从文本中提取配置信息")
        self.step2_button.clicked.connect(self.on_step2_button_clicked)
        button_layout.addWidget(self.step2_button)

        self.step3_button = QPushButton("③ 核查比对")
        self.step3_button.setMinimumHeight(40)
        self.step3_button.setToolTip("步骤3: 对比订单和配置信息")
        self.step3_button.clicked.connect(self.on_step3_button_clicked)
        button_layout.addWidget(self.step3_button)

        # 3. 完整核查按钮
        self.verify_button = QPushButton("🚀 开始核查")
        self.verify_button.setMinimumHeight(40)
        self.verify_button.clicked.connect(self.on_verify_button_clicked)
        button_layout.addWidget(self.verify_button)

        # 4. 强制刷新勾选框 (单行平铺)
        self.force_refresh_checkbox = QCheckBox("🔄 强制刷新")
        self.force_refresh_checkbox.setToolTip("开启后将忽略本地缓存，重新调用 AI API 执行所有步骤")
        self.force_refresh_checkbox.setMinimumHeight(40)
        button_layout.addWidget(self.force_refresh_checkbox)

        # 4.5 AutoGen 多智能体模式勾选框
        self.autogen_mode_checkbox = QCheckBox("🤖 AutoGen模式")
        self.autogen_mode_checkbox.setToolTip("启用多智能体协作模式：订单提取器、配置提取器并行执行，核查审核员汇总结果")
        self.autogen_mode_checkbox.setMinimumHeight(40)
        button_layout.addWidget(self.autogen_mode_checkbox)

        # 4.6 Agent 核查模式（MiniAgent：步骤2/3 并行，步骤4 比对）
        self.agent_mode_checkbox = QCheckBox("🧠 Agent核查")
        self.agent_mode_checkbox.setToolTip(
            "用 MiniAgent 跑核查：分析HTML与分析配置并行（各带技能与工具），再智能比对；"
            "与 AutoGen 模式二选一"
        )
        self.agent_mode_checkbox.setMinimumHeight(40)
        button_layout.addWidget(self.agent_mode_checkbox)

        # 4.7 一键链路：拖入配置包后自动识别单号 → 抓取 → 核查
        self.auto_pipeline_checkbox = QCheckBox("⚡ 拖包自动核查")
        self.auto_pipeline_checkbox.setToolTip(
            "拖入配置压缩包后自动识别订单号，依次完成：抓取订单 → 分析HTML/配置（并行）→ 智能比对，并输出结论"
        )
        self.auto_pipeline_checkbox.setMinimumHeight(40)
        self.auto_pipeline_checkbox.setChecked(True)
        button_layout.addWidget(self.auto_pipeline_checkbox)

        # 5. 查看缓存按钮 (单行平铺)
        self.view_cache_button = QPushButton("📦 查看缓存")
        self.view_cache_button.setMinimumHeight(40)
        self.view_cache_button.clicked.connect(self.show_cache_details)
        button_layout.addWidget(self.view_cache_button)

        # 6. 停止按钮
        self.stop_verify_button = QPushButton("⏹️ 停止核查")
        self.stop_verify_button.setMinimumHeight(40)
        self.stop_verify_button.setEnabled(False)
        self.stop_verify_button.clicked.connect(self.on_stop_verify_button_clicked)
        button_layout.addWidget(self.stop_verify_button)

        # 7. 重置按钮
        self.reset_button = QPushButton("🔄 重置数据")
        self.reset_button.setMinimumHeight(40)
        self.reset_button.clicked.connect(self.on_reset_button_clicked)
        button_layout.addWidget(self.reset_button)

        # 进度条
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        main_layout.addWidget(self.progress_bar)

        self.status_label = QLabel("就绪")
        main_layout.addWidget(self.status_label)

        # 结果展示区域：可停靠面板（可最小化隐藏 / 浮动 / 停靠到左、下、右）
        result_tabs = self.create_result_tabs()
        self.result_tabs = result_tabs
        self.result_dock = QDockWidget("📋 输出 / 日志", self)
        self.result_dock.setObjectName("resultDock")
        self.result_dock.setAllowedAreas(
            Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea | Qt.BottomDockWidgetArea
        )
        self.result_dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
            | QDockWidget.DockWidgetFeature.DockWidgetClosable
        )
        self.result_dock.setWidget(result_tabs)
        self.addDockWidget(Qt.BottomDockWidgetArea, self.result_dock)
        self._populate_view_menu()

        # 模式注册表与初始模式（config.ini 缺省即极简界面）
        self._register_mode_groups()
        self.set_developer_mode(self.config_manager.get_developer_mode(), persist=False)

    def _register_mode_groups(self):
        """登记开发者模式才显示的控件 / 页签 / 动作（只隐藏不销毁）"""
        self._dev_only_widgets = [
            self.step_flow_widget,
            self.product_group,
            self.crawl_button,
            self.step1_button,
            self.step2_button,
            self.step3_button,
            self.force_refresh_checkbox,
            self.autogen_mode_checkbox,
            self.agent_mode_checkbox,
            self.auto_pipeline_checkbox,
            self.view_cache_button,
            self.reset_button,
            self.config_info_label,
            self.status_separator,
            self.connect_server_btn,
        ]

        self._dev_only_tabs = [
            (self.right_tabs, self._html_preview_tab_index),
            (self.right_tabs, self._agent_tab_index),
            (self.result_tabs, self._html_source_tab_index),
            (self.result_tabs, self._log_tab_index),
        ]

        self._dev_only_actions = [self.toolbar_stop_server_action]
        if getattr(self, 'toolbar_separator_action', None) is not None:
            self._dev_only_actions.append(self.toolbar_separator_action)
        for action in self.tools_menu.actions():
            if action is self.exit_action:
                continue
            # 提示词编辑器是员工日常要用的（优化三步提示词），简洁模式不藏
            if action is getattr(self, 'prompt_editor_action', None):
                continue
            self._dev_only_actions.append(action)

    def set_developer_mode(self, enabled: bool, persist: bool = True):
        """切换开发者模式：只改可见性与可操作性，不动核查逻辑"""
        enabled = bool(enabled)
        self._developer_mode = enabled

        for widget in self._dev_only_widgets:
            widget.setVisible(enabled)
        for tabs, index in self._dev_only_tabs:
            tabs.setTabVisible(index, enabled)
        for action in self._dev_only_actions:
            action.setVisible(enabled)

        # 极简模式下停止按钮只在核查运行中露面
        if enabled:
            self.stop_verify_button.setVisible(True)
        else:
            self.stop_verify_button.setVisible(self.stop_verify_button.isEnabled())

        self._update_dev_mode_badge()
        if getattr(self, 'dev_mode_action', None) is not None:
            self.dev_mode_action.setChecked(enabled)

        if persist:
            self.config_manager.save_developer_mode(enabled)

    def toggle_developer_mode(self):
        """徽标入口：翻转当前模式"""
        self.set_developer_mode(not self._developer_mode)

    def _update_dev_mode_badge(self):
        """刷新状态栏模式徽标"""
        if self._developer_mode:
            self.dev_mode_badge.setText("🛠 开发者模式")
            self.dev_mode_badge.setStyleSheet(
                "font-size: 11px; padding: 3px 10px; background-color: #4CAF50; "
                "color: white; border: none; border-radius: 3px;"
            )
        else:
            self.dev_mode_badge.setText("👤 简洁模式")
            self.dev_mode_badge.setStyleSheet(
                "font-size: 11px; padding: 3px 10px; background-color: #6c757d; "
                "color: white; border: none; border-radius: 3px;"
            )

    def create_toolbar(self):
        """创建工具栏"""
        toolbar = QToolBar("主工具栏")
        toolbar.setMovable(False)
        toolbar.setIconSize(QSize(24, 24))
        self.addToolBar(toolbar)

        # 添加停止爬虫服务按钮
        self.toolbar_stop_server_action = QAction("🛑 停止服务", self)
        self.toolbar_stop_server_action.setToolTip("停止爬虫服务端进程")
        self.toolbar_stop_server_action.triggered.connect(self.stop_server_from_toolbar)
        toolbar.addAction(self.toolbar_stop_server_action)

        # 添加分隔符
        self.toolbar_separator_action = toolbar.addSeparator()

        # 添加主题切换按钮
        self.theme_action = QAction(self)
        self.update_theme_button_icon()
        self.theme_action.setToolTip("切换主题")
        self.theme_action.triggered.connect(self.toggle_theme)
        toolbar.addAction(self.theme_action)
    
    def update_theme_button_icon(self):
        """更新主题按钮图标"""
        current_theme = self.config_manager.get_theme()
        if current_theme == ThemeManager.DARK_THEME:
            self.theme_action.setText("🌙 深色")
            self.theme_action.setToolTip("当前: 深色主题 (点击切换到浅色)")
        else:
            self.theme_action.setText("☀️ 浅色")
            self.theme_action.setToolTip("当前: 浅色主题 (点击切换到深色)")
    
    def toggle_theme(self):
        """切换主题"""
        current_theme = self.config_manager.get_theme()
        
        if current_theme == ThemeManager.DARK_THEME:
            new_theme = ThemeManager.LIGHT_THEME
            ThemeManager.apply_light_theme(QApplication.instance())
        else:
            new_theme = ThemeManager.DARK_THEME
            ThemeManager.apply_dark_theme(QApplication.instance())
        
        # 保存主题设置
        self.config_manager.save_theme(new_theme)
        
        # 更新按钮图标
        self.update_theme_button_icon()
        
        # 重新应用日志文本框的样式
        self.update_log_text_style()
        
        # 刷新 AutoGen 可视化对话框的主题
        if self.autogen_dialog is not None:
            self.autogen_dialog.set_theme(new_theme)

        # 刷新 Agent 页签的主题
        if getattr(self, 'agent_panel', None) is not None:
            self.agent_panel.set_theme(new_theme)
        
        self.append_log(f"✅ 主题已切换为: {'浅色' if new_theme == ThemeManager.LIGHT_THEME else '深色'}")
    
    def update_log_text_style(self):
        """更新日志文本框样式"""
        current_theme = self.config_manager.get_theme()
        if current_theme == ThemeManager.DARK_THEME:
            self.log_text.setStyleSheet("QTextEdit { background-color: #1e1e1e; color: #d4d4d4; }")
        else:
            self.log_text.setStyleSheet("QTextEdit { background-color: #ffffff; color: #000000; }")

    def create_menu_bar(self):
        """创建菜单栏"""
        menubar = self.menuBar()

        # 工具菜单
        self.tools_menu = menubar.addMenu("🔧 工具")

        # 服务端配置
        server_config_action = self.tools_menu.addAction("🖥️ 服务端配置")
        server_config_action.setShortcut("Ctrl+S")
        server_config_action.triggered.connect(self.open_server_config)

        # OA配置
        oa_config_action = self.tools_menu.addAction("🔑 OA登录配置")
        oa_config_action.setShortcut("Ctrl+O")
        oa_config_action.triggered.connect(self.open_oa_config)

        self.tools_menu.addSeparator()

        # 爬虫任务管理
        task_manager_action = self.tools_menu.addAction("🕷️ 爬虫任务管理")
        task_manager_action.setShortcut("Ctrl+T")
        task_manager_action.triggered.connect(self.open_crawler_task_manager)

        self.tools_menu.addSeparator()

        # 模型配置管理 (新功能)
        model_manager_action = self.tools_menu.addAction("🔧 模型配置管理")
        model_manager_action.setShortcut("Ctrl+Shift+M")
        model_manager_action.triggered.connect(self.open_model_manager)

        # AI 模型选择
        ai_model_config_action = self.tools_menu.addAction("🎯 AI 模型选择")
        ai_model_config_action.setShortcut("Ctrl+M")
        ai_model_config_action.triggered.connect(self.open_ai_model_config)

        # 分隔符
        self.tools_menu.addSeparator()

        # AI 配置
        ai_config_action = self.tools_menu.addAction("🤖 AI 配置")
        ai_config_action.setShortcut("Ctrl+A")
        ai_config_action.triggered.connect(self.open_ai_config)

        # 提示词编辑器（员工优化三个步骤的提示词，简洁模式也保留入口）
        self.prompt_editor_action = self.tools_menu.addAction("📝 提示词编辑器")
        self.prompt_editor_action.setShortcut("Ctrl+P")
        self.prompt_editor_action.triggered.connect(self.open_prompt_editor)

        # 分隔符
        self.tools_menu.addSeparator()

        # 退出
        self.exit_action = self.tools_menu.addAction("🚪 退出")
        self.exit_action.setShortcut("Ctrl+Q")
        self.exit_action.triggered.connect(self.close)

        # 视图菜单：输出/日志面板的显示、浮动、停靠位置
        # 注意：菜单栏比 setup_ui 先创建，result_dock 还不存在，这里只建空菜单，
        # 等 dock 建好后由 _populate_view_menu() 填内容
        self.view_menu = menubar.addMenu("👁️ 视图")

    def _populate_view_menu(self):
        """result_dock 建好后再填充视图菜单"""
        menu = getattr(self, 'view_menu', None)
        dock = getattr(self, 'result_dock', None)
        if menu is None or dock is None or menu.actions():
            return

        toggle_action = dock.toggleViewAction()
        toggle_action.setText("📋 显示输出/日志面板")
        toggle_action.setShortcut("Ctrl+L")
        menu.addAction(toggle_action)

        float_action = menu.addAction("🗗 浮动输出面板")
        float_action.triggered.connect(lambda: dock.setFloating(True))

        bottom_action = menu.addAction("⬇️ 停靠到底部")
        bottom_action.triggered.connect(lambda: self._dock_result_panel(Qt.BottomDockWidgetArea))

        left_action = menu.addAction("⬅️ 停靠到左侧")
        left_action.triggered.connect(lambda: self._dock_result_panel(Qt.LeftDockWidgetArea))

        right_action = menu.addAction("➡️ 停靠到右侧")
        right_action.triggered.connect(lambda: self._dock_result_panel(Qt.RightDockWidgetArea))

        menu.addSeparator()

        self.dev_mode_action = menu.addAction("🛠 开发者模式")
        self.dev_mode_action.setCheckable(True)
        self.dev_mode_action.setShortcut("Ctrl+Shift+D")
        self.dev_mode_action.setToolTip("显示分步执行、缓存、日志、Agent 页签等全部调试能力")
        self.dev_mode_action.triggered.connect(lambda checked: self.set_developer_mode(checked))

    def _dock_result_panel(self, area):
        """把输出/日志面板停靠到指定区域并显示"""
        if getattr(self, 'result_dock', None) is None:
            return
        self.result_dock.setFloating(False)
        self.addDockWidget(area, self.result_dock)
        self.result_dock.show()

    def show_cache_details(self):
        """显示缓存详情"""
        dialog = CacheDetailDialog(self)
        dialog.exec()

    def open_prompt_editor(self):
        """打开提示词编辑器"""
        dialog = PromptEditorDialog(self.config_manager, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            # 提示词已更新，重新初始化 ZhipuAI 以使用新的提示词
            self.init_zhipu_ai()
            self.append_log("✅ 提示词已更新并重新加载")

    def open_ai_config(self):
        """打开 AI 配置对话框"""
        dialog = AIConfigDialog(self.config_manager, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            # AI 配置已更新，重新初始化 ZhipuAI 以使用新的配置
            self.init_zhipu_ai()
            self.append_log("✅ AI 配置已更新并重新加载")

    def open_model_manager(self):
        """打开模型配置管理对话框"""
        from model_config_dialog import ModelConfigDialog
        dialog = ModelConfigDialog(self)
        dialog.exec()

    def open_ai_model_config(self):
        """打开 AI 模型选择对话框"""
        dialog = AIModelConfigDialog(self.config_manager, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            # AI 模型配置已更新，重新初始化 ZhipuAI 以使用新的配置
            self.init_zhipu_ai()
            self.append_log("✅ AI 模型配置已更新并重新加载")

    def open_server_config(self):
        """打开服务端配置对话框"""
        dialog = ServerConfigDialog(self.config_manager, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            # 服务端配置已更新，更新 API 客户端
            self.api_client = APIClient(self.config_manager.get_server_base_url())
            if getattr(self, 'service_log_thread', None) is not None:
                self.service_log_thread.set_base_url(self.config_manager.get_server_base_url())
            self.append_log("✅ 服务端配置已更新")
            # 更新状态栏显示
            self.config_info_label.setText(
                f"📡 {self.config_manager.get_server_base_url()} | "
                f"🤖 {self._step_models_text()} | "
                f"🔑 OA: 已加载"
            )
            # 立即检查一次服务器连接
            self.check_server_connection_async()

    def open_oa_config(self):
        """打开OA登录配置对话框"""
        dialog = OAConfigDialog(self.config_manager, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.append_log("✅ OA登录配置已更新")

    def open_crawler_task_manager(self):
        """打开爬虫任务管理对话框"""
        dialog = CrawlerTaskManagerDialog(self.api_client, self)
        dialog.exec()

    def show_product_selection_dialog(self, order_info: dict):
        """显示产品信息选择对话框 - 从订单信息中提取产品序号和名称供用户选择"""
        # 从订单信息中分别提取序号和名称候选
        serial_candidates = {}  # 序号候选
        name_candidates = {}    # 名称候选

        # 查找产品序号/序列号相关字段
        serial_keywords = ['序号', '序列号', '产品序号', 'SN', '编号', '产品编号']
        for key, value in order_info.items():
            for keyword in serial_keywords:
                if keyword in key and value:
                    serial_candidates[key] = value
                    break

        # 查找产品名称相关字段
        name_keywords = ['产品名称', '名称', '物料名称', '设备名称']
        for key, value in order_info.items():
            for keyword in name_keywords:
                if keyword in key and value:
                    name_candidates[key] = value
                    break

        # 记录日志帮助调试
        self.append_log(f"🔍 提取到 {len(serial_candidates)} 个序号候选: {list(serial_candidates.keys())}")
        self.append_log(f"🔍 提取到 {len(name_candidates)} 个名称候选: {list(name_candidates.keys())}")

        # 如果没有找到任何候选，显示所有可用字段供用户选择
        if not serial_candidates and not name_candidates:
            self.append_log("⚠️ 未在订单信息中找到产品序号或名称字段，显示所有可用字段")
            # 使用所有非空字段作为候选
            for key, value in order_info.items():
                if value and len(str(value)) < 100:  # 过滤掉太长的值（如HTML内容）
                    # 智能分类：如果包含数字可能是序号，否则可能是名称
                    if any(char.isdigit() for char in str(value)):
                        serial_candidates[key] = value
                    else:
                        name_candidates[key] = value

        # 创建选择对话框
        dialog = QDialog(self)
        dialog.setWindowTitle("📦 选择产品信息")
        dialog.setMinimumWidth(600)
        dialog.setMinimumHeight(400)

        layout = QVBoxLayout(dialog)
        layout.setSpacing(15)
        layout.setContentsMargins(20, 20, 20, 20)

        # 说明文字
        desc_label = QLabel("从订单信息中提取到以下字段，请选择或编辑要填充的内容：")
        desc_label.setStyleSheet("font-size: 13px; color: #333; font-weight: bold;")
        desc_label.setWordWrap(True)
        layout.addWidget(desc_label)

        # 产品序号选择区域
        serial_group = QGroupBox(f"产品序号 ({len(serial_candidates)}个候选)")
        serial_layout = QVBoxLayout()

        self.serial_combo = QComboBox()
        self.serial_combo.setEditable(True)
        self.serial_combo.setMinimumHeight(35)

        # 添加提取的候选值
        for key, value in serial_candidates.items():
            display_text = f"{key}: {value}"
            self.serial_combo.addItem(display_text, value)

        # 如果没有候选，显示提示
        if self.serial_combo.count() == 0:
            self.serial_combo.addItem("未检测到产品序号", "")
        else:
            # 默认选中第一个
            self.serial_combo.setCurrentIndex(0)

        serial_layout.addWidget(self.serial_combo)

        # 复制按钮
        serial_copy_btn = QPushButton("📋 复制序号到剪贴板")
        serial_copy_btn.clicked.connect(lambda: self.copy_to_clipboard(self.get_combo_value(self.serial_combo)))
        serial_layout.addWidget(serial_copy_btn)

        serial_group.setLayout(serial_layout)
        layout.addWidget(serial_group)

        # 产品名称选择区域
        name_group = QGroupBox(f"产品名称 ({len(name_candidates)}个候选)")
        name_layout = QVBoxLayout()

        self.name_combo = QComboBox()
        self.name_combo.setEditable(True)
        self.name_combo.setMinimumHeight(35)

        # 添加提取的候选值
        for key, value in name_candidates.items():
            display_text = f"{key}: {value}"
            self.name_combo.addItem(display_text, value)

        # 如果没有候选，显示提示
        if self.name_combo.count() == 0:
            self.name_combo.addItem("未检测到产品名称", "")
        else:
            # 默认选中第一个
            self.name_combo.setCurrentIndex(0)

        name_layout.addWidget(self.name_combo)

        # 复制按钮
        name_copy_btn = QPushButton("📋 复制到剪贴板")
        name_copy_btn.clicked.connect(lambda: self.copy_to_clipboard(self.name_combo.currentData() or self.name_combo.currentText().split(": ")[-1]))
        name_layout.addWidget(name_copy_btn)

        name_group.setLayout(name_layout)
        layout.addWidget(name_group)

        # 按钮区域
        button_layout = QHBoxLayout()
        button_layout.addStretch()

        skip_btn = QPushButton("跳过")
        skip_btn.clicked.connect(dialog.reject)
        button_layout.addWidget(skip_btn)

        fill_btn = QPushButton("✓ 填充到输入框")
        fill_btn.setStyleSheet("background-color: #28a745; color: white; font-weight: bold;")
        fill_btn.clicked.connect(dialog.accept)
        button_layout.addWidget(fill_btn)

        layout.addLayout(button_layout)

        # 显示对话框
        if dialog.exec() == QDialog.DialogCode.Accepted:
            # 获取选中的值并填充到输入框
            serial_value = self.get_combo_value(self.serial_combo)
            name_value = self.get_combo_value(self.name_combo)

            # 过滤掉提示文本
            if serial_value and not serial_value.startswith("未检测到"):
                self.product_serial.setText(str(serial_value))
                self.append_log(f"✅ 已填充产品序号: {serial_value}")

            if name_value and not name_value.startswith("未检测到"):
                self.product_name.setText(str(name_value))
                self.append_log(f"✅ 已填充产品名称: {name_value}")

    def get_combo_value(self, combo: QComboBox) -> str:
        """从QComboBox获取实际值（处理data或从文本解析）"""
        data = combo.currentData()
        if data:
            return str(data)
        # 如果没有data，从文本解析（格式: "字段名: 值"）
        text = combo.currentText()
        if ": " in text:
            return text.split(": ", 1)[-1]
        return text

    def copy_to_clipboard(self, text: str):
        """复制文本到剪贴板"""
        if text:
            clipboard = QApplication.clipboard()
            clipboard.setText(text)
            self.append_log(f"📋 已复制到剪贴板: {text}")

    def stop_server_from_toolbar(self):
        """从工具栏停止爬虫服务 - 同时停止所有任务和恢复GUI"""
        reply = QMessageBox.question(
            self, "确认",
            "确定要停止爬虫服务端进程吗？\n\n这将停止所有正在进行的爬虫任务并恢复界面。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            self.append_log("🛑 用户请求停止爬虫服务...")

            # 1. 停止核查线程
            if self.verification_thread and self.verification_thread.isRunning():
                self.verification_thread.stop()
                self.verification_thread.wait(2000)
                self.append_log("✅ 核查线程已停止")

            # 2. 停止爬虫线程（这会调用服务端停止API）
            if self.crawler_thread and self.crawler_thread.isRunning():
                self.crawler_thread.stop()  # 调用stop方法，会通知服务端停止
                self.crawler_thread.wait(3000)
                if self.crawler_thread.isRunning():
                    self.crawler_thread.terminate()
                self.append_log("✅ 爬虫线程已停止")

            # 3. 停止单步骤线程
            if hasattr(self, 'single_step_thread') and self.single_step_thread and self.single_step_thread.isRunning():
                self.single_step_thread.terminate()
                self.single_step_thread.wait(2000)
                self.append_log("✅ 单步骤线程已停止")

            # 4. 停止服务端爬虫进程
            if hasattr(self, 'server_process') and self.server_process and self.server_process.poll() is None:
                self.append_log("🛑 正在停止爬虫服务进程...")
                try:
                    self.server_process.terminate()
                    self.server_process.wait(timeout=3)
                    self.append_log("✅ 爬虫服务进程已停止")
                except Exception as e:
                    self.append_log(f"⚠️ 停止爬虫服务进程时出错: {e}")
                    try:
                        self.server_process.kill()
                        self.append_log("✅ 爬虫服务进程已被强制终止")
                    except:
                        pass

            # 恢复按钮状态
            self.set_stop_buttons_enabled(False)
            self.verify_button.setEnabled(True)
            self.crawl_button.setEnabled(True)
            self.step1_button.setEnabled(True)
            self.step2_button.setEnabled(True)
            self.step3_button.setEnabled(True)
            self.reset_button.setEnabled(True)
            self.progress_bar.setVisible(False)
            self.status_label.setText("爬虫服务已停止")
            self.append_log("✅ 所有操作已停止，界面已恢复")

    def init_zhipu_ai(self):
        """初始化智普AI"""
        try:
            from zhipu_ai import ZhipuAI, set_log_callback
            
            api_key = self.config_manager.get_zhipu_api_key()
            model = self.config_manager.get_zhipu_model()
            # 传递 config 对象，以便 ZhipuAI 可以读取不同步骤的模型配置
            self.zhipu_ai = ZhipuAI(api_key, model, config=self.config_manager.config)
            
            # 设置日志回调，将 AI 的打印输出重定向到 GUI 日志
            # 注意：这里不直接设置，而是在线程中设置，避免跨线程问题
            self.append_log(f"✅ 智普AI初始化成功 (默认模型: {model})")
            self.append_log(f"📋 步骤1模型: {self.config_manager.config.get('AI_MODELS', 'step1_model', fallback='未配置')}")
            self.append_log(f"📋 步骤2模型: {self.config_manager.config.get('AI_MODELS', 'step2_model', fallback='未配置')}")
            self.append_log(f"📋 步骤3模型: {self.config_manager.config.get('AI_MODELS', 'step3_model', fallback='未配置')}")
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
        self.product_group = QGroupBox("📦 产品信息")
        product_layout = QVBoxLayout()

        product_layout.addWidget(QLabel("产品序号："))
        self.product_serial = QLineEdit()
        self.product_serial.setPlaceholderText("如：SN123456789")
        product_layout.addWidget(self.product_serial)

        product_layout.addWidget(QLabel("产品名称："))
        self.product_name = QLineEdit()
        self.product_name.setPlaceholderText("如：单相通信模块")
        product_layout.addWidget(self.product_name)

        self.product_group.setLayout(product_layout)
        layout.addWidget(self.product_group)

        # 时间统计组
        self.time_stats_group = QGroupBox("⏱️ 时间统计")
        time_stats_layout = QVBoxLayout()

        self.step_time_labels = {}
        for step_id, step_name in ((1, "① 爬虫抓取"), (2, "② 分析HTML"),
                                   (3, "③ 分析配置"), (4, "④ 智能比对")):
            step_label = QLabel(f"{step_name}：--")
            step_label.setStyleSheet("color: #666; font-size: 12px;")
            time_stats_layout.addWidget(step_label)
            self.step_time_labels[step_id] = step_label

        self.verify_time_label = QLabel("核查耗时：-- 秒")
        self.verify_time_label.setStyleSheet("color: #666; font-size: 12px;")
        time_stats_layout.addWidget(self.verify_time_label)

        self.total_time_label = QLabel("总体耗时：-- 秒")
        self.total_time_label.setStyleSheet("color: #333; font-weight: bold; font-size: 13px;")
        time_stats_layout.addWidget(self.total_time_label)

        self.time_stats_group.setLayout(time_stats_layout)
        layout.addWidget(self.time_stats_group)

        layout.addStretch()
        return widget

    def create_config_input_widget(self) -> QWidget:
        """创建配置输入区域、浏览器预览和终端窗口"""
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # 创建标签页用于切换配置输入、浏览器预览和终端
        self.right_tabs = QTabWidget()

        # 标签页1: 生产配置输入
        config_tab = QWidget()
        config_layout = QVBoxLayout(config_tab)

        # 压缩包解析结果（拖包后自动显示：订单号 / 产品名称 / 包内文件清单）
        # 这是员工需要看的信息，所以在简洁模式下也保留。
        self.archive_summary_group = QGroupBox("📦 压缩包解析结果")
        archive_summary_layout = QVBoxLayout()
        # 默认外边距会白白吃掉一圈高度，这里收紧
        archive_summary_layout.setContentsMargins(6, 4, 6, 6)
        self.archive_summary_text = QTextEdit()
        self.archive_summary_text.setReadOnly(True)
        # 高度由 _fit_archive_summary_height() 按内容自适应，不再钉死 150
        self.archive_summary_text.setMinimumHeight(72)
        self.archive_summary_text.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        # 文件清单是长路径，不换行 + 横向滚动比折行更好读
        self.archive_summary_text.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        archive_summary_font = QFont("Microsoft YaHei UI", 9)
        self.archive_summary_text.setFont(archive_summary_font)
        self.archive_summary_text.setStyleSheet(
            "QTextEdit { background: #f7f9fc; border: 1px solid #d0d7e2; border-radius: 4px; }"
        )
        self.archive_summary_text.setPlainText(
            "把生产配置压缩包拖到下面的输入框，这里会显示识别到的订单号、产品名称和包内文件清单。"
        )
        # 内容变化时重算高度：内容少就矮、内容多就长，长到 1/3 窗口再滚动
        self.archive_summary_text.document().documentLayout().documentSizeChanged.connect(
            self._fit_archive_summary_height)
        archive_summary_layout.addWidget(self.archive_summary_text)
        self.archive_summary_group.setLayout(archive_summary_layout)
        config_layout.addWidget(self.archive_summary_group)

        config_group = QGroupBox("⚙️ 生产配置信息")
        config_group_layout = QVBoxLayout()

        config_group_layout.addWidget(QLabel("请输入生产配置信息（支持直接拖入 .zip 压缩包）："))
        self.config_text = ConfigTextEdit()
        self.config_text.drop_result_signal.connect(self.on_config_dropped)
        config_group_layout.addWidget(self.config_text)

        config_group.setLayout(config_group_layout)
        config_layout.addWidget(config_group)
        self.right_tabs.addTab(config_tab, "⚙️ 配置输入")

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
        self._html_preview_tab_index = self.right_tabs.addTab(browser_tab, "🌐 HTML预览")

        # 标签页3: Agent（模型/Skill/MCP 配置 + 对话 + 工具调用可视化）
        try:
            from agent_panel import AgentPanel
            self.agent_panel = AgentPanel(config_manager=self.config_manager)
            self.agent_panel.set_theme(self.config_manager.get_theme())
            self._agent_tab_index = self.right_tabs.addTab(self.agent_panel, "🤖 Agent")
        except Exception as agent_error:  # MiniAgent 未安装或面板初始化失败时不影响主流程
            self.agent_panel = None
            logger.error(f"Agent 页签初始化失败: {agent_error}")
            error_tab = QWidget()
            error_layout = QVBoxLayout(error_tab)
            error_label = QLabel(f"Agent 页签不可用：{agent_error}")
            error_label.setWordWrap(True)
            error_layout.addWidget(error_label)
            error_layout.addStretch()
            self._agent_tab_index = self.right_tabs.addTab(error_tab, "🤖 Agent")

        layout.addWidget(self.right_tabs, 1)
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
        self._html_source_tab_index = tabs.addTab(self.html_source_text, "📄 HTML源码")

        # 日志页
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        # 移除高度限制，让其自动填充整个 tab 页面
        # 设置等宽字体，便于查看日志
        font = QFont("Consolas", 10)
        font.setStyleHint(QFont.Monospace)
        self.log_text.setFont(font)
        # 根据主题设置背景色
        self.update_log_text_style()
        self._log_tab_index = tabs.addTab(self.log_text, "📝 日志")

        return tabs

    def check_server_connection(self) -> bool:
        """检查服务器连接（同步版本，用于程序逻辑判断）"""
        return self.api_client.health_check()

    def check_server_connection_async(self):
        """检查服务器连接（异步执行，用于定时器等不需要返回值的场景）"""
        # 创建一个轻量级线程来执行健康检查，避免阻塞主线程
        import threading

        def check_in_background():
            is_connected = self.api_client.health_check()
            # 通过信号槽机制在主线程更新UI
            QTimer.singleShot(0, lambda: self._update_server_status_ui(is_connected))

        # 启动后台线程
        thread = threading.Thread(target=check_in_background, daemon=True)
        thread.start()

    def try_auto_start_server(self):
        """尝试自动启动服务端"""
        # 检查是否配置了自动启动
        if not self.config_manager.get_auto_start_server():
            logger.info("未配置自动启动服务端，跳过")
            return

        server_exe_path = self.config_manager.get_server_exe_path()
        if not server_exe_path:
            logger.warning("未配置服务端exe路径，无法自动启动")
            return

        # 获取程序所在目录（兼容打包后的 EXE 和 Python 脚本）
        if getattr(sys, 'frozen', False):
            # 打包后的 EXE，使用 EXE 所在目录
            program_dir = os.path.dirname(sys.executable)
        else:
            # Python 脚本，使用脚本所在目录
            program_dir = os.path.dirname(os.path.abspath(__file__))

        # 构建服务端exe的完整路径
        full_server_path = os.path.join(program_dir, server_exe_path)

        # 如果路径不存在，尝试直接使用配置的路径（可能是绝对路径）
        if not os.path.exists(full_server_path):
            full_server_path = server_exe_path

        if not os.path.exists(full_server_path):
            logger.error(f"服务端exe不存在: {full_server_path}")
            QMessageBox.warning(self, "警告", f"服务端程序不存在:\n{full_server_path}\n\n请检查配置文件中的 server_exe_path 设置。")
            return

        # 先检查服务端是否已经在运行
        try:
            if self.api_client.health_check():
                logger.info("服务端已经在运行，无需重新启动")
                self._update_server_status_ui(True)
                return
        except Exception:
            pass  # 服务端未运行，继续启动

        logger.info(f"正在启动服务端: {full_server_path}")
        self.server_status_label.setText("🚀 启动服务中...")
        self.server_status_label.setStyleSheet("font-size: 12px; padding: 2px 10px; color: orange; font-weight: bold;")

        try:
            # 启动服务端进程（捕获输出）
            startupinfo = None
            if sys.platform == 'win32':
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                startupinfo.wShowWindow = 0  # SW_HIDE

            self.server_process = subprocess.Popen(
                [full_server_path],
                cwd=os.path.dirname(full_server_path),
                startupinfo=startupinfo,
                creationflags=subprocess.CREATE_NEW_CONSOLE if sys.platform == 'win32' else 0
            )

            logger.info(f"服务端进程已启动，PID: {self.server_process.pid}")

            # 等待服务端启动（最多等待10秒）
            QTimer.singleShot(2000, self._check_server_after_start)

        except Exception as e:
            logger.error(f"启动服务端失败: {e}")
            self.server_status_label.setText("❌ 启动失败")
            self.server_status_label.setStyleSheet("font-size: 12px; padding: 2px 10px; color: red; font-weight: bold;")
            QMessageBox.warning(self, "警告", f"启动服务端失败:\n{str(e)}")

    def _check_server_after_start(self):
        """启动后检查服务端状态"""
        max_retries = 8  # 最多检查8次，每次1秒
        retry_count = getattr(self, '_server_start_retry_count', 0)

        try:
            if self.api_client.health_check():
                logger.info("服务端启动成功")
                self._update_server_status_ui(True)
                self._server_start_retry_count = 0
                return
        except Exception:
            pass

        retry_count += 1
        self._server_start_retry_count = retry_count

        if retry_count < max_retries:
            logger.info(f"等待服务端启动... ({retry_count}/{max_retries})")
            self.server_status_label.setText(f"🚀 启动中({retry_count}/{max_retries})...")
            QTimer.singleShot(1000, self._check_server_after_start)
        else:
            logger.error("服务端启动超时")
            self.server_status_label.setText("⚠️ 启动超时")
            self.server_status_label.setStyleSheet("font-size: 12px; padding: 2px 10px; color: orange; font-weight: bold;")
            QMessageBox.warning(self, "警告", "服务端启动超时，请手动检查服务端状态。\n\n可能原因:\n1. 服务端启动较慢\n2. 服务端配置有误\n3. 端口被占用")

    def stop_server(self):
        """停止服务端进程"""
        if self.server_process and self.server_process.poll() is None:
            try:
                self.server_process.terminate()
                self.server_process.wait(timeout=5)
                logger.info("服务端进程已停止")
            except Exception as e:
                logger.error(f"停止服务端进程失败: {e}")
                try:
                    self.server_process.kill()
                except:
                    pass

    def manual_check_server_connection(self):
        """手动检查服务器连接（用户点击按钮触发）"""
        self.server_status_label.setText("🔄 检查中...")
        self.server_status_label.setStyleSheet("font-size: 12px; padding: 2px 10px; color: blue; font-weight: bold;")
        self.connect_server_btn.setEnabled(False)
        self.connect_server_btn.setText("检查中...")

        # 创建工作线程来执行健康检查
        self.server_check_thread = ServerCheckThread(self.api_client)
        self.server_check_thread.finished_signal.connect(self._update_server_status_ui_after_manual)
        self.server_check_thread.start()

    def _update_server_status_ui_after_manual(self, is_connected: bool):
        """手动检查后更新服务器状态UI（在主线程中调用）"""
        if is_connected:
            self.server_status_label.setText("✅ 连接正常")
            self.server_status_label.setStyleSheet("font-size: 12px; padding: 2px 10px; color: green; font-weight: bold;")
        else:
            self.server_status_label.setText("❌ 连接失败")
            self.server_status_label.setStyleSheet("font-size: 12px; padding: 2px 10px; color: red; font-weight: bold;")

        # 恢复按钮状态
        self.connect_server_btn.setEnabled(True)
        self.connect_server_btn.setText("🔌 连接服务器")

    def _update_server_status_ui(self, is_connected: bool):
        """更新服务器状态UI（在主线程中调用）"""
        if is_connected:
            self.server_status_label.setText("✅ 连接正常")
            self.server_status_label.setStyleSheet("font-size: 12px; padding: 2px 10px; color: green; font-weight: bold;")
        else:
            self.server_status_label.setText("❌ 连接失败")
            self.server_status_label.setStyleSheet("font-size: 12px; padding: 2px 10px; color: red; font-weight: bold;")

    def closeEvent(self, event):
        """窗口关闭事件"""
        logger.info("应用程序正在关闭...")

        # 停止所有后台线程，避免 QThread 在窗口销毁后仍运行导致崩溃
        for name in ('service_log_thread', 'server_check_thread'):
            thread = getattr(self, name, None)
            if thread is None:
                continue
            try:
                if hasattr(thread, 'stop'):
                    thread.stop()
                thread.wait(2000)
            except Exception:  # noqa: BLE001
                pass

        for name in ('crawler_thread', 'verification_thread', 'preheat_thread'):
            thread = getattr(self, name, None)
            if thread is None:
                continue
            try:
                if hasattr(thread, 'stop'):
                    thread.stop()
                if thread.isRunning():
                    thread.wait(3000)
            except Exception:  # noqa: BLE001
                pass

        # 停止服务端进程（如果是由本程序启动的）
        if hasattr(self, 'server_process') and self.server_process:
            reply = QMessageBox.question(
                self, '确认',
                '是否同时停止爬虫服务端？',
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )

            if reply == QMessageBox.Yes:
                self.stop_server()

        # 接受关闭事件
        event.accept()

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

    def format_dict_to_string(self, data: dict, indent: int = 0, order_keys: list = None) -> str:
        """将字典格式化为易读的字符串，支持自定义顺序"""
        lines = []
        prefix = "  " * indent

        try:
            # 如果提供了顺序，按指定顺序处理；否则按字典原有顺序
            if order_keys is not None:
                keys_to_process = [k for k in order_keys if k in data]
                # 添加剩余的键（保持原有顺序）
                remaining_keys = [k for k in data.keys() if k not in keys_to_process]
                all_keys = keys_to_process + remaining_keys
            else:
                # 强制按数字前缀数值排序（最可靠方式）
                def get_numeric_value(key):
                    import re
                    # 提取键名中的第一个数字
                    numbers = re.findall(r'\d+', key)
                    if numbers:
                        return int(numbers[0])
                    return float('inf')  # 没有数字的放在最后
                
                # 按数值大小排序
                all_keys = sorted(data.keys(), key=get_numeric_value)
            
            for key in all_keys:
                value = data[key]
                if isinstance(value, dict):
                    lines.append(f"{prefix}{key}:")
                    # 递归处理嵌套字典
                    nested_str = self.format_dict_to_string(value, indent + 1, order_keys=None)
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
                                nested_str = self.format_dict_to_string(item, indent + 2, order_keys=None)
                                if nested_str:
                                    lines.append(nested_str)
                            else:
                                lines.append(f"{prefix}  [{i}]: {item}")
                    else:
                        lines.append(f"{prefix}{key}: {value}")
                else:
                    lines.append(f"{prefix}{key}: {value}")

            return "\n".join(lines)
        except Exception as e:
            # 如果格式化失败，使用 json.dumps 作为后备方案
            import json
            try:
                return json.dumps(data, ensure_ascii=False, indent=2)
            except:
                return str(data)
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
        extracted_info = {}
        if 'form_data' in cache_data:
            form_data = cache_data['form_data']
            if 'fields' in form_data:
                for field in form_data['fields']:
                    label = field.get('label', '')
                    value = field.get('value', '')
                    if label and value:
                        extracted_info[label] = value
            self.order_info = extracted_info
            self.order_info_text.setPlainText(self.format_dict_to_string(extracted_info))
            self.append_log(f"✅ 从缓存加载订单信息: {len(extracted_info)} 个字段")

            # 从缓存加载后也触发产品选择对话框
            self.show_product_selection_dialog(extracted_info)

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
        # 步骤1（爬虫抓取）沿用爬虫计时
        if self.crawl_start_time and self.crawl_end_time:
            self._step_timings[1] = {
                'elapsed': self.crawl_end_time - self.crawl_start_time,
                'cached': False,
            }
        self._update_step_time_labels()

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

    # ---------------- 服务端日志集成

    def start_service_log_tail(self):
        """把服务端日志接到「日志」页签（增量拉取，不阻塞 UI）"""
        try:
            base_url = self.config_manager.get_server_base_url()
        except Exception:  # noqa: BLE001
            base_url = 'http://127.0.0.1:8000'

        self.service_log_thread = ServiceLogThread(base_url)
        self.service_log_thread.lines_signal.connect(self.on_service_log_lines)
        self.service_log_thread.state_signal.connect(self.on_service_log_state)
        self.service_log_thread.start()
        self.append_log("🖥 已开始订阅服务端日志")

    def on_service_log_lines(self, lines):
        """把服务端新增日志追加到日志页签"""
        if not lines:
            return
        for line in lines:
            if line and line.strip():
                self.log_text.append(f"🖥 {line}")
                self._service_log_lines += 1

        # 简单限流：太多时清屏一次，避免 QTextEdit 无限增长
        if self._service_log_lines > 5000:
            self.log_text.clear()
            self.log_text.append("（服务端日志过多，已清屏，后续继续显示新日志）")
            self._service_log_lines = 0

    def on_service_log_state(self, connected: bool):
        """日志订阅连通状态（只在切换时记录一次）"""
        if connected:
            logger.info("服务端日志订阅已连接")
            self.append_log("🖥 服务端日志已连接（抓取过程会实时显示在后面）")
        else:
            logger.info("服务端日志订阅断开（服务未启动或已退出）")
            self.append_log("🖥 服务端日志断开：爬虫服务没启动或已退出")

    def on_config_dropped(self, message: str, success: bool, path: str = ''):
        """配置输入框拖放结果回调：展示解析结果 → 自动选产品 → 预热步骤2 → 跑链路"""
        self.append_log(message)
        if not success:
            QMessageBox.warning(self, "配置载入失败", message)
            return

        self._last_config_path = path or ''

        # 1) 员工可见：把拖进来解析到的订单号 / 产品名称 / 包内文件清单显示出来
        self._render_archive_info(path)

        # 2) 产品名称能确定就自动填，步骤1 直接抽对的那一个产品
        self._auto_fill_product_from_archive()

        # 3) 抓单要 1~2 分钟，而步骤2（配置分析）不依赖订单，先把这一步跑掉
        self._start_step2_preheat()

        # 4) 把配置正文同步给 Agent 页签：否则它在工作目录里翻半天也找不到你说「发给你了」的配置
        self._sync_config_for_agent(path)

        if not getattr(self, 'auto_pipeline_checkbox', None) or not self.auto_pipeline_checkbox.isChecked():
            return

        order_number = self._detect_order_number(path, self.config_text.toPlainText())
        if not order_number:
            self.append_log("🤖 自动链路：配置已载入，但没识别到订单号（文件名/配置里都没有），请手动填写")
            return

        self.start_auto_pipeline(order_number)

    # ---------------- 压缩包解析信息（员工可见）+ 自动选产品 + 步骤2 预热

    def _archive_load_info(self) -> dict:
        """取 ConfigTextEdit 最近一次拖入的完整解析结果"""
        getter = getattr(self.config_text, 'get_last_load_result', None)
        try:
            return dict(getter() or {}) if getter else {}
        except Exception:  # noqa: BLE001
            return {}

    def _archive_product_names(self) -> list:
        """压缩包里像「产品目录」的候选名（包结构：<单号软件包>/<产品目录>/<文件>）"""
        info = self._archive_load_info()
        if not info:
            return []
        try:
            from config_fields import product_names_from_archive

            paths = [info.get('member') or ''] + list(info.get('bin_files') or [])
            paths += list(info.get('members') or [])
            return product_names_from_archive(paths)
        except Exception as exc:  # noqa: BLE001
            logger.warning("解析包内产品目录失败（忽略）：%s", exc)
            return []

    def _fit_archive_summary_height(self, *_):
        """按内容自适应解析面板高度：内容少就矮、内容多就长，到窗口 1/3 才开始滚动"""
        widget = getattr(self, 'archive_summary_text', None)
        if widget is None:
            return
        doc_height = widget.document().size().height()
        chrome = widget.frameWidth() * 2 + widget.document().documentMargin() * 2 + 6
        wanted = int(doc_height + chrome)
        # 窗口还没显示时（构造阶段）给个保守上限，显示后按实际高度算
        limit = max(140, int(self.height() * 0.34)) if self.isVisible() else 240
        target = max(72, min(wanted, limit))
        if abs(widget.height() - target) > 4:
            widget.setFixedHeight(target)

    def resizeEvent(self, event):
        """窗口变大时让解析面板跟着变高（最多占 1/3）"""
        super().resizeEvent(event)
        self._fit_archive_summary_height()

    def _render_archive_info(self, path: str = ''):
        """把「压缩包里看到了什么、提取到了什么」显示到配置页上方的面板"""
        info = self._archive_load_info()
        text_widget = getattr(self, 'archive_summary_text', None)
        if not info or text_widget is None:
            return

        archive = info.get('archive') or (os.path.basename(path) if path else '')
        member = info.get('member') or ''
        members = list(info.get('members') or [])
        bin_files = list(info.get('bin_files') or [])
        config_text = self.config_text.toPlainText()
        order_number = self._detect_order_number(path, config_text)
        names = self._archive_product_names()

        lines = []
        if archive:
            lines.append(f"📦 压缩包：{archive}")
        lines.append(f"🔖 订单号：{order_number or '未识别到（请手动填写订单号）'}")
        if names:
            label = "、".join(names) if len(names) <= 3 else "、".join(names[:3]) + f" 等 {len(names)} 个"
            suffix = "（已自动填入产品名称）" if len(names) == 1 else "（抓单后按订单产品自动匹配）"
            lines.append(f"🏷️ 产品名称：{label}{suffix}")
        else:
            lines.append("🏷️ 产品名称：包内未识别到产品目录")

        if member:
            detail = member
            if info.get('encoding'):
                detail += f"（{info['encoding']}）"
            lines.append(f"📄 选中的配置文件：{detail}")
        lines.append(f"📝 配置正文：{len(config_text)} 字")
        if info.get('low_confidence'):
            lines.append("⚠️ 包内没有匹配到「生产测试架配置参数」文件名，是按体积选的，请核对内容是否对应本单")

        if bin_files:
            lines.append(f"🔧 .bin 文件（= 产品软件信息）：{'、'.join(os.path.basename(b) for b in bin_files)}")

        if members:
            # 面板高度会跟着内容自适应，多列几条比让员工自己翻包更省事
            lines.append(f"📁 包内文件（共 {len(members)} 个）：")
            for index, name in enumerate(members[:20], 1):
                lines.append(f"   {index}. {name}")
            if len(members) > 20:
                lines.append(f"   …还有 {len(members) - 20} 个")
        else:
            lines.append("📁 包内文件：未取到清单（拖入的是单个文本文件？）")

        text_widget.setPlainText("\n".join(lines))
        self._archive_info = {
            'archive': archive,
            'order_number': order_number,
            'products': names,
            'member': member,
            'members': members,
            'bin_files': bin_files,
        }
        if order_number:
            self.append_log(f"📦 拖包解析：单号 {order_number}；产品 {('、'.join(names) if names else '未识别')}；包内 {len(members)} 个文件")

    def _auto_fill_product_from_archive(self):
        """压缩包里只有一个产品目录时，直接当成产品名称填进输入框（员工不用手填）"""
        names = self._archive_product_names()
        if not names:
            return
        if len(names) > 1:
            self.append_log(f"🏷️ 包内有 {len(names)} 个产品目录：{'、'.join(names)}；抓单后按订单产品自动匹配")
            return
        name = names[0]
        if self.product_name.text().strip():
            return
        self.product_name.setText(name)
        self._auto_selected_product = name
        self.append_log(f"🏷️ 已按压缩包目录自动填入产品名称：{name}")

    def _start_step2_preheat(self):
        """拖包后立刻跑步骤2（配置分析），与爬虫同时进行"""
        if self.preheat_thread is not None and self.preheat_thread.isRunning():
            self.append_log("⏳ 上一次配置预热还在跑，本次跳过")
            return
        if self.zhipu_ai is None:
            return

        prompts = {
            'order_html_prompt': self.config_manager.get_order_html_prompt(),
            'config_prompt': self.config_manager.get_config_prompt(),
            'verification_prompt': self.config_manager.get_verification_prompt(),
        }
        self._preheat_done = False
        self.preheat_thread = Step2PreheatThread(
            self.zhipu_ai,
            self.config_text.toPlainText(),
            prompts,
            config=self.config_manager.config,
            user_serial=self.product_serial.text().strip(),
            user_name=self.product_name.text().strip(),
            bin_files=self.config_text.get_bin_files(),
            archive_paths=self.config_text.get_archive_paths(),
        )
        self.preheat_thread.log_signal.connect(self.append_log)
        self.preheat_thread.finished_signal.connect(self._on_preheat_finished)
        self.preheat_thread.start()

    def _on_preheat_finished(self, success: bool, message: str):
        self._preheat_done = bool(success)
        self.append_log(("✅ " if success else "ℹ️ ") + message)

    def _auto_select_product_after_crawl(self, order_info: dict):
        """自动链路：用压缩包产品名匹配订单里的产品；匹配不上才弹窗让员工选"""
        from config_fields import match_archive_product

        order_names = [
            str(value).strip()
            for key, value in (order_info or {}).items()
            if any(word in key for word in ('产品名称', '物料名称', '设备名称')) and str(value).strip()
        ]
        self._order_product_names = order_names

        current = self.product_name.text().strip()
        archive_names = self._archive_product_names()
        # 输入框还空着、包里只有一个产品目录 → 先写进去（此时还未和订单对齐）
        if not current and len(archive_names) == 1:
            current = archive_names[0]
            self.product_name.setText(current)
            self._auto_selected_product = current

        if current or archive_names:
            matched_archive, matched_order = match_archive_product(
                archive_names or [current], order_names)
            if matched_order:
                if matched_order != current:
                    if self._preheat_done:
                        self.append_log("ℹ️ 产品名称与预热时不同，配置分析会重新跑一次（不影响结论）")
                    self.product_name.setText(matched_order)
                self._auto_selected_product = matched_order
                self.append_log(
                    f"🏷️ 已按压缩包产品自动匹配订单产品：包内「{matched_archive}」→ 订单「{matched_order}」")
                return

        # 订单里只有一个产品：直接用它，连弹窗都不必要
        if len(order_names) == 1:
            self.product_name.setText(order_names[0])
            self._auto_selected_product = order_names[0]
            self.append_log(f"🏷️ 订单只有一个产品，已自动选中：{order_names[0]}")
            return

        if not order_names:
            self.append_log("🏷️ 订单信息里没有产品名称字段，跳过产品选择")
            return

        self.append_log(
            f"⚠️ 压缩包产品名与订单产品对不上（订单：{'、'.join(order_names)}），请人工确认要核查的产品")
        self.show_product_selection_dialog(order_info)

    # ---------------- 一键链路（拖包 → 抓取 → Agent 核查）

    def _sync_config_for_agent(self, path: str = ''):
        """
        把当前配置正文落盘到 tmp_agent_workspace/config_<单号>.txt。

        Agent 页签只能看到工作目录，用户说「我把配置发给你了」时它得能自己找到这份文本；
        单号识别不出来就用 config_dropped.txt。
        """
        try:
            from agent_verification import materialize_config

            text = self.config_text.toPlainText()
            if not text.strip():
                return
            order_number = (self._detect_order_number(path or '', text)
                            or self.order_number_input.text().strip()
                            or 'dropped')
            relative = materialize_config(
                text, os.getcwd(), order_number,
                bin_files=self.config_text.get_bin_files(),
                archive_paths=self.config_text.get_archive_paths(),
                source_archive=self.config_text.get_archive_name(),
                member=self.config_text.last_archive_member,
                members=self.config_text.get_archive_members())
            self._agent_config_path = relative
            self.append_log(f"📄 配置已同步给 Agent：{relative}（头部含压缩包信息，正文前 200 行）")
        except Exception as exc:  # noqa: BLE001
            logger.warning("同步配置给 Agent 失败（忽略）：%s", exc)

    def _materialized_config_input(self):
        """
        以落盘配置（tmp_agent_workspace/config_<单号>.txt）作为步骤2 的输入源。

        与 Agent 路径同源：先重新落盘保证与输入框一致，再优先读同名 .full.txt 全文，
        没有全文时读精简版并剥掉头部说明段；bin_files / archive_paths 取旁挂 meta。
        返回 (正文, bin_files, archive_paths, 来源说明)；失败返回 None，由调用方回落到输入框文本。
        """
        try:
            from agent_bridge import _sidecar_meta, _strip_config_header

            self._sync_config_for_agent()
            relative = getattr(self, '_agent_config_path', '')
            if not relative:
                return None
            full = os.path.abspath(relative)
            if not os.path.isfile(full):
                return None

            full_text_path = os.path.splitext(full)[0] + '.full.txt'
            if os.path.isfile(full_text_path):
                with open(full_text_path, encoding='utf-8') as handle:
                    text = handle.read()
                kind = '全文'
            else:
                with open(full, encoding='utf-8') as handle:
                    text = _strip_config_header(handle.read())
                kind = '前 200 行'

            if not text.strip():
                return None

            meta = _sidecar_meta(full)
            bin_files = meta.get('bin_files') or self.config_text.get_bin_files()
            archive_paths = meta.get('archive_paths') or self.config_text.get_archive_paths()
            return text, list(bin_files or []), list(archive_paths or []), f'{relative}（{kind}）'
        except Exception as exc:  # noqa: BLE001
            logger.warning("读取落盘配置失败，回落到输入框文本：%s", exc)
            return None

    def _detect_order_number(self, path: str, text: str) -> str:
        """
        从压缩包文件名和配置文本里识别订单号。

        订单号形如 SCXQ202609332（SCXQ + 9 位数字）；优先文件名，其次文本前 4000 字。
        注意：不能用反斜杠 b 做边界——Python 的 w 类含中文，'SCXQ202609332软件包' 之间没有词边界。
        """
        import re

        base_pattern = re.compile(
            r'(?<![A-Z0-9])(SCXQ\d{8,10}|[A-Z]{2,5}\d{8,12})(?!\d)'
        )
        version_pattern = re.compile(r'^[^\d\n]{0,12}?(-?\d+\.\d+)')

        sources = []
        if path:
            sources.append(os.path.basename(path).upper())
        if text:
            sources.append(text[:4000].upper())

        for source in sources:
            match = base_pattern.search(source)
            if not match:
                continue
            base = match.group(1)

            # 变更单：'SCXQ..._变更-1.0.rar' → SCXQ...-1.0
            tail = source[match.end():match.end() + 14]
            version = version_pattern.match(tail)
            if version:
                suffix = version.group(1).lstrip('-')
                if re.fullmatch(r'\d+\.\d+', suffix):
                    return f'{base}-{suffix}'
            return base

        return ''

    def start_auto_pipeline(self, order_number: str):
        """启动一键链路：填单号 → 抓取 → 核查（优先 Agent）"""
        if self.crawler_thread is not None and self.crawler_thread.isRunning():
            self.append_log("⚠️ 自动链路：已有抓取任务在执行，跳过本次自动流程")
            return
        if self.verification_thread is not None and self.verification_thread.isRunning():
            self.append_log("⚠️ 自动链路：已有核查任务在执行，跳过本次自动流程")
            return

        self._auto_pipeline = True
        self._auto_retry_done = False
        self.order_number_input.setText(order_number)
        self.append_log(f"🤖 自动链路启动：订单号 {order_number}（抓取 → 核查 → 结论）")
        self.on_crawl_button_clicked(auto=True)

    def _auto_start_verification(self):
        """抓取完成后自动进入核查：默认直连模型，不强制走 agent 循环"""
        if not self._auto_pipeline:
            return
        if not self.order_html_content:
            self.append_log("❌ 自动链路：没有订单 HTML，无法继续核查")
            self._auto_pipeline = False
            return

        if getattr(self, 'agent_mode_checkbox', None) is not None:
            self.agent_mode_checkbox.setChecked(False)
        self.autogen_mode_checkbox.setChecked(False)
        self.append_log("🤖 自动链路：使用普通核查模式（直接调模型，不进 agent 循环）")

        self.append_log("🤖 自动链路：开始核查…")
        self.on_verify_button_clicked()

    def on_crawl_button_clicked(self, auto: bool = False):
        """抓取订单按钮点击（auto=True 时用于一键链路：跳过多余弹窗）"""
        import time
        order_number = self.order_number_input.text().strip()
        if not order_number:
            if auto:
                self.append_log("❌ 自动链路：订单号为空")
                self._auto_pipeline = False
            else:
                QMessageBox.warning(self, "警告", "请先输入订单号！")
            return

        # 先检查本地缓存
        cache_data = self.check_cache(order_number)
        if cache_data and not auto:
            # 找到缓存，询问用户是否使用缓存
            reply = QMessageBox.question(
                self, "发现缓存",
                f"订单 {order_number} 存在本地缓存，是否直接使用缓存？\n\n选择「是」使用缓存（速度更快），选择「否」重新抓取。",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            if reply == QMessageBox.StandardButton.Yes:
                # 使用缓存数据 - 记录时间
                cache_start = time.time()

                # 重置流程图并设置爬虫步骤为缓存成功状态
                self.step_flow_widget.reset()
                self.step_flow_widget.set_step_status(1, StepFlowWidget.STATUS_SUCCESS, is_cached=True)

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
            if auto:
                self.append_log("❌ 自动链路：无法连接爬虫服务，流程终止")
                self._auto_pipeline = False
            else:
                QMessageBox.critical(self, "错误", "无法连接到爬虫服务器，请检查服务器地址和服务状态！")
            return

        # 禁用按钮
        self.crawl_button.setEnabled(False)
        self.verify_button.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        self.status_label.setText("正在启动爬虫...")

        # 重置流程图并设置爬虫步骤为运行中
        self.step_flow_widget.reset()
        self.step_flow_widget.set_step_status(1, StepFlowWidget.STATUS_RUNNING)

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

        # 更新流程图爬虫步骤状态
        if success:
            self.step_flow_widget.set_step_status(1, StepFlowWidget.STATUS_SUCCESS)
        else:
            self.step_flow_widget.set_step_status(1, StepFlowWidget.STATUS_ERROR)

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

            if self._auto_pipeline:
                self.append_log(f"✅ 抓取完成（自动链路）：{message}")
            else:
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

                # 从订单信息中提取产品序号和名称
                # 自动链路：先用压缩包产品名自动匹配，对不上才弹窗（不打扰员工）
                if self._auto_pipeline:
                    self._auto_select_product_after_crawl(extracted_info)
                else:
                    self.show_product_selection_dialog(extracted_info)

            if self._auto_pipeline:
                QTimer.singleShot(300, self._auto_start_verification)

        else:
            if self._auto_pipeline:
                self.append_log(f"❌ 自动链路：抓取失败 - {message}")
                self._auto_pipeline = False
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
            if self._developer_mode:
                QMessageBox.warning(self, "警告", "请先抓取订单信息！")
                return
            # 极简模式：复用一键链路先抓取、抓完自动核查，不另写状态机
            self.append_log("🤖 简洁模式：订单尚未抓取，先自动抓取再核查")
            self.start_auto_pipeline(self.order_number_input.text().strip())
            return

        # 检查 AI 是否已初始化
        if not self.zhipu_ai:
            QMessageBox.critical(self, "错误", "智普AI未初始化，请检查配置文件中的 API Key！")
            return

        # 检查 AutoGen 依赖（opentelemetry 等被破坏时明确提示，别等到线程里才炸）
        if self.autogen_mode_checkbox.isChecked():
            from autogen_verification import AUTOGEN_AVAILABLE, autogen_unavailable_reason
            if not AUTOGEN_AVAILABLE:
                reason = autogen_unavailable_reason()
                self.append_log(f"❌ AutoGen 模式不可用：{reason}")
                QMessageBox.critical(
                    self, "AutoGen 不可用",
                    f"AutoGen 依赖不可用，无法启用多智能体模式：\n\n{reason}\n\n"
                    "可先取消勾选「AutoGen模式」用普通模式；修复依赖后重试：\n"
                    "python -m pip install --force-reinstall --no-deps opentelemetry-api==1.39.1"
                )
                return

        # 检查 Agent 模式（与 AutoGen 二选一）
        use_agent_mode = getattr(self, 'agent_mode_checkbox', None) is not None \
            and self.agent_mode_checkbox.isChecked()
        if use_agent_mode and self.autogen_mode_checkbox.isChecked():
            QMessageBox.warning(self, "模式冲突", "「Agent核查」与「AutoGen模式」只能选一个")
            return
        if use_agent_mode:
            import agent_config
            if not agent_config.is_available():
                reason = agent_config.unavailable_reason()
                self.append_log(f"❌ Agent 模式不可用：{reason}")
                QMessageBox.critical(
                    self, "Agent 不可用",
                    f"MiniAgent 依赖不可用：\n\n{reason}\n\n"
                    "安装：python -m pip install --no-deps <MiniAgent 源码目录>"
                )
                return

        # 重置流程图状态
        self.step_flow_widget.reset()

        # 记录核查开始时间
        self.verify_start_time = time.time()
        if self.total_start_time is None:
            self.total_start_time = time.time()

        # 禁用按钮
        self.verify_button.setEnabled(False)
        self.crawl_button.setEnabled(False)
        self.set_stop_buttons_enabled(True)  # 启用停止按钮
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

        # 检查是否使用 AutoGen 多智能体模式
        use_autogen = self.autogen_mode_checkbox.isChecked()

        if use_agent_mode:
            # 使用 MiniAgent 流水线：步骤2/3 并行，步骤4 比对
            self.append_log("🧠 使用 Agent 核查模式（步骤2/3 并行 → 步骤4 比对）...")
            self.verification_thread = AgentVerificationThread(
                self.zhipu_ai,
                self.order_html_content,
                self.config_text.toPlainText(),
                user_serial,
                user_name,
                prompts,
                config=self.config_manager.config,
                force_refresh=self.force_refresh_checkbox.isChecked(),
                order_number=self.order_number_input.text().strip(),
                bin_files=self.config_text.get_bin_files(),
                archive_paths=self.config_text.get_archive_paths()
            )
        elif use_autogen:
            # 使用 AutoGen 多智能体模式
            self.append_log("🤖 使用 AutoGen 多智能体模式...")
            
            # 创建并显示可视化对话框
            current_theme = self.config_manager.get_theme()
            if self.autogen_dialog is None:
                self.autogen_dialog = AutoGenVisualizationDialog(self, theme=current_theme)
            else:
                # 刷新主题
                self.autogen_dialog.set_theme(current_theme)
            self.autogen_dialog.reset()
            self.autogen_dialog.show()
            self.autogen_dialog.raise_()
            self.autogen_dialog.activateWindow()
            
            self.verification_thread = VerificationWorkerThreadAutoGen(
                self.zhipu_ai,
                self.order_html_content,
                self.config_text.toPlainText(),
                user_serial,
                user_name,
                prompts,
                config=self.config_manager.config,
                force_refresh=self.force_refresh_checkbox.isChecked()
            )
            
            # 连接 AutoGen 可视化信号
            self.verification_thread.agent_status_signal.connect(self.autogen_dialog.agent_status)
            self.verification_thread.agent_log_signal.connect(self.autogen_dialog.agent_log)
            self.verification_thread.agent_response_signal.connect(self.autogen_dialog.agent_response)
            self.verification_thread.data_flow_signal.connect(self.autogen_dialog.add_data_flow)
            self.verification_thread.total_status_signal.connect(self.autogen_dialog.set_total_status)
        else:
            # 使用传统模式
            self.verification_thread = VerificationWorkerThread(
                self.zhipu_ai,
                self.order_html_content,
                self.config_text.toPlainText(),
                user_serial,
                user_name,
                prompts,
                config=self.config_manager.config,
                force_refresh=self.force_refresh_checkbox.isChecked(),
                bin_files=self.config_text.get_bin_files(),
                archive_paths=self.config_text.get_archive_paths()
            )

        # 连接信号（两种模式信号相同）
        self.verification_thread.log_signal.connect(self.append_log)
        self.verification_thread.progress_signal.connect(self.on_verification_progress)
        self.verification_thread.finished_signal.connect(self.on_verification_finished)
        self.verification_thread.order_extracted_signal.connect(self.on_order_info_extracted)
        self.verification_thread.config_extracted_signal.connect(self.on_config_info_extracted)
        self.verification_thread.step_status_signal.connect(self.on_step_status_changed)
        self.verification_thread.start()

    def set_stop_buttons_enabled(self, enabled: bool):
        """统一设置停止按钮的启用/禁用状态（极简模式下同步可见性）"""
        self.stop_verify_button.setEnabled(enabled)
        if not self._developer_mode:
            self.stop_verify_button.setVisible(enabled)

    def on_stop_verify_button_clicked(self):
        """停止核查按钮点击"""
        reply = QMessageBox.question(self, "确认", "确定要停止当前操作吗？\n\n这将停止爬虫服务和所有正在进行的核查任务。",
                                   QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            self.append_log("⚠️ 用户请求停止操作...")

            # 1. 停止核查线程
            if self.verification_thread and self.verification_thread.isRunning():
                self.verification_thread.stop()
                self.verification_thread.wait(2000)
                self.append_log("✅ 核查线程已停止")

            # 2. 停止爬虫线程
            if self.crawler_thread and self.crawler_thread.isRunning():
                self.crawler_thread.stop()  # 调用stop方法，会通知服务端停止
                self.crawler_thread.wait(3000)  # 等待线程自然结束
                if self.crawler_thread.isRunning():
                    self.crawler_thread.terminate()  # 如果还没结束，强制终止
                self.append_log("✅ 爬虫线程已停止")

            # 3. 停止单步骤线程
            if hasattr(self, 'single_step_thread') and self.single_step_thread and self.single_step_thread.isRunning():
                self.single_step_thread.terminate()
                self.single_step_thread.wait(2000)
                self.append_log("✅ 单步骤线程已停止")

            # 4. 停止服务端爬虫进程（如果是由本程序启动的）
            if hasattr(self, 'server_process') and self.server_process and self.server_process.poll() is None:
                self.append_log("🛑 正在停止爬虫服务...")
                try:
                    self.server_process.terminate()
                    self.server_process.wait(timeout=3)
                    self.append_log("✅ 爬虫服务已停止")
                except Exception as e:
                    self.append_log(f"⚠️ 停止爬虫服务时出错: {e}")
                    try:
                        self.server_process.kill()
                        self.append_log("✅ 爬虫服务已被强制终止")
                    except:
                        pass

            # 恢复按钮状态
            self.set_stop_buttons_enabled(False)
            self.verify_button.setEnabled(True)
            self.crawl_button.setEnabled(True)
            self.step1_button.setEnabled(True)
            self.step2_button.setEnabled(True)
            self.step3_button.setEnabled(True)
            self.reset_button.setEnabled(True)
            self.progress_bar.setVisible(False)
            self.status_label.setText("操作已停止")
            self.append_log("✅ 所有操作已停止")

    def _record_step_timing(self, step_id: int, status: str, is_cached: bool):
        """记录步骤耗时：running 记起点，success/error 结算"""
        entry = dict(self._step_timings.get(step_id) or {})
        if status == "running":
            entry = {'start': time.time(), 'elapsed': None, 'cached': False}
        elif status in ("success", "error"):
            if entry.get('start'):
                entry['elapsed'] = time.time() - entry['start']
            entry['cached'] = bool(is_cached)
        self._step_timings[step_id] = entry
        self._update_step_time_labels()

    def _update_step_time_labels(self):
        """刷新每步耗时显示（简洁模式下也可见，用于统计工具效率）"""
        names = {1: "① 爬虫抓取", 2: "② 分析HTML", 3: "③ 分析配置", 4: "④ 智能比对"}
        for step_id, label in getattr(self, 'step_time_labels', {}).items():
            entry = self._step_timings.get(step_id) or {}
            elapsed = entry.get('elapsed')
            name = names.get(step_id, f"步骤{step_id}")
            if elapsed is None:
                label.setText(f"{name}：--")
            else:
                suffix = "（缓存）" if entry.get('cached') else ""
                label.setText(f"{name}：{self.format_time(elapsed)}{suffix}")

    def on_step_status_changed(self, step_id: int, status: str, is_cached: bool, model_name: str = ""):
        """步骤状态改变回调"""
        self._record_step_timing(step_id, status, is_cached)

        # status 映射到 StepFlowWidget 的常量
        if status == "running":
            sw_status = StepFlowWidget.STATUS_RUNNING
        elif status == "success":
            sw_status = StepFlowWidget.STATUS_SUCCESS
        elif status == "error":
            sw_status = StepFlowWidget.STATUS_ERROR
        else:
            sw_status = StepFlowWidget.STATUS_PENDING
            
        self.step_flow_widget.set_step_status(step_id, sw_status, is_cached, model_name)
        
        if is_cached and status == "success":
            self.append_log(f"⚡ 步骤 {step_id} 已从缓存恢复结果，执行时间 < 10ms")

    def on_verification_progress(self, progress: int, status: str):
        """核查进度更新"""
        self.progress_bar.setValue(progress)
        self.status_label.setText(status)

    def on_order_info_extracted(self, order_info: dict):
        """订单信息提取完成（完整核查流程中使用）"""
        try:
            # 注意：多产品选择现在在 on_step1_finished 中处理
            # 这里只处理单产品或已选择产品的显示

            # 移除内部字段
            order_info.pop('_all_products', None)
            order_info.pop('_multi_product_count', None)

            self.order_info = order_info
            # 强制按指定顺序排序（确保1-10的顺序）
            ORDER_INFO_ORDER = [
                "1.序号", "2.产品名称", "3.产品硬件信息", "4.产品软件信息",
                "5.版本信息", "6.厂商代码", "7.芯片代码", "8.网省信息",
                "9.是否南网订单", "10.备注"
            ]

            # 创建有序数据（确保顺序）
            ordered_data = OrderedDict()
            for key in ORDER_INFO_ORDER:
                if key in order_info:
                    ordered_data[key] = order_info[key]

            # 添加任何其他未在顺序列表中的字段（排除内部字段）
            for key in order_info.keys():
                if key not in ordered_data and not key.startswith('_'):
                    ordered_data[key] = order_info[key]

            # 显示提取的订单信息（使用固定顺序）
            formatted = self.format_dict_to_string(
                ordered_data,
                order_keys=ORDER_INFO_ORDER if all(k in order_info for k in ORDER_INFO_ORDER) else None
            )
            self.order_info_text.setPlainText(formatted)
            self.append_log(f"✅ 订单信息提取完成: {len([k for k in order_info.keys() if not k.startswith('_')])} 个字段")

            # 状态更新现在由 on_step_status_changed 处理
        except Exception as e:
            self.append_log(f"⚠️ 显示订单信息失败: {e}")
            import traceback
            traceback.print_exc()

    def _show_multi_product_dialog_and_update(self, all_products: list, order_info: dict):
        """显示多产品选择对话框并更新订单信息（在主线程中执行）"""
        try:
            selected = self.show_multi_product_dialog(all_products)
            if selected:
                # 用户选择了特定产品，更新订单信息
                order_info.update(selected)
                self.order_info = order_info  # 更新self.order_info
                self.append_log(f"✅ 用户选择了产品: {selected.get('产品名称', selected.get('2.产品名称', '未知'))}")

                # 自动填充产品序号和名称到输入框
                self._fill_product_inputs(selected)

                # 刷新显示
                self._refresh_order_info_display(order_info)
        except Exception as e:
            self.append_log(f"⚠️ 显示多产品选择对话框失败: {e}")
            import traceback
            traceback.print_exc()

    def _fill_product_inputs(self, product: dict):
        """根据选中的产品自动填充序号和名称到主界面输入框"""
        try:
            # 提取序号
            serial = product.get('1.序号', product.get('序号', ''))
            if serial and str(serial).strip():
                self.product_serial.setText(str(serial).strip())
                self.append_log(f"✅ 已自动填充产品序号: {serial}")

            # 提取产品名称
            name = product.get('2.产品名称', product.get('产品名称', ''))
            if name and str(name).strip():
                self.product_name.setText(str(name).strip())
                self.append_log(f"✅ 已自动填充产品名称: {name}")
        except Exception as e:
            self.append_log(f"⚠️ 自动填充产品信息失败: {e}")

    def _refresh_order_info_display(self, order_info: dict):
        """刷新订单信息显示"""
        try:
            ORDER_INFO_ORDER = [
                "1.序号", "2.产品名称", "3.产品硬件信息", "4.产品软件信息",
                "5.版本信息", "6.厂商代码", "7.芯片代码", "8.网省信息",
                "9.是否南网订单", "10.备注"
            ]

            ordered_data = OrderedDict()
            for key in ORDER_INFO_ORDER:
                if key in order_info:
                    ordered_data[key] = order_info[key]

            for key in order_info.keys():
                if key not in ordered_data and not key.startswith('_'):
                    ordered_data[key] = order_info[key]

            formatted = self.format_dict_to_string(
                ordered_data,
                order_keys=ORDER_INFO_ORDER if all(k in order_info for k in ORDER_INFO_ORDER) else None
            )
            self.order_info_text.setPlainText(formatted)
        except Exception as e:
            self.append_log(f"⚠️ 刷新订单信息显示失败: {e}")

    def show_multi_product_dialog(self, products: list) -> dict:
        """显示多产品选择对话框"""
        try:
            self.append_log(f"🔍 [DEBUG] show_multi_product_dialog 被调用")
            self.append_log(f"🔍 [DEBUG] products 类型: {type(products)}")
            self.append_log(f"🔍 [DEBUG] products 长度: {len(products) if products else 0}")
            
            if not products or len(products) <= 1:
                self.append_log("🔍 [DEBUG] 产品数量<=1，直接返回")
                return products[0] if products else {}

            self.append_log("🔍 [DEBUG] 准备创建 QDialog")
            dialog = QDialog(self)
            dialog.setWindowTitle(f"📦 选择产品 (共{len(products)}个)")
            dialog.setMinimumWidth(600)
            dialog.setMinimumHeight(400)

            layout = QVBoxLayout(dialog)
            layout.setSpacing(15)
            layout.setContentsMargins(20, 20, 20, 20)

            # 说明文字
            desc_label = QLabel(f"订单包含 {len(products)} 个产品，请选择要核查的产品：")
            desc_label.setStyleSheet("font-size: 13px; color: #333; font-weight: bold;")
            desc_label.setWordWrap(True)
            layout.addWidget(desc_label)

            self.append_log("🔍 [DEBUG] 准备创建 QTableWidget")
            # 产品列表表格
            table = QTableWidget()
            table.setColumnCount(4)
            table.setHorizontalHeaderLabels(["序号", "产品名称", "硬件信息", "选择"])
            table.setRowCount(len(products))
            table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
            table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)

            # 设置列宽
            table.setColumnWidth(0, 120)
            table.setColumnWidth(1, 200)
            table.setColumnWidth(2, 200)
            table.setColumnWidth(3, 60)

            self.append_log("🔍 [DEBUG] 准备填充产品数据")
            # 填充数据
            for i, product in enumerate(products):
                self.append_log(f"🔍 [DEBUG] 处理产品 {i+1}/{len(products)}")
                # 序号
                serial = str(product.get('序号', product.get('1.序号', 'N/A')))
                item = QTableWidgetItem(serial)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                table.setItem(i, 0, item)

                # 产品名称
                name = str(product.get('产品名称', product.get('2.产品名称', 'N/A')))
                item = QTableWidgetItem(name)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                table.setItem(i, 1, item)

                # 硬件信息
                hardware = str(product.get('产品硬件信息', product.get('3.产品硬件信息', 'N/A')))
                if len(hardware) > 50:
                    hardware = hardware[:50] + "..."
                item = QTableWidgetItem(hardware)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                table.setItem(i, 2, item)

                # 选择按钮
                radio = QRadioButton()
                radio.setProperty("product_index", i)
                if i == 0:  # 默认选中第一个
                    radio.setChecked(True)
                table.setCellWidget(i, 3, radio)

            layout.addWidget(table)

            # 按钮区域
            button_layout = QHBoxLayout()
            button_layout.addStretch()

            cancel_btn = QPushButton("取消")
            cancel_btn.clicked.connect(dialog.reject)
            button_layout.addWidget(cancel_btn)

            ok_btn = QPushButton("✓ 确认选择")
            ok_btn.setStyleSheet("background-color: #28a745; color: white; font-weight: bold;")
            ok_btn.clicked.connect(dialog.accept)
            button_layout.addWidget(ok_btn)

            layout.addLayout(button_layout)

            # 显示对话框
            self.append_log("🔍 [DEBUG] 准备显示对话框 (dialog.exec)")
            result = dialog.exec()
            self.append_log(f"🔍 [DEBUG] 对话框返回结果: {result} (Accepted={QDialog.DialogCode.Accepted})")
            
            if result == QDialog.DialogCode.Accepted:
                # 找到选中的产品
                for i in range(table.rowCount()):
                    radio = table.cellWidget(i, 3)
                    if radio and radio.isChecked():
                        self.append_log(f"🔍 [DEBUG] 用户选择了产品索引: {i}")
                        return products[i]
                self.append_log("🔍 [DEBUG] 未找到选中的产品，返回第一个")
                return products[0] if products else {}
            else:
                # 用户取消，返回第一个产品
                self.append_log("🔍 [DEBUG] 用户取消，返回第一个产品")
                return products[0] if products else {}
        except Exception as e:
            self.append_log(f"❌ [ERROR] show_multi_product_dialog 异常: {e}")
            import traceback
            self.append_log(f"❌ [ERROR] 异常堆栈:\n{traceback.format_exc()}")
            # 出错时返回第一个产品
            return products[0] if products else {}

    def on_config_info_extracted(self, config_info: dict):
        """配置信息提取完成"""
        try:
            self.config_info = config_info
            # 定义配置信息显示顺序（按实际JSON键名）
            CONFIG_INFO_ORDER = [
                "1.序号", "2.产品名称", "3.产品硬件信息", "4.产品软件信息",
                "5.版本信息", "6.厂商代码", "7.芯片代码", "8.网省信息",
                "9.是否南网订单", "10.备注"
            ]
            # 强制按指定顺序显示（确保1-10的正确顺序）
            EXPECTED_ORDER = [
                "1.序号", "2.产品名称", "3.产品硬件信息", "4.产品软件信息",
                "5.版本信息", "6.厂商代码", "7.芯片代码", "8.网省信息",
                "9.是否南网订单", "10.备注"
            ]
            
            # 创建有序数据
            ordered_config = OrderedDict()
            for key in EXPECTED_ORDER:
                if key in config_info:
                    ordered_config[key] = config_info[key]
            
            # 添加任何其他未在顺序列表中的字段
            for key in config_info.keys():
                if key not in ordered_config:
                    ordered_config[key] = config_info[key]
            
            # 显示提取的配置信息（使用固定顺序）
            formatted = self.format_dict_to_string(
                ordered_config,
                order_keys=EXPECTED_ORDER if all(k in config_info for k in EXPECTED_ORDER) else None
            )
            self.config_info_text.setPlainText(formatted)
            self.append_log(f"✅ 配置信息提取完成: {len(config_info)} 个字段")

            # 状态更新现在由 on_step_status_changed 处理
        except Exception as e:
            self.append_log(f"⚠️ 显示配置信息失败: {e}")
            import traceback
            traceback.print_exc()

    def _render_verification_result(self, result: dict, show_dialog: bool = False,
                                    modal_dialog: bool = True):
        """把核查结果渲染到「核查结果」页 + 更新总体结论（弹窗可选）"""
        self.verification_result = result
        VERIFICATION_ORDER = [
            "1.序号", "2.产品名称",
            "3.产品硬件信息", "4.产品软件信息",
            "5.版本信息", "6.厂商代码",
            "7.芯片代码", "8.网省信息",
            "9.备注", "10.总体结论", "11.不匹配项"
        ]
        try:
            ordered_result = OrderedDict()
            for key in VERIFICATION_ORDER:
                if key in result:
                    ordered_result[key] = result[key]
            for key in result.keys():
                if key not in ordered_result:
                    ordered_result[key] = result[key]

            formatted_result = self.format_dict_to_string(
                ordered_result,
                order_keys=VERIFICATION_ORDER if all(k in result for k in VERIFICATION_ORDER) else None
            )
            self.verification_result_text.setPlainText(formatted_result)
        except Exception as format_err:  # noqa: BLE001
            self.append_log(f"⚠️ 格式化核查结果失败: {format_err}")
            import json
            self.verification_result_text.setPlainText(
                json.dumps(result, ensure_ascii=False, indent=2))

        try:
            self.update_overall_conclusion(result)
        except Exception as conclusion_err:  # noqa: BLE001
            self.append_log(f"⚠️ 更新总体结论失败: {conclusion_err}")

        try:
            self.update_time_stats()
        except Exception:  # noqa: BLE001
            pass

        if show_dialog:
            try:
                self.show_verification_result_dialog(result, modal=modal_dialog)
            except Exception as dialog_err:  # noqa: BLE001
                self.append_log(f"⚠️ 显示结果弹窗失败: {dialog_err}")

    def _agent_ui_sink(self, action: str, payload: dict) -> bool:
        """agent 工具（子线程）调用的入口：只发信号，由主线程执行"""
        try:
            self.agent_ui_signal.emit(action, payload or {})
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("agent 界面联动信号发送失败：%s", exc)
            return False

    def _apply_agent_ui(self, action: str, payload: dict):
        """主线程：执行 agent 请求的界面动作"""
        try:
            if action == 'show_result':
                result = payload.get('result') or {}
                if isinstance(result, list):
                    result = result[0] if result else {}
                if not isinstance(result, dict):
                    return
                conclusion = ''
                for key, value in result.items():
                    if '总体结论' in str(key):
                        conclusion = str(value)
                        break
                self.append_log(f"🧠 Agent 展示比对结论：{conclusion or '（无总体结论字段）'}")
                self._render_verification_result(
                    result,
                    show_dialog=bool(payload.get('open_dialog', True)),
                    modal_dialog=False)  # agent 触发的结果窗不阻塞对话                # 切到核查结果页，让用户直接看到
                try:
                    for index in range(self.result_tabs.count()):
                        if '核查结果' in self.result_tabs.tabText(index):
                            self.result_tabs.setCurrentIndex(index)
                            break
                except Exception:  # noqa: BLE001
                    pass
            elif action == 'log':
                self.append_log(str(payload.get('text') or ''))
        except Exception as exc:  # noqa: BLE001
            logger.warning("执行 agent 界面动作失败：%s", exc)

    def _record_audit(self, success: bool, message: str, result: dict):
        """
        把本次核查结论追加到跨会话审计历史，供 Agent 页签回答「刚才那个订单怎么样」。

        只记一次：Agent 模式下流水线自己会记（mode=agent），这里跳过，避免重复。
        """
        try:
            agent_mode = bool(getattr(self, 'agent_mode_checkbox', None)
                              and self.agent_mode_checkbox.isChecked())
            if agent_mode:
                return
            autogen_mode = bool(getattr(self, 'autogen_mode_checkbox', None)
                                and self.autogen_mode_checkbox.isChecked())
            from agent_memory import record_audit

            # 与 agent 的 workspace 保持一致（recent_audits 也按它找历史文件）
            try:
                from agent_config import load_config
                workspace = load_config().workspace
            except Exception:  # noqa: BLE001
                workspace = os.getcwd()

            order_number = self.order_number_input.text().strip()
            record_audit(
                workspace,
                order_number,
                result if isinstance(result, dict) else {},
                mode='autogen' if autogen_mode else 'normal',
                success=success,
                error='' if success else str(message or ''),
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("写审计历史失败（忽略）：%s", exc)

    def on_verification_finished(self, success: bool, message: str, result: dict):
        """核查完成"""
        self._record_audit(success, message, result)
        # 自动链路收尾：把结论写进日志并复位标志
        if getattr(self, '_auto_pipeline', False):
            if success:
                conclusion = (result or {}).get('10.总体结论') or (result or {}).get('总体结论') or '（无结论字段）'
                mismatches = (result or {}).get('11.不匹配项') or []
                count = len(mismatches) if isinstance(mismatches, list) else mismatches
                self.append_log(f"🎯 自动链路完成：{conclusion}；不匹配 {count} 项")
                self._auto_pipeline = False
            elif (not getattr(self, '_auto_retry_done', False)
                  and getattr(self, 'agent_mode_checkbox', None) is not None
                  and self.agent_mode_checkbox.isChecked()):
                # Agent 模式失败（如上下文预算超限）→ 自动改用普通模式重试一次
                self._auto_retry_done = True
                self.agent_mode_checkbox.setChecked(False)
                self.autogen_mode_checkbox.setChecked(False)
                self.append_log(f"⚠️ 自动链路：Agent 核查失败（{message}），改用普通模式重试一次…")
                self.verify_button.setEnabled(True)
                self.crawl_button.setEnabled(True)
                self.set_stop_buttons_enabled(False)
                self.reset_button.setEnabled(True)
                self.progress_bar.setVisible(False)
                QTimer.singleShot(300, self.on_verify_button_clicked)
                return
            else:
                self.append_log(f"❌ 自动链路：核查失败 - {message}")
                self._auto_pipeline = False
        try:
            import time
            # 记录核查结束时间
            self.verify_end_time = time.time()
            # 记录总体结束时间
            self.total_end_time = time.time()

            self.verify_button.setEnabled(True)
            self.crawl_button.setEnabled(True)
            self.set_stop_buttons_enabled(False)  # 禁用停止按钮
            self.reset_button.setEnabled(True)
            self.progress_bar.setVisible(False)

            if success:
                # 步骤 3 的状态更新现在由 on_step_status_changed 统一处理
                self._render_verification_result(result, show_dialog=True)
            else:
                # 步骤 3 的失败状态也由 on_step_status_changed 处理
                # 核查失败，显示未知状态
                try:
                    self.update_overall_conclusion(None)
                except Exception as conclusion_err:
                    self.append_log(f"⚠️ 更新总体结论失败: {conclusion_err}")

                QMessageBox.critical(self, "失败", f"❌ {message}")

            self.status_label.setText(message)
        except Exception as e:
            # 异常情况的状态更新已由线程内 catch 处理并发送信号
            self.append_log(f"❌ 处理核查完成时发生错误: {e}")
            import traceback
            traceback.print_exc()
            # 确保界面状态恢复
            self.verify_button.setEnabled(True)
            self.crawl_button.setEnabled(True)
            self.set_stop_buttons_enabled(False)
            self.reset_button.setEnabled(True)
            self.progress_bar.setVisible(False)

    def update_overall_conclusion(self, result: Optional[Dict[str, Any]]):
        """更新总体结论显示 - 智能查找总体结论"""
        if not result:
            # 未知结论 - 透明背景
            self.overall_conclusion_label.setText("❓ 未知结论")
            self.overall_conclusion_label.setStyleSheet(
                "QLabel { padding: 8px; border-radius: 6px; color: #856404; }"
            )
            return

        # 尝试多种方式查找总体结论
        conclusion = None
        
        # 方式1: 直接查找"总体结论"键
        if "总体结论" in result:
            conclusion = result["总体结论"]
        
        # 方式2: 查找包含"结论"的键
        if not conclusion:
            for key in result.keys():
                if "结论" in key or "conclusion" in key.lower():
                    conclusion = result[key]
                    self.append_log(f"📋 从键 '{key}' 获取总体结论")
                    break
        
        # 方式3: 如果结果是嵌套字典，递归查找
        if not conclusion:
            def find_conclusion_recursive(data, depth=0):
                if depth > 3:  # 限制递归深度
                    return None
                if isinstance(data, dict):
                    for key, value in data.items():
                        if "结论" in str(key) or "conclusion" in str(key).lower():
                            return value
                        if isinstance(value, (dict, list)):
                            result = find_conclusion_recursive(value, depth + 1)
                            if result:
                                return result
                elif isinstance(data, list):
                    for item in data:
                        result = find_conclusion_recursive(item, depth + 1)
                        if result:
                            return result
                return None
            
            conclusion = find_conclusion_recursive(result)
            if conclusion:
                self.append_log(f"📋 通过递归查找获取总体结论")
        
        # 方式4: 查找最后一个字段（通常总体结论在最后）
        if not conclusion and isinstance(result, dict) and len(result) > 0:
            last_key = list(result.keys())[-1]
            last_value = result[last_key]
            # 如果最后一个值是字符串且包含关键词，可能是结论
            if isinstance(last_value, str) and any(kw in last_value for kw in ["通过", "失败", "匹配", "不匹配", "正确", "错误"]):
                conclusion = last_value
                self.append_log(f"📋 从最后一个字段 '{last_key}' 获取总体结论")

        if not conclusion:
            # 未找到总体结论 - 显示调试信息
            self.overall_conclusion_label.setText("❓ 未找到结论")
            self.overall_conclusion_label.setStyleSheet(
                "QLabel { padding: 8px; border-radius: 6px; color: #856404; }"
            )
            self.append_log(f"⚠️ 未找到总体结论，结果键: {list(result.keys())}")
            return

        # 转换为字符串
        conclusion_str = str(conclusion)

        # 判断结论类型 - 先检查失败状态（避免"不匹配"被"匹配"误判）
        conclusion_lower = conclusion_str.lower()
        
        # 失败关键词（优先检测，避免被成功关键词误判）
        failure_keywords = ["失败", "错误", "不匹配", "异常", "fail", "error", "不正确"]
        # 成功关键词
        success_keywords = ["通过", "成功", "匹配成功", "正确", "ok", "pass"]
        
        if any(keyword in conclusion_lower for keyword in failure_keywords):
            # 失败 - 红色文字
            self.overall_conclusion_label.setText(f"❌ 核查失败: {conclusion_str}")
            self.overall_conclusion_label.setStyleSheet(
                "QLabel { padding: 8px; border-radius: 6px; color: #dc3545; }"
            )
        elif any(keyword in conclusion_lower for keyword in success_keywords):
            # 通过 - 绿色文字
            self.overall_conclusion_label.setText(f"✅ 核查通过: {conclusion_str}")
            self.overall_conclusion_label.setStyleSheet(
                "QLabel { padding: 8px; border-radius: 6px; color: #28a745; }"
            )
        else:
            # 其他结论（警告/部分匹配等）- 透明背景
            self.overall_conclusion_label.setText(f"⚠️ {conclusion_str}")
            self.overall_conclusion_label.setStyleSheet(
                "QLabel { padding: 8px; border-radius: 6px; color: #856404; }"
            )
    
    def show_verification_result_dialog(self, result: dict, modal: bool = True):
        """显示核查结果通知弹窗（agent 触发时用非模态，别挡住对话）"""
        # 获取总体结论
        conclusion = "未知结论"
        
        # 尝试多种方式查找总体结论
        if "总体结论" in result:
            conclusion = str(result["总体结论"])
        else:
            for key in result.keys():
                if "结论" in key or "conclusion" in key.lower():
                    conclusion = str(result[key])
                    break
        
        # 创建并显示对话框
        dialog = VerificationResultDialog(result, conclusion, self)
        if modal:
            dialog.exec()
        else:
            dialog.setModal(False)
            dialog.show()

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

            # 重置总体结论显示 - 透明背景，绿色文字
            self.overall_conclusion_label.setText("等待核查...")
            self.overall_conclusion_label.setStyleSheet("QLabel { padding: 8px; border-radius: 6px; color: #28a745; }")

            # 重置时间统计
            self.crawl_start_time = None
            self.crawl_end_time = None
            self.verify_start_time = None
            self.verify_end_time = None
            self.total_start_time = None
            self.total_end_time = None
            self._step_timings = {}
            self._update_step_time_labels()
            self.verify_time_label.setText("核查耗时：-- 秒")
            self.total_time_label.setText("总体耗时：-- 秒")

            self.append_log("所有数据已重置")
            QMessageBox.information(self, "完成", "✅ 所有数据已重置")

    def on_step1_button_clicked(self):
        """步骤1按钮点击 - 仅执行订单信息提取"""
        import time

        # 检查必要条件
        if not self.order_html_content:
            QMessageBox.warning(self, "警告", "请先抓取订单或加载订单HTML文件！")
            return

        if not self.zhipu_ai:
            QMessageBox.critical(self, "错误", "智普AI未初始化，请检查配置文件中的 API Key！")
            return

        # 重置流程图状态
        self.step_flow_widget.reset()

        # 记录开始时间
        self.verify_start_time = time.time()
        if self.total_start_time is None:
            self.total_start_time = time.time()

        # 禁用按钮
        self.step1_button.setEnabled(False)
        self.step2_button.setEnabled(False)
        self.step3_button.setEnabled(False)
        self.verify_button.setEnabled(False)
        self.crawl_button.setEnabled(False)
        self.set_stop_buttons_enabled(True)
        self.reset_button.setEnabled(False)

        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(10)
        self.status_label.setText("正在执行步骤1: 提取订单信息...")

        # 获取用户输入的产品序号和名称
        user_serial = self.product_serial.text().strip()
        user_name = self.product_name.text().strip()

        # 创建单步骤线程 - 仅执行步骤1
        from single_step_thread import SingleStep1Thread

        self.single_step_thread = SingleStep1Thread(
            self.zhipu_ai,
            self.order_html_content,
            self.config_manager.get_order_html_prompt(),
            self.config_manager.config,
            user_serial,
            user_name,
            force_refresh=self.force_refresh_checkbox.isChecked()
        )

        # 连接信号
        self.single_step_thread.log_signal.connect(self.append_log)
        self.single_step_thread.progress_signal.connect(self.on_verification_progress)
        self.single_step_thread.finished_signal.connect(self.on_step1_finished)
        self.single_step_thread.step_status_signal.connect(self.on_step_status_changed)

        # 启动线程
        self.single_step_thread.start()

    def on_step2_button_clicked(self):
        """步骤2按钮点击 - 仅执行配置信息提取"""
        import time

        # 检查必要条件
        if not self.config_text.toPlainText().strip():
            QMessageBox.warning(self, "警告", "请先输入生产配置信息！")
            return

        if not self.zhipu_ai:
            QMessageBox.critical(self, "错误", "智普AI未初始化，请检查配置文件中的 API Key！")
            return

        # 重置流程图状态
        self.step_flow_widget.reset()

        # 记录开始时间
        self.verify_start_time = time.time()
        if self.total_start_time is None:
            self.total_start_time = time.time()

        # 禁用按钮
        self.step1_button.setEnabled(False)
        self.step2_button.setEnabled(False)
        self.step3_button.setEnabled(False)
        self.verify_button.setEnabled(False)
        self.crawl_button.setEnabled(False)
        self.set_stop_buttons_enabled(True)
        self.reset_button.setEnabled(False)

        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(10)
        self.status_label.setText("正在执行步骤2: 提取配置信息...")

        # 获取用户输入的产品序号和名称
        user_serial = self.product_serial.text().strip()
        user_name = self.product_name.text().strip()

        # 创建单步骤线程 - 仅执行步骤2
        from single_step_thread import SingleStep2Thread

        # 与 Agent 路径同源：从落盘的 config_<单号>.txt 提取，失败才回落到输入框文本
        config_input = self.config_text.toPlainText()
        bin_files = self.config_text.get_bin_files()
        archive_paths = self.config_text.get_archive_paths()
        materialized = self._materialized_config_input()
        if materialized:
            config_input, bin_files, archive_paths, source = materialized
            self.append_log(f"📄 步骤2：从落盘配置提取：{source}")
        else:
            self.append_log("📄 步骤2：落盘配置不可用，改用输入框文本")

        self.single_step_thread = SingleStep2Thread(
            self.zhipu_ai,
            config_input,
            self.config_manager.get_config_prompt(),
            self.config_manager.config,
            user_serial,
            user_name,
            force_refresh=self.force_refresh_checkbox.isChecked(),
            bin_files=bin_files,
            archive_paths=archive_paths
        )

        # 连接信号
        self.single_step_thread.log_signal.connect(self.append_log)
        self.single_step_thread.progress_signal.connect(self.on_verification_progress)
        self.single_step_thread.finished_signal.connect(self.on_step2_finished)
        self.single_step_thread.step_status_signal.connect(self.on_step_status_changed)

        # 启动线程
        self.single_step_thread.start()

    def on_step3_button_clicked(self):
        """步骤3按钮点击 - 仅执行核查比对"""
        import time

        # 检查必要条件
        if not self.order_info or not self.config_info:
            QMessageBox.warning(self, "警告", "请先执行步骤1和步骤2获取订单和配置信息！")
            return

        if not self.zhipu_ai:
            QMessageBox.critical(self, "错误", "智普AI未初始化，请检查配置文件中的 API Key！")
            return

        # 重置流程图状态
        self.step_flow_widget.reset()

        # 记录开始时间
        self.verify_start_time = time.time()
        if self.total_start_time is None:
            self.total_start_time = time.time()

        # 禁用按钮
        self.step1_button.setEnabled(False)
        self.step2_button.setEnabled(False)
        self.step3_button.setEnabled(False)
        self.verify_button.setEnabled(False)
        self.crawl_button.setEnabled(False)
        self.set_stop_buttons_enabled(True)
        self.reset_button.setEnabled(False)

        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(10)
        self.status_label.setText("正在执行步骤3: 核查比对...")

        # 创建单步骤线程 - 仅执行步骤3
        from single_step_thread import SingleStep3Thread

        # 获取用户输入的产品序号和名称
        user_serial = self.product_serial.text().strip()
        user_name = self.product_name.text().strip()

        self.single_step_thread = SingleStep3Thread(
            self.zhipu_ai,
            self.order_info,
            self.config_info,
            self.config_manager.get_verification_prompt(),
            self.config_manager.config,
            user_serial,
            user_name,
            force_refresh=self.force_refresh_checkbox.isChecked()
        )

        # 连接信号
        self.single_step_thread.log_signal.connect(self.append_log)
        self.single_step_thread.progress_signal.connect(self.on_verification_progress)
        self.single_step_thread.finished_signal.connect(self.on_step3_finished)
        self.single_step_thread.step_status_signal.connect(self.on_step_status_changed)

        # 启动线程
        self.single_step_thread.start()

    def on_step1_finished(self, success: bool, message: str, result: dict):
        """步骤1完成回调"""
        try:
            import time
            import traceback
            
            self.append_log("="*80)
            self.append_log(f"🔍 [DEBUG] on_step1_finished 被调用")
            self.append_log(f"🔍 [DEBUG] success: {success}")
            self.append_log(f"🔍 [DEBUG] message: {message}")
            self.append_log(f"🔍 [DEBUG] result 类型: {type(result)}")
            
            # 恢复按钮状态
            self.step1_button.setEnabled(True)
            self.step2_button.setEnabled(True)
            self.step3_button.setEnabled(True)
            self.verify_button.setEnabled(True)
            self.crawl_button.setEnabled(True)
            self.set_stop_buttons_enabled(False)
            self.reset_button.setEnabled(True)
            self.progress_bar.setVisible(False)

            if success and result:
                # 调试日志
                self.append_log(f"🔍 [DEBUG] result keys: {list(result.keys())}")

                # 检查是否有产品列表（无论是一个还是多个产品，都显示选择对话框）
                if '_all_products' in result and '_multi_product_count' in result:
                    multi_count = result['_multi_product_count']
                    all_products = result['_all_products']
                    self.append_log(f"⚠️ 检测到 {multi_count} 个产品，准备显示选择对话框")
                    self.append_log(f"🔍 [DEBUG] all_products 类型: {type(all_products)}")
                    self.append_log(f"🔍 [DEBUG] all_products 长度: {len(all_products)}")

                    try:
                        # 显示产品选择对话框（无论是一个还是多个产品）
                        self.append_log("🔍 [DEBUG] 准备调用 show_multi_product_dialog")
                        selected = self.show_multi_product_dialog(all_products)
                        self.append_log(f"🔍 [DEBUG] show_multi_product_dialog 返回: {type(selected)}")

                        if selected:
                            # 用户选择了特定产品，更新结果
                            result.update(selected)
                            # 移除内部字段
                            result.pop('_all_products', None)
                            result.pop('_multi_product_count', None)
                            self.append_log(f"✅ 用户选择了产品: {selected.get('产品名称', selected.get('2.产品名称', '未知'))}")

                            # 自动填充产品序号和名称到输入框
                            self._fill_product_inputs(selected)
                    except Exception as e:
                        self.append_log(f"❌ [ERROR] 产品选择对话框异常: {e}")
                        self.append_log(f"❌ [ERROR] 异常堆栈:\n{traceback.format_exc()}")
                        raise
                else:
                    # 如果没有产品列表，也显示产品选择对话框（使用当前结果作为单个产品）
                    self.append_log("⚠️ 未检测到产品列表，将当前结果作为单个产品处理")
                    try:
                        # 将当前结果包装为产品列表
                        single_product = [dict(result)]
                        selected = self.show_multi_product_dialog(single_product)

                        if selected:
                            result.update(selected)
                            self.append_log(f"✅ 用户确认了产品: {selected.get('产品名称', selected.get('2.产品名称', '未知'))}")
                            self._fill_product_inputs(selected)
                    except Exception as e:
                        self.append_log(f"❌ [ERROR] 产品选择对话框异常: {e}")
                        import traceback
                        self.append_log(f"❌ [ERROR] 异常堆栈:\n{traceback.format_exc()}")

                self.order_info = result
                # 定义订单信息显示顺序
                ORDER_INFO_ORDER = [
                    "1.序号", "2.产品名称", "3.产品硬件信息", "4.产品软件信息",
                    "5.版本信息", "6.厂商代码", "7.芯片代码", "8.网省信息",
                    "9.是否南网订单", "10.备注"
                ]
                # 显示提取的订单信息
                formatted = self.format_dict_to_string(result, order_keys=ORDER_INFO_ORDER)
                self.order_info_text.setPlainText(formatted)
                self.append_log(f"✅ 步骤1完成，提取到 {len([k for k in result.keys() if not k.startswith('_')])} 个字段")
                QMessageBox.information(self, "成功", "步骤1完成: 订单信息提取成功！")
            else:
                self.append_log(f"❌ 步骤1失败: {message}")
                QMessageBox.critical(self, "失败", f"步骤1失败: {message}")

            self.status_label.setText(message)
            self.append_log("="*80)
        except Exception as e:
            self.append_log(f"❌ [FATAL] 处理步骤1结果时发生致命错误: {e}")
            import traceback
            error_msg = traceback.format_exc()
            self.append_log(f"❌ [FATAL] 异常堆栈:\n{error_msg}")
            QMessageBox.critical(self, "错误", f"处理步骤1结果时发生错误:\n{str(e)}\n\n详情请查看日志")

    def on_step2_finished(self, success: bool, message: str, result: dict):
        """步骤2完成回调"""
        try:
            import time
            # 恢复按钮状态
            self.step1_button.setEnabled(True)
            self.step2_button.setEnabled(True)
            self.step3_button.setEnabled(True)
            self.verify_button.setEnabled(True)
            self.crawl_button.setEnabled(True)
            self.set_stop_buttons_enabled(False)
            self.reset_button.setEnabled(True)
            self.progress_bar.setVisible(False)

            if success and result:
                self.config_info = result
                # 定义配置信息显示顺序（与AI提取的字段名匹配）
                CONFIG_INFO_ORDER = [
                    "1.序号", "2.产品名称", "3.产品硬件信息", "4.产品软件信息",
                    "5.版本信息", "6.厂商代码", "7.芯片代码", "8.网省信息",
                    "9.是否南网订单", "10.备注"
                ]
                # 显示提取的配置信息
                formatted = self.format_dict_to_string(result, order_keys=CONFIG_INFO_ORDER)
                print(f"result={result}")
                self.config_info_text.setPlainText(formatted)
                print(f"formatted={formatted}")
                self.append_log(f"✅ 步骤2完成，提取到 {len(result)} 个字段")
                QMessageBox.information(self, "成功", "步骤2完成: 配置信息提取成功！")
            else:
                self.append_log(f"❌ 步骤2失败: {message}")
                QMessageBox.critical(self, "失败", f"步骤2失败: {message}")

            self.status_label.setText(message)
        except Exception as e:
            self.append_log(f"❌ 处理步骤2结果时发生错误: {e}")
            import traceback
            traceback.print_exc()

    def on_step3_finished(self, success: bool, message: str, result: dict):
        """步骤3完成回调"""
        try:
            import time
            # 恢复按钮状态
            self.step1_button.setEnabled(True)
            self.step2_button.setEnabled(True)
            self.step3_button.setEnabled(True)
            self.verify_button.setEnabled(True)
            self.crawl_button.setEnabled(True)
            self.set_stop_buttons_enabled(False)
            self.reset_button.setEnabled(True)
            self.progress_bar.setVisible(False)

            if success and result:
                self.verification_result = result
                # 定义核查结果显示顺序（可根据实际需要调整）
                VERIFICATION_RESULT_ORDER = [
                    "核查结论", "问题列表", "建议措施", "置信度", "处理建议", 
                    "相关依据", "备注"
                ]
                # 直接显示原始JSON（保持AI返回的原始顺序）
                import json
                try:
                    # 如果是字典，用json.dumps保持顺序
                    if isinstance(result, dict):
                        formatted = json.dumps(result, ensure_ascii=False, indent=2)
                    else:
                        formatted = str(result)
                    self.verification_result_text.setPlainText(formatted)
                except Exception as e:
                    self.verification_result_text.setPlainText(str(result))
                self.append_log(f"✅ 步骤3完成: 核查比对成功")

                # 更新总体结论显示
                self.update_overall_conclusion(result)

                # 显示核查结果通知弹窗
                try:
                    self.show_verification_result_dialog(result)
                except Exception as dialog_err:
                    self.append_log(f"⚠️ 显示结果弹窗失败: {dialog_err}")
                    import traceback
                    traceback.print_exc()
                    # 如果弹窗失败，使用传统消息框
                    QMessageBox.information(self, "成功", "步骤3完成: 核查比对成功！")
            else:
                self.append_log(f"❌ 步骤3失败: {message}")
                QMessageBox.critical(self, "失败", f"步骤3失败: {message}")

            self.status_label.setText(message)
        except Exception as e:
            self.append_log(f"❌ 处理步骤3结果时发生错误: {e}")
            import traceback
            traceback.print_exc()

def main():
    """主函数"""
    app = QApplication(sys.argv)

    # 加载配置以获取主题设置
    try:
        config_manager = ConfigManager()
        theme = config_manager.get_theme()
        
        # 应用主题
        if theme == ThemeManager.LIGHT_THEME:
            ThemeManager.apply_light_theme(app)
        else:
            ThemeManager.apply_dark_theme(app)
        
        logger.info(f"应用主题: {theme}")
    except Exception as e:
        logger.error(f"加载主题失败，使用默认深色主题: {e}")
        ThemeManager.apply_dark_theme(app)

    # 创建主窗口
    window = MainWindow()
    window.show()

    sys.exit(app.exec())
