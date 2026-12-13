# -*- coding: utf-8 -*-
"""三步提示词编辑器"""

from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QTabWidget, QTextEdit, QVBoxLayout,
)
from PySide6.QtGui import QFont
from PySide6.QtCore import Qt

class PromptEditorDialog(QDialog):
    """提示词编辑器对话框"""

    def __init__(self, config_manager, parent=None):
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

        # 撤销未保存的修改（重新从 config.ini 读回当前生效的提示词）
        reset_button = QPushButton("↩️ 撤销未保存修改")
        reset_button.setToolTip("放弃本次改动，重新读回 config.ini 里当前生效的提示词")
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
        """撤销未保存的修改：重新读回 config.ini 里当前生效的提示词"""
        reply = QMessageBox.question(
            self,
            "确认撤销",
            "确定放弃本次编辑，重新读回已保存的提示词吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.load_prompts()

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
