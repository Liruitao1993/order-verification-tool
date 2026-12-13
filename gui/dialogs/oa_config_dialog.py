# -*- coding: utf-8 -*-
"""OA 登录配置对话框"""

from PySide6.QtWidgets import (
    QCheckBox, QDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout,
)
from PySide6.QtCore import Qt

class OAConfigDialog(QDialog):
    """OA登录配置对话框"""

    def __init__(self, config_manager, parent=None):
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
