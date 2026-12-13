#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
OA 登录会话管理（P0 + P1）

解决两个问题：
    1. 每次抓取都重新登录：把 Playwright 的 storage_state（cookie + localStorage）
       落到本地文件，下次直接用；
    2. 每次抓取都冷启动浏览器：服务进程内保持一个常驻 browser/context，
       任务只新开 page，用完关 page、不关浏览器。

配套能力：
    - 会话保活：空闲时定期用 context.request 打一次轻量请求，避免服务端 session 过期；
    - 空闲回收：超过 idle_timeout 没有任务就关闭浏览器，下次按需重建；
    - 崩溃自愈：browser.is_connected() 为假时自动重建；
    - 单独运行时（managed=False）依旧会保存登录态，退出时关闭浏览器。

配置（config.ini [OA]，都可缺省）：
    state_dir              登录态目录，默认 %LOCALAPPDATA%\\订单审核工具\\sessions
    headless               true/false，默认 false（有头，便于人工登录兜底）
    idle_timeout_minutes   空闲多少分钟回收浏览器，默认 15
    heartbeat_seconds      保活间隔秒数，默认 300，0 表示关闭保活
"""

import asyncio
import logging
import os
import re
import time
from contextlib import asynccontextmanager

logger = logging.getLogger("OASession")

DEFAULT_IDLE_TIMEOUT_MINUTES = 15
DEFAULT_HEARTBEAT_SECONDS = 300

# 与 order_crawler 保持一致的浏览器候选顺序
BROWSER_CANDIDATES = (
    {"channel": "msedge", "name": "Microsoft Edge"},
    {"channel": "chrome", "name": "Google Chrome"},
    {"channel": None, "name": "Bundled Chromium"},
)

# 登录页特征 / 已登录特征
LOGIN_FORM_SELECTOR = 'input[id="login_username"]'
LOGGED_IN_SELECTOR = 'a, .menu, .sidebar, [class*="menu"], [class*="nav"]'

# 共享的 Playwright 实例（进程级，永不随单个任务退出）
_playwright_instance = None
_playwright_lock = asyncio.Lock()


async def get_playwright():
    """获取进程级共享的 Playwright 实例（首次调用时启动）"""
    global _playwright_instance
    async with _playwright_lock:
        if _playwright_instance is None:
            from playwright.async_api import async_playwright

            _playwright_instance = await async_playwright().start()
            logger.info("Playwright 驱动已启动（进程级共享）")
        return _playwright_instance


def read_oa_config():
    """从 config.ini 读取会话相关设置（缺省走默认值）"""
    import configparser

    cfg = configparser.ConfigParser()
    base_dir = os.path.dirname(os.path.abspath(__file__))
    cfg.read(os.path.join(base_dir, "config.ini"), encoding="utf-8")
    section = cfg["OA"] if cfg.has_section("OA") else {}
    settings = cfg["SETTINGS"] if cfg.has_section("SETTINGS") else {}

    def as_bool(value, default=False):
        if value is None or str(value).strip() == "":
            return default
        return str(value).strip().lower() in ("1", "true", "yes", "on")

    def as_int(value, default):
        try:
            return int(str(value).strip())
        except (TypeError, ValueError):
            return default

    return {
        "login_url": section.get("login_url", ""),
        "username": section.get("username", ""),
        "password": section.get("password", ""),
        "state_dir": section.get("state_dir", "").strip(),
        "headless": as_bool(section.get("headless", ""), default=False),
        "idle_timeout_minutes": as_int(
            section.get("idle_timeout_minutes", ""), DEFAULT_IDLE_TIMEOUT_MINUTES
        ),
        "heartbeat_seconds": as_int(
            section.get("heartbeat_seconds", ""), DEFAULT_HEARTBEAT_SECONDS
        ),
    }


def default_state_dir() -> str:
    """默认登录态目录：用户本地数据目录，不进仓库"""
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "订单审核工具", "sessions")


def _safe_filename(text: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "_", str(text or "").strip())
    return cleaned or "default"


class BrowserSession:
    """
    一个账号的常驻浏览器会话。

    生命周期：
        ensure_started() -> new_page() ... release_page() -> (空闲) close()
    """

    def __init__(
        self,
        login_url: str = "",
        username: str = "",
        headless: bool = False,
        state_dir: str = "",
        idle_timeout_minutes: int = DEFAULT_IDLE_TIMEOUT_MINUTES,
        heartbeat_seconds: int = DEFAULT_HEARTBEAT_SECONDS,
        managed: bool = True,
    ):
        self.login_url = login_url or ""
        self.username = username or ""
        self.headless = bool(headless)
        self.state_dir = state_dir or default_state_dir()
        self.idle_timeout = max(int(idle_timeout_minutes or 0), 0) * 60
        self.heartbeat_seconds = max(int(heartbeat_seconds or 0), 0)
        self.managed = managed

        self._browser = None
        self._context = None
        self._start_lock = asyncio.Lock()
        self._active_pages = 0
        self._last_used = time.time()
        self._heartbeat_task = None
        self.last_heartbeat = None  # (time, ok, detail)
        self.login_events = 0       # 本进程内真正执行登录的次数（含自动登录与人工登录）
        self.reused_sessions = 0    # 未出现登录表单、直接复用登录态的次数

    # ------------------------------------------------------------ 基础属性

    @property
    def state_path(self) -> str:
        account = _safe_filename(self.username or "default")
        return os.path.join(self.state_dir, f"session_{account}.json")

    def has_state(self) -> bool:
        try:
            return os.path.isfile(self.state_path) and os.path.getsize(self.state_path) > 2
        except OSError:
            return False

    @property
    def idle_seconds(self) -> float:
        return max(0.0, time.time() - self._last_used)

    def is_connected(self) -> bool:
        try:
            return bool(self._browser and self._browser.is_connected())
        except Exception:
            return False

    # ------------------------------------------------------------ 启停

    async def ensure_started(self):
        """确保 browser/context 可用；不可用则重建"""
        if self.is_connected() and self._context is not None:
            return
        async with self._start_lock:
            if self.is_connected() and self._context is not None:
                return
            await self._start()

    async def _start(self):
        playwright = await get_playwright()
        browser = await self._launch_browser(playwright)

        state = self.state_path if self.has_state() else None
        context_args = {
            "viewport": {"width": 1920, "height": 1080},
            "ignore_https_errors": True,
        }
        if state:
            context_args["storage_state"] = state

        try:
            self._context = await browser.new_context(**context_args)
            logger.info("浏览器会话已创建（%s）", "复用登录态" if state else "无登录态，将执行登录")
        except Exception as exc:
            # 登录态文件损坏时不能让整个会话起不来
            logger.warning("加载登录态失败，回退为全新会话：%s", exc)
            if self.has_state():
                try:
                    os.replace(self.state_path, self.state_path + ".broken")
                except OSError:
                    pass
            context_args.pop("storage_state", None)
            self._context = await browser.new_context(**context_args)

        self._browser = browser
        self._last_used = time.time()
        self._start_heartbeat()

    async def _launch_browser(self, playwright):
        errors = []
        for config in BROWSER_CANDIDATES:
            args = [
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-dev-shm-usage",
                "--disable-blink-features=AutomationControlled",
            ]
            if not self.headless:
                args.append("--start-maximized")
            launch_args = {"headless": self.headless, "args": args}
            if config["channel"]:
                launch_args["channel"] = config["channel"]
            try:
                browser = await playwright.chromium.launch(**launch_args)
                logger.info("浏览器已启动：%s（headless=%s）", config["name"], self.headless)
                return browser
            except Exception as exc:
                errors.append(f"{config['name']}: {exc}")
                logger.warning("启动 %s 失败: %s", config["name"], exc)

        raise RuntimeError(
            "无法启动任何浏览器。请确保已安装 Edge 或 Chrome，"
            "或运行 'python -m playwright install chromium'。\n" + "\n".join(errors)
        )

    async def new_page(self):
        """新开一个 page（context 复用，登录态共享）"""
        await self.ensure_started()
        page = await self._context.new_page()
        self._active_pages += 1
        self._last_used = time.time()
        return page

    async def release_page(self, page):
        """关闭单个 page，浏览器与登录态保留"""
        self._active_pages = max(0, self._active_pages - 1)
        self._last_used = time.time()
        if page is None:
            return
        try:
            if not page.is_closed():
                await page.close()
        except Exception as exc:
            logger.debug("关闭页面失败（忽略）：%s", exc)

    async def save_state(self):
        """把当前 cookie/localStorage 落盘，供下次复用"""
        if self._context is None:
            return False
        try:
            os.makedirs(self.state_dir, exist_ok=True)
            temp_path = self.state_path + ".tmp"
            await self._context.storage_state(path=temp_path)
            os.replace(temp_path, self.state_path)
            logger.info("登录态已保存：%s", self.state_path)
            return True
        except Exception as exc:
            logger.warning("保存登录态失败：%s", exc)
            return False

    async def clear_state(self):
        """废弃当前登录态（下次强制重新登录）"""
        await self.close()
        try:
            if os.path.isfile(self.state_path):
                os.replace(self.state_path, self.state_path + ".expired")
        except OSError as exc:
            logger.warning("清理登录态失败：%s", exc)

    async def close(self):
        """彻底关闭浏览器（空闲回收 / 服务退出）"""
        self._stop_heartbeat()
        context, browser = self._context, self._browser
        self._context = None
        self._browser = None
        if context is not None:
            try:
                await context.close()
            except Exception as exc:
                logger.debug("关闭 context 失败（忽略）：%s", exc)
        if browser is not None:
            try:
                await browser.close()
            except Exception as exc:
                logger.debug("关闭浏览器失败（忽略）：%s", exc)
        logger.info("浏览器会话已关闭")

    # ------------------------------------------------------------ 保活与自愈

    def _start_heartbeat(self):
        if not self.managed or self.heartbeat_seconds <= 0:
            return
        if self._heartbeat_task and not self._heartbeat_task.done():
            return
        try:
            self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())
        except RuntimeError:
            # 没有事件循环（同步上下文）时跳过保活
            self._heartbeat_task = None

    def _stop_heartbeat(self):
        task = self._heartbeat_task
        self._heartbeat_task = None
        if task and not task.done():
            task.cancel()

    async def _heartbeat_loop(self):
        while True:
            await asyncio.sleep(self.heartbeat_seconds)
            try:
                if not self.is_connected():
                    return
                # 空闲回收：没有任务在跑且超过 idle_timeout
                if self._active_pages == 0 and self.idle_timeout and self.idle_seconds > self.idle_timeout:
                    logger.info("会话空闲 %.0f 秒，回收浏览器", self.idle_seconds)
                    self._heartbeat_task = None  # 避免 close() 里把自己 cancel 掉
                    try:
                        await self.close()
                    finally:
                        return
                if self._active_pages == 0:
                    await self.heartbeat_once()
            except asyncio.CancelledError:
                return
            except Exception as exc:
                logger.debug("心跳异常（忽略）：%s", exc)

    async def heartbeat_once(self):
        """用 context 的 cookie 打一次轻量请求，保持服务端 session 活跃"""
        if self._context is None or not self.login_url:
            return False
        try:
            response = await self._context.request.get(self.login_url, timeout=20000)
            body = ""
            try:
                body = (await response.text())[:4000]
            except Exception:
                pass
            needs_login = ("login_username" in body) or ("userLogin" in (response.url or ""))
            ok = response.status == 200 and not needs_login
            self.last_heartbeat = (time.time(), ok, f"HTTP {response.status}")
            if not ok:
                logger.warning("登录态保活失败：%s，下次任务将重新登录", self.last_heartbeat[2])
            return ok
        except Exception as exc:
            self.last_heartbeat = (time.time(), False, str(exc))
            logger.debug("保活请求异常（忽略）：%s", exc)
            return False

    # ------------------------------------------------------------ 观测

    async def status(self) -> dict:
        return {
            "account": self.username,
            "started": self.is_connected(),
            "has_state": self.has_state(),
            "state_path": self.state_path,
            "active_pages": self._active_pages,
            "idle_seconds": round(self.idle_seconds, 1),
            "idle_timeout_seconds": self.idle_timeout,
            "heartbeat_seconds": self.heartbeat_seconds,
            "last_heartbeat": (
                {"time": round(self.last_heartbeat[0], 1), "ok": self.last_heartbeat[1],
                 "detail": self.last_heartbeat[2]}
                if self.last_heartbeat else None
            ),
            "login_events": self.login_events,
            "reused_sessions": self.reused_sessions,
            "headless": self.headless,
        }


# ---------------------------------------------------------------- 会话注册表

_sessions = {}


def get_session(login_url: str = "", username: str = "", **overrides) -> BrowserSession:
    """按账号取（或创建）常驻会话；同一账号始终复用同一个实例"""
    cfg = read_oa_config()
    login_url = login_url or cfg["login_url"]
    username = username or cfg["username"]
    key = (username or "default", login_url)

    session = _sessions.get(key)
    if session is None:
        session = BrowserSession(
            login_url=login_url,
            username=username,
            headless=overrides.get("headless", cfg["headless"]),
            state_dir=overrides.get("state_dir", cfg["state_dir"]),
            idle_timeout_minutes=overrides.get(
                "idle_timeout_minutes", cfg["idle_timeout_minutes"]
            ),
            heartbeat_seconds=overrides.get("heartbeat_seconds", cfg["heartbeat_seconds"]),
            managed=True,
        )
        _sessions[key] = session
        logger.info("创建会话：%s（登录态文件 %s）", key[0] or "default", session.state_path)
    return session


async def close_all_sessions():
    for session in list(_sessions.values()):
        try:
            await session.close()
        except Exception as exc:
            logger.debug("关闭会话失败（忽略）：%s", exc)
    _sessions.clear()


async def stop_playwright():
    """停止进程级 Playwright 驱动（服务退出时调用，避免残留子进程）"""
    global _playwright_instance
    if _playwright_instance is None:
        return
    try:
        await _playwright_instance.stop()
        logger.info("Playwright 驱动已停止")
    except Exception as exc:
        logger.debug("停止 Playwright 失败（忽略）：%s", exc)
    finally:
        _playwright_instance = None


async def shutdown():
    """彻底收尾：关浏览器 + 停驱动"""
    await close_all_sessions()
    await stop_playwright()


@asynccontextmanager
async def open_page_session(session: BrowserSession = None, managed_fallback: bool = False, **kwargs):
    """
    供 order_crawler 使用的页面上下文：
        - 传入 session：复用常驻浏览器，退出时只关 page 并保存登录态；
        - 不传：自建临时会话，退出时关闭浏览器（也保存登录态）。
    """
    owned = False
    if session is None:
        cfg = read_oa_config()
        session = BrowserSession(
            login_url=kwargs.get("login_url", cfg["login_url"]),
            username=kwargs.get("username", cfg["username"]),
            headless=kwargs.get("headless", cfg["headless"]),
            state_dir=kwargs.get("state_dir", cfg["state_dir"]),
            managed=managed_fallback,
        )
        owned = True

    page = await session.new_page()
    try:
        yield page
    finally:
        try:
            await session.save_state()
        except Exception as exc:
            logger.debug("退出时保存登录态失败（忽略）：%s", exc)
        await session.release_page(page)
        if owned:
            await session.close()
