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
import subprocess
import time
import threading

# PyInstaller --windowed 模式下 sys.stdout/stderr 可能为 None，需要重定向到 devnull
if sys.stdout is None:
    sys.stdout = open(os.devnull, 'w')
if sys.stderr is None:
    sys.stderr = open(os.devnull, 'w')

# 启用 faulthandler 来捕捉段错误
try:
    import faulthandler
    faulthandler.enable()
except Exception:
    pass

# 全局异常钩子
def _global_excepthook(exc_type, exc_value, exc_tb):
    # 忽略键盘中断（用户按Ctrl+C）
    if exc_type is KeyboardInterrupt:
        return
    import traceback
    error_msg = ''.join(traceback.format_exception(exc_type, exc_value, exc_tb))
    try:
        logging.getLogger('GUI_Main').critical(f"[GLOBAL EXCEPTHOOK] {error_msg}")
    except Exception:
        pass
    sys.__excepthook__(exc_type, exc_value, exc_tb)

sys.excepthook = _global_excepthook

# 线程异常钩子
def _thread_excepthook(args):
    # 忽略键盘中断
    if args.exc_type is KeyboardInterrupt:
        return
    import traceback
    error_msg = ''.join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
    try:
        logging.getLogger('GUI_Main').critical(f"[THREAD EXCEPTHOOK] {error_msg}")
    except Exception:
        pass

threading.excepthook = _thread_excepthook
from typing import Optional, Dict, Any
from collections import OrderedDict
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QGroupBox, QLabel, QLineEdit, QTextEdit, QPushButton, QProgressBar,
    QTabWidget, QSplitter, QCheckBox, QMessageBox, QFileDialog,
    QGridLayout, QFrame, QDialog, QMenuBar, QComboBox, QToolBar,
    QTableWidget, QTableWidgetItem, QHeaderView, QRadioButton
)
from PySide6.QtCore import Qt, QThread, Signal, QTimer, QTime, QSize, QUrl, Slot
from PySide6.QtGui import QFont, QIcon, QPalette, QColor, QAction, QBrush
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEngineSettings
from verification_thread import VerificationWorkerThread

# 导入模型配置管理相关模块
from model_config_manager import ModelConfigManager, ModelConfig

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


class ThemeManager:
    """主题管理器"""

    LIGHT_THEME = "light"
    DARK_THEME = "dark"
    
    @staticmethod
    def apply_light_theme(app: QApplication):
        """应用浅色主题"""
        app.setStyle("Fusion")
        palette = QPalette()
        
        # 浅色主题配色
        palette.setColor(QPalette.Window, QColor(240, 240, 240))
        palette.setColor(QPalette.WindowText, QColor(0, 0, 0))
        palette.setColor(QPalette.Base, QColor(255, 255, 255))
        palette.setColor(QPalette.AlternateBase, QColor(245, 245, 245))
        palette.setColor(QPalette.ToolTipBase, QColor(255, 255, 220))
        palette.setColor(QPalette.ToolTipText, QColor(0, 0, 0))
        palette.setColor(QPalette.Text, QColor(0, 0, 0))
        palette.setColor(QPalette.Button, QColor(240, 240, 240))
        palette.setColor(QPalette.ButtonText, QColor(0, 0, 0))
        palette.setColor(QPalette.BrightText, QColor(255, 0, 0))
        palette.setColor(QPalette.Link, QColor(0, 122, 204))
        palette.setColor(QPalette.Highlight, QColor(0, 120, 215))
        palette.setColor(QPalette.HighlightedText, QColor(255, 255, 255))
        
        app.setPalette(palette)
        
        # 设置样式表
        app.setStyleSheet("""
            QGroupBox {
                border: 1px solid #cccccc;
                border-radius: 5px;
                margin-top: 10px;
                padding-top: 10px;
                font-weight: bold;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px;
            }
            QPushButton {
                background-color: #e0e0e0;
                border: 1px solid #b0b0b0;
                border-radius: 4px;
                padding: 5px 15px;
            }
            QPushButton:hover {
                background-color: #d0d0d0;
            }
            QPushButton:pressed {
                background-color: #c0c0c0;
            }
            QPushButton:disabled {
                background-color: #f0f0f0;
                color: #a0a0a0;
            }
            QTextEdit, QLineEdit {
                background-color: #ffffff;
                border: 1px solid #cccccc;
                border-radius: 3px;
                padding: 3px;
            }
            QTabWidget::pane {
                border: 1px solid #cccccc;
                border-radius: 3px;
            }
            QTabBar::tab {
                background-color: #e0e0e0;
                border: 1px solid #b0b0b0;
                border-bottom: none;
                border-top-left-radius: 4px;
                border-top-right-radius: 4px;
                padding: 5px 10px;
                margin-right: 2px;
            }
            QTabBar::tab:selected {
                background-color: #ffffff;
            }
            QTabBar::tab:hover {
                background-color: #d0d0d0;
            }
        """)
    
    @staticmethod
    def apply_dark_theme(app: QApplication):
        """应用深色主题"""
        app.setStyle("Fusion")
        palette = QPalette()
        
        # 深色主题配色
        palette.setColor(QPalette.Window, QColor(53, 53, 53))
        palette.setColor(QPalette.WindowText, Qt.white)
        palette.setColor(QPalette.Base, QColor(25, 25, 25))
        palette.setColor(QPalette.AlternateBase, QColor(53, 53, 53))
        palette.setColor(QPalette.ToolTipBase, QColor(53, 53, 53))
        palette.setColor(QPalette.ToolTipText, Qt.white)
        palette.setColor(QPalette.Text, Qt.white)
        palette.setColor(QPalette.Button, QColor(53, 53, 53))
        palette.setColor(QPalette.ButtonText, Qt.white)
        palette.setColor(QPalette.BrightText, Qt.red)
        palette.setColor(QPalette.Link, QColor(42, 130, 218))
        palette.setColor(QPalette.Highlight, QColor(42, 130, 218))
        palette.setColor(QPalette.HighlightedText, Qt.black)
        
        app.setPalette(palette)
        
        # 设置样式表
        app.setStyleSheet("""
            QGroupBox {
                border: 1px solid #555555;
                border-radius: 5px;
                margin-top: 10px;
                padding-top: 10px;
                font-weight: bold;
                color: #ffffff;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px;
            }
            QPushButton {
                background-color: #505050;
                border: 1px solid #707070;
                border-radius: 4px;
                padding: 5px 15px;
                color: #ffffff;
            }
            QPushButton:hover {
                background-color: #606060;
            }
            QPushButton:pressed {
                background-color: #404040;
            }
            QPushButton:disabled {
                background-color: #3a3a3a;
                color: #808080;
            }
            QTextEdit, QLineEdit {
                background-color: #2a2a2a;
                border: 1px solid #555555;
                border-radius: 3px;
                padding: 3px;
                color: #ffffff;
            }
            QTabWidget::pane {
                border: 1px solid #555555;
                border-radius: 3px;
            }
            QTabBar::tab {
                background-color: #404040;
                border: 1px solid #555555;
                border-bottom: none;
                border-top-left-radius: 4px;
                border-top-right-radius: 4px;
                padding: 5px 10px;
                margin-right: 2px;
                color: #ffffff;
            }
            QTabBar::tab:selected {
                background-color: #2a2a2a;
            }
            QTabBar::tab:hover {
                background-color: #505050;
            }
        """)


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

    def get_available_models(self) -> list:
        """从配置文件获取可选模型列表"""
        # 默认模型列表
        default_models = [
            "glm-4-flash",
            "glm-4-plus",
            "glm-4.6v-flash",
            "glm-4.6v-plus",
            "glm-4-air",
            "glm-4",
            "glm-4-0520",
            "glm-3-turbo",
        ]
        try:
            models_str = self.config.get('API', 'models', fallback="")
            if models_str:
                # 解析逗号分隔的字符串
                models = [m.strip() for m in models_str.split(',') if m.strip()]
                if models:
                    return models
            return default_models
        except Exception:
            return default_models

    def get_oa_login_url(self) -> str:
        """获取OA登录地址"""
        return self.config.get('OA', 'login_url', fallback='')

    def get_oa_username(self) -> str:
        """获取OA用户名"""
        return self.config.get('OA', 'username', fallback='')

    def get_oa_password(self) -> str:
        """获取OA密码"""
        return self.config.get('OA', 'password', fallback='')

    def save_oa_config(self, login_url: str, username: str, password: str) -> bool:
        """保存OA配置"""
        try:
            if 'OA' not in self.config:
                self.config.add_section('OA')

            self.config.set('OA', 'login_url', login_url)
            self.config.set('OA', 'username', username)
            self.config.set('OA', 'password', password)

            with open(self.config_file, 'w', encoding='utf-8') as f:
                self.config.write(f)

            logger.info("OA配置保存成功")
            return True
        except Exception as e:
            logger.error(f"保存OA配置失败: {e}")
            return False

    def get_server_base_url(self) -> str:
        """获取服务器地址"""
        return self.config.get('SERVER', 'base_url', fallback='http://localhost:8000')

    def get_server_exe_path(self) -> str:
        """获取服务端exe路径"""
        return self.config.get('SERVER', 'server_exe_path', fallback='')

    def get_auto_start_server(self) -> bool:
        """获取是否自动启动服务端"""
        return self.config.getboolean('SERVER', 'auto_start_server', fallback=False)

    def save_server_config(self, base_url: str, server_exe_path: str, auto_start: bool) -> bool:
        """保存服务端配置"""
        try:
            if 'SERVER' not in self.config:
                self.config.add_section('SERVER')

            self.config.set('SERVER', 'base_url', base_url)
            self.config.set('SERVER', 'server_exe_path', server_exe_path)
            self.config.set('SERVER', 'auto_start_server', str(auto_start).lower())

            with open(self.config_file, 'w', encoding='utf-8') as f:
                self.config.write(f)

            logger.info("服务端配置保存成功")
            return True
        except Exception as e:
            logger.error(f"保存服务端配置失败: {e}")
            return False

    def get_order_html_prompt(self) -> str:
        """获取订单HTML分析提示词"""
        return self.config.get('PROMPTS', 'order_html_prompt', fallback='')

    def get_config_prompt(self) -> str:
        """获取配置分析提示词"""
        return self.config.get('PROMPTS', 'config_prompt', fallback='')

    def get_verification_prompt(self) -> str:
        """获取核查比对提示词"""
        return self.config.get('PROMPTS', 'verification_prompt', fallback='')

    def save_prompts(self, order_html_prompt: str, config_prompt: str, verification_prompt: str) -> bool:
        """保存提示词到配置文件"""
        try:
            # 确保 PROMPTS 部分存在
            if 'PROMPTS' not in self.config:
                self.config.add_section('PROMPTS')

            # 更新提示词
            self.config.set('PROMPTS', 'order_html_prompt', order_html_prompt)
            self.config.set('PROMPTS', 'config_prompt', config_prompt)
            self.config.set('PROMPTS', 'verification_prompt', verification_prompt)

            # 写入文件
            with open(self.config_file, 'w', encoding='utf-8') as f:
                self.config.write(f)

            logger.info("提示词保存成功")
            return True
        except Exception as e:
            logger.error(f"保存提示词失败: {e}")
            return False

    def reload_config(self):
        """重新加载配置文件"""
        self.load_config()
    
    def get_theme(self) -> str:
        """获取主题设置"""
        return self.config.get('SETTINGS', 'theme', fallback='dark')
    
    def save_theme(self, theme: str) -> bool:
        """保存主题设置"""
        try:
            if 'SETTINGS' not in self.config:
                self.config.add_section('SETTINGS')
            
            self.config.set('SETTINGS', 'theme', theme)
            
            with open(self.config_file, 'w', encoding='utf-8') as f:
                self.config.write(f)
            
            logger.info(f"主题设置已保存: {theme}")
            return True
        except Exception as e:
            logger.error(f"保存主题设置失败: {e}")
            return False

    def save_ai_config(self, api_key: str, model: str) -> bool:
        """保存AI配置到配置文件"""
        try:
            # 确保 API 部分存在
            if 'API' not in self.config:
                self.config.add_section('API')

            # 更新配置
            self.config.set('API', 'zhipu_api_key', api_key)
            self.config.set('API', 'zhipu_model', model)

            # 写入文件
            with open(self.config_file, 'w', encoding='utf-8') as f:
                self.config.write(f)

            logger.info("AI配置保存成功")
            return True
        except Exception as e:
            logger.error(f"保存AI配置失败: {e}")
            return False


