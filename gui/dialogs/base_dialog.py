# -*- coding: utf-8 -*-
"""
对话框基类
提供通用的对话框功能
"""

from PySide6.QtWidgets import QDialog, QPushButton, QHBoxLayout


class BaseDialog(QDialog):
    """对话框基类"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setup_ui()

    def setup_ui(self):
        """设置UI布局，子类可重写"""
        pass

    def create_button_box(self, save_action=None, cancel_action=None):
        """创建标准的按钮布局"""
        button_layout = QHBoxLayout()
        button_layout.addStretch()

        if save_action:
            save_button = QPushButton("保存")
            save_button.setMinimumWidth(100)
            save_button.clicked.connect(save_action)
            button_layout.addWidget(save_button)

        cancel_button = QPushButton("取消")
        cancel_button.setMinimumWidth(100)
        cancel_button.clicked.connect(self.reject)
        button_layout.addWidget(cancel_button)

        return button_layout
