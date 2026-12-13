# -*- coding: utf-8 -*-
"""步骤流程条（爬虫抓取 → 分析HTML → 分析配置 → 智能比对）"""

from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtGui import QColor, QFont, QPainter, QPalette, QPen, QPolygonF
from PySide6.QtCore import Qt, QPointF, QRectF


class StepFlowWidget(QWidget):
    """三步核查流程图组件 - 紧凑优雅设计"""

    # 步骤状态
    STATUS_PENDING = "pending"   # 等待中
    STATUS_RUNNING = "running"   # 进行中
    STATUS_SUCCESS = "success"   # 完成
    STATUS_ERROR = "error"       # 错误

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(52)
        self.setMaximumHeight(52)
        self.steps = {
            1: {"name": "爬虫抓取", "status": self.STATUS_PENDING},
            2: {"name": "分析HTML", "status": self.STATUS_PENDING},
            3: {"name": "分析配置", "status": self.STATUS_PENDING},
            4: {"name": "智能比对", "status": self.STATUS_PENDING}
        }

    def set_step_status(self, step: int, status: str, is_cached: bool = False, model_name: str = ""):
        """设置步骤状态"""
        if step in self.steps:
            self.steps[step]["status"] = status
            self.steps[step]["is_cached"] = is_cached
            if model_name:
                self.steps[step]["model"] = model_name
            self.update()

    def reset(self):
        """重置所有步骤"""
        for step_id in self.steps:
            self.steps[step_id]["status"] = self.STATUS_PENDING
            self.steps[step_id]["is_cached"] = False
            if "model" in self.steps[step_id]:
                self.steps[step_id]["model"] = ""
        self.update()

    def paintEvent(self, event):
        """绘制流程图 - 紧凑优雅风格"""
        from PySide6.QtGui import QPainter
        from PySide6.QtCore import Qt

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        width = self.width()
        height = self.height()

        # 紧凑布局参数 - 4个步骤（整体高度压到 52px，给下方标签页腾空间）
        step_width = 108
        step_height = 34
        spacing = 26  # 箭头区域
        num_steps = 4
        total_width = num_steps * step_width + (num_steps - 1) * spacing
        start_x = (width - total_width) / 2
        y = (height - step_height) / 2

        # 先绘制连接箭头（在步骤下方）
        self._draw_connections(painter, start_x, y, step_width, step_height, spacing, num_steps)

        # 绘制四个步骤
        for i in range(1, num_steps + 1):
            x = start_x + (i - 1) * (step_width + spacing)
            self._draw_step_card(painter, x, y, step_width, step_height, i)

    def _draw_step_card(self, painter, x, y, width, height, step_num):
        """绘制单个步骤卡片 - 紧凑设计"""
        from PySide6.QtGui import QColor, QPen, QFont
        from PySide6.QtCore import QRectF, Qt

        step = self.steps[step_num]
        status = step["status"]
        is_cached = step.get("is_cached", False)

        # 获取当前应用的主题（通过检查窗口背景色）
        app = QApplication.instance()
        if app:
            palette = app.palette()
            window_color = palette.color(QPalette.Window)
            # 判断是否为浅色主题：如果窗口背景色较亮（R+G+B > 300）
            is_light_theme = (window_color.red() + window_color.green() + window_color.blue()) > 300
        else:
            is_light_theme = False

        # 配色方案 - 根据主题选择
        if is_light_theme:
            # 浅色主题配色
            if status == self.STATUS_PENDING:
                bg_color = QColor(240, 240, 240, 230)  # 浅灰背景
                border_color = QColor("#cccccc")         # 浅灰边框
                text_color = QColor("#333333")           # 深灰文字
                num_color = QColor("#666666")            # 中灰编号
            elif status == self.STATUS_RUNNING:
                bg_color = QColor(230, 230, 230, 230)  # 浅灰背景
                border_color = QColor("#ff9800")        # 橙色边框（保持不变）
                text_color = QColor("#000000")          # 黑色文字
                num_color = QColor("#ff9800")           # 橙色编号
            elif status == self.STATUS_SUCCESS:
                if is_cached:
                    bg_color = QColor(230, 245, 235, 230)  # 浅绿背景
                    border_color = QColor("#4caf50")        # 标准绿边框
                    text_color = QColor("#000000")          # 黑色文字
                    num_color = QColor("#4caf50")           # 绿色编号
                else:
                    bg_color = QColor(230, 245, 235, 230)  # 浅绿背景
                    border_color = QColor("#00e676")        # 亮绿边框
                    text_color = QColor("#000000")          # 黑色文字
                    num_color = QColor("#00e676")           # 亮绿色编号
            elif status == self.STATUS_ERROR:
                bg_color = QColor(245, 230, 230, 230)  # 浅红背景
                border_color = QColor("#f44336")        # 红色边框
                text_color = QColor("#000000")          # 黑色文字
                num_color = QColor("#f44336")           # 红色编号
            else:
                bg_color = QColor(240, 240, 240, 230)  # 浅灰背景
                border_color = QColor("#cccccc")         # 浅灰边框
                text_color = QColor("#333333")           # 深灰文字
                num_color = QColor("#666666")            # 中灰编号
        else:
            # 深色主题配色（保持原有逻辑）
            if status == self.STATUS_PENDING:
                bg_color = QColor(50, 50, 50, 200)  # 半透明深灰
                border_color = QColor("#555555")
                text_color = QColor("#aaaaaa")
                num_color = QColor("#666666")
            elif status == self.STATUS_RUNNING:
                bg_color = QColor(40, 40, 40, 230)
                border_color = QColor("#ff9800")  # 橙色
                text_color = QColor("#ffffff")
                num_color = QColor("#ff9800")
            elif status == self.STATUS_SUCCESS:
                if is_cached:
                    bg_color = QColor(20, 50, 30, 230)
                    border_color = QColor("#4caf50")  # 标准绿
                    text_color = QColor("#ffffff")
                    num_color = QColor("#4caf50")
                else:
                    bg_color = QColor(20, 50, 30, 230)
                    border_color = QColor("#00e676")  # 亮绿
                    text_color = QColor("#ffffff")
                    num_color = QColor("#00e676")
            elif status == self.STATUS_ERROR:
                bg_color = QColor(50, 20, 20, 230)
                border_color = QColor("#f44336")  # 红色
                text_color = QColor("#ffffff")
                num_color = QColor("#f44336")
            else:
                bg_color = QColor(50, 50, 50, 200)
                border_color = QColor("#555555")
                text_color = QColor("#aaaaaa")
                num_color = QColor("#666666")

        # 绘制卡片背景
        rect = QRectF(x, y, width, height)
        painter.setPen(QPen(border_color, 2))
        painter.setBrush(bg_color)
        painter.drawRoundedRect(rect, 6, 6)

        # 绘制编号（左侧小圆圈）
        circle_r = 9
        circle_x = x + 13
        circle_y = y + height / 2
        
        painter.setPen(QPen(num_color, 1.5))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(circle_x - circle_r, circle_y - circle_r, 2 * circle_r, 2 * circle_r)
        
        num_font = QFont("Arial", 8, QFont.Weight.Bold)
        painter.setFont(num_font)
        painter.setPen(num_color)
        num_rect = QRectF(circle_x - circle_r, circle_y - circle_r, 2 * circle_r, 2 * circle_r)
        painter.drawText(num_rect, Qt.AlignmentFlag.AlignCenter, str(step_num))

        # 绘制步骤名称（居中偏右）
        name_font = QFont("Microsoft YaHei", 9, QFont.Weight.Bold)
        painter.setFont(name_font)
        painter.setPen(text_color)
        name_rect = QRectF(x + 26, y + 3, width - 34, 17)
        painter.drawText(name_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, 
                        step["name"])

        # 绘制模型名称（小字，底部）
        model_name = step.get("model", "")
        if model_name:
            model_font = QFont("Consolas", 7)
            painter.setFont(model_font)
            painter.setPen(QColor("#bbbbbb"))
            model_rect = QRectF(x + 26, y + 19, width - 34, 13)
            if len(model_name) > 16:
                model_name = model_name[:13] + "..."
            painter.drawText(model_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, 
                           model_name)

        # 状态图标（右上角小图标）
        if status == self.STATUS_RUNNING:
            icon = "●"
            icon_color = QColor("#ff9800")
        elif status == self.STATUS_SUCCESS:
            icon = "✓"
            icon_color = num_color
        elif status == self.STATUS_ERROR:
            icon = "✕"
            icon_color = QColor("#f44336")
        else:
            icon = ""
            icon_color = QColor("#666666")

        if icon:
            icon_font = QFont("Arial", 10, QFont.Weight.Bold)
            painter.setFont(icon_font)
            painter.setPen(icon_color)
            icon_rect = QRectF(x + width - 20, y + 2, 16, 16)
            painter.drawText(icon_rect, Qt.AlignmentFlag.AlignCenter, icon)

    def _draw_connections(self, painter, start_x, y, step_width, step_height, spacing, num_steps=4):
        """绘制步骤之间的连接箭头 - 简洁风格"""
        from PySide6.QtGui import QPen, QColor, QPolygonF
        from PySide6.QtCore import QPointF

        line_y = y + step_height / 2

        # 绘制 num_steps-1 个箭头
        for i in range(1, num_steps):
            x1 = start_x + i * step_width + (i - 1) * spacing + 5
            x2 = start_x + i * (step_width + spacing) - 5
            self._draw_arrow(painter, x1, line_y, x2, line_y, i)

    def _draw_arrow(self, painter, x1, y1, x2, y2, arrow_num):
        """绘制单个箭头 - 简洁风格"""
        from PySide6.QtGui import QPen, QColor, QPolygonF
        from PySide6.QtCore import QPointF

        # 判断是否激活 - 当前步骤成功则箭头激活
        is_active = False
        if arrow_num in self.steps and self.steps[arrow_num]["status"] == self.STATUS_SUCCESS:
            is_active = True

        # 颜色
        if is_active:
            color = QColor("#00e676")
            width = 2
        else:
            color = QColor("#555555")
            width = 1.5

        # 绘制线条
        painter.setPen(QPen(color, width))
        painter.drawLine(x1, y1, x2 - 8, y2)

        # 绘制箭头
        arrow_size = 6
        arrow = QPolygonF([
            QPointF(x2, y2),
            QPointF(x2 - arrow_size, y2 - arrow_size / 2),
            QPointF(x2 - arrow_size, y2 + arrow_size / 2)
        ])
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPolygon(arrow)