class AIModelConfigDialog(QDialog):
    """AI 模型配置对话框 - 支持动态加载已配置的模型列表"""

    def __init__(self, config_manager: ConfigManager, parent=None):
        super().__init__(parent)
        self.config_manager = config_manager
        # 初始化模型配置管理器
        self.model_config_manager = ModelConfigManager()
        self.setWindowTitle("AI 模型选择")
        self.setMinimumWidth(600)
        self.setMinimumHeight(350)
        self.setup_ui()
        self.load_current_config()

    def setup_ui(self):
        """设置界面布局"""
        layout = QVBoxLayout(self)

        # 说明文字
        description = QLabel(
            "<b>为三个核查步骤选择AI模型</b><br><br>"
            "从下方列表中选择已配置的模型。如需添加新模型，请点击「管理模型」按钮。"
        )
        description.setTextFormat(Qt.TextFormat.RichText)
        description.setStyleSheet("color: #333; font-size: 12px; padding: 5px;")
        layout.addWidget(description)

        # 创建表单布局
        form_layout = QGridLayout()
        form_layout.setSpacing(15)

        # 步骤1模型选择
        form_layout.addWidget(QLabel("步骤1 模型:"), 0, 0)
        step1_widget = self.create_model_selection_widget()
        self.step1_combo = step1_widget.findChild(QComboBox, "model_combo")
        form_layout.addWidget(step1_widget, 0, 1)

        step1_desc = QLabel("分析订单HTML，提取订单信息")
        step1_desc.setStyleSheet("color: #666; font-size: 10px;")
        form_layout.addWidget(step1_desc, 0, 2)

        # 步骤2模型选择
        form_layout.addWidget(QLabel("步骤2 模型:"), 1, 0)
        step2_widget = self.create_model_selection_widget()
        self.step2_combo = step2_widget.findChild(QComboBox, "model_combo")
        form_layout.addWidget(step2_widget, 1, 1)

        step2_desc = QLabel("分析配置信息，提取配置数据")
        step2_desc.setStyleSheet("color: #666; font-size: 10px;")
        form_layout.addWidget(step2_desc, 1, 2)

        # 步骤3模型选择
        form_layout.addWidget(QLabel("步骤3 模型:"), 2, 0)
        step3_widget = self.create_model_selection_widget()
        self.step3_combo = step3_widget.findChild(QComboBox, "model_combo")
        form_layout.addWidget(step3_widget, 2, 1)

        step3_desc = QLabel("智能比对，核查订单与配置")
        step3_desc.setStyleSheet("color: #666; font-size: 10px;")
        form_layout.addWidget(step3_desc, 2, 2)

        layout.addLayout(form_layout)

        # 添加说明文本
        hint = QLabel(
            "💡 提示：步骤1和2推荐轻量级模型，步骤3推荐高级模型以获得更好的推理能力"
        )
        hint.setStyleSheet("color: #666; font-size: 11px; padding: 10px; background-color: #f5f5f5; border-radius: 5px;")
        layout.addWidget(hint)

        # 添加按钮
        button_layout = QHBoxLayout()
        button_layout.addStretch()

        # 管理模型按钮
        manage_button = QPushButton("🔧 管理模型")
        manage_button.setMinimumWidth(120)
        manage_button.clicked.connect(self.open_model_manager)
        button_layout.addWidget(manage_button)

        save_button = QPushButton("💾 保存")
        save_button.setMinimumWidth(100)
        save_button.clicked.connect(self.save_config)
        button_layout.addWidget(save_button)

        cancel_button = QPushButton("❌ 取消")
        cancel_button.setMinimumWidth(100)
        cancel_button.clicked.connect(self.reject)
        button_layout.addWidget(cancel_button)

        layout.addLayout(button_layout)

    def create_model_selection_widget(self):
        """创建模型选择控件（下拉框+手动输入）"""
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)

        combo = QComboBox()
        combo.setObjectName("model_combo")  # 设置对象名称以便findChild查找
        combo.setEditable(True)
        combo.setMinimumWidth(300)
        layout.addWidget(combo, 1)

        # 刷新按钮
        refresh_btn = QPushButton("🔄")
        refresh_btn.setFixedWidth(35)
        refresh_btn.setToolTip("重新加载模型列表")
        refresh_btn.clicked.connect(lambda: self.load_models_to_combo(combo))
        layout.addWidget(refresh_btn)

        # 加载模型列表
        self.load_models_to_combo(combo)

        return widget

    def load_models_to_combo(self, combo: QComboBox):
        """加载已配置的模型列表到下拉框"""
        try:
            # 保存当前选中的值
            current_value = combo.currentText()
            current_data = combo.currentData()

            # 清空列表
            combo.clear()

            # 添加已配置的模型
            configured_models = self.model_config_manager.get_enabled_models()

            if configured_models:
                # 添加"使用已配置模型"分组
                for model in configured_models:
                    display_text = f"{model.name} ({model.provider})"
                    combo.addItem(display_text, f"config:{model.id}")

                # 添加分隔符
                combo.insertSeparator(len(configured_models))

            # 添加"使用智谱SDK"选项（保留原有功能）
            default_models = self.config_manager.get_available_models()
            for model in default_models:
                display_text = f"{model} (智谱SDK)"
                if "flash" in model.lower():
                    display_text += " ⚡"
                elif "plus" in model.lower():
                    display_text += " 🚀"
                combo.addItem(display_text, f"sdk:{model}")

            # 尝试恢复之前的选择
            if current_value:
                index = combo.findText(current_value)
                if index >= 0:
                    combo.setCurrentIndex(index)
                elif current_data:
                    # 通过data恢复
                    for i in range(combo.count()):
                        if combo.itemData(i) == current_data:
                            combo.setCurrentIndex(i)
                            break

        except Exception as e:
            logger.error(f"加载模型列表失败: {e}")

    def open_model_manager(self):
        """打开模型管理对话框"""
        from model_config_dialog import ModelConfigDialog

        dialog = ModelConfigDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            # 重新加载模型列表
            if self.step1_combo:
                self.load_models_to_combo(self.step1_combo)
            if self.step2_combo:
                self.load_models_to_combo(self.step2_combo)
            if self.step3_combo:
                self.load_models_to_combo(self.step3_combo)
            QMessageBox.information(self, "成功", "模型列表已刷新！")

    def load_current_config(self):
        """加载当前配置"""
        try:
            # 从配置文件读取当前模型设置
            step1_model = self.config_manager.config.get('AI_MODELS', 'step1_model', fallback='sdk:glm-4.6v-flash')
            step2_model = self.config_manager.config.get('AI_MODELS', 'step2_model', fallback='sdk:glm-4.6v-flash')
            step3_model = self.config_manager.config.get('AI_MODELS', 'step3_model', fallback='sdk:glm-4.6v-plus')

            # 设置下拉框的当前值
            if self.step1_combo:
                self.set_combo_value(self.step1_combo, step1_model)
            if self.step2_combo:
                self.set_combo_value(self.step2_combo, step2_model)
            if self.step3_combo:
                self.set_combo_value(self.step3_combo, step3_model)
        except Exception as e:
            logger.error(f"加载AI模型配置失败: {e}")

    def set_combo_value(self, combo: QComboBox, value: str):
        """设置下拉框的值"""
        if not combo:
            return
        for i in range(combo.count()):
            if combo.itemData(i) == value:
                combo.setCurrentIndex(i)
                break

    def save_config(self):
        """保存配置"""
        try:
            # 检查combo是否为None
            if not self.step1_combo or not self.step2_combo or not self.step3_combo:
                QMessageBox.warning(self, "警告", "模型选择控件未正确初始化！")
                return

            # 获取选择的模型（存储的是data，格式为 "config:model_id" 或 "sdk:model_name"）
            step1_model = self.step1_combo.currentData()
            step2_model = self.step2_combo.currentData()
            step3_model = self.step3_combo.currentData()

            # 如果用户手动输入了文本（没有data），则保存为SDK模式
            if not step1_model:
                step1_model = f"sdk:{self.step1_combo.currentText()}"
            if not step2_model:
                step2_model = f"sdk:{self.step2_combo.currentText()}"
            if not step3_model:
                step3_model = f"sdk:{self.step3_combo.currentText()}"

            # 确保 AI_MODELS 部分存在
            if 'AI_MODELS' not in self.config_manager.config:
                self.config_manager.config.add_section('AI_MODELS')

            # 更新配置（保存完整的标识符）
            self.config_manager.config.set('AI_MODELS', 'step1_model', step1_model)
            self.config_manager.config.set('AI_MODELS', 'step2_model', step2_model)
            self.config_manager.config.set('AI_MODELS', 'step3_model', step3_model)

            # 写入文件
            with open(self.config_manager.config_file, 'w', encoding='utf-8') as f:
                self.config_manager.config.write(f)

            logger.info(f"AI模型配置保存成功: step1={step1_model}, step2={step2_model}, step3={step3_model}")
            QMessageBox.information(self, "成功", "AI模型配置已保存！")
            self.accept()
        except Exception as e:
            logger.error(f"保存AI模型配置失败: {e}")
            QMessageBox.critical(self, "错误", f"保存配置失败：{str(e)}")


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

    def get_all_tasks(self) -> Optional[Dict]:
        """获取所有爬虫任务"""
        try:
            response = self.session.get(f"{self.base_url}/crawl/tasks", timeout=5)
            if response.status_code == 200:
                return response.json()
            else:
                logger.error(f"获取任务列表失败: {response.status_code}")
                return None
        except Exception as e:
            logger.error(f"获取任务列表异常: {e}")
            return None

    def stop_task(self, task_id: str) -> Optional[Dict]:
        """停止指定任务"""
        try:
            response = self.session.post(f"{self.base_url}/crawl/stop/{task_id}", timeout=5)
            if response.status_code == 200:
                return response.json()
            else:
                logger.error(f"停止任务失败: {response.status_code}")
                return None
        except Exception as e:
            logger.error(f"停止任务异常: {e}")
            return None


