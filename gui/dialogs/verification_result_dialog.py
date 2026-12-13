# -*- coding: utf-8 -*-
"""核查结果展示对话框"""


from PySide6.QtWidgets import (
    QApplication, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)
from PySide6.QtGui import QBrush, QColor, QFont, QPalette
from PySide6.QtCore import Qt

class VerificationResultDialog(QDialog):
    """核查结果通知弹窗"""
    
    def __init__(self, result: dict, conclusion: str, parent=None):
        super().__init__(parent)
        self.result = result
        self.conclusion = conclusion
        self.setWindowTitle(f"核查结果: {conclusion}")
        self.setMinimumSize(950, 650)  # 增加宽度以容纳4列，增加高度以显示更多内容
        self.setup_ui()
    
    def is_dark_theme(self):
        """检测当前是否为深色主题"""
        # 通过检查应用程序调色板来判断主题
        app = QApplication.instance()
        if app:
            # 获取窗口背景色的亮度
            bg_color = app.palette().color(QPalette.ColorRole.Window)
            # 如果背景色较暗，认为是深色主题
            return bg_color.lightness() < 128
        return False

    def setup_ui(self):
        """设置UI"""
        layout = QVBoxLayout(self)

        # 检测当前主题
        is_dark = self.is_dark_theme()

        # 根据主题设置颜色
        if is_dark:
            text_color = "#ffffff"
            bg_color = "#3d3d3d"
            header_bg = "#4d4d4d"
            grid_color = "#666666"
            alt_row_color = "#454545"
            stats_bg = "#4d4d4d"
        else:
            text_color = "#000000"
            bg_color = "#ffffff"
            header_bg = "#f0f0f0"
            grid_color = "#d0d0d0"
            alt_row_color = "#f5f5f5"
            stats_bg = "#f8f9fa"

        # 标题区域
        title_widget = QWidget()
        title_layout = QHBoxLayout(title_widget)
        title_layout.setContentsMargins(10, 10, 10, 10)

        # 根据结论显示不同的图标和颜色（适配深浅主题）
        conclusion_lower = self.conclusion.lower()
        
        # 失败关键词（优先检测，避免被成功关键词误判）
        failure_keywords = ["失败", "错误", "不匹配", "异常", "fail", "error", "不正确"]
        # 成功关键词
        success_keywords = ["通过", "成功", "匹配成功", "正确", "ok", "pass"]
        
        if any(kw in conclusion_lower for kw in failure_keywords):
            icon = "❌"
            title_color = "#dc3545" if not is_dark else "#f87171"
            title_bg = "#f8d7da" if not is_dark else "#7f1d1d"
        elif any(kw in conclusion_lower for kw in success_keywords):
            icon = "✅"
            title_color = "#28a745" if not is_dark else "#4ade80"
            title_bg = "#d4edda" if not is_dark else "#1a472a"
        else:
            icon = "⚠️"
            title_color = "#856404" if not is_dark else "#fbbf24"
            title_bg = "#fff3cd" if not is_dark else "#713f12"

        title_label = QLabel(f"{icon} {self.conclusion}")
        title_font = QFont()
        title_font.setPointSize(16)
        title_font.setBold(True)
        title_label.setFont(title_font)
        title_label.setStyleSheet(f"color: {title_color}; padding: 10px; background-color: {title_bg}; border-radius: 5px;")
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_layout.addWidget(title_label)

        layout.addWidget(title_widget)

        # 创建表格（4列：检查项、订单值、配置值、差异说明）
        self.table = QTableWidget()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["检查项", "订单值", "配置值", "差异说明"])

        # 设置表格样式 - 紧凑模式
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)

        # 设置初始列宽
        self.table.setColumnWidth(1, 280)
        self.table.setColumnWidth(2, 180)

        # 紧凑样式设置
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setWordWrap(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.setTextElideMode(Qt.TextElideMode.ElideNone)

        # 设置表格字体 - 更大更粗
        table_font = QFont("Microsoft YaHei", 11)
        table_font.setBold(True)
        self.table.setFont(table_font)

        # 设置表格样式表 - 支持深浅色主题
        # 注意：不在样式表中设置文字颜色，以便单元格可以单独设置颜色
        self.table.setStyleSheet(f"""
            QTableWidget {{
                gridline-color: {grid_color};
                background-color: {bg_color};
                alternate-background-color: {alt_row_color};
                font-family: "Microsoft YaHei";
                font-size: 11pt;
                font-weight: bold;
            }}
            QTableWidget::item {{
                padding: 3px 5px;
                line-height: 1.3;
                background-color: transparent;
                font-weight: bold;
            }}
            QTableWidget::item:selected {{
                background-color: #0078d4;
                color: #ffffff;
                font-weight: bold;
            }}
            QTableWidget::item:alternate {{
                background-color: {alt_row_color};
            }}
            QHeaderView::section {{
                background-color: {header_bg};
                color: {text_color};
                padding: 5px;
                border: 1px solid {grid_color};
                font-weight: bold;
                font-size: 11pt;
            }}
        """)

        # 填充表格数据
        self.populate_table()

        layout.addWidget(self.table)

        # 统计信息
        stats_label = QLabel(self.get_statistics())
        stats_label.setStyleSheet(f"padding: 10px; background-color: {stats_bg}; border-radius: 5px; font-size: 12px; color: {text_color};")
        layout.addWidget(stats_label)
        
        # 按钮区域
        button_layout = QHBoxLayout()
        button_layout.addStretch()
        
        # 导出按钮
        export_btn = QPushButton("📄 导出结果")
        export_btn.clicked.connect(self.export_result)
        button_layout.addWidget(export_btn)
        
        # 关闭按钮
        close_btn = QPushButton("✓ 确定")
        close_btn.setMinimumWidth(100)
        close_btn.clicked.connect(self.accept)
        button_layout.addWidget(close_btn)
        
        layout.addLayout(button_layout)
    
    def populate_table(self):
        """填充表格数据 - 根据实际核查结果格式"""
        rows = []
        
        # 定义检查项显示顺序（与配置信息字段顺序一致）
        # 注意：根据实际核查结果JSON格式，键名为"9.备注"而非"9.是否南网订单"
        VERIFICATION_ITEM_ORDER = [
            "1.序号", "2.产品名称", "3.产品硬件信息", "4.产品软件信息",
            "5.版本信息", "6.厂商代码", "7.芯片代码", "8.网省信息",
            "9.备注"
        ]
        
        # 按照定义的顺序遍历结果字典
        for key in VERIFICATION_ITEM_ORDER:
            if key not in self.result:
                continue
            value = self.result[key]
            # 跳过序号、总体结论、不匹配项、产品名称这些元数据（序号和产品名称必须匹配，无需展示）
            if key in ["序号", "总体结论", "不匹配项", "产品名称"]:
                continue
            
            # 解析每个检查项
            if isinstance(value, dict):
                # 标准格式：包含"订单值"、"配置值"、"是否匹配"、"差异说明"等字段
                order_val = value.get("订单值", "")
                config_val = value.get("配置值", "")
                is_match_str = value.get("是否匹配", "")
                diff_desc = value.get("差异说明", "")
                
                # 判断是否匹配
                if is_match_str:
                    is_match = is_match_str in ["是", "匹配", "一致", "True", "true", "yes"]
                else:
                    # 如果没有明确说明，通过订单值和配置值判断
                    is_match = str(order_val).strip() == str(config_val).strip()
                
                # 构建显示文本
                order_display = str(order_val) if order_val else "-"
                config_display = str(config_val) if config_val else "-"
                
                # 差异说明单独显示，添加图标
                if diff_desc:
                    diff_icon = "✓" if is_match else "⚠"
                    diff_display = f"{diff_icon} {diff_desc}"
                else:
                    diff_display = "-"
                
                rows.append({
                    "item": key,
                    "order": order_display,
                    "config": config_display,
                    "diff": diff_display,
                    "match": is_match
                })
            elif isinstance(value, str):
                # 如果值是字符串，尝试解析
                # 可能是简单的描述性文本
                # 注意：先检测否定词，避免"不匹配"被误判
                value_lower = value.lower()
                if any(kw in value_lower for kw in ["不匹配", "失败", "错误", "否", "no", "false"]):
                    is_match = False
                elif any(kw in value_lower for kw in ["匹配", "一致", "正确", "是", "yes", "true"]):
                    is_match = True
                else:
                    is_match = False
                rows.append({
                    "item": key,
                    "order": value,
                    "config": "",
                    "diff": "-",
                    "match": is_match
                })
        
        # 设置表格行数
        self.table.setRowCount(len(rows))
        
        # 填充数据
        for i, row in enumerate(rows):
            # 检查项（第一列）
            item_widget = QTableWidgetItem(row["item"])
            item_widget.setTextAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(i, 0, item_widget)
            
            # 订单值（第二列）- 优化长文本显示
            order_text = row["order"]
            # 如果文本过长，手动插入换行符以优化显示
            if len(order_text) > 50 and '\n' not in order_text:
                # 在合适的位置插入换行（如括号、逗号后）
                order_text = self.smart_wrap_text(order_text, 45)
            
            order_widget = QTableWidgetItem(order_text)
            order_widget.setTextAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(i, 1, order_widget)
            
            # 配置值（第三列）
            config_widget = QTableWidgetItem(row["config"])
            config_widget.setTextAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(i, 2, config_widget)
            
            # 根据匹配状态设置文字颜色（绿色=匹配，红色=不匹配）
            if row["match"]:
                # 匹配 - 绿色文字
                text_color = QColor(40, 167, 69)   # #28a745
            else:
                # 不匹配 - 红色文字
                text_color = QColor(220, 53, 69)   # #dc3545

            # 差异说明（第四列）- 先设置颜色再添加到表格
            diff_widget = QTableWidgetItem(row["diff"])
            diff_widget.setTextAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)
            diff_widget.setForeground(QBrush(text_color))
            self.table.setItem(i, 3, diff_widget)

            # 应用文字颜色到前三列
            for col in range(3):
                item = self.table.item(i, col)
                if item:
                    item.setForeground(QBrush(text_color))
        
        # 自动调整行高以适应内容（支持多行文本）
        self.table.resizeRowsToContents()
        
        # 优化行高 - 移除固定的最小/最大高度限制，让其真正自适应
        for i in range(len(rows)):
            # 获取自动计算的行高
            auto_height = self.table.rowHeight(i)
            
            # 计算实际需要的高度（基于文本内容）
            max_text_height = 0
            for col in range(4):
                item = self.table.item(i, col)
                if item:
                    # 获取单元格文本
                    text = item.text()
                    # 计算文本行数（简单估算）
                    line_count = text.count('\n') + 1
                    # 估算每行高度（字体8pt约12px + 行间距）
                    estimated_height = line_count * 16 + 10  # 10px为上下padding
                    max_text_height = max(max_text_height, estimated_height)
            
            # 使用自动高度和估算高度中的较大值，但设置合理的范围
            final_height = max(auto_height, max_text_height)
            final_height = max(30, min(final_height, 150))  # 最小30px，最大150px
            
            self.table.setRowHeight(i, final_height)
    
    def smart_wrap_text(self, text: str, max_length: int = 45) -> str:
        """智能换行：在合适的位置插入换行符"""
        if len(text) <= max_length:
            return text
        
        # 在括号、逗号、下划线等分隔符处换行
        result = []
        current_line = ""
        
        for char in text:
            current_line += char
            # 在特定字符后检查是否需要换行
            if char in ['(', ')', ',', '_', '-'] and len(current_line) >= max_length:
                result.append(current_line)
                current_line = ""
        
        # 添加剩余部分
        if current_line:
            result.append(current_line)
        
        return '\n'.join(result) if len(result) > 1 else text
    
    def get_statistics(self):
        """获取统计信息"""
        total = self.table.rowCount()
        matched = 0
        unmatched = 0
        
        for i in range(total):
            item = self.table.item(i, 0)
            if item:
                bg_color = item.background().color()
                # 判断是绿色还是红色（绿色的green值大于red值）
                if bg_color.green() > bg_color.red():
                    matched += 1
                else:
                    unmatched += 1
        
        # 添加emoji图标
        stats_text = f"📊 统计: 共 {total} 项"
        if matched > 0:
            stats_text += f" | ✅ 匹配 {matched} 项"
        if unmatched > 0:
            stats_text += f" | ❌ 不匹配 {unmatched} 项"
        
        return stats_text
    
    def export_result(self):
        """导出结果"""
        try:
            import json
            from datetime import datetime
            
            # 选择保存路径
            file_path, _ = QFileDialog.getSaveFileName(
                self,
                "导出核查结果",
                f"核查结果_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
                "JSON文件 (*.json);;文本文件 (*.txt)"
            )
            
            if file_path:
                with open(file_path, 'w', encoding='utf-8') as f:
                    json.dump(self.result, f, ensure_ascii=False, indent=2)
                
                QMessageBox.information(self, "成功", f"结果已导出到:\n{file_path}")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"导出失败: {str(e)}")
