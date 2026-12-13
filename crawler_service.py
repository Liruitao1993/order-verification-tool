import asyncio
import logging
import os
import sys
import time
import uuid
from contextlib import asynccontextmanager
from typing import List, Optional, Dict, Any
from fastapi import FastAPI, HTTPException, BackgroundTasks
from pydantic import BaseModel
import uvicorn
from order_crawler import crawl_order_info, get_order_type, is_change_order
from oa_session import get_session, shutdown as shutdown_sessions, read_oa_config

# 配置日志
# 打包成 exe 后工作目录下可能没有 logs/，先建出来，否则启动即 FileNotFoundError。
# 注意：onefile 模式下 __file__ 在临时解包目录，日志要落在 exe 所在目录。
if getattr(sys, 'frozen', False):
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(APP_DIR, "logs")
os.makedirs(LOG_DIR, exist_ok=True)
LOG_PATH = os.path.join(LOG_DIR, "crawler_service.log")
LOG_FORMAT = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
# /logs/tail 单次最多回读的字节数（太大文件只从尾部读，避免一次拉几十 MB）
MAX_TAIL_BYTES = 512 * 1024


def _setup_logging():
    """
    把日志同时写进 logs/crawler_service.log 和控制台。

    不用 logging.basicConfig：root 上已经有别处装的 handler 时它是空操作
    （实测日志文件根本没建，或者被别的 GBK handler 接管，GUI 里读到一堆乱码）。
    这里逐个 handler 检查：同一路径已有 utf-8 文件 handler 就复用，否则换掉。
    """
    root = logging.getLogger()
    root.setLevel(logging.INFO)

    target = os.path.abspath(LOG_PATH)
    has_file = has_console = False
    for handler in list(root.handlers):
        filename = getattr(handler, 'baseFilename', None)
        if filename and os.path.abspath(filename) == target:
            encoding = (getattr(handler, 'encoding', '') or '').lower().replace('-', '')
            if encoding == 'utf8':
                has_file = True
                continue
            # 老版本/别处装的 GBK 文件 handler：摘掉重装，否则 GUI 读到乱码
            root.removeHandler(handler)
            try:
                handler.close()
            except Exception:  # noqa: BLE001
                pass
            continue
        if filename is None and handler.__class__.__name__ == 'StreamHandler':
            has_console = True

    legacy_name = _rotate_legacy_log()
    formatter = logging.Formatter(LOG_FORMAT)
    if not has_file:
        file_handler = logging.FileHandler(LOG_PATH, encoding='utf-8', errors='replace')
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)
    if not has_console:
        console = logging.StreamHandler()
        console.setFormatter(formatter)
        root.addHandler(console)
    if legacy_name:
        logging.getLogger('CrawlerService').info(
            '旧日志不是 UTF-8，已另存为 %s，新日志重新开始写', os.path.basename(legacy_name))


def _rotate_legacy_log() -> str:
    """
    旧版本用系统默认编码（GBK）写过日志时，把老文件改名归档。

    否则同一个文件里前半段 GBK、后半段 UTF-8，无论按哪种编码解都会花掉一半。
    Returns: 归档后的文件名（没轮转则返回空串）
    """
    if not os.path.isfile(LOG_PATH) or os.path.getsize(LOG_PATH) == 0:
        return ''
    try:
        with open(LOG_PATH, 'rb') as handle:
            sample = handle.read()
    except OSError:
        return ''
    try:
        sample.decode('utf-8')
        return ''            # 已经是干净的 UTF-8
    except UnicodeDecodeError:
        pass
    legacy = os.path.join(LOG_DIR, time.strftime('crawler_service_legacy_%Y%m%d_%H%M%S.log'))
    try:
        os.replace(LOG_PATH, legacy)
        return legacy
    except OSError:
        return ''


class _PrintBridge:
    """
    把 print() 的 stdout/stderr 转成日志行。

    order_crawler / oa_session 通篇是 print（登录、切页签、抓字段快照…），
    只写 stdout 的话 GUI 通过 /logs/tail 读日志文件时一行都看不到。
    """

    def __init__(self, level=logging.INFO, tag='crawler'):
        self._level = level
        self._logger = logging.getLogger(tag)
        self._buffer = ''
        self.encoding = 'utf-8'
        self.errors = 'replace'

    def write(self, text):
        if not text:
            return 0
        self._buffer += text
        while '\n' in self._buffer:
            line, self._buffer = self._buffer.split('\n', 1)
            line = line.rstrip('\r')
            if line.strip():
                self._logger.log(self._level, line)
        return len(text)

    def flush(self):
        if self._buffer.strip():
            self._logger.log(self._level, self._buffer.rstrip('\r'))
        self._buffer = ''

    def isatty(self):
        return False

    def writable(self):
        return True

    def fileno(self):
        raise OSError('PrintBridge 不支持 fileno')

    def close(self):
        self.flush()


