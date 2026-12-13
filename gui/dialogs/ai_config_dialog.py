# -*- coding: utf-8 -*-
"""AI 配置对话框（API Key / 模型 / 重试）"""

from PySide6.QtWidgets import (
    QDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)
from PySide6.QtGui import QFont
from PySide6.QtCore import Qt

class AIConfigDialog(QDialog):
    """AI 配置对话框"""

    def __init__(self, config_manager, parent=None):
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
