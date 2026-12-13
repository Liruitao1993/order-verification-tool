# -*- coding: utf-8 -*-
"""配置输入框（支持把 zip/rar/txt 直接拖进来）"""

import logging
import os

from PySide6.QtWidgets import QTextEdit
from PySide6.QtCore import Qt, Signal

from config_archive import ConfigArchiveError, describe_candidates, read_config_text

logger = logging.getLogger("GUI_Main")


class ConfigTextEdit(QTextEdit):
    """
    生产配置输入框

    在普通 QTextEdit 基础上支持拖入文件：
    - 拖入 .zip：自动在压缩包内定位「生产测试架配置参数-…」这类配置文件并填入；
    - 拖入 .txt/.csv 等文本：直接解码填入；
    - 拖入其他格式：给出明确提示，不做静默失败。
    """

    # 拖放结果提示：(消息, 是否成功)
    drop_result_signal = Signal(str, bool, str)  # 消息, 是否成功, 来源文件路径

    DROP_EXTENSIONS = ('.zip', '.jar', '.rar', '.7z', '.tar', '.gz', '.tgz', '.bz2', '.xz',
                       '.txt', '.text', '.csv', '.log', '.ini', '.cfg', '.dat', '.conf')

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        # 最近一次载入的压缩包里的 .bin 文件名（= 订单侧「产品软件信息」）
        self.last_bin_files = []
        # 最近一次选定的配置文件在包内的相对路径（用于取第 2 层目录名当产品名称）
        self.last_archive_member = ''
        # 包内文件清单与压缩包文件名（写进配置落盘文件头部，agent 靠它看目录结构）
        self.last_archive_members = []
        self.last_archive_name = ''
        # 最近一次拖入的完整解析结果（订单号/产品名/文件清单等，给员工看）
        self.last_load_result = {}
        self.setPlaceholderText(
            "在此粘贴生产配置信息，或直接把配置压缩包（.zip）拖进来：\n"
            "程序会自动在包内查找「生产测试架配置参数-…」这样的配置文件并读取内容。"
        )

    def get_bin_files(self):
        """返回最近一次载入的压缩包内的 .bin 文件名列表"""
        return list(self.last_bin_files or [])

    def get_archive_paths(self):
        """返回包内相对路径（选定的配置文件 member），配置侧据此取第 2 层目录名"""
        return [self.last_archive_member] if self.last_archive_member else []

    def get_archive_members(self):
        """返回包内文件清单（写进配置落盘文件头部，供 Agent 判断目录与 .bin）"""
        return list(self.last_archive_members or [])

    def get_archive_name(self):
        """返回压缩包文件名（不含路径）"""
        return self.last_archive_name or ''

    def get_last_load_result(self):
        """返回最近一次拖入的解析结果（含 member/members/bin_files/candidates/low_confidence 等）"""
        return dict(self.last_load_result or {})

    def clear_last_load_result(self):
        self.last_load_result = {}

    # ---------- 拖放事件 ----------

    @staticmethod
    def _local_paths(mime_data):
        """从拖放数据里取出本地文件路径列表（只认 file:// 本地文件）"""
        paths = []
        if not mime_data or not mime_data.hasUrls():
            return paths
        for url in mime_data.urls():
            if not url.isLocalFile():
                continue
            path = url.toLocalFile()
            if path:
                paths.append(path)
        return paths

    def _acceptable(self, mime_data) -> bool:
        paths = self._local_paths(mime_data)
        if not paths:
            return False
        return any(
            os.path.splitext(p)[1].lower() in self.DROP_EXTENSIONS or os.path.isdir(p)
            for p in paths
        )

    def dragEnterEvent(self, event):
        if self._acceptable(event.mimeData()):
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if self._acceptable(event.mimeData()):
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        paths = self._local_paths(event.mimeData())
        if not paths:
            super().dropEvent(event)
            return
        self.load_paths(paths)
        # 只要拖入的是受支持的配置文件/目录，就消费掉这次拖放：
        # 失败时已经弹过提示，不能让 QTextEdit 再把文件路径当文本插进来
        if self._acceptable(event.mimeData()):
            event.acceptProposedAction()
        else:
            super().dropEvent(event)

    # ---------- 载入逻辑 ----------

    def load_paths(self, paths) -> bool:
        """依次尝试载入拖入的文件，成功一个即返回 True（同时把结果信号发出去）"""
        for path in paths:
            try:
                result = self._load_single_path(path)
            except ConfigArchiveError as exc:
                self.drop_result_signal.emit(f"❌ {os.path.basename(path)}：{exc}", False, "")
                logger.warning(f"拖放载入配置失败: {path} -> {exc}")
                continue
            except Exception as exc:  # 兜底，避免拖放异常冒到 Qt 事件循环
                self.drop_result_signal.emit(f"❌ {os.path.basename(path)}：{exc}", False, "")
                logger.error(f"拖放载入配置异常: {path} -> {exc}")
                continue

            self.setPlainText(result['text'])
            self.last_bin_files = list(result.get('bin_files') or [])
            self.last_archive_member = result.get('member') or ''
            self.last_archive_members = list(result.get('members') or [])
            self.last_archive_name = result.get('archive') or os.path.basename(path)
            # 完整结果留给界面展示（解析出什么就给员工看什么）
            self.last_load_result = dict(result)
            self.last_load_result['source_path'] = path
            if self.last_bin_files:
                logger.info(f"压缩包内 .bin 文件：{self.last_bin_files}")
            detail = result['member']
            if result.get('encoding') and result['encoding'] != 'utf-8-sig':
                detail += f"，{result['encoding']}"
            candidates = result.get('candidates') or []
            if len(candidates) > 1:
                # 包里有多个同类配置时，把候选清单写进日志，便于人工确认选对了文件
                logger.info(f"压缩包内多个候选：{describe_candidates(candidates)}")
            if result.get('low_confidence'):
                # 文件名里没有「生产测试架配置参数」等关键词，按体积选的，提醒人工核对
                self.drop_result_signal.emit(
                    f"⚠️ 未识别到「生产测试架配置参数」文件名，已选用：{detail}"
                    f"（{len(result['text'])} 字），请核对内容是否正确", True, path
                )
                return True
            self.drop_result_signal.emit(
                f"✅ 已载入配置：{detail}（{len(result['text'])} 字）", True, path
            )
            return True
        return False

    def _load_single_path(self, path):
        """把单个拖入项解析成配置文本；目录则在其内部找 zip/文本"""
        if os.path.isdir(path):
            candidate = self._first_supported_in_dir(path)
            if not candidate:
                raise ConfigArchiveError("文件夹里没有找到 .zip 或配置文件")
            path = candidate
        return read_config_text(path)

    def _first_supported_in_dir(self, folder):
        """在文件夹里挑一个可解析的文件（优先 zip，其次文本）"""
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            return None

        zips, texts = [], []
        for name in names:
            full = os.path.join(folder, name)
            if not os.path.isfile(full):
                continue
            ext = os.path.splitext(name)[1].lower()
            if ext in ('.zip', '.jar'):
                zips.append(full)
            elif ext in self.DROP_EXTENSIONS:
                texts.append(full)
        return (zips or texts or [None])[0]