def install_output_bridge():
    """接管 stdout/stderr（控制台 handler 一律指向原始流，避免日志转圈）"""
    if getattr(sys, 'stdout', None) is None:
        sys.stdout = open(os.devnull, 'w', encoding='utf-8')  # windowed 模式没有控制台
    if getattr(sys, 'stderr', None) is None:
        sys.stderr = open(os.devnull, 'w', encoding='utf-8')
    stdout, stderr = sys.stdout, sys.stderr
    sys.stdout = _PrintBridge(logging.INFO, 'crawler')
    sys.stderr = _PrintBridge(logging.ERROR, 'crawler.err')
    # 关键：控制台 handler 不能写回 bridge，否则日志自己喂自己
    for handler in logging.getLogger().handlers:
        if isinstance(handler, logging.StreamHandler) and not hasattr(handler, 'baseFilename'):
            if handler.stream in (sys.stdout, sys.stderr):
                handler.setStream(stderr or stdout)


_setup_logging()
logger = logging.getLogger("CrawlerService")


@asynccontextmanager
async def lifespan(app):
    """服务生命周期：启动时不做重操作，退出时关闭常驻浏览器"""
    logger.info("爬虫服务启动（浏览器会话按需创建、常驻复用）")
    yield
    logger.info("爬虫服务退出，正在关闭浏览器会话...")
    await shutdown_sessions()


app = FastAPI(title="Order Crawler Service", version="1.1.0", lifespan=lifespan)

# 任务状态存储 (简单内存存储，实际生产可使用 Redis)
tasks: Dict[str, Dict[str, Any]] = {}

# 任务取消标志
task_cancel_flags: Dict[str, bool] = {}

# 运行中的任务对象 (用于强制取消)
running_tasks: Dict[str, asyncio.Task] = {}

# 串行闸门：同一浏览器会话不并发导航，任务按到达顺序排队
SESSION_LOCK = asyncio.Lock()

class CrawlRequest(BaseModel):
    order_number: str
    login_url: str = ""      # 留空 -> config.ini [OA]
    username: str = ""       # 留空 -> config.ini [OA]
    password: str = ""       # 留空 -> config.ini [OA]

class CrawlResponse(BaseModel):
    task_id: str
    status: str
    message: str


async def _acquire_session_slot(task_id: str, timeout_tick: float = 0.5) -> bool:
    """
    排队等待串行闸门；等待期间持续检查取消标志，避免已取消的任务仍占队。
    返回 True 表示拿到执行权。
    """
    while True:
        if task_cancel_flags.get(task_id):
            return False
        try:
            await asyncio.wait_for(SESSION_LOCK.acquire(), timeout=timeout_tick)
            return True
        except asyncio.TimeoutError:
            continue
        except asyncio.CancelledError:
            raise

