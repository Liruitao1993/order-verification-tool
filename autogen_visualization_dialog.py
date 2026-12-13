#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
AutoGen 多智能体可视化对话框
实时展示三个智能体的状态、日志、响应和信息传递路径
支持深色/浅色主题适配，通过参数传递主题设置
支持AI响应区域折叠、悬停提示和点击查看详情
"""

import time
from typing import Optional, Dict, Any, List
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QWidget, QLabel, 
    QTextEdit, QFrame, QScrollArea, QPushButton, QSizePolicy,
    QApplication, QToolTip, QMessageBox
)
from PySide6.QtCore import Qt, Signal, Slot, QTimer, QPropertyAnimation, QRect, QEasingCurve, QEvent
from PySide6.QtGui import QFont, QColor, QPalette, QPainter, QPen, QBrush, QLinearGradient, QPainterPath, QCursor, QMouseEvent


# 全局主题变量 - 通过 set_theme() 设置
_current_theme = "dark"  # 默认深色主题


def set_theme(theme: str):
    """设置当前主题
    
    Args:
        theme: "light" 或 "dark"
    """
    global _current_theme
    _current_theme = theme


def get_theme() -> str:
    """获取当前主题
    
    Returns:
        "light" 或 "dark"
    """
    return _current_theme


def is_dark_theme() -> bool:
    """判断当前是否为深色主题
    
    Returns:
        True 如果是深色主题，False 如果是浅色主题
    """
    return _current_theme == "dark"


class AgentCard(QFrame):
    """智能体卡片组件 - 支持深色主题、可折叠AI响应、悬停提示和点击详情"""
    
    # 信号：点击卡片时发射
    clicked = Signal(str, str)  # agent_id, response_content
    
    def __init__(self, agent_id: str, name: str, role: str, parent=None):
        super().__init__(parent)
        self.agent_id = agent_id
        self.name = name
        self.role = role
        self.status = "idle"  # idle, running, success, error
        self.log_messages: List[str] = []
        self.response_text = ""
        self._response_expanded = False  # AI响应是否展开
        self._set_tooltip = False  # 是否已设置tooltip
        
        # 启用鼠标跟踪和悬停事件
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        
        self._init_ui()
        self._apply_style()
    
    def _init_ui(self):
        """初始化UI"""
        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(12, 12, 12, 12)
        
        # 检测当前主题
        dark = is_dark_theme()
        
        # 根据主题设置颜色 - 与主GUI保持一致
        # 主GUI浅色主题: 窗口背景#f0f0f0, 基础背景white, 交替行#f5f5f5
        text_color = "#000000" if not dark else "#ffffff"
        subtext_color = "#666666" if not dark else "#aaaaaa"
        bg_color = "#ffffff" if not dark else "#3d3d3d"
        border_color = "#cccccc" if not dark else "#555555"
        log_bg = "#f5f5f5" if not dark else "#2d2d2d"
        log_border = "#e0e0e0" if not dark else "#444444"
        response_bg = "#fff8e1" if not dark else "#3d3520"
        response_border = "#ffe082" if not dark else "#5c4a20"
        
        # 标题区域（机器人图标 + 名称）
        header_layout = QHBoxLayout()
        
        # 机器人图标
        self.icon_label = QLabel()
        self.icon_label.setFixedSize(48, 48)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_label.setText("🤖")
        self.icon_label.setStyleSheet("font-size: 36px;")
        header_layout.addWidget(self.icon_label)
        
        # 名称和角色
        info_layout = QVBoxLayout()
        self.name_label = QLabel(self.name)
        self.name_label.setStyleSheet(f"font-size: 14px; font-weight: bold; color: {text_color};")
        self.role_label = QLabel(self.role)
        self.role_label.setStyleSheet(f"font-size: 11px; color: {subtext_color};")
        info_layout.addWidget(self.name_label)
        info_layout.addWidget(self.role_label)
        header_layout.addLayout(info_layout)
        header_layout.addStretch()
        
        # 状态标签
        self.status_label = QLabel("待命")
        self._apply_status_style("idle", dark)
        header_layout.addWidget(self.status_label)
        
        layout.addLayout(header_layout)
        
        # 分隔线
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet(f"background-color: {border_color};")
        line.setFixedHeight(1)
        layout.addWidget(line)
        
        # 日志区域
        log_label = QLabel("📋 执行日志:")
        log_label.setStyleSheet(f"font-size: 11px; color: {subtext_color}; margin-top: 4px;")
        layout.addWidget(log_label)
        
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumHeight(100)
        self.log_text.setStyleSheet(f"""
            QTextEdit {{
                background-color: {log_bg};
                border: 1px solid {log_border};
                border-radius: 4px;
                padding: 4px;
                font-family: 'Consolas', 'Monaco', monospace;
                font-size: 11px;
                color: {text_color};
            }}
        """)
        layout.addWidget(self.log_text)
        
        # AI响应区域 - 可折叠设计
        self.response_header = QLabel("🤖 AI响应 (点击展开)")
        self.response_header.setStyleSheet(f"font-size: 11px; color: {subtext_color}; margin-top: 4px; cursor: pointer;")
        self.response_header.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.response_header.mousePressEvent = self._toggle_response
        layout.addWidget(self.response_header)
        
        # AI响应内容区域（默认隐藏）
        self.response_container = QWidget()
        response_container_layout = QVBoxLayout(self.response_container)
        response_container_layout.setContentsMargins(0, 0, 0, 0)
        
        self.response_text_widget = QTextEdit()
        self.response_text_widget.setReadOnly(True)
        self.response_text_widget.setMinimumHeight(120)
        self.response_text_widget.setMaximumHeight(200)
        self.response_text_widget.setStyleSheet(f"""
            QTextEdit {{
                background-color: {response_bg};
                border: 1px solid {response_border};
                border-radius: 4px;
                padding: 4px;
                font-family: 'Consolas', 'Monaco', monospace;
                font-size: 10px;
                color: {text_color};
            }}
        """)
        response_container_layout.addWidget(self.response_text_widget)
        
        # 默认折叠状态
        self.response_container.setVisible(False)
        layout.addWidget(self.response_container)
        
        # AI响应摘要（折叠时显示）
        self.response_summary = QLabel("暂无响应")
        self.response_summary.setStyleSheet(f"""
            QLabel {{
                background-color: {response_bg};
                border: 1px solid {response_border};
                border-radius: 4px;
                padding: 4px;
                font-family: 'Consolas', 'Monaco', monospace;
                font-size: 10px;
                color: {text_color};
            }}
        """)
        self.response_summary.setWordWrap(True)
        self.response_summary.setMaximumHeight(60)
        self.response_summary.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.response_summary.mousePressEvent = self._toggle_response
        layout.addWidget(self.response_summary)
        
        # 移除固定大小策略，允许卡片根据内容自适应
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
    
    def _apply_style(self):
        """应用样式"""
        dark = is_dark_theme()
        # 与主GUI保持一致
        bg_color = "#ffffff" if not dark else "#3d3d3d"
        border_color = "#cccccc" if not dark else "#555555"
        
        self.setStyleSheet(f"""
            AgentCard {{
                background-color: {bg_color};
                border: 2px solid {border_color};
                border-radius: 12px;
            }}
        """)
    
    def _apply_status_style(self, status: str, dark: bool = None):
        """应用状态样式"""
        if dark is None:
            dark = is_dark_theme()
        
        # 状态样式 - 与主GUI保持一致
        status_styles = {
            "idle": {
                "text": "待命",
                "light": ("#e0e0e0", "#333333"),
                "dark": ("#444444", "#aaaaaa")
            },
            "running": {
                "text": "执行中...",
                "light": ("#fff3e0", "#f57c00"),
                "dark": ("#4a3720", "#ffb74d")
            },
            "success": {
                "text": "完成",
                "light": ("#e8f5e9", "#4caf50"),
                "dark": ("#1a472a", "#4ade80")
            },
            "error": {
                "text": "错误",
                "light": ("#ffebee", "#f44336"),
                "dark": ("#4a2020", "#f87171")
            },
        }
        
        config = status_styles.get(status, status_styles["idle"])
        bg_color, text_color = config["dark"] if dark else config["light"]
        
        self.status_label.setStyleSheet(f"""
            QLabel {{
                padding: 4px 12px;
                border-radius: 12px;
                background-color: {bg_color};
                color: {text_color};
                font-size: 11px;
                font-weight: bold;
            }}
        """)
    
    def set_status(self, status: str, status_text: str = None):
        """设置状态"""
        self.status = status
        dark = is_dark_theme()
        
        self._apply_status_style(status, dark)
        
        # 更新状态文字
        status_texts = {
            "idle": "待命",
            "running": "执行中...",
            "success": "完成",
            "error": "错误",
        }
        text = status_texts.get(status, "未知")
        if status_text:
            text = status_text
        self.status_label.setText(text)
        
        # 更新边框颜色 - 与主GUI保持一致
        border_colors = {
            "idle": "#555555" if dark else "#cccccc",
            "running": "#ff9800",
            "success": "#4caf50",
            "error": "#f44336",
        }
        border_color = border_colors.get(status, "#555555" if dark else "#cccccc")
        bg_color = "#3d3d3d" if dark else "#ffffff"
        self.setStyleSheet(f"""
            AgentCard {{
                background-color: {bg_color};
                border: 2px solid {border_color};
                border-radius: 12px;
            }}
        """)
        
        # 图标动画效果
        if status == "running":
            self.icon_label.setText("🤖")
            self.icon_label.setStyleSheet("font-size: 36px;")
        elif status == "success":
            self.icon_label.setText("✅")
        elif status == "error":
            self.icon_label.setText("❌")
    
    def _refresh_theme(self, dark: bool):
        """刷新主题样式
        
        Args:
            dark: True 为深色主题，False 为浅色主题
        """
        # 刷新卡片背景和边框
        border_colors = {
            "idle": "#555555" if dark else "#cccccc",
            "running": "#ff9800",
            "success": "#4caf50",
            "error": "#f44336",
        }
        border_color = border_colors.get(self.status, "#555555" if dark else "#cccccc")
        bg_color = "#3d3d3d" if dark else "#ffffff"
        self.setStyleSheet(f"""
            AgentCard {{
                background-color: {bg_color};
                border: 2px solid {border_color};
                border-radius: 12px;
            }}
        """)
        
        # 刷新标题颜色
        text_color = "#000000" if not dark else "#ffffff"
        subtext_color = "#666666" if not dark else "#aaaaaa"
        self.name_label.setStyleSheet(f"font-size: 14px; font-weight: bold; color: {text_color};")
        self.role_label.setStyleSheet(f"font-size: 11px; color: {subtext_color};")
        
        # 刷新状态标签
        self._apply_status_style(self.status, dark)
        
        # 刷新日志区域
        log_bg = "#f5f5f5" if not dark else "#2d2d2d"
        log_border = "#e0e0e0" if not dark else "#444444"
        self.log_text.setStyleSheet(f"""
            QTextEdit {{
                background-color: {log_bg};
                border: 1px solid {log_border};
                border-radius: 4px;
                padding: 4px;
                font-family: 'Consolas', 'Monaco', monospace;
                font-size: 11px;
                color: {text_color};
            }}
        """)
        
        # 刷新AI响应区域
        response_bg = "#fff8e1" if not dark else "#3d3520"
        response_border = "#ffe082" if not dark else "#5c4a20"
        self.response_text_widget.setStyleSheet(f"""
            QTextEdit {{
                background-color: {response_bg};
                border: 1px solid {response_border};
                border-radius: 4px;
                padding: 4px;
                font-family: 'Consolas', 'Monaco', monospace;
                font-size: 10px;
                color: {text_color};
            }}
        """)
        
        # 刷新响应摘要样式
        self.response_summary.setStyleSheet(f"""
            QLabel {{
                background-color: {response_bg};
                border: 1px solid {response_border};
                border-radius: 4px;
                padding: 4px;
                font-family: 'Consolas', 'Monaco', monospace;
                font-size: 10px;
                color: {text_color};
            }}
        """)
        
        # 刷新响应标题样式
        self.response_header.setStyleSheet(f"font-size: 11px; color: {subtext_color}; margin-top: 4px; cursor: pointer;")
    
    def add_log(self, message: str):
        """添加日志"""
        timestamp = time.strftime("%H:%M:%S")
        self.log_messages.append(f"[{timestamp}] {message}")
        if len(self.log_messages) > 50:
            self.log_messages = self.log_messages[-50:]
        self.log_text.setText("\n".join(self.log_messages))
        # 滚动到底部
        scrollbar = self.log_text.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())
    
    def set_response(self, response: str):
        """设置AI响应"""
        # 截取前2000字符
        if len(response) > 2000:
            response = response[:2000] + "..."
        self.response_text = response
        self.response_text_widget.setText(response)
        
        # 更新摘要（折叠时显示）
        summary = self._get_response_summary(response)
        self.response_summary.setText(summary)
        
        # 更新tooltip（悬停时显示）
        tooltip_text = self._get_tooltip_text(response)
        self.response_summary.setToolTip(tooltip_text)
        self.response_header.setToolTip(tooltip_text)
        
        # 滚动到顶部
        scrollbar = self.response_text_widget.verticalScrollBar()
        scrollbar.setValue(scrollbar.minimum())
    
    def _get_response_summary(self, response: str) -> str:
        """获取响应摘要（显示前几行）"""
        if not response:
            return "暂无响应"
        
        # 尝试解析JSON并提取关键字段
        try:
            import json
            # 尝试解析JSON
            if response.strip().startswith('['):
                data = json.loads(response)
                if isinstance(data, list) and len(data) > 0:
                    first_item = data[0]
                    # 提取前3个字段作为摘要
                    keys = list(first_item.keys())[:3]
                    summary_parts = []
                    for key in keys:
                        value = str(first_item[key])[:30]
                        if len(str(first_item[key])) > 30:
                            value += "..."
                        summary_parts.append(f"{key}: {value}")
                    return " | ".join(summary_parts) + f" ... ({len(data)}条)"
            elif response.strip().startswith('{'):
                data = json.loads(response)
                keys = list(data.keys())[:3]
                summary_parts = []
                for key in keys:
                    value = str(data[key])[:30]
                    if len(str(data[key])) > 30:
                        value += "..."
                    summary_parts.append(f"{key}: {value}")
                return " | ".join(summary_parts) + " ..."
        except:
            pass
        
        # 如果不是JSON或解析失败，显示前100个字符
        if len(response) > 100:
            return response[:100] + "..."
        return response
    
    def _get_tooltip_text(self, response: str) -> str:
        """获取tooltip文本"""
        if not response:
            return "暂无响应内容"
        
        # 截取前500字符作为tooltip
        if len(response) > 500:
            return response[:500] + "...\n\n点击查看完整内容"
        return response + "\n\n点击查看完整内容"
    
    def _toggle_response(self, event=None):
        """切换AI响应区域的展开/折叠状态"""
        self._response_expanded = not self._response_expanded
        
        if self._response_expanded:
            # 展开状态
            self.response_container.setVisible(True)
            self.response_summary.setVisible(False)
            self.response_header.setText("🤖 AI响应 (点击收起)")
        else:
            # 折叠状态
            self.response_container.setVisible(False)
            self.response_summary.setVisible(True)
            self.response_header.setText("🤖 AI响应 (点击展开)")
    
    def enterEvent(self, event):
        """鼠标进入事件 - 显示悬停提示"""
        if self.response_text:
            # 设置卡片整体的tooltip
            tooltip = f"<b>{self.name}</b><br><br>"
            tooltip += f"<b>状态:</b> {self.status}<br>"
            tooltip += f"<b>角色:</b> {self.role}<br><br>"
            tooltip += f"<b>AI响应摘要:</b><br>"
            tooltip += self._get_response_summary(self.response_text)
            tooltip += "<br><br><i>💡 点击卡片查看完整响应</i>"
            self.setToolTip(tooltip)
        super().enterEvent(event)
    
    def leaveEvent(self, event):
        """鼠标离开事件"""
        super().leaveEvent(event)
    
    def mousePressEvent(self, event):
        """鼠标点击事件 - 弹出详情窗口"""
        if event.button() == Qt.MouseButton.LeftButton and self.response_text:
            # 发射点击信号
            self.clicked.emit(self.agent_id, self.response_text)
        super().mousePressEvent(event)


class AgentResponseDetailDialog(QDialog):
    """智能体响应详情对话框 - 点击卡片时弹出"""
    
    def __init__(self, agent_name: str, response: str, parent=None):
        super().__init__(parent)
        self.agent_name = agent_name
        self.response = response
        
        self.setWindowTitle(f"📋 {agent_name} - AI响应详情")
        self.setMinimumSize(700, 500)
        self.resize(800, 600)
        
        self._init_ui()
    
    def _init_ui(self):
        """初始化UI"""
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)
        
        # 检测当前主题
        dark = is_dark_theme()
        
        # 根据主题设置颜色
        text_color = "#000000" if not dark else "#ffffff"
        subtext_color = "#666666" if not dark else "#aaaaaa"
        dialog_bg = "#f0f0f0" if not dark else "#353535"
        content_bg = "#ffffff" if not dark else "#2d2d2d"
        content_border = "#cccccc" if not dark else "#555555"
        
        # 设置对话框背景
        self.setStyleSheet(f"QDialog {{ background-color: {dialog_bg}; }}")
        
        # 标题
        title_label = QLabel(f"🤖 {self.agent_name}")
        title_label.setStyleSheet(f"font-size: 16px; font-weight: bold; color: {text_color};")
        layout.addWidget(title_label)
        
        # 副标题
        subtitle_label = QLabel("AI响应完整内容")
        subtitle_label.setStyleSheet(f"font-size: 12px; color: {subtext_color};")
        layout.addWidget(subtitle_label)
        
        # 响应内容
        self.response_text = QTextEdit()
        self.response_text.setReadOnly(True)
        self.response_text.setText(self.response)
        self.response_text.setStyleSheet(f"""
            QTextEdit {{
                background-color: {content_bg};
                border: 2px solid {content_border};
                border-radius: 8px;
                padding: 8px;
                font-family: 'Consolas', 'Monaco', monospace;
                font-size: 11px;
                color: {text_color};
            }}
        """)
        layout.addWidget(self.response_text)
        
        # 复制按钮
        button_layout = QHBoxLayout()
        button_layout.addStretch()
        
        copy_button = QPushButton("📋 复制内容")
        copy_button.setStyleSheet(f"""
            QPushButton {{
                padding: 8px 20px;
                border-radius: 4px;
                background-color: #2196f3;
                color: white;
                font-size: 12px;
            }}
            QPushButton:hover {{
                background-color: #1976d2;
            }}
        """)
        copy_button.clicked.connect(self._copy_content)
        button_layout.addWidget(copy_button)
        
        close_button = QPushButton("关闭")
        close_button.setStyleSheet(f"""
            QPushButton {{
                padding: 8px 20px;
                border-radius: 4px;
                background-color: #f44336;
                color: white;
                font-size: 12px;
            }}
            QPushButton:hover {{
                background-color: #d32f2f;
            }}
        """)
        close_button.clicked.connect(self.close)
        button_layout.addWidget(close_button)
        
        layout.addLayout(button_layout)
    
    def _copy_content(self):
        """复制内容到剪贴板"""
        clipboard = QApplication.clipboard()
        clipboard.setText(self.response)
        
        # 显示复制成功提示
        QMessageBox.information(self, "复制成功", "AI响应内容已复制到剪贴板")


class DataFlowWidget(QWidget):
    """数据流可视化组件"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.flow_steps: List[Dict[str, Any]] = []
        self.setMinimumHeight(80)
        self.setMaximumHeight(100)
    
    def add_flow_step(self, from_agent: str, to_agent: str, data_type: str, status: str = "pending"):
        """添加数据流步骤"""
        self.flow_steps.append({
            "from": from_agent,
            "to": to_agent,
            "type": data_type,
            "status": status,
            "time": time.strftime("%H:%M:%S")
        })
        if len(self.flow_steps) > 10:
            self.flow_steps = self.flow_steps[-10:]
        self.update()
    
    def update_step_status(self, index: int, status: str):
        """更新步骤状态"""
        if 0 <= index < len(self.flow_steps):
            self.flow_steps[index]["status"] = status
            self.update()
    
    def clear_flows(self):
        """清除所有数据流"""
        self.flow_steps = []
        self.update()
    
    def paintEvent(self, event):
        """绘制数据流"""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        # 检测主题
        dark = is_dark_theme()
        
        if not self.flow_steps:
            # 绘制空状态提示 - 与主GUI保持一致
            painter.setPen(QPen(QColor("#666666" if not dark else "#aaaaaa")))
            painter.setFont(QFont("Microsoft YaHei", 10))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "等待智能体执行...")
            return
        
        # 绘制数据流
        width = self.width()
        height = self.height()
        
        step_width = min(150, (width - 40) // max(len(self.flow_steps), 1))
        start_x = 20
        
        for i, step in enumerate(self.flow_steps):
            x = start_x + i * (step_width + 10)
            
            # 状态颜色 - 深色主题下统一使用绿色框，浅色主题保持原有配色
            if dark:
                # 深色主题：统一使用绿色边框
                border_color = QColor("#4caf50")  # 绿色边框
                fill_color = QColor("#1a472a")    # 深绿色填充
                text_color = QColor("#ffffff")    # 白色文字
                subtext_color = QColor("#aaaaaa") # 浅灰色次要文字
            else:
                # 浅色主题：保持原有配色
                status_colors = {
                    "pending": QColor("#cccccc"),
                    "running": QColor("#ff9800"),
                    "success": QColor("#4caf50"),
                    "error": QColor("#f44336"),
                }
                border_color = status_colors.get(step["status"], QColor("#cccccc"))
                fill_color = border_color.lighter(150)
                text_color = QColor("#000000")
                subtext_color = QColor("#666666")
            
            # 绘制节点
            painter.setBrush(QBrush(fill_color))
            painter.setPen(QPen(border_color, 2))
            painter.drawRoundedRect(x, 15, step_width - 10, 50, 8, 8)
            
            # 绘制文本
            painter.setPen(QPen(text_color))
            painter.setFont(QFont("Microsoft YaHei", 9, QFont.Weight.Bold))
            
            # From -> To
            from_name = step["from"].replace("_extractor", "").replace("_agent", "").title()
            to_name = step["to"].replace("_extractor", "").replace("_agent", "").title()
            painter.drawText(x + 5, 35, f"{from_name} → {to_name}")
            
            # 数据类型
            painter.setFont(QFont("Microsoft YaHei", 8))
            painter.setPen(QPen(subtext_color))
            painter.drawText(x + 5, 52, step["type"])
            
            # 时间
            painter.drawText(x + 5, 65, step["time"])
            
            # 绘制箭头（如果不是最后一个）
            if i < len(self.flow_steps) - 1:
                arrow_x = x + step_width - 5
                painter.setPen(QPen(border_color, 2))
                painter.drawLine(arrow_x, 40, arrow_x + 15, 40)
                # 箭头头部
                painter.drawLine(arrow_x + 10, 35, arrow_x + 15, 40)
                painter.drawLine(arrow_x + 10, 45, arrow_x + 15, 40)


class AutoGenVisualizationDialog(QDialog):
    """AutoGen 多智能体可视化对话框"""
    
    # 信号定义
    log_signal = Signal(str, str)  # agent_id, message
    response_signal = Signal(str, str)  # agent_id, response
    status_signal = Signal(str, str)  # agent_id, status
    flow_signal = Signal(str, str, str)  # from_agent, to_agent, data_type
    
    def __init__(self, parent=None, theme: str = "dark"):
        """初始化对话框
        
        Args:
            parent: 父窗口
            theme: 当前主题 "light" 或 "dark"
        """
        super().__init__(parent)
        
        # 设置全局主题
        set_theme(theme)
        
        self.setWindowTitle("🤖 AutoGen 多智能体系统")
        self.setMinimumSize(1000, 700)
        self.resize(1200, 800)
        
        # 创建智能体卡片
        self.agent_cards: Dict[str, AgentCard] = {}
        self.flow_widget: Optional[DataFlowWidget] = None
        
        self._init_ui()
        self._connect_signals()
    
    def set_theme(self, theme: str):
        """设置主题并刷新界面
        
        Args:
            theme: "light" 或 "dark"
        """
        set_theme(theme)
        self._refresh_theme()
    
    def _refresh_theme(self):
        """刷新所有组件的主题样式"""
        dark = is_dark_theme()
        
        # 根据主题设置颜色
        text_color = "#000000" if not dark else "#ffffff"
        subtext_color = "#666666" if not dark else "#aaaaaa"
        dialog_bg = "#f0f0f0" if not dark else "#353535"
        # 信息传递区域：深色主题使用主窗口背景色，绿色边框
        flow_bg = "#f5f5f5" if not dark else "#353535"
        flow_border = "#cccccc" if not dark else "#4caf50"
        
        # 刷新对话框背景
        self.setStyleSheet(f"QDialog {{ background-color: {dialog_bg}; }}")
        
        # 刷新标题标签
        self.title_label.setStyleSheet(f"font-size: 18px; font-weight: bold; color: {text_color};")
        self.flow_title.setStyleSheet(f"font-size: 14px; font-weight: bold; color: {text_color}; margin-top: 8px;")
        self.log_title.setStyleSheet(f"font-size: 14px; font-weight: bold; color: {text_color}; margin-top: 8px;")
        
        # 刷新信息传递区域外框
        self.flow_frame.setStyleSheet(f"""
            QFrame {{
                background-color: {flow_bg};
                border: 1px solid {flow_border};
                border-radius: 8px;
            }}
        """)
        
        # 刷新所有智能体卡片
        for agent_id, card in self.agent_cards.items():
            card._refresh_theme(dark)
        
        # 刷新数据流组件
        if self.flow_widget:
            self.flow_widget.update()
        
        # 刷新关闭按钮
        close_btn_hover = "#b71c1c" if dark else "#d32f2f"
        self.close_button.setStyleSheet(f"""
            QPushButton {{
                padding: 8px 24px;
                border-radius: 4px;
                background-color: #f44336;
                color: white;
                font-size: 12px;
            }}
            QPushButton:hover {{
                background-color: {close_btn_hover};
            }}
        """)
        
        # 刷新总体状态
        self._refresh_total_status(dark)
    
    def _init_ui(self):
        """初始化UI"""
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(16)
        main_layout.setContentsMargins(16, 16, 16, 16)
        
        # 检测当前主题
        dark = is_dark_theme()
        
        # 根据主题设置颜色 - 与主GUI保持一致
        # 主GUI浅色主题: 窗口背景#f0f0f0, 基础背景white, 交替行#f5f5f5
        text_color = "#000000" if not dark else "#ffffff"
        subtext_color = "#666666" if not dark else "#aaaaaa"
        dialog_bg = "#f0f0f0" if not dark else "#353535"
        # 信息传递区域：深色主题使用主窗口背景色，绿色边框
        flow_bg = "#f5f5f5" if not dark else "#353535"
        flow_border = "#cccccc" if not dark else "#4caf50"
        
        # 标题区域
        header_layout = QHBoxLayout()
        self.title_label = QLabel("🤖 AutoGen 多智能体协作系统")
        self.title_label.setStyleSheet(f"font-size: 18px; font-weight: bold; color: {text_color};")
        header_layout.addWidget(self.title_label)
        header_layout.addStretch()
        
        # 总体状态
        self.total_status_label = QLabel("准备就绪")
        self._apply_total_status_style("ready", dark)
        header_layout.addWidget(self.total_status_label)
        
        main_layout.addLayout(header_layout)
        
        # 智能体卡片区域
        agents_layout = QHBoxLayout()
        agents_layout.setSpacing(16)
        
        # Agent 1: 订单信息提取器
        self.agent_cards["order_extractor"] = AgentCard(
            "order_extractor",
            "智能体 1 - 订单提取器",
            "从订单HTML中提取关键信息"
        )
        self.agent_cards["order_extractor"].clicked.connect(self._on_card_clicked)
        agents_layout.addWidget(self.agent_cards["order_extractor"])
        
        # Agent 2: 配置信息提取器
        self.agent_cards["config_extractor"] = AgentCard(
            "config_extractor", 
            "智能体 2 - 配置提取器",
            "从配置文本中提取关键信息"
        )
        self.agent_cards["config_extractor"].clicked.connect(self._on_card_clicked)
        agents_layout.addWidget(self.agent_cards["config_extractor"])
        
        # Agent 3: 核查审核员
        self.agent_cards["verification_agent"] = AgentCard(
            "verification_agent",
            "智能体 3 - 核查审核员",
            "对比验证订单与配置信息"
        )
        self.agent_cards["verification_agent"].clicked.connect(self._on_card_clicked)
        agents_layout.addWidget(self.agent_cards["verification_agent"])
        
        main_layout.addLayout(agents_layout)
        
        # 信息传递路径标题
        self.flow_title = QLabel("📊 信息传递路径")
        self.flow_title.setStyleSheet(f"font-size: 14px; font-weight: bold; color: {text_color}; margin-top: 8px;")
        main_layout.addWidget(self.flow_title)
        
        # 数据流可视化区域
        self.flow_frame = QFrame()
        self.flow_frame.setStyleSheet(f"""
            QFrame {{
                background-color: {flow_bg};
                border: 1px solid {flow_border};
                border-radius: 8px;
            }}
        """)
        flow_layout = QVBoxLayout(self.flow_frame)
        flow_layout.setContentsMargins(8, 8, 8, 8)
        
        self.flow_widget = DataFlowWidget()
        flow_layout.addWidget(self.flow_widget)
        
        main_layout.addWidget(self.flow_frame)
        
        # 系统日志区域
        self.log_title = QLabel("📝 系统日志")
        self.log_title.setStyleSheet(f"font-size: 14px; font-weight: bold; color: {text_color}; margin-top: 8px;")
        main_layout.addWidget(self.log_title)
        
        self.system_log = QTextEdit()
        self.system_log.setReadOnly(True)
        # 系统日志保持深色背景（类似终端风格）
        self.system_log.setStyleSheet("""
            QTextEdit {
                background-color: #1e1e1e;
                color: #d4d4d4;
                border: 1px solid #333;
                border-radius: 8px;
                padding: 8px;
                font-family: 'Consolas', 'Monaco', monospace;
                font-size: 11px;
            }
        """)
        main_layout.addWidget(self.system_log)
        
        # 底部按钮
        button_layout = QHBoxLayout()
        button_layout.addStretch()
        
        self.close_button = QPushButton("关闭")
        close_btn_hover = "#b71c1c" if dark else "#d32f2f"
        self.close_button.setStyleSheet(f"""
            QPushButton {{
                padding: 8px 24px;
                border-radius: 4px;
                background-color: #f44336;
                color: white;
                font-size: 12px;
            }}
            QPushButton:hover {{
                background-color: {close_btn_hover};
            }}
        """)
        self.close_button.clicked.connect(self.hide)
        button_layout.addWidget(self.close_button)
        
        main_layout.addLayout(button_layout)
        
        # 设置对话框样式
        self.setStyleSheet(f"""
            QDialog {{
                background-color: {dialog_bg};
            }}
        """)
    
    def _apply_total_status_style(self, status: str, dark: bool = None):
        """应用总体状态样式"""
        if dark is None:
            dark = is_dark_theme()
        
        status_configs = {
            "ready": {
                "text": "准备就绪",
                "light": ("#e8f5e9", "#4caf50"),
                "dark": ("#1a472a", "#4ade80")
            },
            "running": {
                "text": "执行中...",
                "light": ("#fff3e0", "#f57c00"),
                "dark": ("#4a3720", "#ffb74d")
            },
            "success": {
                "text": "执行成功",
                "light": ("#e8f5e9", "#4caf50"),
                "dark": ("#1a472a", "#4ade80")
            },
            "error": {
                "text": "执行失败",
                "light": ("#ffebee", "#f44336"),
                "dark": ("#4a2020", "#f87171")
            },
        }
        
        config = status_configs.get(status, status_configs["ready"])
        bg_color, text_color = config["dark"] if dark else config["light"]
        display_text = config["text"]
        
        self.total_status_label.setText(display_text)
        self.total_status_label.setStyleSheet(f"""
            QLabel {{
                padding: 6px 16px;
                border-radius: 16px;
                background-color: {bg_color};
                color: {text_color};
                font-size: 12px;
                font-weight: bold;
            }}
        """)
    
    def _refresh_total_status(self, dark: bool):
        """刷新总体状态样式"""
        # 获取当前状态文字
        current_text = self.total_status_label.text()
        
        # 根据当前文字判断状态
        status = "ready"
        if "执行中" in current_text:
            status = "running"
        elif "成功" in current_text:
            status = "success"
        elif "失败" in current_text:
            status = "error"
        
        self._apply_total_status_style(status, dark)
    
    def _on_card_clicked(self, agent_id: str, response: str):
        """处理智能体卡片点击事件 - 弹出详情窗口"""
        # 获取智能体名称
        agent_names = {
            "order_extractor": "智能体 1 - 订单提取器",
            "config_extractor": "智能体 2 - 配置提取器",
            "verification_agent": "智能体 3 - 核查审核员"
        }
        agent_name = agent_names.get(agent_id, agent_id)
        
        # 创建并显示详情对话框
        detail_dialog = AgentResponseDetailDialog(agent_name, response, self)
        detail_dialog.exec()
    
    def _connect_signals(self):
        """连接内部信号"""
        self.log_signal.connect(self._on_log)
        self.response_signal.connect(self._on_response)
        self.status_signal.connect(self._on_status)
        self.flow_signal.connect(self._on_flow)
    
    @Slot(str, str)
    def _on_log(self, agent_id: str, message: str):
        """处理日志信号"""
        if agent_id in self.agent_cards:
            self.agent_cards[agent_id].add_log(message)
        # 也添加到系统日志
        self._add_system_log(f"[{agent_id}] {message}")
    
    @Slot(str, str)
    def _on_response(self, agent_id: str, response: str):
        """处理响应信号"""
        if agent_id in self.agent_cards:
            self.agent_cards[agent_id].set_response(response)
    
    @Slot(str, str)
    def _on_status(self, agent_id: str, status: str):
        """处理状态信号"""
        if agent_id in self.agent_cards:
            self.agent_cards[agent_id].set_status(status)
    
    @Slot(str, str, str)
    def _on_flow(self, from_agent: str, to_agent: str, data_type: str):
        """处理数据流信号"""
        self.flow_widget.add_flow_step(from_agent, to_agent, data_type)
    
    def _add_system_log(self, message: str):
        """添加系统日志"""
        timestamp = time.strftime("%H:%M:%S")
        self.system_log.append(f"[{timestamp}] {message}")
        # 滚动到底部
        scrollbar = self.system_log.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())
    
    # ============ 公共接口方法 ============
    
    def agent_log(self, agent_id: str, message: str):
        """记录智能体日志"""
        self.log_signal.emit(agent_id, message)
    
    def agent_response(self, agent_id: str, response: str):
        """设置智能体响应"""
        self.response_signal.emit(agent_id, response)
    
    def agent_status(self, agent_id: str, status: str):
        """设置智能体状态"""
        self.status_signal.emit(agent_id, status)
    
    def add_data_flow(self, from_agent: str, to_agent: str, data_type: str):
        """添加数据流"""
        self.flow_signal.emit(from_agent, to_agent, data_type)
    
    def set_total_status(self, status: str, text: str = None):
        """设置总体状态"""
        dark = is_dark_theme()
        
        status_configs = {
            "ready": {
                "text": "准备就绪",
                "light": ("#e8f5e9", "#4caf50"),
                "dark": ("#1a472a", "#4ade80")
            },
            "running": {
                "text": "执行中...",
                "light": ("#fff3e0", "#f57c00"),
                "dark": ("#4a3720", "#ffb74d")
            },
            "success": {
                "text": "执行成功",
                "light": ("#e8f5e9", "#4caf50"),
                "dark": ("#1a472a", "#4ade80")
            },
            "error": {
                "text": "执行失败",
                "light": ("#ffebee", "#f44336"),
                "dark": ("#4a2020", "#f87171")
            },
        }
        
        config = status_configs.get(status, status_configs["ready"])
        bg_color, text_color = config["dark"] if dark else config["light"]
        display_text = config["text"]
        
        if text:
            display_text = text
        
        self.total_status_label.setText(display_text)
        self.total_status_label.setStyleSheet(f"""
            QLabel {{
                padding: 6px 16px;
                border-radius: 16px;
                background-color: {bg_color};
                color: {text_color};
                font-size: 12px;
                font-weight: bold;
            }}
        """)
    
    def reset(self):
        """重置所有状态"""
        for agent_id, card in self.agent_cards.items():
            card.set_status("idle")
            card.log_text.clear()
            card.log_messages.clear()
            card.response_text_widget.clear()
            card.response_text = ""
        
        self.flow_widget.clear_flows()
        self.system_log.clear()
        self.set_total_status("ready")
    
    def closeEvent(self, event):
        """关闭事件处理"""
        # 隐藏而不是关闭
        event.ignore()
        self.hide()


