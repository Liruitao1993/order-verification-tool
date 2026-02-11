import asyncio
import logging
import os
import time
from typing import Optional, Dict, Any
from fastapi import FastAPI, HTTPException, BackgroundTasks
from pydantic import BaseModel
import uvicorn
from order_crawler import crawl_order_info, get_order_type, is_change_order

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("crawler_service.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger("CrawlerService")

app = FastAPI(title="Order Crawler Service", version="1.0.0")

# 任务状态存储 (简单内存存储，实际生产可使用 Redis)
tasks: Dict[str, Dict[str, Any]] = {}

# 任务取消标志
task_cancel_flags: Dict[str, bool] = {}

# 运行中的任务对象 (用于强制取消)
running_tasks: Dict[str, asyncio.Task] = {}

class CrawlRequest(BaseModel):
    order_number: str
    login_url: str
    username: str = "lirt"
    password: str = "Liruitao234897"

class CrawlResponse(BaseModel):
    task_id: str
    status: str
    message: str

async def run_crawl_task(task_id: str, request: CrawlRequest):
    """
    异步执行爬虫任务的后台函数
    """
    tasks[task_id]["status"] = "running"
    task_cancel_flags[task_id] = False
    try:
        logger.info(f"开始爬虫任务 {task_id}: 订单号 {request.order_number}")

        # 检查是否被取消
        if task_cancel_flags.get(task_id, False):
            tasks[task_id]["status"] = "cancelled"
            tasks[task_id]["message"] = "任务已被取消"
            logger.info(f"任务 {task_id} 在开始执行前被取消")
            return

        result = await crawl_order_info(
            request.order_number,
            request.login_url,
            request.username,
            request.password,
            cancel_flag=lambda: task_cancel_flags.get(task_id, False)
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
        # 从运行中任务列表移除
        if task_id in running_tasks:
            del running_tasks[task_id]

@app.post("/crawl/start", response_model=CrawlResponse)
async def start_crawl(request: CrawlRequest):
    """
    启动爬虫任务
    """
    task_id = f"{request.order_number}_{int(time.time())}"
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
    if tasks[task_id]["status"] in ["pending", "running"]:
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
        "running": sum(1 for t in tasks.values() if t.get("status") in ["pending", "running", "stopping"])
    }

@app.get("/health")
async def health_check():
    """
    服务健康检查
    """
    return {"status": "healthy", "timestamp": time.time()}

if __name__ == "__main__":
    # 启动服务，监听 8000 端口
    uvicorn.run(app, host="0.0.0.0", port=8000)
