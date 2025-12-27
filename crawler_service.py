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
    try:
        logger.info(f"开始爬虫任务 {task_id}: 订单号 {request.order_number}")
        result = await crawl_order_info(
            request.order_number,
            request.login_url,
            request.username,
            request.password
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
            
    except Exception as e:
        tasks[task_id]["status"] = "failed"
        tasks[task_id]["message"] = str(e)
        logger.error(f"任务 {task_id} 发生异常: {str(e)}")

@app.post("/crawl/start", response_model=CrawlResponse)
async def start_crawl(request: CrawlRequest, background_tasks: BackgroundTasks):
    """
    启动爬虫任务
    """
    task_id = f"{request.order_number}_{int(time.time())}"
    tasks[task_id] = {
        "status": "pending",
        "order_number": request.order_number,
        "start_time": time.time()
    }
    
    background_tasks.add_task(run_crawl_task, task_id, request)
    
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

@app.get("/health")
async def health_check():
    """
    服务健康检查
    """
    return {"status": "healthy", "timestamp": time.time()}

if __name__ == "__main__":
    # 启动服务，监听 8000 端口
    uvicorn.run(app, host="0.0.0.0", port=8000)