async def run_crawl_task(task_id: str, request: CrawlRequest):
    """
    异步执行爬虫任务的后台函数

    流程：排队等待串行闸门 -> 复用常驻浏览器会话抓取 -> 释放闸门。
    抓取本身串行（同一浏览器会话不能并发导航），队列长度在 /crawl/tasks 可见。
    """
    tasks[task_id]["status"] = "queued"
    tasks[task_id]["message"] = "排队中：等待当前抓取任务结束"
    task_cancel_flags[task_id] = False
    acquired = False
    try:
        oa_cfg = read_oa_config()
        login_url = request.login_url or oa_cfg.get('login_url', '')
        username = request.username or oa_cfg.get('username', '')
        password = request.password or oa_cfg.get('password', '')
        session = get_session(login_url, username)
        tasks[task_id]["queued_at"] = time.time()

        acquired = await _acquire_session_slot(task_id)
        if not acquired:
            tasks[task_id]["status"] = "cancelled"
            tasks[task_id]["message"] = "排队期间被取消"
            logger.info(f"任务 {task_id} 在排队期间被取消")
            return

        tasks[task_id]["status"] = "running"
        tasks[task_id]["start_time"] = time.time()
        logger.info(
            f"开始爬虫任务 {task_id}: 订单号 {request.order_number}"
            f"（会话 {username or 'default'}，已有登录态={session.has_state()}）"
        )

        # 检查是否被取消
        if task_cancel_flags.get(task_id, False):
            tasks[task_id]["status"] = "cancelled"
            tasks[task_id]["message"] = "任务已被取消"
            logger.info(f"任务 {task_id} 在开始执行前被取消")
            return

        result = await crawl_order_info(
            request.order_number,
            login_url,
            username,
            password,
            cancel_flag=lambda: task_cancel_flags.get(task_id, False),
            session=session,
        )

        if result:
            # 如果抓取成功并保存了 HTML，则直接读取内容并返回
            logger.info(f"任务 {task_id} 爬虫结果键: {list(result.keys())}")
            logger.info(f"detail_html_saved: {result.get('detail_html_saved')}")
            logger.info(f"detail_html: {result.get('detail_html')}")

            if result.get("detail_html_saved") and result.get("detail_html"):
                html_path = result.get("detail_html")
                # 如果是相对路径，转换为绝对路径
                if not os.path.isabs(html_path):
                    html_path = os.path.abspath(html_path)

                logger.info(f"尝试读取 HTML 文件: {html_path}")
                logger.info(f"当前工作目录: {os.getcwd()}")

                if os.path.exists(html_path):
                    try:
                        with open(html_path, 'r', encoding='utf-8') as f:
                            result["html_content"] = f.read()
                        logger.info(f"已将 HTML 内容加载到任务 {task_id} 的结果中，长度: {len(result['html_content'])} 字符")
                    except Exception as read_e:
                        logger.error(f"读取 HTML 文件失败: {read_e}")
                else:
                    logger.warning(f"HTML 文件不存在: {html_path}")
                    # 列出当前目录的 HTML 文件
                    html_files = [f for f in os.listdir('.') if f.endswith('.html')]
                    logger.info(f"当前目录的 HTML 文件: {html_files}")
            else:
                logger.warning(f"未保存 HTML 文件或 detail_html 字段为空")

            tasks[task_id]["status"] = "completed"
            tasks[task_id]["result"] = result
            logger.info(f"任务 {task_id} 完成")
        else:
            tasks[task_id]["status"] = "failed"
            tasks[task_id]["message"] = "未找到订单信息或抓取失败"
            logger.warning(f"任务 {task_id} 失败: 未找到数据")

    except asyncio.CancelledError:
        tasks[task_id]["status"] = "cancelled"
        tasks[task_id]["message"] = "任务已被强制取消"
        logger.info(f"任务 {task_id} 被强制取消")
        raise  # 重新抛出以便正确处理
    except Exception as e:
        tasks[task_id]["status"] = "failed"
        tasks[task_id]["message"] = str(e)
        logger.error(f"任务 {task_id} 发生异常: {str(e)}")
    finally:
        # 释放串行闸门（只在真正拿到执行权时释放）
        if acquired and SESSION_LOCK.locked():
            SESSION_LOCK.release()
        # 从运行中任务列表移除
        if task_id in running_tasks:
            del running_tasks[task_id]

@app.post("/crawl/start", response_model=CrawlResponse)
async def start_crawl(request: CrawlRequest):
    """
    启动爬虫任务
    """
    # 同一秒内可能有多个请求，必须加随机后缀，否则任务 ID 撞车、后一个覆盖前一个
    task_id = f"{request.order_number}_{int(time.time())}_{uuid.uuid4().hex[:6]}"
    tasks[task_id] = {
        "status": "pending",
        "order_number": request.order_number,
        "start_time": time.time()
    }

    # 创建任务并保存引用，以便可以取消
    task = asyncio.create_task(run_crawl_task(task_id, request))
    running_tasks[task_id] = task

    return CrawlResponse(
        task_id=task_id,
        status="pending",
        message="任务已启动，正在后台处理"
    )

@app.get("/crawl/status/{task_id}")
async def get_status(task_id: str):
    """
    获取任务状态和结果
    """
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="任务不存在")

    return tasks[task_id]

@app.post("/crawl/stop/{task_id}")
async def stop_crawl(task_id: str):
    """
    停止爬虫任务 - 强制立即取消
    """
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="任务不存在")

    # 设置取消标志（用于优雅取消）
    task_cancel_flags[task_id] = True

    # 更新任务状态
    if tasks[task_id]["status"] in ["pending", "queued", "running"]:
        # 强制取消运行中的任务
        if task_id in running_tasks:
            task = running_tasks[task_id]
            if not task.done():
                task.cancel()  # 强制取消任务
                logger.info(f"任务 {task_id} 已被强制取消")

        tasks[task_id]["status"] = "cancelled"
        tasks[task_id]["message"] = "任务已被停止"
        logger.info(f"任务 {task_id} 收到停止请求")
        return {"status": "cancelled", "message": "任务已被停止"}
    else:
        return {"status": tasks[task_id]["status"], "message": "任务已完成或已失败"}

@app.get("/crawl/tasks")
async def get_all_tasks():
    """
    获取所有任务列表
    """
    return {
        "tasks": [
            {
                "task_id": task_id,
                "order_number": task_info.get("order_number", ""),
                "status": task_info.get("status", ""),
                "start_time": task_info.get("start_time", 0),
                "message": task_info.get("message", "")
            }
            for task_id, task_info in tasks.items()
        ],
        "total": len(tasks),
        "running": sum(1 for t in tasks.values() if t.get("status") in ["pending", "queued", "running", "stopping"])
    }

