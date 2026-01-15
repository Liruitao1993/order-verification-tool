#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
通用AI客户端 - 支持所有OpenAI兼容的API
包括：OpenAI、智谱AI、DeepSeek、百川、月之暗面、通义千问等
"""

import requests
import json
from typing import Optional, Dict, Any, List
import logging

logger = logging.getLogger("UniversalAIClient")


class UniversalAIClient:
    """
    通用AI客户端 - 使用OpenAI兼容API格式

    支持的API提供商：
    - OpenAI: https://api.openai.com/v1
    - 智谱AI: https://open.bigmodel.cn/api/paas/v4
    - DeepSeek: https://api.deepseek.com/v1
    - 百川智能: https://api.baichuan-ai.com/v1
    - 月之暗面: https://api.moonshot.cn/v1
    - 通义千问: https://dashscope.aliyuncs.com/compatible-mode/v1
    """

    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        timeout: int = 120,
        verify_ssl: bool = True
    ):
        """
        初始化通用AI客户端

        Args:
            api_key: API密钥
            base_url: API基础URL (如: https://api.openai.com/v1)
            model: 模型名称 (如: gpt-4, glm-4-plus)
            timeout: 请求超时时间(秒)
            verify_ssl: 是否验证SSL证书
        """
        self.api_key = api_key
        self.base_url = base_url.rstrip('/')
        self.model = model
        self.timeout = timeout
        self.verify_ssl = verify_ssl

        # 构建完整的聊天API端点
        self.chat_url = f"{self.base_url}/chat/completions"

        logger.info(f"UniversalAIClient初始化: base_url={base_url}, model={model}")

    def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 4096,
        top_p: float = 1.0,
        **kwargs
    ) -> Optional[str]:
        """
        发送聊天请求 (标准OpenAI格式)

        Args:
            messages: 消息列表
            temperature: 温度参数 (0-2)
            max_tokens: 最大token数
            top_p: 核采样参数
            **kwargs: 其他参数

        Returns:
            AI响应文本或None
        """
        try:
            # 构建请求头
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json"
            }

            # 构建请求体 (标准OpenAI格式)
            payload = {
                "model": self.model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "top_p": top_p,
                **kwargs
            }

            logger.debug(f"发送请求到: {self.chat_url}")
            logger.debug(f"请求模型: {self.model}")

            # 发送POST请求
            response = requests.post(
                self.chat_url,
                headers=headers,
                json=payload,
                timeout=self.timeout,
                verify=self.verify_ssl
            )

            # 检查响应状态
            if response.status_code == 200:
                result = response.json()
                # 提取响应内容 (标准OpenAI格式)
                if "choices" in result and len(result["choices"]) > 0:
                    content = result["choices"][0]["message"]["content"]
                    logger.info(f"API调用成功, 响应长度: {len(content)} 字符")
                    return content
                else:
                    logger.error("响应中没有choices字段")
                    logger.error(f"响应内容: {result}")
                    return None
            else:
                logger.error(f"API请求失败: {response.status_code}")
                logger.error(f"错误信息: {response.text}")
                return None

        except requests.exceptions.Timeout:
            logger.error(f"请求超时 (timeout={self.timeout}s)")
            return None
        except requests.exceptions.ConnectionError as e:
            logger.error(f"连接错误: {e}")
            return None
        except Exception as e:
            logger.error(f"请求异常: {e}")
            import traceback
            traceback.print_exc()
            return None

    def test_connection(self) -> Dict[str, Any]:
        """
        测试API连接是否可用

        Returns:
            测试结果字典: {"success": bool, "message": str, "response_time": float}
        """
        import time

        test_message = [
            {"role": "user", "content": "你好，请回复'连接成功'"}
        ]

        start_time = time.time()
        try:
            response = self.chat(
                messages=test_message,
                max_tokens=50,
                temperature=0.1
            )

            elapsed_time = time.time() - start_time

            if response:
                return {
                    "success": True,
                    "message": "连接成功",
                    "response": response,
                    "response_time": elapsed_time
                }
            else:
                return {
                    "success": False,
                    "message": "连接失败：未收到响应",
                    "response_time": elapsed_time
                }

        except Exception as e:
            elapsed_time = time.time() - start_time
            return {
                "success": False,
                "message": f"连接失败：{str(e)}",
                "response_time": elapsed_time
            }

    @staticmethod
    def get_default_providers() -> Dict[str, Dict[str, Any]]:
        """
        获取预定义的API提供商配置

        Returns:
            提供商配置字典
        """
        return {
            "OpenAI": {
                "name": "OpenAI",
                "base_url": "https://api.openai.com/v1",
                "models": [
                    {"id": "gpt-4o", "name": "GPT-4o"},
                    {"id": "gpt-4o-mini", "name": "GPT-4o Mini"},
                    {"id": "gpt-4-turbo", "name": "GPT-4 Turbo"},
                    {"id": "gpt-3.5-turbo", "name": "GPT-3.5 Turbo"},
                ],
                "api_key_format": "sk-xxxxxxxxxxxxxxxxxxxxxxxx",
                "description": "OpenAI官方API"
            },
            "智谱AI": {
                "name": "智谱AI",
                "base_url": "https://open.bigmodel.cn/api/paas/v4",
                "models": [
                    {"id": "glm-4-plus", "name": "GLM-4 Plus (高级版)"},
                    {"id": "glm-4-flash", "name": "GLM-4 Flash (极速版)"},
                    {"id": "glm-4.6v", "name": "GLM-4.6v (视觉版)"},
                    {"id": "glm-4.6v-flash", "name": "GLM-4.6v Flash (视觉极速版)"},
                    {"id": "glm-4.7", "name": "GLM-4.7 (最新版)"},
                    {"id": "glm-4-air", "name": "GLM-4 Air (轻量版)"},
                ],
                "api_key_format": "xxxxxxxxxxxxxxxx.xxxxxxxxxxxxxx",
                "description": "智谱AI官方API"
            },
            "DeepSeek": {
                "name": "DeepSeek",
                "base_url": "https://api.deepseek.com/v1",
                "models": [
                    {"id": "deepseek-chat", "name": "DeepSeek Chat"},
                    {"id": "deepseek-coder", "name": "DeepSeek Coder"},
                ],
                "api_key_format": "sk-xxxxxxxxxxxxxxxxxxxxxxxx",
                "description": "DeepSeek官方API"
            },
            "百川智能": {
                "name": "百川智能",
                "base_url": "https://api.baichuan-ai.com/v1",
                "models": [
                    {"id": "Baichuan4", "name": "Baichuan4"},
                    {"id": "Baichuan3-Turbo", "name": "Baichuan3 Turbo"},
                    {"id": "Baichuan2-Turbo", "name": "Baichuan2 Turbo"},
                ],
                "api_key_format": "sk-xxxxxxxxxxxxxxxxxxxxxxxx",
                "description": "百川智能官方API"
            },
            "月之暗面": {
                "name": "月之暗面",
                "base_url": "https://api.moonshot.cn/v1",
                "models": [
                    {"id": "moonshot-v1-128k", "name": "Moonshot v1 128K"},
                    {"id": "moonshot-v1-32k", "name": "Moonshot v1 32K"},
                    {"id": "moonshot-v1-8k", "name": "Moonshot v1 8K"},
                ],
                "api_key_format": "sk-xxxxxxxxxxxxxxxxxxxxxxxx",
                "description": "月之暗面(Kimi)官方API"
            },
            "通义千问": {
                "name": "通义千问",
                "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
                "models": [
                    {"id": "qwen-max", "name": "Qwen Max (旗舰版)"},
                    {"id": "qwen-plus", "name": "Qwen Plus (高级版)"},
                    {"id": "qwen-turbo", "name": "Qwen Turbo (极速版)"},
                    {"id": "qwen-long", "name": "Qwen Long (长文本版)"},
                ],
                "api_key_format": "sk-xxxxxxxxxxxxxxxxxxxxxxxx",
                "description": "阿里云通义千问官方API"
            }
        }


if __name__ == "__main__":
    # 测试代码
    import sys

    # 配置日志
    logging.basicConfig(
        level=logging.DEBUG,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

    # 测试智谱AI
    print("=" * 60)
    print("测试智谱AI连接...")
    print("=" * 60)

    client = UniversalAIClient(
        api_key="your_api_key_here",  # 替换为实际的API Key
        base_url="https://open.bigmodel.cn/api/paas/v4",
        model="glm-4-flash"
    )

    result = client.test_connection()
    print(f"测试结果: {result}")