class ServerCheckThread(QThread):
    """服务器健康检查线程"""
    finished_signal = Signal(bool)  # 连接状态

    def __init__(self, api_client: APIClient):
        super().__init__()
        self.api_client = api_client

    def run(self):
        """执行健康检查"""
        is_connected = self.api_client.health_check()
        self.finished_signal.emit(is_connected)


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
        self._is_stopped = False  # 停止标志

    def stop(self):
        """停止爬虫线程"""
        self._is_stopped = True
        # 如果已有任务ID，调用服务端停止API
        if self.task_id and self.api_client:
            try:
                self.api_client.stop_task(self.task_id)
            except Exception as e:
                logger.error(f"停止服务端任务失败: {e}")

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
                # 检查是否被停止
                if self._is_stopped:
                    self.log_signal.emit("⚠ 爬虫任务已被用户停止")
                    self.finished_signal.emit(False, "任务已被用户停止", {})
                    return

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

                    elif status == 'cancelled':
                        self.finished_signal.emit(False, "任务已被取消", {})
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


class ServerConfigDialog(QDialog):
    """服务端配置对话框 - 配置服务端路径和自动启动选项"""

    def __init__(self, config_manager: ConfigManager, parent=None):
        super().__init__(parent)
        self.config_manager = config_manager
        self.setWindowTitle("服务端配置")
        self.setMinimumWidth(550)
        self.setMinimumHeight(300)
        self.setup_ui()
        self.load_current_config()

    def setup_ui(self):
        """设置界面布局"""
        layout = QVBoxLayout(self)
        layout.setSpacing(15)
        layout.setContentsMargins(20, 20, 20, 20)

        # 说明文字
        description = QLabel(
            "<b>配置爬虫服务端</b><br><br>"
            "设置服务端程序路径和自动启动选项。"
        )
        description.setTextFormat(Qt.TextFormat.RichText)
        description.setStyleSheet("color: #333; font-size: 12px; padding: 5px;")
        layout.addWidget(description)

        # 表单布局
        form_layout = QGridLayout()
        form_layout.setSpacing(15)

        # 服务器地址
        form_layout.addWidget(QLabel("服务器地址:"), 0, 0)
        self.base_url_input = QLineEdit()
        self.base_url_input.setPlaceholderText("http://localhost:8000")
        self.base_url_input.setMinimumWidth(350)
        form_layout.addWidget(self.base_url_input, 0, 1)

        base_url_hint = QLabel("服务端API地址")
        base_url_hint.setStyleSheet("color: #666; font-size: 10px;")
        form_layout.addWidget(base_url_hint, 0, 2)

        # 服务端exe路径
        form_layout.addWidget(QLabel("服务端路径:"), 1, 0)
        path_layout = QHBoxLayout()
        self.server_path_input = QLineEdit()
        self.server_path_input.setPlaceholderText("dist/订单审核服务.exe")
        self.server_path_input.setMinimumWidth(300)
        path_layout.addWidget(self.server_path_input)

        browse_btn = QPushButton("浏览...")
        browse_btn.setFixedWidth(70)
        browse_btn.clicked.connect(self.browse_server_exe)
        path_layout.addWidget(browse_btn)
        form_layout.addLayout(path_layout, 1, 1)

        path_hint = QLabel("服务端exe程序路径")
        path_hint.setStyleSheet("color: #666; font-size: 10px;")
        form_layout.addWidget(path_hint, 1, 2)

        # 自动启动选项
        form_layout.addWidget(QLabel("自动启动:"), 2, 0)
        self.auto_start_checkbox = QCheckBox("启动客户端时自动启动服务端")
        self.auto_start_checkbox.setStyleSheet("font-size: 12px;")
        form_layout.addWidget(self.auto_start_checkbox, 2, 1)

        auto_start_hint = QLabel("建议开启")
        auto_start_hint.setStyleSheet("color: #666; font-size: 10px;")
        form_layout.addWidget(auto_start_hint, 2, 2)

        layout.addLayout(form_layout)

        # 添加说明文本
        hint = QLabel(
            "💡 提示：路径可以是相对路径（相对于客户端exe所在目录）或绝对路径<br>"
            "示例相对路径：dist/订单审核服务.exe<br>"
            "示例绝对路径：E:/tools/订单审核服务.exe"
        )
        hint.setTextFormat(Qt.TextFormat.RichText)
        hint.setStyleSheet("color: #666; font-size: 11px; padding: 10px; background-color: #f5f5f5; border-radius: 5px;")
        layout.addWidget(hint)

        # 添加按钮
        button_layout = QHBoxLayout()
        button_layout.addStretch()

        # 测试连接按钮
        test_btn = QPushButton("🔌 测试连接")
        test_btn.setMinimumWidth(120)
        test_btn.clicked.connect(self.test_connection)
        button_layout.addWidget(test_btn)

        save_button = QPushButton("💾 保存")
        save_button.setMinimumWidth(100)
        save_button.clicked.connect(self.save_config)
        button_layout.addWidget(save_button)

        cancel_button = QPushButton("❌ 取消")
        cancel_button.setMinimumWidth(100)
        cancel_button.clicked.connect(self.reject)
        button_layout.addWidget(cancel_button)

        layout.addLayout(button_layout)

    def browse_server_exe(self):
        """浏览选择服务端exe文件"""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "选择服务端程序",
            "",
            "可执行文件 (*.exe);;所有文件 (*.*)"
        )
        if file_path:
            # 尝试转换为相对路径
            if getattr(sys, 'frozen', False):
                program_dir = os.path.dirname(sys.executable)
            else:
                program_dir = os.path.dirname(os.path.abspath(__file__))

            try:
                rel_path = os.path.relpath(file_path, program_dir)
                # 如果相对路径比绝对路径短，使用相对路径
                if len(rel_path) < len(file_path):
                    file_path = rel_path
            except ValueError:
                pass  # 使用绝对路径

            self.server_path_input.setText(file_path.replace('\\', '/'))

    def load_current_config(self):
        """加载当前配置"""
        base_url = self.config_manager.get_server_base_url()
        server_path = self.config_manager.get_server_exe_path()
        auto_start = self.config_manager.get_auto_start_server()

        self.base_url_input.setText(base_url)
        self.server_path_input.setText(server_path)
        self.auto_start_checkbox.setChecked(auto_start)

    def test_connection(self):
        """测试服务端连接"""
        base_url = self.base_url_input.text().strip() or "http://localhost:8000"

        try:
            import requests
            response = requests.get(f"{base_url}/health", timeout=5)
            if response.status_code == 200:
                QMessageBox.information(self, "成功", "✅ 服务端连接正常！")
            else:
                QMessageBox.warning(self, "警告", f"❌ 服务端返回异常状态码: {response.status_code}")
        except requests.exceptions.ConnectionError:
            QMessageBox.warning(self, "警告", "❌ 无法连接到服务端\n\n请检查：\n1. 服务端是否已启动\n2. 服务器地址是否正确\n3. 端口是否被占用")
        except Exception as e:
            QMessageBox.warning(self, "错误", f"连接测试失败:\n{str(e)}")

    def save_config(self):
        """保存配置"""
        base_url = self.base_url_input.text().strip() or "http://localhost:8000"
        server_path = self.server_path_input.text().strip()
        auto_start = self.auto_start_checkbox.isChecked()

        # 验证路径（如果提供了路径）
        if server_path:
            if getattr(sys, 'frozen', False):
                program_dir = os.path.dirname(sys.executable)
            else:
                program_dir = os.path.dirname(os.path.abspath(__file__))

            full_path = os.path.join(program_dir, server_path)
            if not os.path.exists(full_path):
                full_path = server_path

            if not os.path.exists(full_path):
                reply = QMessageBox.question(
                    self, "确认",
                    f"服务端程序不存在:\n{full_path}\n\n是否仍要保存配置？",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No
                )
                if reply == QMessageBox.No:
                    return

        if self.config_manager.save_server_config(base_url, server_path, auto_start):
            QMessageBox.information(self, "成功", "✅ 服务端配置已保存！")
            self.accept()
        else:
            QMessageBox.critical(self, "错误", "❌ 保存配置失败！")