@app.get("/health")
async def health_check():
    """
    服务健康检查
    """
    return {"status": "healthy", "timestamp": time.time()}


@app.get("/logs/tail")
async def logs_tail(offset: int = 0, limit: int = 400):
    """
    增量读取服务端日志（给 GUI 的日志窗口用）

    Args:
        offset: 起始字节偏移；传上次返回的 offset 即可只取新增内容
        limit: 最多返回多少行

    Returns:
        {"offset": 新偏移, "lines": [..], "size": 文件大小}

    两个坑都在这里处理：
    1. 只吃到最后一个换行为止 —— 否则慢速写入时会把半行（甚至半个汉字）读走，
       下一轮从那半行中间接着读，日志就整段花了；
    2. 老版本写的日志可能是 GBK，按 utf-8 解码会全是乱码，这里做编码回退。
    """
    path = LOG_PATH
    if not os.path.isfile(path):
        return {"offset": 0, "lines": [], "size": 0}

    size = os.path.getsize(path)
    if offset < 0 or offset > size:
        offset = 0                       # 日志被轮转/截断，从头读
    if offset == 0 and size > MAX_TAIL_BYTES:
        # 太大的历史文件不必整读，从尾部一段开始（并对齐到行首）
        start = size - MAX_TAIL_BYTES
        with open(path, 'rb') as handle:
            handle.seek(start)
            handle.readline()            # 丢掉可能被截断的半行
            offset = handle.tell()

    try:
        with open(path, 'rb') as handle:
            handle.seek(offset)
            chunk = handle.read(max(0, size - offset))
    except OSError as exc:
        return {"offset": offset, "lines": [f"[日志读取失败] {exc}"], "size": size}

    # 只保留完整的行，剩下的留给下一轮（offset 也只推进到最后一个换行）
    cut = chunk.rfind(b'\n')
    if cut < 0:
        return {"offset": offset, "lines": [], "size": size}
    body, new_offset = chunk[:cut + 1], offset + cut + 1

    lines = [line for line in _decode_lines(body) if line.strip()]
    if len(lines) > limit:
        lines = lines[-limit:]
    return {"offset": new_offset, "lines": lines, "size": size}


def _decode_lines(raw: bytes) -> List[str]:
    """
    逐行解码：新日志是 utf-8，老版本可能是 GBK。

    逐行而不是整段，是因为同一个文件里可能前半段 GBK、后半段 UTF-8
    （老版本写下的历史 + 新版本追加），整段按一种编码解必然花掉一半。
    """
    lines = []
    for line in raw.split(b'\n'):
        for encoding in ('utf-8', 'gb18030'):
            try:
                lines.append(line.decode(encoding).rstrip('\r'))
                break
            except UnicodeDecodeError:
                continue
        else:
            lines.append(line.decode('utf-8', errors='replace').rstrip('\r'))
    return lines


@app.get("/session/status")
async def session_status():
    """查看登录会话状态：是否已启动、是否有登录态、空闲多久、保活结果"""
    session = get_session()
    data = await session.status()
    data["queue_size"] = sum(1 for t in tasks.values() if t.get("status") == "queued")
    data["lock_held"] = SESSION_LOCK.locked()
    return data


@app.post("/session/reload")
async def session_reload():
    """清除登录态并关闭浏览器，下次任务重新登录（用于账号切换或登录异常）"""
    session = get_session()
    # 与抓取任务互斥：避免把正在抓取的浏览器关掉
    async with SESSION_LOCK:
        await session.clear_state()
    logger.info("登录态已按请求清除")
    return {"status": "ok", "message": "登录态已清除，下次任务将重新登录"}

def run_service(host: str = '0.0.0.0', port: int = 8000):
    """
    唯一推荐的服务启动方式：装好 stdout 桥 + 让 uvicorn 日志也进同一个文件。

    内置（同进程）使用也调这个函数：uvicorn.run 会阻塞当前线程，
    放在子线程里跑即可，日志同样会进 logs/crawler_service.log，GUI 通过 /logs/tail 看得到。
    """
    install_output_bridge()
    # access 日志压到 WARNING：GUI 每秒轮询 /logs/tail，否则日志全被访问记录刷屏
    logging.getLogger('uvicorn.access').setLevel(logging.WARNING)
    # log_config=None：不装 uvicorn 自己那套 handler，日志走 root → 同一个文件
    uvicorn.run(app, host=host, port=port, log_config=None)


if __name__ == "__main__":
    # 启动服务，监听 8000 端口
    run_service()
