# -*- coding: utf-8 -*-
"""爬虫服务端 HTTP 客户端"""

import logging
from typing import Dict, Optional

import requests

logger = logging.getLogger("GUI_APIClient")


class APIClient:
    """API 客户端类，用于与服务器通信"""

    def __init__(self, base_url: str = "http://localhost:8000"):
        self.base_url = base_url
        self.session = requests.Session()
        logger.info(f"API 客户端初始化: {base_url}")

    def start_crawl(self, order_number: str, login_url: str,
                    username: str, password: str) -> Optional[Dict]:
        """启动爬虫任务"""
        try:
            response = self.session.post(
                f"{self.base_url}/crawl/start",
                json={
                    "order_number": order_number,
                    "login_url": login_url,
                    "username": username,
                    "password": password
                },
                timeout=10
            )
            if response.status_code == 200:
                return response.json()
            else:
                logger.error(f"启动爬虫失败: {response.status_code} - {response.text}")
                return None
        except Exception as e:
            logger.error(f"启动爬虫异常: {e}")
            return None

    def get_crawl_status(self, task_id: str) -> Optional[Dict]:
        """获取爬虫任务状态"""
        try:
            response = self.session.get(
                f"{self.base_url}/crawl/status/{task_id}",
                timeout=5
            )
            if response.status_code == 200:
                return response.json()
            else:
                logger.error(f"获取状态失败: {response.status_code}")
                return None
        except Exception as e:
            logger.error(f"获取状态异常: {e}")
            return None

    def health_check(self) -> bool:
        """健康检查"""
        try:
            response = self.session.get(f"{self.base_url}/health", timeout=3)
            return response.status_code == 200
        except:
            return False

    def get_all_tasks(self) -> Optional[Dict]:
        """获取所有爬虫任务"""
        try:
            response = self.session.get(f"{self.base_url}/crawl/tasks", timeout=5)
            if response.status_code == 200:
                return response.json()
            else:
                logger.error(f"获取任务列表失败: {response.status_code}")
                return None
        except Exception as e:
            logger.error(f"获取任务列表异常: {e}")
            return None

    def stop_task(self, task_id: str) -> Optional[Dict]:
        """停止指定任务"""
        try:
            response = self.session.post(f"{self.base_url}/crawl/stop/{task_id}", timeout=5)
            if response.status_code == 200:
                return response.json()
            else:
                logger.error(f"停止任务失败: {response.status_code}")
                return None
        except Exception as e:
            logger.error(f"停止任务异常: {e}")
            return None
