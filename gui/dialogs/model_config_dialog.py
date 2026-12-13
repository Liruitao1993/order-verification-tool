# -*- coding: utf-8 -*-
"""模型配置管理对话框"""

from PySide6.QtWidgets import (
    QComboBox, QDialog, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)
from PySide6.QtCore import Qt

import logging

from model_config_manager import ModelConfigManager

logger = logging.getLogger("GUI_ModelConfigDialog")

class AIModelConfigDialog(QDialog):
    """AI 模型配置对话框 - 支持动态加载已配置的模型列表"""

    def __init__(self, config_manager, parent=None):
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
