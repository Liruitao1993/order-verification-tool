# -*- coding: utf-8 -*-
"""爬虫任务管理对话框（任务列表 / 启动 / 取消）"""

from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtCore import Qt, QTimer


class CrawlerTaskManagerDialog(QDialog):
    """爬虫任务管理对话框 - 显示和管理所有爬虫任务"""

    def __init__(self, api_client, parent=None):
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
