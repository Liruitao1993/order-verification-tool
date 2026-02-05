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
    QGridLayout, QFrame, QDialog, QMenuBar, QComboBox
)
from PySide6.QtCore import Qt, QThread, Signal, QTimer, QTime, QSize, QUrl
from PySide6.QtGui import QFont, QIcon, QPalette, QColor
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
    """三步核查流程图组件"""

    # 步骤状态
    STATUS_PENDING = "pending"   # 等待中
    STATUS_RUNNING = "running"   # 进行中
    STATUS_SUCCESS = "success"   # 完成
    STATUS_ERROR = "error"       # 错误

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(120)  # 增加高度 (100 -> 120) 以完整显示模型名称
        self.steps = {
            1: {"name": "分析HTML", "status": self.STATUS_PENDING},
            2: {"name": "分析配置", "status": self.STATUS_PENDING},
            3: {"name": "智能比对", "status": self.STATUS_PENDING}
        }
        self.current_step = 0
        self.animation_offset = 0  # 箭头动画偏移量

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
        self.current_step = 0
        self.update()

    def paintEvent(self, event):
        """绘制流程图"""
        from PySide6.QtGui import QPainter
        from PySide6.QtCore import Qt

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        width = self.width()
        height = self.height()

        # 不绘制背景，使用父控件背景（透明）
        # 计算步骤位置 - 使用更小的圆形（缩小40%），增加左右边距
        circle_radius = 17  # 圆的半径
        margin_x = 30  # 左右边距
        spacing = (width - 2 * margin_x - 6 * circle_radius) / 4
        y = height / 2 - 15  # 进一步上移圆形 (10 -> 15)，留出下方两行文字的空间

        # 绘制连接箭头
        self._draw_arrows(painter, width, height, circle_radius, spacing)

        # 绘制三个步骤（圆形）- 加上左边距
        for i in range(1, 4):
            x = margin_x + spacing + (i - 1) * (2 * circle_radius + spacing) + circle_radius
            self._draw_step_circle(painter, x, y, circle_radius, i)

    def _draw_step_circle(self, painter, cx, cy, radius, step_num):
        """绘制单个步骤（圆形）"""
        from PySide6.QtGui import QColor, QPen, QFont
        from PySide6.QtCore import QRectF, Qt

        step = self.steps[step_num]
        status = step["status"]

        # 根据状态和缓存情况确定颜色
        is_cached = step.get("is_cached", False)
        
        if status == self.STATUS_PENDING:
            bg_color = QColor("#6c757d")  # 灰色
            border_color = QColor("#495057")
        elif status == self.STATUS_RUNNING:
            bg_color = QColor("#ffc107")  # 黄色
            border_color = QColor("#d39e00")
        elif status == self.STATUS_SUCCESS:
            # 成功状态统一使用绿色，但区分实时和缓存
            if is_cached:
                bg_color = QColor("#28a745")  # 深绿色 (已缓存)
                border_color = QColor("#1e7e34")
            else:
                bg_color = QColor("#2ecc71")  # 翠绿色 (实时调用成功)
                border_color = QColor("#27ae60")
        elif status == self.STATUS_ERROR:
            bg_color = QColor("#dc3545")  # 红色
            border_color = QColor("#bd2130")
        else:
            bg_color = QColor("#6c757d")
            border_color = QColor("#495057")

        # 编号使用白色
        text_color = QColor("#ffffff")

        # 根据状态确定图标
        if status == self.STATUS_PENDING:
            icon = ""
        elif status == self.STATUS_RUNNING:
            icon = "⚡"
        elif status == self.STATUS_SUCCESS:
            icon = "✅"
        elif status == self.STATUS_ERROR:
            icon = "❌"
        else:
            icon = ""

        # 绘制圆形背景（边框缩小40%）
        painter.setPen(QPen(border_color, 1.5))
        painter.setBrush(bg_color)
        painter.drawEllipse(cx - radius, cy - radius, 2 * radius, 2 * radius)

        # 绘制步骤编号（在中心）- 缩小字体40%
        num_font = QFont("Arial", 10, QFont.Weight.Bold)  # 16 -> 10
        painter.setFont(num_font)
        painter.setPen(text_color)

        # 绘制编号
        num_rect = QRectF(cx - radius, cy - radius, 2 * radius, 2 * radius)
        painter.drawText(num_rect, Qt.AlignmentFlag.AlignCenter, str(step_num))

        # 绘制步骤名称（在圆下方）
        name_font = QFont("Microsoft YaHei", 8, QFont.Weight.Bold)
        painter.setFont(name_font)
        name_color = QColor("#28a745")  # 绿色
        painter.setPen(name_color)
        # 增加文字矩形的宽度和高度，确保文字完整显示
        name_rect = QRectF(cx - radius - 20, cy + radius + 2, 2 * radius + 40, 20)
        painter.drawText(name_rect, Qt.AlignmentFlag.AlignCenter, step["name"])

        # 绘制模型名称 (在步骤名称下方)
        model_name = step.get("model", "")
        if model_name:
            model_font = QFont("Consolas", 7)
            painter.setFont(model_font)
            painter.setPen(QColor("#666666"))  # 稍深的灰色
            model_rect = QRectF(cx - radius - 30, cy + radius + 18, 2 * radius + 60, 20)
            painter.drawText(model_rect, Qt.AlignmentFlag.AlignCenter, model_name)

        # 如果是运行状态，在顶部绘制图标
        if status == self.STATUS_RUNNING:
            icon_font = QFont("Segoe UI Emoji", 8)  # 12 -> 8
            painter.setFont(icon_font)
            painter.setPen(text_color)
            icon_rect = QRectF(cx - 8, cy - radius - 12, 16, 12)  # 调整位置
            painter.drawText(icon_rect, Qt.AlignmentFlag.AlignCenter, icon)

    def _draw_arrows(self, painter, width, height, circle_radius, spacing):
        """绘制连接箭头（圆形之间的箭头）"""
        from PySide6.QtGui import QPainterPath, QPen, QColor
        from PySide6.QtCore import Qt

        margin_x = 30  # 左右边距
        arrow_y = height / 2

        # 箭头1: 圆1 -> 圆2
        x1 = margin_x + spacing + circle_radius * 2 + 5
        x2 = margin_x + spacing * 2 + circle_radius * 2 - 5
        self._draw_arrow(painter, x1, arrow_y, x2, arrow_y, 1)

        # 箭头2: 圆2 -> 圆3
        x1 = margin_x + spacing * 2 + circle_radius * 4 + 5
        x2 = margin_x + spacing * 3 + circle_radius * 4 - 5
        self._draw_arrow(painter, x1, arrow_y, x2, arrow_y, 2)

    def _draw_arrow(self, painter, x1, y1, x2, y2, arrow_num):
        """绘制单个箭头"""
        from PySide6.QtGui import QPainterPath, QPen, QColor, QPolygonF
        from PySide6.QtCore import QPointF, Qt

        # 检查箭头是否应该高亮
        is_active = False
        if arrow_num == 1 and self.steps[1]["status"] in [self.STATUS_RUNNING, self.STATUS_SUCCESS]:
            if self.steps[2]["status"] == self.STATUS_PENDING:
                is_active = True
        elif arrow_num == 2 and self.steps[2]["status"] in [self.STATUS_RUNNING, self.STATUS_SUCCESS]:
            if self.steps[3]["status"] == self.STATUS_PENDING:
                is_active = True

        # 箭头颜色
        if is_active:
            arrow_color = QColor("#ffc107")
            arrow_width = 3
        else:
            arrow_color = QColor("#dee2e6")
            arrow_width = 2

        # 创建路径
        path = QPainterPath()

        # 线条
        path.moveTo(x1, y1)
        path.lineTo(x2 - 10, y1)

        # 箭头头部
        arrow_head = QPolygonF([
            QPointF(x2, y1),
            QPointF(x2 - 10, y1 - 5),
            QPointF(x2 - 10, y1 + 5)
        ])
        path.addPolygon(arrow_head)

        # 绘制
        painter.setPen(QPen(arrow_color, arrow_width))
        painter.setBrush(arrow_color)
        painter.drawPath(path)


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

        # 三步核查流程图
        self.step_flow_widget = StepFlowWidget()
        self.step_flow_widget.setMinimumHeight(70)
        self.step_flow_widget.setMaximumHeight(70)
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

    def create_menu_bar(self):
        """创建菜单栏"""
        menubar = self.menuBar()

        # 工具菜单
        tools_menu = menubar.addMenu("🔧 工具")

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

        # 重置流程图状态
        self.step_flow_widget.reset()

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
        """订单信息提取完成"""
        try:
            self.order_info = order_info
            # 显示提取的订单信息
            formatted = self.format_dict_to_string(order_info)
            self.order_info_text.setPlainText(formatted)
            self.append_log(f"✅ 订单信息提取完成: {len(order_info)} 个字段")

            # 状态更新现在由 on_step_status_changed 处理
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
            self.stop_verify_button.setEnabled(False)  # 禁用停止按钮
            self.reset_button.setEnabled(True)
            self.progress_bar.setVisible(False)

            if success:
                # 步骤 3 的状态更新现在由 on_step_status_changed 统一处理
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
        """更新总体结论显示"""
        if not result:
            # 未知结论 - 透明背景
            self.overall_conclusion_label.setText("❓ 未知结论")
            self.overall_conclusion_label.setStyleSheet(
                "QLabel { padding: 8px; border-radius: 6px; color: #856404; }"
            )
            return

        conclusion = result.get("总体结论", "")

        if not conclusion:
            # 未找到总体结论 - 透明背景
            self.overall_conclusion_label.setText("❓ 未找到结论")
            self.overall_conclusion_label.setStyleSheet(
                "QLabel { padding: 8px; border-radius: 6px; color: #856404; }"
            )
            return

        # 判断结论类型
        conclusion_lower = conclusion.lower()
        if any(keyword in conclusion_lower for keyword in ["通过", "成功", "匹配", "正确", "ok", "pass"]):
            # 通过 - 透明背景，绿色文字
            self.overall_conclusion_label.setText(f"✅ 核查通过 {conclusion}")
            self.overall_conclusion_label.setStyleSheet(
                "QLabel { padding: 8px; border-radius: 6px; color: #28a745; }"
            )
        elif any(keyword in conclusion_lower for keyword in ["失败", "错误", "不匹配", "异常", "fail", "error"]):
            # 失败 - 透明背景，红色文字
            self.overall_conclusion_label.setText(f"❌ 核查失败 {conclusion}")
            self.overall_conclusion_label.setStyleSheet(
                "QLabel { padding: 8px; border-radius: 6px; color: #dc3545; }"
            )
        else:
            # 其他结论（警告/部分匹配等）- 透明背景
            self.overall_conclusion_label.setText(f"⚠️ {conclusion}")
            self.overall_conclusion_label.setStyleSheet(
                "QLabel { padding: 8px; border-radius: 6px; color: #856404; }"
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
                self.order_info = result
                # 显示提取的订单信息
                formatted = self.format_dict_to_string(result)
                self.order_info_text.setPlainText(formatted)
                self.append_log(f"✅ 步骤1完成，提取到 {len(result)} 个字段")
                QMessageBox.information(self, "成功", "步骤1完成: 订单信息提取成功！")
            else:
                self.append_log(f"❌ 步骤1失败: {message}")
                QMessageBox.critical(self, "失败", f"步骤1失败: {message}")

            self.status_label.setText(message)
        except Exception as e:
            self.append_log(f"❌ 处理步骤1结果时发生错误: {e}")
            import traceback
            traceback.print_exc()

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
                # 显示提取的配置信息
                formatted = self.format_dict_to_string(result)
                self.config_info_text.setPlainText(formatted)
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
                # 显示核查结果
                formatted = self.format_dict_to_string(result)
                self.verification_result_text.setPlainText(formatted)
                self.append_log(f"✅ 步骤3完成: 核查比对成功")

                # 更新总体结论显示
                self.update_overall_conclusion(result)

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
