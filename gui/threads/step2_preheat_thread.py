# -*- coding: utf-8 -*-
"""
步骤2 预热线程（拖包即跑配置分析，与爬虫并行）

为什么要有它：正常流程是「拖包 → 爬虫抓单（1~2 分钟）→ 步骤1/2 并行 → 步骤3」，
其中步骤2（生产配置文本 → 10 字段）根本不需要订单 HTML，完全可以和爬虫同时跑。
拖包时先把它算完写进结果缓存，等爬虫回来时步骤2 直接命中缓存，等于白省几十秒。

实现上刻意复用 ``verification_thread.run_step2_extract()``（正式链路用的同一份代码），
所以提示词、归一化、派生字段、缓存键都与正式核查完全一致——不一致就命不中缓存了。
"""

import logging

from PySide6.QtCore import QThread, Signal

from result_cache import ResultCache
from verification_thread import resolve_model_config, run_step2_extract

logger = logging.getLogger("GUI_Step2Preheat")


class Step2PreheatThread(QThread):
    """拖包后立刻分析配置（不依赖订单）"""

    log_signal = Signal(str)              # 日志（主线程写进日志页）
    finished_signal = Signal(bool, str)   # 成功, 说明（一句话，员工能看懂）

    def __init__(self, zhipu_ai, config_text: str, prompts: dict, config=None,
                 user_serial: str = '', user_name: str = '',
                 bin_files=None, archive_paths=None, parent=None):
        super().__init__(parent)
        self.zhipu_ai = zhipu_ai
        self.config_text = config_text or ''
        self.prompts = prompts or {}
        self.config = config
        self.user_serial = user_serial or ''
        self.user_name = user_name or ''
        self.bin_files = list(bin_files or [])
        self.archive_paths = list(archive_paths or [])
        self._stopped = False

    def stop(self):
        """请求停止（下一次重试前退出）"""
        self._stopped = True

    def _log(self, message: str):
        try:
            self.log_signal.emit(message)
        except Exception:  # 窗口已销毁时忽略
            pass

    def run(self):
        if not self.config_text.strip():
            self.finished_signal.emit(False, "配置文本为空，跳过预热")
            return
        if self.zhipu_ai is None:
            self.finished_signal.emit(False, "AI 未初始化，跳过预热")
            return

        try:
            prompt = self.prompts.get('config_prompt', '')
            model = resolve_model_config(self.config, 'step2_model', 'glm-4.6v-flash')
            max_retries = 3
            try:
                if self.config is not None:
                    max_retries = int(self.config.get('SETTINGS', 'max_retries', fallback='3'))
            except Exception:
                max_retries = 3

            self._log("⏳ 步骤2预热：抓单的同时先分析配置…")
            result = run_step2_extract(
                zhipu_ai=self.zhipu_ai,
                cache=ResultCache(),
                config_text=self.config_text,
                user_serial=self.user_serial,
                user_name=self.user_name,
                prompt=prompt,
                model=model,
                max_retries=max_retries,
                force_refresh=False,
                bin_files=self.bin_files,
                archive_paths=self.archive_paths,
                log=self._log,
                on_status=lambda state, cached: None,
                is_stopped=lambda: self._stopped,
            )
        except Exception as exc:  # noqa: BLE001 - 预热失败绝不能影响主流程
            logger.warning("步骤2预热失败（忽略）：%s", exc)
            self.finished_signal.emit(False, f"预热失败：{exc}")
            return

        if self._stopped:
            self.finished_signal.emit(False, "预热已取消")
            return
        if not result:
            self.finished_signal.emit(False, "配置分析返回空，核查时会重试")
            return

        product = str(result.get('产品名称') or '').strip()
        detail = f"，产品：{product}" if product else ''
        self.finished_signal.emit(True, f"配置已预先分析完成{detail}（抓单结束后可直接比对）")