# 测试代码
if __name__ == "__main__":
    import sys
    from PySide6.QtWidgets import QApplication
    
    app = QApplication(sys.argv)
    
    dialog = AutoGenVisualizationDialog()
    dialog.show()
    
    # 模拟数据
    QTimer.singleShot(1000, lambda: dialog.agent_status("order_extractor", "running"))
    QTimer.singleShot(1500, lambda: dialog.agent_log("order_extractor", "开始分析订单HTML..."))
    QTimer.singleShot(2000, lambda: dialog.agent_log("order_extractor", "检测到订单表格..."))
    QTimer.singleShot(2500, lambda: dialog.agent_status("config_extractor", "running"))
    QTimer.singleShot(3000, lambda: dialog.agent_log("config_extractor", "开始分析配置文本..."))
    QTimer.singleShot(3500, lambda: dialog.agent_response("order_extractor", '{"1.序号": "1", "2.产品名称": "测试产品"}'))
    QTimer.singleShot(4000, lambda: dialog.agent_status("order_extractor", "success"))
    QTimer.singleShot(4500, lambda: dialog.add_data_flow("order_extractor", "verification_agent", "订单信息"))
    QTimer.singleShot(5000, lambda: dialog.agent_status("config_extractor", "success"))
    QTimer.singleShot(5500, lambda: dialog.add_data_flow("config_extractor", "verification_agent", "配置信息"))
    QTimer.singleShot(6000, lambda: dialog.agent_status("verification_agent", "running"))
    QTimer.singleShot(6500, lambda: dialog.agent_log("verification_agent", "开始核查比对..."))
    QTimer.singleShot(7000, lambda: dialog.agent_status("verification_agent", "success"))
    QTimer.singleShot(7500, lambda: dialog.set_total_status("success", "核查完成"))
    
    sys.exit(app.exec())
