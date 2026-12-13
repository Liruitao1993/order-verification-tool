# -*- coding: utf-8 -*-
"""服务端配置对话框（exe 路径 / 自动启动）"""

import os
import sys

from PySide6.QtWidgets import (
    QCheckBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout,
)
from PySide6.QtCore import Qt


class ServerConfigDialog(QDialog):
    """服务端配置对话框 - 配置服务端路径和自动启动选项"""

    def __init__(self, config_manager, parent=None):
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
