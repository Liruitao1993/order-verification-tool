#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
直接测试小米API连接 - 诊断问题
"""

import requests
import json

# 您的配置
API_KEY = "sk-cv8ta8jgdrlawpkcf36g87p9xrquksaevvy49p6ys0l6hrpy"
BASE_URL = "https://api.xiaomimimo.com/v1"
MODEL = "mimo-v2-flash"

def test_direct():
    """直接测试API连接"""
    print("=" * 60)
    print("测试小米API连接")
    print("=" * 60)

    # 构建请求
    url = f"{BASE_URL}/chat/completions"
    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "user", "content": "你好，请回复'连接成功'"}
        ],
        "temperature": 0.1,
        "max_tokens": 50
    }

    print(f"\n请求URL: {url}")
    print(f"Model: {MODEL}")
    print(f"Headers: {json.dumps({k: v[:20] + '...' if k == 'Authorization' else v for k, v in headers.items()}, indent=2)}")
    print(f"Payload: {json.dumps(payload, ensure_ascii=False)}")

    try:
        print("\n发送请求...")
        response = requests.post(url, headers=headers, json=payload, timeout=30)

        print(f"\n状态码: {response.status_code}")
        print(f"响应头: {dict(response.headers)}")

        if response.status_code == 200:
            result = response.json()
            print(f"\n✅ 连接成功!")
            print(f"响应内容: {json.dumps(result, ensure_ascii=False, indent=2)}")

            if "choices" in result and len(result["choices"]) > 0:
                content = result["choices"][0]["message"]["content"]
                print(f"\nAI回复: {content}")
        else:
            print(f"\n❌ 连接失败!")
            print(f"错误内容: {response.text}")

    except requests.exceptions.Timeout:
        print("\n❌ 请求超时 (30秒)")
    except requests.exceptions.ConnectionError as e:
        print(f"\n❌ 连接错误: {e}")
    except Exception as e:
        print(f"\n❌ 异常: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    test_direct()
