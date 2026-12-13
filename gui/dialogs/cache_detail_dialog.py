# -*- coding: utf-8 -*-
"""结果缓存详情对话框"""


from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QTextEdit, QVBoxLayout,
)
from PySide6.QtGui import QFont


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