class CrawlerTaskManagerDialog(QDialog):
    """爬虫任务管理对话框 - 显示和管理所有爬虫任务"""

    def __init__(self, api_client: APIClient, parent=None):
        super().__init__(parent)
        self.api_client = api_client
        self.setWindowTitle("爬虫任务管理")
        self.setMinimumSize(800, 500)
        self.setup_ui()
        self.refresh_tasks()

        # 设置定时器自动刷新任务列表
        self.refresh_timer = QTimer()
        self.refresh_timer.timeout.connect(self.refresh_tasks)
        self.refresh_timer.start(2000)  # 每2秒刷新一次

    def setup_ui(self):
        """设置界面"""
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(15, 15, 15, 15)

        # 标题
        title_label = QLabel("🕷️ 爬虫任务列表")
        title_font = QFont()
        title_font.setPointSize(14)
        title_font.setBold(True)
        title_label.setFont(title_font)
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title_label)

        # 说明文字
        desc_label = QLabel("显示所有正在运行和已完成的爬虫任务，可以单独停止某个任务。")
        desc_label.setStyleSheet("color: #666; font-size: 11px;")
        desc_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(desc_label)

        # 任务表格
        self.task_table = QTableWidget()
        self.task_table.setColumnCount(5)
        self.task_table.setHorizontalHeaderLabels(["任务ID", "订单号", "状态", "开始时间", "操作"])

        # 设置列宽
        header = self.task_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)  # 任务ID
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)  # 订单号
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)  # 状态
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)  # 开始时间
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)  # 操作

        self.task_table.setColumnWidth(0, 200)
        self.task_table.setColumnWidth(1, 150)
        self.task_table.setColumnWidth(3, 150)

        # 表格样式
        self.task_table.setAlternatingRowColors(True)
        self.task_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.task_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.task_table.verticalHeader().setVisible(False)

        layout.addWidget(self.task_table)

        # 统计信息
        self.stats_label = QLabel("正在加载任务列表...")
        self.stats_label.setStyleSheet("padding: 10px; background-color: #f0f0f0; border-radius: 5px;")
        layout.addWidget(self.stats_label)

        # 按钮区域
        button_layout = QHBoxLayout()
        button_layout.addStretch()

        refresh_btn = QPushButton("🔄 刷新")
        refresh_btn.clicked.connect(self.refresh_tasks)
        button_layout.addWidget(refresh_btn)

        stop_all_btn = QPushButton("⏹️ 停止所有")
        stop_all_btn.setStyleSheet("background-color: #dc3545; color: white;")
        stop_all_btn.clicked.connect(self.stop_all_tasks)
        button_layout.addWidget(stop_all_btn)

        close_btn = QPushButton("❌ 关闭")
        close_btn.clicked.connect(self.close)
        button_layout.addWidget(close_btn)

        layout.addLayout(button_layout)

    def refresh_tasks(self):
        """刷新任务列表"""
        result = self.api_client.get_all_tasks()
        if result is None:
            self.stats_label.setText("❌ 无法获取任务列表，请检查服务是否运行")
            return

        tasks = result.get("tasks", [])
        total = result.get("total", 0)
        running = result.get("running", 0)

        # 更新统计
        self.stats_label.setText(f"📊 总任务: {total} | 🟢 运行中: {running}")

        # 更新表格
        self.task_table.setRowCount(len(tasks))

        for i, task in enumerate(tasks):
            # 任务ID
            task_id_item = QTableWidgetItem(task.get("task_id", ""))
            self.task_table.setItem(i, 0, task_id_item)

            # 订单号
            order_item = QTableWidgetItem(task.get("order_number", ""))
            self.task_table.setItem(i, 1, order_item)

            # 状态
            status = task.get("status", "")
            status_item = QTableWidgetItem(status)
            # 根据状态设置颜色
            if status in ["running", "pending"]:
                status_item.setForeground(QBrush(QColor("#28a745")))  # 绿色
            elif status in ["failed", "cancelled"]:
                status_item.setForeground(QBrush(QColor("#dc3545")))  # 红色
            elif status == "completed":
                status_item.setForeground(QBrush(QColor("#007bff")))  # 蓝色
            self.task_table.setItem(i, 2, status_item)

            # 开始时间
            start_time = task.get("start_time", 0)
            if start_time:
                from datetime import datetime
                time_str = datetime.fromtimestamp(start_time).strftime("%H:%M:%S")
            else:
                time_str = "-"
            time_item = QTableWidgetItem(time_str)
            self.task_table.setItem(i, 3, time_item)

            # 操作按钮
            if status in ["running", "pending", "stopping"]:
                stop_btn = QPushButton("⏹️ 停止")
                stop_btn.setStyleSheet("background-color: #dc3545; color: white; padding: 2px 8px;")
                stop_btn.clicked.connect(lambda checked, tid=task.get("task_id"): self.stop_task(tid))
                self.task_table.setCellWidget(i, 4, stop_btn)
            else:
                status_text = QTableWidgetItem("已完成" if status == "completed" else status)
                self.task_table.setItem(i, 4, status_text)

    def stop_task(self, task_id: str):
        """停止指定任务"""
        reply = QMessageBox.question(
            self, "确认",
            f"确定要停止任务 {task_id} 吗？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            result = self.api_client.stop_task(task_id)
            if result:
                QMessageBox.information(self, "成功", f"✅ 任务 {task_id} 已停止")
                self.refresh_tasks()
            else:
                QMessageBox.warning(self, "失败", f"❌ 无法停止任务 {task_id}")

    def stop_all_tasks(self):
        """停止所有任务"""
        reply = QMessageBox.question(
            self, "确认",
            "确定要停止所有正在运行的任务吗？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            result = self.api_client.get_all_tasks()
            if result:
                tasks = result.get("tasks", [])
                stopped_count = 0
                for task in tasks:
                    if task.get("status") in ["running", "pending"]:
                        self.api_client.stop_task(task.get("task_id"))
                        stopped_count += 1
                QMessageBox.information(self, "完成", f"✅ 已停止 {stopped_count} 个任务")
                self.refresh_tasks()

    def closeEvent(self, event):
        """关闭事件"""
        self.refresh_timer.stop()
        event.accept()


class OAConfigDialog(QDialog):
    """OA登录配置对话框"""

    def __init__(self, config_manager: ConfigManager, parent=None):
        super().__init__(parent)
        self.config_manager = config_manager
        self.setWindowTitle("OA登录配置")
        self.setMinimumWidth(500)
        self.setMinimumHeight(280)
        self.setup_ui()
        self.load_current_config()

    def setup_ui(self):
        """设置界面布局"""
        layout = QVBoxLayout(self)
        layout.setSpacing(15)
        layout.setContentsMargins(20, 20, 20, 20)

        # 说明文字
        description = QLabel(
            "<b>配置OA系统登录信息</b><br><br>"
            "设置OA系统的登录地址、用户名和密码。"
        )
        description.setTextFormat(Qt.TextFormat.RichText)
        description.setStyleSheet("color: #333; font-size: 12px; padding: 5px;")
        layout.addWidget(description)

        # 表单布局
        form_layout = QGridLayout()
        form_layout.setSpacing(15)

        # 登录地址
        form_layout.addWidget(QLabel("登录地址:"), 0, 0)
        self.login_url_input = QLineEdit()
        self.login_url_input.setPlaceholderText("http://oa.example.com/seeyon/main.do?method=main")
        self.login_url_input.setMinimumWidth(350)
        form_layout.addWidget(self.login_url_input, 0, 1)

        login_url_hint = QLabel("OA系统登录页面URL")
        login_url_hint.setStyleSheet("color: #666; font-size: 10px;")
        form_layout.addWidget(login_url_hint, 0, 2)

        # 用户名
        form_layout.addWidget(QLabel("用户名:"), 1, 0)
        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("请输入OA用户名")
        form_layout.addWidget(self.username_input, 1, 1)

        username_hint = QLabel("OA系统用户名")
        username_hint.setStyleSheet("color: #666; font-size: 10px;")
        form_layout.addWidget(username_hint, 1, 2)

        # 密码
        form_layout.addWidget(QLabel("密码:"), 2, 0)
        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("请输入OA密码")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        form_layout.addWidget(self.password_input, 2, 1)

        # 显示密码复选框
        self.show_password_checkbox = QCheckBox("显示密码")
        self.show_password_checkbox.stateChanged.connect(self.toggle_password_visibility)
        form_layout.addWidget(self.show_password_checkbox, 2, 2)

        layout.addLayout(form_layout)

        # 添加说明文本
        hint = QLabel(
            "💡 提示：这些信息用于爬虫自动登录OA系统抓取订单数据<br>"
            "密码将以明文形式保存在配置文件中，请妥善保管配置文件"
        )
        hint.setTextFormat(Qt.TextFormat.RichText)
        hint.setStyleSheet("color: #666; font-size: 11px; padding: 10px; background-color: #f5f5f5; border-radius: 5px;")
        layout.addWidget(hint)

        # 添加按钮
        button_layout = QHBoxLayout()
        button_layout.addStretch()

        save_button = QPushButton("💾 保存")
        save_button.setMinimumWidth(100)
        save_button.clicked.connect(self.save_config)
        button_layout.addWidget(save_button)

        cancel_button = QPushButton("❌ 取消")
        cancel_button.setMinimumWidth(100)
        cancel_button.clicked.connect(self.reject)
        button_layout.addWidget(cancel_button)

        layout.addLayout(button_layout)

    def toggle_password_visibility(self, state):
        """切换密码可见性"""
        if state == Qt.CheckState.Checked.value:
            self.password_input.setEchoMode(QLineEdit.EchoMode.Normal)
        else:
            self.password_input.setEchoMode(QLineEdit.EchoMode.Password)

    def load_current_config(self):
        """加载当前配置"""
        login_url = self.config_manager.get_oa_login_url()
        username = self.config_manager.get_oa_username()
        password = self.config_manager.get_oa_password()

        self.login_url_input.setText(login_url)
        self.username_input.setText(username)
        self.password_input.setText(password)

    def save_config(self):
        """保存配置"""
        login_url = self.login_url_input.text().strip()
        username = self.username_input.text().strip()
        password = self.password_input.text().strip()

        # 验证输入
        if not login_url:
            QMessageBox.warning(self, "警告", "登录地址不能为空！")
            return
        if not username:
            QMessageBox.warning(self, "警告", "用户名不能为空！")
            return
        if not password:
            QMessageBox.warning(self, "警告", "密码不能为空！")
            return

        if self.config_manager.save_oa_config(login_url, username, password):
            QMessageBox.information(self, "成功", "✅ OA配置已保存！")
            self.accept()
        else:
            QMessageBox.critical(self, "错误", "❌ 保存配置失败！")


class PromptEditorDialog(QDialog):
    """提示词编辑器对话框"""

    def __init__(self, config_manager: ConfigManager, parent=None):
        super().__init__(parent)
        self.config_manager = config_manager
        self.setWindowTitle("提示词编辑器")
        self.setMinimumSize(900, 700)
        self.setup_ui()
        self.load_prompts()

    def setup_ui(self):
        """设置UI"""
        layout = QVBoxLayout(self)

        # 标题
        title_label = QLabel("📝 AI 提示词编辑器")
        title_font = QFont()
        title_font.setPointSize(14)
        title_font.setBold(True)
        title_label.setFont(title_font)
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title_label)

        # 说明文字
        info_label = QLabel("编辑下方提示词，点击保存后立即生效，无需重启软件")
        info_label.setStyleSheet("color: #666; font-size: 11px; padding: 5px;")
        info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(info_label)

        # 创建选项卡
        tab_widget = QTabWidget()
        layout.addWidget(tab_widget)

        # 步骤1：订单HTML分析
        self.step1_editor = QTextEdit()
        self.step1_editor.setPlaceholderText("请输入步骤1的提示词...")
        self.step1_editor.setFont(QFont("Consolas", 10))
        tab_widget.addTab(self.step1_editor, "🔍 步骤1: 订单HTML分析")

        # 步骤2：配置信息分析
        self.step2_editor = QTextEdit()
        self.step2_editor.setPlaceholderText("请输入步骤2的提示词...")
        self.step2_editor.setFont(QFont("Consolas", 10))
        tab_widget.addTab(self.step2_editor, "⚙️ 步骤2: 配置信息分析")

        # 步骤3：核查比对
        self.step3_editor = QTextEdit()
        self.step3_editor.setPlaceholderText("请输入步骤3的提示词...")
        self.step3_editor.setFont(QFont("Consolas", 10))
        tab_widget.addTab(self.step3_editor, "✅ 步骤3: 核查比对")

        # 按钮区域
        button_layout = QHBoxLayout()
        layout.addLayout(button_layout)

        # 恢复默认按钮
        reset_button = QPushButton("🔄 恢复默认")
        reset_button.clicked.connect(self.reset_to_default)
        button_layout.addWidget(reset_button)

        button_layout.addStretch()

        # 取消按钮
        cancel_button = QPushButton("❌ 取消")
        cancel_button.clicked.connect(self.reject)
        button_layout.addWidget(cancel_button)

        # 保存按钮
        save_button = QPushButton("💾 保存并应用")
        save_button.setMinimumWidth(120)
        save_button.clicked.connect(self.save_and_apply)
        button_layout.addWidget(save_button)

    def load_prompts(self):
        """加载现有提示词"""
        self.step1_editor.setPlainText(self.config_manager.get_order_html_prompt())
        self.step2_editor.setPlainText(self.config_manager.get_config_prompt())
        self.step3_editor.setPlainText(self.config_manager.get_verification_prompt())

    def reset_to_default(self):
        """恢复默认提示词"""
        reply = QMessageBox.question(
            self,
            "确认恢复",
            "确定要恢复默认提示词吗？当前修改将丢失。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.step1_editor.setPlainText("")
            self.step2_editor.setPlainText("")
            self.step3_editor.setPlainText("")

    def save_and_apply(self):
        """保存并应用提示词"""
        order_prompt = self.step1_editor.toPlainText().strip()
        config_prompt = self.step2_editor.toPlainText().strip()
        verify_prompt = self.step3_editor.toPlainText().strip()

        if not order_prompt or not config_prompt or not verify_prompt:
            QMessageBox.warning(self, "警告", "所有提示词都不能为空！")
            return

        # 保存到配置文件
        if self.config_manager.save_prompts(order_prompt, config_prompt, verify_prompt):
            # 重新加载配置
            self.config_manager.reload_config()
            QMessageBox.information(
                self,
                "保存成功",
                "提示词已保存并应用！\n\n下次核查任务将使用新的提示词。"
            )
            self.accept()
        else:
            QMessageBox.critical(self, "错误", "保存提示词失败！请检查文件权限。")


class AIConfigDialog(QDialog):
    """AI 配置对话框"""

    def __init__(self, config_manager: ConfigManager, parent=None):
        super().__init__(parent)
        self.config_manager = config_manager
        self.setWindowTitle("AI 模型配置")
        self.setMinimumSize(550, 350)
        self.setup_ui()
        self.load_config()

    def setup_ui(self):
        """设置UI"""
        layout = QVBoxLayout(self)

        # 标题
        title_label = QLabel("🤖 智谱 AI 配置")
        title_font = QFont()
        title_font.setPointSize(14)
        title_font.setBold(True)
        title_label.setFont(title_font)
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title_label)

        # 说明文字
        info_label = QLabel("配置 API Key 和模型，保存后立即生效")
        info_label.setStyleSheet("color: #666; font-size: 11px; padding: 5px;")
        info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(info_label)

        # 表单布局
        form_layout = QGridLayout()
        form_layout.setSpacing(15)
        form_layout.setContentsMargins(20, 10, 20, 10)
        layout.addLayout(form_layout)

        # API Key 输入
        api_key_label = QLabel("API Key：")
        api_key_label.setStyleSheet("font-weight: bold;")
        form_layout.addWidget(api_key_label, 0, 0)

        self.api_key_input = QLineEdit()
        self.api_key_input.setPlaceholderText("请输入智谱 AI API Key (格式: xxx.xxx)")
        self.api_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        form_layout.addWidget(self.api_key_input, 0, 1)

        # 显示/隐藏密码按钮
        self.toggle_password_btn = QPushButton("👁️ 显示")
        self.toggle_password_btn.setFixedWidth(80)
        self.toggle_password_btn.clicked.connect(self.toggle_password_visibility)
        form_layout.addWidget(self.toggle_password_btn, 0, 2)

        # 模型选择
        model_label = QLabel("模型：")
        model_label.setStyleSheet("font-weight: bold;")
        form_layout.addWidget(model_label, 1, 0)

        model_widget = QWidget()
        model_layout = QHBoxLayout(model_widget)
        model_layout.setContentsMargins(0, 0, 0, 0)

        self.model_combo = QLineEdit()
        self.model_combo.setPlaceholderText("输入或选择模型名称")
        model_layout.addWidget(self.model_combo, 1)

        # 模型下拉按钮
        model_dropdown_btn = QPushButton("▼ 选择")
        model_dropdown_btn.setFixedWidth(80)
        model_dropdown_btn.clicked.connect(self.show_model_menu)
        model_layout.addWidget(model_dropdown_btn)

        form_layout.addWidget(model_widget, 1, 1, 1, 2)

        # 模型说明
        model_hint = QLabel("💡 提示：点击「选择」按钮从常用模型中选择，或直接输入模型名称")
        model_hint.setStyleSheet("color: #888; font-size: 10px;")
        model_hint.setWordWrap(True)
        form_layout.addWidget(model_hint, 2, 1, 1, 2)

        layout.addStretch()

        # 按钮区域
        button_layout = QHBoxLayout()
        layout.addLayout(button_layout)

        button_layout.addStretch()

        # 取消按钮
        cancel_button = QPushButton("❌ 取消")
        cancel_button.clicked.connect(self.reject)
        button_layout.addWidget(cancel_button)

        # 保存按钮
        save_button = QPushButton("💾 保存并应用")
        save_button.setMinimumWidth(120)
        save_button.clicked.connect(self.save_and_apply)
        button_layout.addWidget(save_button)

    def load_config(self):
        """加载现有配置"""
        api_key = self.config_manager.get_zhipu_api_key()
        model = self.config_manager.get_zhipu_model()
        self.api_key_input.setText(api_key)
        self.model_combo.setText(model)

    def toggle_password_visibility(self):
        """切换密码可见性"""
        if self.api_key_input.echoMode() == QLineEdit.EchoMode.Password:
            self.api_key_input.setEchoMode(QLineEdit.EchoMode.Normal)
            self.toggle_password_btn.setText("🙈 隐藏")
        else:
            self.api_key_input.setEchoMode(QLineEdit.EchoMode.Password)
            self.toggle_password_btn.setText("👁️ 显示")

    def show_model_menu(self):
        """显示模型选择菜单"""
        from PySide6.QtWidgets import QMenu
        from PySide6.QtGui import QAction
        from PySide6.QtCore import QPoint

        menu = QMenu(self)

        # 从配置管理器获取模型列表
        available_models = self.config_manager.get_available_models()

        for model in available_models:
            action = QAction(model, self)
            action.triggered.connect(lambda checked, m=model: self.model_combo.setText(m))
            menu.addAction(action)

        # 添加自定义选项
        menu.addSeparator()
        custom_action = QAction("✏️ 自定义...", self)
        custom_action.triggered.connect(lambda: self.model_combo.setFocus())
        menu.addAction(custom_action)

        # 在按钮下方显示菜单
        sender = self.sender()
        if sender and isinstance(sender, QPushButton):
            # 获取按钮的底部中心位置
            button_rect = sender.geometry()
            global_pos = sender.mapToGlobal(QPoint(0, button_rect.height()))
            menu.popup(global_pos)

    def save_and_apply(self):
        """保存并应用配置"""
        api_key = self.api_key_input.text().strip()
        model = self.model_combo.text().strip()

        if not api_key:
            QMessageBox.warning(self, "警告", "API Key 不能为空！")
            return

        if not model:
            QMessageBox.warning(self, "警告", "模型名称不能为空！")
            return

        # 验证 API Key 格式（基本格式：xxx.xxx）
        if '.' not in api_key:
            reply = QMessageBox.question(
                self,
                "API Key 格式警告",
                "输入的 API Key 可能格式不正确。\n\n智谱 AI API Key 格式通常为：xxx.xxx\n\n是否继续保存？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            if reply == QMessageBox.StandardButton.No:
                return

        # 保存到配置文件
        if self.config_manager.save_ai_config(api_key, model):
            # 重新加载配置
            self.config_manager.reload_config()
            QMessageBox.information(
                self,
                "保存成功",
                f"AI 配置已保存并应用！\n\nAPI Key: {api_key[:20]}...\n模型: {model}\n\n下次核查任务将使用新的配置。"
            )
            self.accept()
        else:
            QMessageBox.critical(self, "错误", "保存 AI 配置失败！请检查文件权限。")


class VerificationResultDialog(QDialog):
    """核查结果通知弹窗"""
    
    def __init__(self, result: dict, conclusion: str, parent=None):
        super().__init__(parent)
        self.result = result
        self.conclusion = conclusion
        self.setWindowTitle(f"核查结果: {conclusion}")
        self.setMinimumSize(950, 650)  # 增加宽度以容纳4列，增加高度以显示更多内容
        self.setup_ui()
    
    def is_dark_theme(self):
        """检测当前是否为深色主题"""
        # 通过检查应用程序调色板来判断主题
        app = QApplication.instance()
        if app:
            # 获取窗口背景色的亮度
            bg_color = app.palette().color(QPalette.ColorRole.Window)
            # 如果背景色较暗，认为是深色主题
            return bg_color.lightness() < 128
        return False

    def setup_ui(self):
        """设置UI"""
        layout = QVBoxLayout(self)

        # 检测当前主题
        is_dark = self.is_dark_theme()

        # 根据主题设置颜色
        if is_dark:
            text_color = "#ffffff"
            bg_color = "#3d3d3d"
            header_bg = "#4d4d4d"
            grid_color = "#666666"
            alt_row_color = "#454545"
            stats_bg = "#4d4d4d"
        else:
            text_color = "#000000"
            bg_color = "#ffffff"
            header_bg = "#f0f0f0"
            grid_color = "#d0d0d0"
            alt_row_color = "#f5f5f5"
            stats_bg = "#f8f9fa"

        # 标题区域
        title_widget = QWidget()
        title_layout = QHBoxLayout(title_widget)
        title_layout.setContentsMargins(10, 10, 10, 10)

        # 根据结论显示不同的图标和颜色（适配深浅主题）
        conclusion_lower = self.conclusion.lower()
        if any(kw in conclusion_lower for kw in ["通过", "成功", "匹配", "正确", "ok", "pass"]):
            icon = "✅"
            title_color = "#28a745" if not is_dark else "#4ade80"
            title_bg = "#d4edda" if not is_dark else "#1a472a"
        elif any(kw in conclusion_lower for kw in ["失败", "错误", "不匹配", "异常", "fail", "error"]):
            icon = "❌"
            title_color = "#dc3545" if not is_dark else "#f87171"
            title_bg = "#f8d7da" if not is_dark else "#7f1d1d"
        else:
            icon = "⚠️"
            title_color = "#856404" if not is_dark else "#fbbf24"
            title_bg = "#fff3cd" if not is_dark else "#713f12"

        title_label = QLabel(f"{icon} {self.conclusion}")
        title_font = QFont()
        title_font.setPointSize(16)
        title_font.setBold(True)
        title_label.setFont(title_font)
        title_label.setStyleSheet(f"color: {title_color}; padding: 10px; background-color: {title_bg}; border-radius: 5px;")
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_layout.addWidget(title_label)

        layout.addWidget(title_widget)

        # 创建表格（4列：检查项、订单值、配置值、差异说明）
        self.table = QTableWidget()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["检查项", "订单值", "配置值", "差异说明"])

        # 设置表格样式 - 紧凑模式
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)

        # 设置初始列宽
        self.table.setColumnWidth(1, 280)
        self.table.setColumnWidth(2, 180)

        # 紧凑样式设置
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setWordWrap(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.setTextElideMode(Qt.TextElideMode.ElideNone)

        # 设置表格字体 - 更大更粗
        table_font = QFont("Microsoft YaHei", 11)
        table_font.setBold(True)
        self.table.setFont(table_font)

        # 设置表格样式表 - 支持深浅色主题
        # 注意：不在样式表中设置文字颜色，以便单元格可以单独设置颜色
        self.table.setStyleSheet(f"""
            QTableWidget {{
                gridline-color: {grid_color};
                background-color: {bg_color};
                alternate-background-color: {alt_row_color};
                font-family: "Microsoft YaHei";
                font-size: 11pt;
                font-weight: bold;
            }}
            QTableWidget::item {{
                padding: 3px 5px;
                line-height: 1.3;
                background-color: transparent;
                font-weight: bold;
            }}
            QTableWidget::item:selected {{
                background-color: #0078d4;
                color: #ffffff;
                font-weight: bold;
            }}
            QTableWidget::item:alternate {{
                background-color: {alt_row_color};
            }}
            QHeaderView::section {{
                background-color: {header_bg};
                color: {text_color};
                padding: 5px;
                border: 1px solid {grid_color};
                font-weight: bold;
                font-size: 11pt;
            }}
        """)

        # 填充表格数据
        self.populate_table()

        layout.addWidget(self.table)

        # 统计信息
        stats_label = QLabel(self.get_statistics())
        stats_label.setStyleSheet(f"padding: 10px; background-color: {stats_bg}; border-radius: 5px; font-size: 12px; color: {text_color};")
        layout.addWidget(stats_label)
        
        # 按钮区域
        button_layout = QHBoxLayout()
        button_layout.addStretch()
        
        # 导出按钮
        export_btn = QPushButton("📄 导出结果")
        export_btn.clicked.connect(self.export_result)
        button_layout.addWidget(export_btn)
        
        # 关闭按钮
        close_btn = QPushButton("✓ 确定")
        close_btn.setMinimumWidth(100)
        close_btn.clicked.connect(self.accept)
        button_layout.addWidget(close_btn)
        
        layout.addLayout(button_layout)
    
    def populate_table(self):
        """填充表格数据 - 根据实际核查结果格式"""
        rows = []
        
        # 定义检查项显示顺序（与配置信息字段顺序一致）
        # 注意：根据实际核查结果JSON格式，键名为"9.备注"而非"9.是否南网订单"
        VERIFICATION_ITEM_ORDER = [
            "1.序号", "2.产品名称", "3.产品硬件信息", "4.产品软件信息",
            "5.版本信息", "6.厂商代码", "7.芯片代码", "8.网省信息",
            "9.备注"
        ]
        
        # 按照定义的顺序遍历结果字典
        for key in VERIFICATION_ITEM_ORDER:
            if key not in self.result:
                continue
            value = self.result[key]
            # 跳过序号、总体结论、不匹配项、产品名称这些元数据（序号和产品名称必须匹配，无需展示）
            if key in ["序号", "总体结论", "不匹配项", "产品名称"]:
                continue
            
            # 解析每个检查项
            if isinstance(value, dict):
                # 标准格式：包含"订单值"、"配置值"、"是否匹配"、"差异说明"等字段
                order_val = value.get("订单值", "")
                config_val = value.get("配置值", "")
                is_match_str = value.get("是否匹配", "")
                diff_desc = value.get("差异说明", "")
                
                # 判断是否匹配
                if is_match_str:
                    is_match = is_match_str in ["是", "匹配", "一致", "True", "true", "yes"]
                else:
                    # 如果没有明确说明，通过订单值和配置值判断
                    is_match = str(order_val).strip() == str(config_val).strip()
                
                # 构建显示文本
                order_display = str(order_val) if order_val else "-"
                config_display = str(config_val) if config_val else "-"
                
                # 差异说明单独显示，添加图标
                if diff_desc:
                    diff_icon = "✓" if is_match else "⚠"
                    diff_display = f"{diff_icon} {diff_desc}"
                else:
                    diff_display = "-"
                
                rows.append({
                    "item": key,
                    "order": order_display,
                    "config": config_display,
                    "diff": diff_display,
                    "match": is_match
                })
            elif isinstance(value, str):
                # 如果值是字符串，尝试解析
                # 可能是简单的描述性文本
                is_match = "匹配" in value or "一致" in value or "正确" in value or "是" in value
                rows.append({
                    "item": key,
                    "order": value,
                    "config": "",
                    "diff": "-",
                    "match": is_match
                })
        
        # 设置表格行数
        self.table.setRowCount(len(rows))
        
        # 填充数据
        for i, row in enumerate(rows):
            # 检查项（第一列）
            item_widget = QTableWidgetItem(row["item"])
            item_widget.setTextAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(i, 0, item_widget)
            
            # 订单值（第二列）- 优化长文本显示
            order_text = row["order"]
            # 如果文本过长，手动插入换行符以优化显示
            if len(order_text) > 50 and '\n' not in order_text:
                # 在合适的位置插入换行（如括号、逗号后）
                order_text = self.smart_wrap_text(order_text, 45)
            
            order_widget = QTableWidgetItem(order_text)
            order_widget.setTextAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(i, 1, order_widget)
            
            # 配置值（第三列）
            config_widget = QTableWidgetItem(row["config"])
            config_widget.setTextAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(i, 2, config_widget)
            
            # 根据匹配状态设置文字颜色（绿色=匹配，红色=不匹配）
            if row["match"]:
                # 匹配 - 绿色文字
                text_color = QColor(40, 167, 69)   # #28a745
            else:
                # 不匹配 - 红色文字
                text_color = QColor(220, 53, 69)   # #dc3545

            # 差异说明（第四列）- 先设置颜色再添加到表格
            diff_widget = QTableWidgetItem(row["diff"])
            diff_widget.setTextAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)
            diff_widget.setForeground(QBrush(text_color))
            self.table.setItem(i, 3, diff_widget)

            # 应用文字颜色到前三列
            for col in range(3):
                item = self.table.item(i, col)
                if item:
                    item.setForeground(QBrush(text_color))
        
        # 自动调整行高以适应内容（支持多行文本）
        self.table.resizeRowsToContents()
        
        # 优化行高 - 移除固定的最小/最大高度限制，让其真正自适应
        for i in range(len(rows)):
            # 获取自动计算的行高
            auto_height = self.table.rowHeight(i)
            
            # 计算实际需要的高度（基于文本内容）
            max_text_height = 0
            for col in range(4):
                item = self.table.item(i, col)
                if item:
                    # 获取单元格文本
                    text = item.text()
                    # 计算文本行数（简单估算）
                    line_count = text.count('\n') + 1
                    # 估算每行高度（字体8pt约12px + 行间距）
                    estimated_height = line_count * 16 + 10  # 10px为上下padding
                    max_text_height = max(max_text_height, estimated_height)
            
            # 使用自动高度和估算高度中的较大值，但设置合理的范围
            final_height = max(auto_height, max_text_height)
            final_height = max(30, min(final_height, 150))  # 最小30px，最大150px
            
            self.table.setRowHeight(i, final_height)
    
    def smart_wrap_text(self, text: str, max_length: int = 45) -> str:
        """智能换行：在合适的位置插入换行符"""
        if len(text) <= max_length:
            return text
        
        # 在括号、逗号、下划线等分隔符处换行
        result = []
        current_line = ""
        
        for char in text:
            current_line += char
            # 在特定字符后检查是否需要换行
            if char in ['(', ')', ',', '_', '-'] and len(current_line) >= max_length:
                result.append(current_line)
                current_line = ""
        
        # 添加剩余部分
        if current_line:
            result.append(current_line)
        
        return '\n'.join(result) if len(result) > 1 else text
    
    def get_statistics(self):
        """获取统计信息"""
        total = self.table.rowCount()
        matched = 0
        unmatched = 0
        
        for i in range(total):
            item = self.table.item(i, 0)
            if item:
                bg_color = item.background().color()
                # 判断是绿色还是红色（绿色的green值大于red值）
                if bg_color.green() > bg_color.red():
                    matched += 1
                else:
                    unmatched += 1
        
        # 添加emoji图标
        stats_text = f"📊 统计: 共 {total} 项"
        if matched > 0:
            stats_text += f" | ✅ 匹配 {matched} 项"
        if unmatched > 0:
            stats_text += f" | ❌ 不匹配 {unmatched} 项"
        
        return stats_text
    
    def export_result(self):
        """导出结果"""
        try:
            import json
            from datetime import datetime
            
            # 选择保存路径
            file_path, _ = QFileDialog.getSaveFileName(
                self,
                "导出核查结果",
                f"核查结果_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
                "JSON文件 (*.json);;文本文件 (*.txt)"
            )
            
            if file_path:
                with open(file_path, 'w', encoding='utf-8') as f:
                    json.dump(self.result, f, ensure_ascii=False, indent=2)
                
                QMessageBox.information(self, "成功", f"结果已导出到:\n{file_path}")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"导出失败: {str(e)}")


