# -*- coding: utf-8 -*-
"""
对话框模块（GUI 对话框统一出口）

B2 已从 main_gui.py 迁出：模型 / 服务端 / 爬虫任务 / OA / 提示词 / AI / 核查结果 / 缓存详情。
"""

from .base_dialog import BaseDialog
from .ai_config_dialog import AIConfigDialog
from .cache_detail_dialog import CacheDetailDialog
from .crawler_task_dialog import CrawlerTaskManagerDialog
from .model_config_dialog import AIModelConfigDialog
from .oa_config_dialog import OAConfigDialog
from .prompt_editor_dialog import PromptEditorDialog
from .server_config_dialog import ServerConfigDialog
from .verification_result_dialog import VerificationResultDialog

__all__ = [
    'BaseDialog',
    'AIModelConfigDialog',
    'ServerConfigDialog',
    'CrawlerTaskManagerDialog',
    'OAConfigDialog',
    'PromptEditorDialog',
    'AIConfigDialog',
    'VerificationResultDialog',
    'CacheDetailDialog',
]
