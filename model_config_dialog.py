#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
模型配置对话框 - 类似CherryStudio的模型管理界面
功能：添加、编辑、删除、测试模型配置
"""

import os
from typing import Optional
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QLineEdit, QPushButton, QComboBox, QTableWidget,
    QTableWidgetItem, QHeaderView, QMessageBox, QCheckBox,
    QGroupBox, QFileDialog, QProgressBar, QStatusBar, QWidget,
    QAbstractItemView, QFrame, QApplication
)
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QFont

from model_config_manager import ModelConfig, ModelConfigManager
from universal_ai_client import UniversalAIClient


class TestConnectionThread(QThread):
    """测试连接的工作线程"""
    log_signal = Signal(str)
    progress_signal = Signal(int, str)
    finished_signal = Signal(bool, str, float)  # 成功, 消息, 响应时间

    def __init__(self, model_config: ModelConfig):
        super().__init__()
        self.model_config = model_config

    def run(self):
        """执行连接测试"""
        try:
            self.log_signal.emit(f"正在测试 {self.model_config.name} 的连接...")
            self.progress_signal.emit(10, "初始化客户端...")

            # 创建通用AI客户端
            client = UniversalAIClient(
                api_key=self.model_config.api_key,
                base_url=self.model_config.base_url,
                model=self.model_config.model,
                timeout=30
            )

            self.progress_signal.emit(30, "发送测试请求...")

            # 测试连接（跟随「关闭思考链」开关，避免测试本身被推理预算拖死）
            extra = {}
            if str(getattr(self.model_config, 'thinking', '')).lower() == 'disabled':
                extra['thinking'] = {'type': 'disabled'}
            result = client.test_connection(**extra)

            if result["success"]:
                self.progress_signal.emit(100, "连接成功")
                response_time = result.get("response_time", 0)
                self.finished_signal.emit(
                    True,
                    f"连接成功！\n响应: {result.get('response', '')[:100]}",
                    response_time
                )
            else:
                self.progress_signal.emit(100, "连接失败")
                self.finished_signal.emit(False, result.get("message", "未知错误"), 0)

        except Exception as e:
            self.progress_signal.emit(100, "测试异常")
            self.finished_signal.emit(False, f"测试异常: {str(e)}", 0)


class ModelConfigDialog(QDialog):
    """
    模型配置对话框 - 主界面

    类似CherryStudio的模型管理页面：
    - 左侧：模型列表
    - 右侧：配置详情和操作
    - 顶部：工具栏
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("模型配置管理")
        self.setMinimumSize(1200, 700)

        self.model_manager = ModelConfigManager()
        self.current_model_id = None
        self.test_thread = None

        self.setup_ui()
        self.load_models_to_table()

    def setup_ui(self):
        """设置UI布局"""
        layout = QVBoxLayout(self)

        # ========== 顶部：标题和说明 ==========
        title_widget = self.create_title_section()
        layout.addWidget(title_widget)

        # ========== 中间：左右分栏布局 ==========
        content_widget = QWidget()
        content_layout = QHBoxLayout(content_widget)
        content_layout.setContentsMargins(0, 0, 0, 0)

        # 左侧：模型列表
        left_panel = self.create_left_panel()
        content_layout.addWidget(left_panel, 1)

        # 右侧：配置详情
        right_panel = self.create_right_panel()
        content_layout.addWidget(right_panel, 2)

        layout.addWidget(content_widget, 1)

        # ========== 底部：按钮区 ==========
        button_layout = QHBoxLayout()
        button_layout.addStretch()

        close_button = QPushButton("关闭")
        close_button.setMinimumWidth(100)
        close_button.clicked.connect(self.accept)
        button_layout.addWidget(close_button)

        layout.addLayout(button_layout)

    def create_title_section(self) -> QWidget:
        """创建标题区域"""
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(10, 10, 10, 10)

        # 标题
        title = QLabel("🤖 模型配置管理")
        title_font = QFont()
        title_font.setPointSize(16)
        title_font.setBold(True)
        title.setFont(title_font)
        layout.addWidget(title)

        # 说明
        desc = QLabel(
            "配置和管理您的AI模型。支持OpenAI兼容格式的所有API提供商。"
        )
        desc.setStyleSheet("color: #666; font-size: 11px;")
        layout.addWidget(desc)

        return widget

    def create_left_panel(self) -> QWidget:
        """创建左侧面板：模型列表"""
        group = QGroupBox("已配置的模型")
        layout = QVBoxLayout(group)

        # 工具栏
        toolbar_layout = QHBoxLayout()

        add_button = QPushButton("➕ 添加")
        add_button.clicked.connect(self.on_add_model)
        toolbar_layout.addWidget(add_button)

        delete_button = QPushButton("🗑️ 删除")
        delete_button.clicked.connect(self.on_delete_model)
        toolbar_layout.addWidget(delete_button)

        refresh_button = QPushButton("🔄 刷新")
        refresh_button.clicked.connect(self.load_models_to_table)
        toolbar_layout.addWidget(refresh_button)

        fetch_button = QPushButton("🌐 获取模型列表")
        fetch_button.setToolTip("按当前表单里的 base_url / API Key 拉取供应商的模型列表，可批量加入")
        fetch_button.clicked.connect(self.on_fetch_models)
        toolbar_layout.addWidget(fetch_button)

        toolbar_layout.addStretch()

        layout.addLayout(toolbar_layout)

        # 模型列表表格
        self.model_table = QTableWidget()
        self.model_table.setColumnCount(5)
        self.model_table.setHorizontalHeaderLabels(["名称", "提供商", "模型ID", "上下文", "状态"])

        # 设置表格属性
        self.model_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.model_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.model_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.model_table.horizontalHeader().setStretchLastSection(True)
        self.model_table.verticalHeader().setVisible(False)

        # 设置列宽
        header = self.model_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)

        # 连接选择事件
        self.model_table.itemSelectionChanged.connect(self.on_model_selected)

        layout.addWidget(self.model_table)

        # 统计信息
        self.stats_label = QLabel("总计: 0 个模型")
        self.stats_label.setStyleSheet("color: #666; font-size: 10px;")
        layout.addWidget(self.stats_label)

        return group

    def create_right_panel(self) -> QWidget:
        """创建右侧面板：配置详情"""
        group = QGroupBox("模型配置详情")
        layout = QVBoxLayout(group)

        # 基本信息表单
        form_layout = QGridLayout()
        form_layout.setSpacing(10)

        # 模型名称
        form_layout.addWidget(QLabel("模型名称*:"), 0, 0)
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("如: 智谱GLM-4 Flash")
        form_layout.addWidget(self.name_input, 0, 1)

        # 提供商
        form_layout.addWidget(QLabel("提供商*:"), 1, 0)
        self.provider_combo = QComboBox()
        self.provider_combo.setEditable(True)
        self.provider_combo.addItems([
            "智谱AI", "OpenAI", "DeepSeek", "百川智能",
            "月之暗面", "通义千问", "自定义"
        ])
        self.provider_combo.currentTextChanged.connect(self.on_provider_changed)
        form_layout.addWidget(self.provider_combo, 1, 1)

        # API Key
        form_layout.addWidget(QLabel("API Key*:"), 2, 0)
        api_key_widget = QWidget()
        api_key_layout = QHBoxLayout(api_key_widget)
        api_key_layout.setContentsMargins(0, 0, 0, 0)

        self.api_key_input = QLineEdit()
        self.api_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_input.setPlaceholderText("输入API密钥")
        api_key_layout.addWidget(self.api_key_input, 1)

        self.toggle_api_key_btn = QPushButton("👁️")
        self.toggle_api_key_btn.setFixedWidth(40)
        self.toggle_api_key_btn.clicked.connect(self.toggle_api_key_visibility)
        api_key_layout.addWidget(self.toggle_api_key_btn)

        form_layout.addWidget(api_key_widget, 2, 1)

        # API Base URL
        form_layout.addWidget(QLabel("API Base URL*:"), 3, 0)
        self.base_url_input = QLineEdit()
        self.base_url_input.setPlaceholderText("如: https://open.bigmodel.cn/api/paas/v4")
        form_layout.addWidget(self.base_url_input, 3, 1)

        # Model ID
        form_layout.addWidget(QLabel("Model ID*:"), 4, 0)
        model_id_widget = QWidget()
        model_id_layout = QHBoxLayout(model_id_widget)
        model_id_layout.setContentsMargins(0, 0, 0, 0)

        self.model_id_input = QLineEdit()
        self.model_id_input.setPlaceholderText("如: glm-4-flash")
        model_id_layout.addWidget(self.model_id_input, 1)

        # 快速选择按钮
        quick_select_btn = QPushButton("📋")
        quick_select_btn.setFixedWidth(40)
        quick_select_btn.setToolTip("快速选择常用模型")
        quick_select_btn.clicked.connect(self.show_quick_model_select)
        model_id_layout.addWidget(quick_select_btn)

        form_layout.addWidget(model_id_widget, 4, 1)

        # 启用开关
        self.enabled_checkbox = QCheckBox("启用此模型")
        self.enabled_checkbox.setChecked(True)
        form_layout.addWidget(self.enabled_checkbox, 5, 0, 1, 2)

        # 思考链开关（推理模型专用）
        self.thinking_checkbox = QCheckBox("关闭思考链（推理模型提速、输出更稳定）")
        self.thinking_checkbox.setToolTip(
            "勾选后请求会带上 thinking={\"type\": \"disabled\"}。\n"
            "推理模型的思维链会占用输出预算，关掉可显著提速并避免「正文为空」；\n"
            "部分渠道不支持该参数，勾选后无变化就改回不勾。"
        )
        form_layout.addWidget(self.thinking_checkbox, 6, 0, 1, 2)

        layout.addLayout(form_layout)

        # 分隔线
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setFrameShadow(QFrame.Sunken)
        layout.addWidget(line)

        # 测试连接区域
        test_group = QGroupBox("连接测试")
        test_layout = QVBoxLayout(test_group)

        self.test_progress_bar = QProgressBar()
        self.test_progress_bar.setVisible(False)
        test_layout.addWidget(self.test_progress_bar)

        self.test_status_label = QLabel("点击下方按钮测试连接")
        self.test_status_label.setStyleSheet("color: #666; font-size: 11px;")
        test_layout.addWidget(self.test_status_label)

        test_button_layout = QHBoxLayout()

        self.test_button = QPushButton("🔍 测试连接")
        self.test_button.setMinimumWidth(120)
        self.test_button.clicked.connect(self.on_test_connection)
        test_button_layout.addWidget(self.test_button)

        test_button_layout.addStretch()

        test_layout.addLayout(test_button_layout)
        layout.addWidget(test_group)

        # 保存按钮
        save_button_layout = QHBoxLayout()
        save_button_layout.addStretch()

        self.save_button = QPushButton("💾 保存配置")
        self.save_button.setMinimumWidth(120)
        self.save_button.clicked.connect(self.on_save_model)
        save_button_layout.addWidget(self.save_button)

        layout.addLayout(save_button_layout)

        layout.addStretch()

        return group

    def load_models_to_table(self):
        """加载模型列表到表格"""
        try:
            self.model_table.setRowCount(0)

            models = self.model_manager.get_all_models()

            for model in models:
                row = self.model_table.rowCount()
                self.model_table.insertRow(row)

                # 名称
                self.model_table.setItem(row, 0, QTableWidgetItem(model.name))

                # 提供商
                self.model_table.setItem(row, 1, QTableWidgetItem(model.provider))

                # 模型ID
                self.model_table.setItem(row, 2, QTableWidgetItem(model.model))

                # 上下文（tokens）
                window = getattr(model, 'context_window', 0) or 0
                window_text = f"{window // 1024}K" if window else "未知"
                self.model_table.setItem(row, 3, QTableWidgetItem(window_text))

                # 状态
                status_text = "✅ 启用" if model.enabled else "❌ 禁用"
                status_item = QTableWidgetItem(status_text)
                if not model.enabled:
                    status_item.setForeground(Qt.GlobalColor.gray)
                self.model_table.setItem(row, 4, status_item)

            # 更新统计
            enabled_count = len(self.model_manager.get_enabled_models())
            self.stats_label.setText(f"总计: {len(models)} 个模型 ({enabled_count} 个启用)")

        except Exception as e:
            QMessageBox.critical(self, "错误", f"加载模型列表失败:\n{str(e)}")

    def on_model_selected(self):
        """模型选择事件"""
        try:
            selected_items = self.model_table.selectedItems()
            if not selected_items:
                return

            row = selected_items[0].row()
            model_name = self.model_table.item(row, 0).text()

            # 查找模型配置
            models = self.model_manager.get_all_models()
            selected_model = None
            for model in models:
                if model.name == model_name:
                    selected_model = model
                    break

            if selected_model:
                self.current_model_id = selected_model.id
                self.load_model_to_form(selected_model)

        except Exception as e:
            print(f"选择模型失败: {e}")

    def load_model_to_form(self, model: ModelConfig):
        """加载模型配置到表单"""
        self.name_input.setText(model.name)
        self.provider_combo.setCurrentText(model.provider)
        self.api_key_input.setText(model.api_key)
        self.base_url_input.setText(model.base_url)
        self.model_id_input.setText(model.model)
        self.enabled_checkbox.setChecked(model.enabled)
        self.thinking_checkbox.setChecked(str(getattr(model, 'thinking', '')).lower() == 'disabled')

    def on_provider_changed(self, provider: str):
        """提供商改变事件，自动填充API Base URL"""
        from universal_ai_client import UniversalAIClient

        providers = UniversalAIClient.get_default_providers()

        if provider in providers:
            provider_info = providers[provider]
            self.base_url_input.setText(provider_info["base_url"])

    def toggle_api_key_visibility(self):
        """切换API Key可见性"""
        if self.api_key_input.echoMode() == QLineEdit.EchoMode.Password:
            self.api_key_input.setEchoMode(QLineEdit.EchoMode.Normal)
            self.toggle_api_key_btn.setText("🙈")
        else:
            self.api_key_input.setEchoMode(QLineEdit.EchoMode.Password)
            self.toggle_api_key_btn.setText("👁️")

    def show_quick_model_select(self):
        """显示快速模型选择菜单"""
        from PySide6.QtWidgets import QMenu
        from PySide6.QtCore import QPoint
        from universal_ai_client import UniversalAIClient

        menu = QMenu(self)

        current_provider = self.provider_combo.currentText()
        providers = UniversalAIClient.get_default_providers()

        if current_provider in providers:
            models = providers[current_provider]["models"]
            for model_info in models:
                action = menu.addAction(f"{model_info['name']} ({model_info['id']})")
                action.triggered.connect(
                    lambda checked, mid=model_info['id']: self.model_id_input.setText(mid)
                )

        # 显示菜单
        sender = self.sender()
        if sender:
            button_pos = sender.mapToGlobal(QPoint(0, sender.height()))
            menu.popup(button_pos)

    def on_fetch_models(self):
        """
        拉取供应商模型列表（GET {base_url}/models），勾选后批量加入配置。

        上下文大小：供应商返回里带 context_window/n_ctx 就用，否则按模型名推断
        （`guess_context_window`），推断不到记 0 显示「未知」。
        """
        from model_config_manager import fetch_provider_models, guess_context_window

        base_url = self.base_url_input.text().strip()
        api_key = self.api_key_input.text().strip()
        provider = self.provider_combo.currentText().strip()
        if not base_url:
            QMessageBox.warning(self, "提示", "先在右侧填好 base_url（如 https://ark.cn-beijing.volces.com/api/coding/v3）")
            return

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            result = fetch_provider_models(base_url, api_key)
        finally:
            QApplication.restoreOverrideCursor()

        if not result.get('ok'):
            QMessageBox.warning(self, "获取失败", f"拉取模型列表失败：\n{result.get('error')}")
            return

        models = result.get('models') or []
        if not models:
            QMessageBox.information(self, "提示", "供应商没有返回任何模型")
            return

        existing = {item.model for item in self.model_manager.get_all_models()}
        dialog = QDialog(self)
        dialog.setWindowTitle(f"供应商模型列表（{len(models)} 个）")
        dialog.resize(560, 460)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(f"来源：{base_url}\n勾选要加入的模型（已配置的会跳过）"))

        table = QTableWidget(len(models), 3)
        table.setHorizontalHeaderLabels(["加入", "模型 ID", "上下文"])
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        for row, item in enumerate(models):
            check = QTableWidgetItem()
            check.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            already = item['id'] in existing
            check.setCheckState(Qt.Unchecked if already else Qt.Checked)
            if already:
                check.setToolTip('已配置')
            table.setItem(row, 0, check)
            table.setItem(row, 1, QTableWidgetItem(item['id']))
            window = item.get('context_window') or 0
            table.setItem(row, 2, QTableWidgetItem(f"{window // 1024}K" if window else "未知"))
        layout.addWidget(table)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = QPushButton("取消")
        cancel.clicked.connect(dialog.reject)
        buttons.addWidget(cancel)
        ok = QPushButton("加入所选")
        ok.clicked.connect(dialog.accept)
        buttons.addWidget(ok)
        layout.addLayout(buttons)

        if dialog.exec() != QDialog.Accepted:
            return

        added = 0
        for row, item in enumerate(models):
            cell = table.item(row, 0)
            if not cell or cell.checkState() != Qt.Checked:
                continue
            if item['id'] in existing:
                continue
            window = item.get('context_window') or guess_context_window(item['id'])
            config = ModelConfig(
                id=self.model_manager.generate_model_id(),
                name=item['id'],
                provider=provider or '自定义',
                api_key=api_key,
                base_url=base_url,
                model=item['id'],
                enabled=True,
                context_window=window,
            )
            if self.model_manager.add_model(config):
                added += 1
                existing.add(item['id'])

        self.load_models_to_table()
        QMessageBox.information(self, "完成", f"已加入 {added} 个模型")

    def on_add_model(self):
        """添加新模型"""
        # 清空表单
        self.current_model_id = None
        self.name_input.clear()
        self.api_key_input.clear()
        self.base_url_input.clear()
        self.model_id_input.clear()
        self.enabled_checkbox.setChecked(True)
        self.thinking_checkbox.setChecked(False)

        # 取消表格选择
        self.model_table.clearSelection()

        QMessageBox.information(
            self,
            "提示",
            "请在右侧填写模型配置信息，然后点击「保存配置」"
        )

    def on_delete_model(self):
        """删除模型"""
        selected_items = self.model_table.selectedItems()
        if not selected_items:
            QMessageBox.warning(self, "警告", "请先选择要删除的模型！")
            return

        row = selected_items[0].row()
        model_name = self.model_table.item(row, 0).text()

        reply = QMessageBox.question(
            self,
            "确认删除",
            f"确定要删除模型「{model_name}」吗？\n\n此操作不可撤销！",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )

        if reply == QMessageBox.StandardButton.Yes:
            models = self.model_manager.get_all_models()
            for model in models:
                if model.name == model_name:
                    if self.model_manager.delete_model(model.id):
                        QMessageBox.information(self, "成功", "模型已删除")
                        self.load_models_to_table()

                        # 清空表单
                        self.current_model_id = None
                        self.name_input.clear()
                        self.api_key_input.clear()
                        self.base_url_input.clear()
                        self.model_id_input.clear()
                    else:
                        QMessageBox.critical(self, "错误", "删除失败")
                    break

    def on_save_model(self):
        """保存模型配置"""
        # 验证输入
        name = self.name_input.text().strip()
        provider = self.provider_combo.currentText().strip()
        api_key = self.api_key_input.text().strip()
        base_url = self.base_url_input.text().strip()
        model_id = self.model_id_input.text().strip()

        if not all([name, provider, api_key, base_url, model_id]):
            QMessageBox.warning(self, "警告", "请填写所有必填字段（带*号）！")
            return

        # 创建或更新模型配置
        if self.current_model_id:
            # 更新现有模型
            existing_model = self.model_manager.get_model(self.current_model_id)
            if existing_model:
                existing_model.name = name
                existing_model.provider = provider
                existing_model.api_key = api_key
                existing_model.base_url = base_url
                existing_model.model = model_id
                existing_model.enabled = self.enabled_checkbox.isChecked()
                existing_model.thinking = 'disabled' if self.thinking_checkbox.isChecked() else ''

                if self.model_manager.update_model(self.current_model_id, existing_model):
                    QMessageBox.information(self, "成功", "模型配置已更新")
                    self.load_models_to_table()
                else:
                    QMessageBox.critical(self, "错误", "更新失败")
        else:
            # 添加新模型
            new_model = ModelConfig(
                id=self.model_manager.generate_model_id(),
                name=name,
                provider=provider,
                api_key=api_key,
                base_url=base_url,
                model=model_id,
                enabled=self.enabled_checkbox.isChecked(),
                thinking='disabled' if self.thinking_checkbox.isChecked() else ''
            )

            if self.model_manager.add_model(new_model):
                QMessageBox.information(self, "成功", "新模型已添加")
                self.current_model_id = new_model.id
                self.load_models_to_table()
            else:
                QMessageBox.critical(self, "错误", "添加失败")

    def on_test_connection(self):
        """测试连接"""
        # 验证输入
        api_key = self.api_key_input.text().strip()
        base_url = self.base_url_input.text().strip()
        model_id = self.model_id_input.text().strip()

        if not all([api_key, base_url, model_id]):
            QMessageBox.warning(self, "警告", "请先填写API Key、Base URL和Model ID！")
            return

        # 禁用测试按钮
        self.test_button.setEnabled(False)
        self.test_progress_bar.setVisible(True)
        self.test_progress_bar.setRange(0, 0)  # 不确定进度模式
        self.test_status_label.setText("正在测试连接...")

        # 创建测试模型配置
        test_model = ModelConfig(
            id="test_temp",
            name=self.name_input.text().strip() or "测试模型",
            provider=self.provider_combo.currentText().strip(),
            api_key=api_key,
            base_url=base_url,
            model=model_id,
            enabled=True,
            thinking='disabled' if self.thinking_checkbox.isChecked() else ''
        )

        # 启动测试线程
        self.test_thread = TestConnectionThread(test_model)
        self.test_thread.log_signal.connect(self.on_test_log)
        self.test_thread.progress_signal.connect(self.on_test_progress)
        self.test_thread.finished_signal.connect(self.on_test_finished)
        self.test_thread.start()

    def on_test_log(self, message: str):
        """测试日志"""
        print(f"[测试] {message}")

    def on_test_progress(self, progress: int, status: str):
        """测试进度"""
        self.test_progress_bar.setRange(0, 100)
        self.test_progress_bar.setValue(progress)
        self.test_status_label.setText(status)

    def on_test_finished(self, success: bool, message: str, response_time: float):
        """测试完成"""
        self.test_button.setEnabled(True)
        self.test_progress_bar.setVisible(False)

        if success:
            time_text = f"{response_time*1000:.0f}ms" if response_time < 1 else f"{response_time:.2f}s"
            self.test_status_label.setText(f"✅ 测试成功 (响应时间: {time_text})")
            self.test_status_label.setStyleSheet("color: green; font-size: 11px;")
            QMessageBox.information(self, "测试成功", f"{message}\n\n响应时间: {time_text}")
        else:
            self.test_status_label.setText(f"❌ 测试失败")
            self.test_status_label.setStyleSheet("color: red; font-size: 11px;")
            QMessageBox.critical(self, "测试失败", message)