class CacheDetailDialog(QDialog):
    """缓存详情对话框"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("缓存数据查看器")
        self.setMinimumSize(800, 600)
        self.setup_ui()
        self.load_data()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        
        # 统计信息
        self.stats_label = QLabel("正在读取缓存...")
        layout.addWidget(self.stats_label)

        # 缓存列表
        self.cache_list = QTextEdit()
        self.cache_list.setReadOnly(True)
        self.cache_list.setFont(QFont("Consolas", 9))
        layout.addWidget(self.cache_list)

        # 按钮
        btn_layout = QHBoxLayout()
        clear_btn = QPushButton("🗑️ 清空所有缓存")
        clear_btn.clicked.connect(self.clear_cache)
        btn_layout.addWidget(clear_btn)
        
        refresh_btn = QPushButton("🔄 刷新")
        refresh_btn.clicked.connect(self.load_data)
        btn_layout.addWidget(refresh_btn)
        
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)
        btn_layout.addWidget(close_btn)
        
        layout.addLayout(btn_layout)

    def load_data(self):
        try:
            import sqlite3
            import time
            from result_cache import ResultCache
            conn = sqlite3.connect("result_cache.db")
            cursor = conn.cursor()
            cursor.execute("SELECT id, step_id, timestamp, model_id FROM cache ORDER BY timestamp DESC")
            rows = cursor.fetchall()
            conn.close()

            self.stats_label.setText(f"总计 {len(rows)} 条缓存记录")
            
            text = ""
            for row in rows:
                cid, step, ts, model = row
                dt = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(ts))
                text += f"ID: {cid[:10]}... | 步骤: {step} | 时间: {dt} | 模型: {model}\n"
            
            self.cache_list.setPlainText(text if text else "暂无缓存记录")
        except Exception as e:
            self.cache_list.setPlainText(f"加载失败: {e}")

    def clear_cache(self):
        reply = QMessageBox.question(self, "确认", "确定要清空所有缓存吗？", 
                                   QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            from result_cache import ResultCache
            ResultCache().clear_all()
            self.load_data()


class StepFlowWidget(QWidget):
    """三步核查流程图组件 - 紧凑优雅设计"""

    # 步骤状态
    STATUS_PENDING = "pending"   # 等待中
    STATUS_RUNNING = "running"   # 进行中
    STATUS_SUCCESS = "success"   # 完成
    STATUS_ERROR = "error"       # 错误

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(80)
        self.setMaximumHeight(80)
        self.steps = {
            1: {"name": "爬虫抓取", "status": self.STATUS_PENDING},
            2: {"name": "分析HTML", "status": self.STATUS_PENDING},
            3: {"name": "分析配置", "status": self.STATUS_PENDING},
            4: {"name": "智能比对", "status": self.STATUS_PENDING}
        }

    def set_step_status(self, step: int, status: str, is_cached: bool = False, model_name: str = ""):
        """设置步骤状态"""
        if step in self.steps:
            self.steps[step]["status"] = status
            self.steps[step]["is_cached"] = is_cached
            if model_name:
                self.steps[step]["model"] = model_name
            self.update()

    def reset(self):
        """重置所有步骤"""
        for step_id in self.steps:
            self.steps[step_id]["status"] = self.STATUS_PENDING
            self.steps[step_id]["is_cached"] = False
            if "model" in self.steps[step_id]:
                self.steps[step_id]["model"] = ""
        self.update()

    def paintEvent(self, event):
        """绘制流程图 - 紧凑优雅风格"""
        from PySide6.QtGui import QPainter
        from PySide6.QtCore import Qt

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        width = self.width()
        height = self.height()

        # 紧凑布局参数 - 4个步骤
        step_width = 130
        step_height = 50
        spacing = 40  # 箭头区域
        num_steps = 4
        total_width = num_steps * step_width + (num_steps - 1) * spacing
        start_x = (width - total_width) / 2
        y = (height - step_height) / 2

        # 先绘制连接箭头（在步骤下方）
        self._draw_connections(painter, start_x, y, step_width, step_height, spacing, num_steps)

        # 绘制四个步骤
        for i in range(1, num_steps + 1):
            x = start_x + (i - 1) * (step_width + spacing)
            self._draw_step_card(painter, x, y, step_width, step_height, i)

    def _draw_step_card(self, painter, x, y, width, height, step_num):
        """绘制单个步骤卡片 - 紧凑设计"""
        from PySide6.QtGui import QColor, QPen, QFont
        from PySide6.QtCore import QRectF, Qt

        step = self.steps[step_num]
        status = step["status"]
        is_cached = step.get("is_cached", False)

        # 获取当前应用的主题（通过检查窗口背景色）
        app = QApplication.instance()
        if app:
            palette = app.palette()
            window_color = palette.color(QPalette.Window)
            # 判断是否为浅色主题：如果窗口背景色较亮（R+G+B > 300）
            is_light_theme = (window_color.red() + window_color.green() + window_color.blue()) > 300
        else:
            is_light_theme = False

        # 配色方案 - 根据主题选择
        if is_light_theme:
            # 浅色主题配色
            if status == self.STATUS_PENDING:
                bg_color = QColor(240, 240, 240, 230)  # 浅灰背景
                border_color = QColor("#cccccc")         # 浅灰边框
                text_color = QColor("#333333")           # 深灰文字
                num_color = QColor("#666666")            # 中灰编号
            elif status == self.STATUS_RUNNING:
                bg_color = QColor(230, 230, 230, 230)  # 浅灰背景
                border_color = QColor("#ff9800")        # 橙色边框（保持不变）
                text_color = QColor("#000000")          # 黑色文字
                num_color = QColor("#ff9800")           # 橙色编号
            elif status == self.STATUS_SUCCESS:
                if is_cached:
                    bg_color = QColor(230, 245, 235, 230)  # 浅绿背景
                    border_color = QColor("#4caf50")        # 标准绿边框
                    text_color = QColor("#000000")          # 黑色文字
                    num_color = QColor("#4caf50")           # 绿色编号
                else:
                    bg_color = QColor(230, 245, 235, 230)  # 浅绿背景
                    border_color = QColor("#00e676")        # 亮绿边框
                    text_color = QColor("#000000")          # 黑色文字
                    num_color = QColor("#00e676")           # 亮绿色编号
            elif status == self.STATUS_ERROR:
                bg_color = QColor(245, 230, 230, 230)  # 浅红背景
                border_color = QColor("#f44336")        # 红色边框
                text_color = QColor("#000000")          # 黑色文字
                num_color = QColor("#f44336")           # 红色编号
            else:
                bg_color = QColor(240, 240, 240, 230)  # 浅灰背景
                border_color = QColor("#cccccc")         # 浅灰边框
                text_color = QColor("#333333")           # 深灰文字
                num_color = QColor("#666666")            # 中灰编号
        else:
            # 深色主题配色（保持原有逻辑）
            if status == self.STATUS_PENDING:
                bg_color = QColor(50, 50, 50, 200)  # 半透明深灰
                border_color = QColor("#555555")
                text_color = QColor("#aaaaaa")
                num_color = QColor("#666666")
            elif status == self.STATUS_RUNNING:
                bg_color = QColor(40, 40, 40, 230)
                border_color = QColor("#ff9800")  # 橙色
                text_color = QColor("#ffffff")
                num_color = QColor("#ff9800")
            elif status == self.STATUS_SUCCESS:
                if is_cached:
                    bg_color = QColor(20, 50, 30, 230)
                    border_color = QColor("#4caf50")  # 标准绿
                    text_color = QColor("#ffffff")
                    num_color = QColor("#4caf50")
                else:
                    bg_color = QColor(20, 50, 30, 230)
                    border_color = QColor("#00e676")  # 亮绿
                    text_color = QColor("#ffffff")
                    num_color = QColor("#00e676")
            elif status == self.STATUS_ERROR:
                bg_color = QColor(50, 20, 20, 230)
                border_color = QColor("#f44336")  # 红色
                text_color = QColor("#ffffff")
                num_color = QColor("#f44336")
            else:
                bg_color = QColor(50, 50, 50, 200)
                border_color = QColor("#555555")
                text_color = QColor("#aaaaaa")
                num_color = QColor("#666666")

        # 绘制卡片背景
        rect = QRectF(x, y, width, height)
        painter.setPen(QPen(border_color, 2))
        painter.setBrush(bg_color)
        painter.drawRoundedRect(rect, 6, 6)

        # 绘制编号（左侧小圆圈）
        circle_r = 12
        circle_x = x + 18
        circle_y = y + height / 2
        
        painter.setPen(QPen(num_color, 1.5))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(circle_x - circle_r, circle_y - circle_r, 2 * circle_r, 2 * circle_r)
        
        num_font = QFont("Arial", 10, QFont.Weight.Bold)
        painter.setFont(num_font)
        painter.setPen(num_color)
        num_rect = QRectF(circle_x - circle_r, circle_y - circle_r, 2 * circle_r, 2 * circle_r)
        painter.drawText(num_rect, Qt.AlignmentFlag.AlignCenter, str(step_num))

        # 绘制步骤名称（居中偏右）
        name_font = QFont("Microsoft YaHei", 11, QFont.Weight.Bold)
        painter.setFont(name_font)
        painter.setPen(text_color)
        name_rect = QRectF(x + 40, y + 8, width - 50, 20)
        painter.drawText(name_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, 
                        step["name"])

        # 绘制模型名称（小字，底部）
        model_name = step.get("model", "")
        if model_name:
            model_font = QFont("Consolas", 8)  # 增大字体 7->8
            painter.setFont(model_font)
            painter.setPen(QColor("#bbbbbb"))  # 更亮的颜色 #999999->#bbbbbb
            model_rect = QRectF(x + 40, y + 28, width - 50, 16)
            if len(model_name) > 18:
                model_name = model_name[:15] + "..."
            painter.drawText(model_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, 
                           model_name)

        # 状态图标（右上角小图标）
        if status == self.STATUS_RUNNING:
            icon = "●"
            icon_color = QColor("#ff9800")
        elif status == self.STATUS_SUCCESS:
            icon = "✓"
            icon_color = num_color
        elif status == self.STATUS_ERROR:
            icon = "✕"
            icon_color = QColor("#f44336")
        else:
            icon = ""
            icon_color = QColor("#666666")

        if icon:
            icon_font = QFont("Arial", 12, QFont.Weight.Bold)
            painter.setFont(icon_font)
            painter.setPen(icon_color)
            icon_rect = QRectF(x + width - 25, y + 5, 20, 20)
            painter.drawText(icon_rect, Qt.AlignmentFlag.AlignCenter, icon)

    def _draw_connections(self, painter, start_x, y, step_width, step_height, spacing, num_steps=4):
        """绘制步骤之间的连接箭头 - 简洁风格"""
        from PySide6.QtGui import QPen, QColor, QPolygonF
        from PySide6.QtCore import QPointF

        line_y = y + step_height / 2

        # 绘制 num_steps-1 个箭头
        for i in range(1, num_steps):
            x1 = start_x + i * step_width + (i - 1) * spacing + 5
            x2 = start_x + i * (step_width + spacing) - 5
            self._draw_arrow(painter, x1, line_y, x2, line_y, i)

    def _draw_arrow(self, painter, x1, y1, x2, y2, arrow_num):
        """绘制单个箭头 - 简洁风格"""
        from PySide6.QtGui import QPen, QColor, QPolygonF
        from PySide6.QtCore import QPointF

        # 判断是否激活 - 当前步骤成功则箭头激活
        is_active = False
        if arrow_num in self.steps and self.steps[arrow_num]["status"] == self.STATUS_SUCCESS:
            is_active = True

        # 颜色
        if is_active:
            color = QColor("#00e676")
            width = 2
        else:
            color = QColor("#555555")
            width = 1.5

        # 绘制线条
        painter.setPen(QPen(color, width))
        painter.drawLine(x1, y1, x2 - 8, y2)

        # 绘制箭头
        arrow_size = 6
        arrow = QPolygonF([
            QPointF(x2, y2),
            QPointF(x2 - arrow_size, y2 - arrow_size / 2),
            QPointF(x2 - arrow_size, y2 + arrow_size / 2)
        ])
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPolygon(arrow)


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

            self.init_ui()
            self.init_zhipu_ai()

            # 初始化服务端进程变量
            self.server_process = None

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
        self.server_status_label = QLabel("⚫ 未连接")
        self.server_status_label.setStyleSheet("font-size: 12px; padding: 2px 10px; color: orange; font-weight: bold;")
        self.statusBar.addPermanentWidget(self.server_status_label)

        # 添加手动连接服务器按钮
        self.connect_server_btn = QPushButton("🔌 连接服务器")
        self.connect_server_btn.setStyleSheet("font-size: 11px; padding: 3px 10px; background-color: #4CAF50; color: white; border: none; border-radius: 3px;")
        self.connect_server_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.connect_server_btn.clicked.connect(self.manual_check_server_connection)
        self.statusBar.addPermanentWidget(self.connect_server_btn)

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

        # 结果展示区域
        result_tabs = self.create_result_tabs()
        main_layout.addWidget(result_tabs, 1)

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
        toolbar.addSeparator()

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
        tools_menu = menubar.addMenu("🔧 工具")

        # 服务端配置
        server_config_action = tools_menu.addAction("🖥️ 服务端配置")
        server_config_action.setShortcut("Ctrl+S")
        server_config_action.triggered.connect(self.open_server_config)

        # OA配置
        oa_config_action = tools_menu.addAction("🔑 OA登录配置")
        oa_config_action.setShortcut("Ctrl+O")
        oa_config_action.triggered.connect(self.open_oa_config)

        tools_menu.addSeparator()

        # 爬虫任务管理
        task_manager_action = tools_menu.addAction("🕷️ 爬虫任务管理")
        task_manager_action.setShortcut("Ctrl+T")
        task_manager_action.triggered.connect(self.open_crawler_task_manager)

        tools_menu.addSeparator()

        # 模型配置管理 (新功能)
        model_manager_action = tools_menu.addAction("🔧 模型配置管理")
        model_manager_action.setShortcut("Ctrl+Shift+M")
        model_manager_action.triggered.connect(self.open_model_manager)

        # AI 模型选择
        ai_model_config_action = tools_menu.addAction("🎯 AI 模型选择")
        ai_model_config_action.setShortcut("Ctrl+M")
        ai_model_config_action.triggered.connect(self.open_ai_model_config)

        # 分隔符
        tools_menu.addSeparator()

        # AI 配置
        ai_config_action = tools_menu.addAction("🤖 AI 配置")
        ai_config_action.setShortcut("Ctrl+A")
        ai_config_action.triggered.connect(self.open_ai_config)

        # 提示词编辑器
        prompt_editor_action = tools_menu.addAction("📝 提示词编辑器")
        prompt_editor_action.setShortcut("Ctrl+P")
        prompt_editor_action.triggered.connect(self.open_prompt_editor)

        # 分隔符
        tools_menu.addSeparator()

        # 退出
        exit_action = tools_menu.addAction("🚪 退出")
        exit_action.setShortcut("Ctrl+Q")
        exit_action.triggered.connect(self.close)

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
            self.append_log("✅ 服务端配置已更新")
            # 更新状态栏显示
            self.config_info_label.setText(
                f"📡 {self.config_manager.get_server_base_url()} | "
                f"🤖 {self.config_manager.get_zhipu_model()} | "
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
        """创建配置输入区域、浏览器预览和终端窗口"""
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # 创建标签页用于切换配置输入、浏览器预览和终端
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
        # 根据主题设置背景色
        self.update_log_text_style()
        tabs.addTab(self.log_text, "📝 日志")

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

                # 从订单信息中提取产品序号和名称，显示选择对话框
                self.show_product_selection_dialog(extracted_info)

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

        # 启动核查工作线程（传递完整参数）
        self.verification_thread = VerificationWorkerThread(
            self.zhipu_ai,
            self.order_html_content,
            self.config_text.toPlainText(),
            user_serial,
            user_name,
            prompts,
            config=self.config_manager.config,
            force_refresh=self.force_refresh_checkbox.isChecked()
        )
        self.verification_thread.log_signal.connect(self.append_log)
        self.verification_thread.progress_signal.connect(self.on_verification_progress)
        self.verification_thread.finished_signal.connect(self.on_verification_finished)
        self.verification_thread.order_extracted_signal.connect(self.on_order_info_extracted)
        self.verification_thread.config_extracted_signal.connect(self.on_config_info_extracted)
        self.verification_thread.step_status_signal.connect(self.on_step_status_changed)
        self.verification_thread.start()

    def set_stop_buttons_enabled(self, enabled: bool):
        """统一设置停止按钮的启用/禁用状态"""
        self.stop_verify_button.setEnabled(enabled)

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
            self.stop_verify_button.setEnabled(False)
            self.verify_button.setEnabled(True)
            self.crawl_button.setEnabled(True)
            self.step1_button.setEnabled(True)
            self.step2_button.setEnabled(True)
            self.step3_button.setEnabled(True)
            self.reset_button.setEnabled(True)
            self.progress_bar.setVisible(False)
            self.status_label.setText("操作已停止")
            self.append_log("✅ 所有操作已停止")

    def on_step_status_changed(self, step_id: int, status: str, is_cached: bool, model_name: str = ""):
        """步骤状态改变回调"""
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
            self.set_stop_buttons_enabled(False)  # 禁用停止按钮
            self.reset_button.setEnabled(True)
            self.progress_bar.setVisible(False)

            if success:
                # 步骤 3 的状态更新现在由 on_step_status_changed 统一处理
                self.verification_result = result
                try:
                    # 定义核查结果的字段顺序（使用固定顺序列表，确保按1-11的数字顺序）
                    VERIFICATION_ORDER = [
                        "1.序号", "2.产品名称",
                        "3.产品硬件信息", "4.产品软件信息",
                        "5.版本信息", "6.厂商代码",
                        "7.芯片代码", "8.网省信息",
                        "9.备注", "10.总体结论", "11.不匹配项"
                    ]
                    
                    # 创建有序数据（严格按照 VERIFICATION_ORDER 的顺序）
                    ordered_result = OrderedDict()
                    for key in VERIFICATION_ORDER:
                        if key in result:
                            ordered_result[key] = result[key]
                    
                    # 添加任何其他未在顺序列表中的字段（按原始顺序追加到最后）
                    for key in result.keys():
                        if key not in ordered_result:
                            ordered_result[key] = result[key]
                    
                    # 使用 order_keys 参数传递固定顺序，避免内部重新排序
                    formatted_result = self.format_dict_to_string(
                        ordered_result, 
                        order_keys=VERIFICATION_ORDER if all(k in result for k in VERIFICATION_ORDER) else None
                    )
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
                
                # 显示核查结果通知弹窗
                try:
                    self.show_verification_result_dialog(result)
                except Exception as dialog_err:
                    self.append_log(f"⚠️ 显示结果弹窗失败: {dialog_err}")
                    import traceback
                    traceback.print_exc()
                    # 如果弹窗失败，使用传统消息框
                    QMessageBox.information(self, "成功", f"✅ {message}")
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
            self.stop_verify_button.setEnabled(False)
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

        # 判断结论类型
        conclusion_lower = conclusion_str.lower()
        if any(keyword in conclusion_lower for keyword in ["通过", "成功", "匹配", "正确", "ok", "pass"]):
            # 通过 - 透明背景，绿色文字
            self.overall_conclusion_label.setText(f"✅ 核查通过: {conclusion_str}")
            self.overall_conclusion_label.setStyleSheet(
                "QLabel { padding: 8px; border-radius: 6px; color: #28a745; }"
            )
        elif any(keyword in conclusion_lower for keyword in ["失败", "错误", "不匹配", "异常", "fail", "error"]):
            # 失败 - 透明背景，红色文字
            self.overall_conclusion_label.setText(f"❌ 核查失败: {conclusion_str}")
            self.overall_conclusion_label.setStyleSheet(
                "QLabel { padding: 8px; border-radius: 6px; color: #dc3545; }"
            )
        else:
            # 其他结论（警告/部分匹配等）- 透明背景
            self.overall_conclusion_label.setText(f"⚠️ {conclusion_str}")
            self.overall_conclusion_label.setStyleSheet(
                "QLabel { padding: 8px; border-radius: 6px; color: #856404; }"
            )
    
    def show_verification_result_dialog(self, result: dict):
        """显示核查结果通知弹窗"""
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
        dialog.exec()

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
            self.crawl_time_label.setText("爬虫耗时：-- 秒")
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
        self.stop_verify_button.setEnabled(True)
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
        self.stop_verify_button.setEnabled(True)
        self.reset_button.setEnabled(False)

        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(10)
        self.status_label.setText("正在执行步骤2: 提取配置信息...")

        # 获取用户输入的产品序号和名称
        user_serial = self.product_serial.text().strip()
        user_name = self.product_name.text().strip()

        # 创建单步骤线程 - 仅执行步骤2
        from single_step_thread import SingleStep2Thread

        self.single_step_thread = SingleStep2Thread(
            self.zhipu_ai,
            self.config_text.toPlainText(),
            self.config_manager.get_config_prompt(),
            self.config_manager.config,
            user_serial,
            user_name,
            force_refresh=self.force_refresh_checkbox.isChecked()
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
        self.stop_verify_button.setEnabled(True)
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
            self.stop_verify_button.setEnabled(False)
            self.reset_button.setEnabled(True)
            self.progress_bar.setVisible(False)

            if success and result:
                # 调试日志
                self.append_log(f"🔍 [DEBUG] result keys: {list(result.keys())}")

                # 检查是否有多产品
                if '_all_products' in result and '_multi_product_count' in result:
                    multi_count = result['_multi_product_count']
                    all_products = result['_all_products']
                    self.append_log(f"⚠️ 检测到 {multi_count} 个产品，准备显示选择对话框")
                    self.append_log(f"🔍 [DEBUG] all_products 类型: {type(all_products)}")
                    self.append_log(f"🔍 [DEBUG] all_products 长度: {len(all_products)}")

                    try:
                        # 显示多产品选择对话框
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
                        self.append_log(f"❌ [ERROR] 多产品对话框异常: {e}")
                        self.append_log(f"❌ [ERROR] 异常堆栈:\n{traceback.format_exc()}")
                        raise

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
            self.stop_verify_button.setEnabled(False)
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
            self.stop_verify_button.setEnabled(False)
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


if __name__ == "__main__":
    main()
