#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
测试小米API的不同请求格式
"""

import requests
import json

API_KEY = "sk-cv8ta8jgdrlawpkcf36g87p9xrquksaevvy49p6ys0l6hrpy"
BASE_URL = "https://api.xiaomimimo.com/v1"
MODEL = "mimo-v2-flash"

def test_variant_1():
    """标准OpenAI格式"""
    print("\n" + "="*60)
    print("测试1: 标准OpenAI格式")
    print("="*60)

    url = f"{BASE_URL}/chat/completions"
    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "user", "content": "你好"}
        ],
        "temperature": 0.7,
        "max_tokens": 100
    }

    try:
        response = requests.post(url, headers=headers, json=payload, timeout=30)
        print(f"状态码: {response.status_code}")
        print(f"响应: {response.text[:500]}")
    except Exception as e:
        print(f"错误: {e}")

def test_variant_2():
    """简化格式 - 不包含temperature"""
    print("\n" + "="*60)
    print("测试2: 简化格式（无temperature）")
    print("="*60)

    url = f"{BASE_URL}/chat/completions"
    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "user", "content": "你好，请回复'连接成功'"}
        ]
    }

    try:
        response = requests.post(url, headers=headers, json=payload, timeout=30)
        print(f"状态码: {response.status_code}")
        print(f"响应: {response.text[:500]}")
    except Exception as e:
        print(f"错误: {e}")

def test_variant_3():
    """尝试使用prompt字段（有些API用prompt代替messages）"""
    print("\n" + "="*60)
    print("测试3: 使用prompt字段")
    print("="*60)

    url = f"{BASE_URL}/chat/completions"
    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": MODEL,
        "prompt": "你好，请回复'连接成功'"
    }

    try:
        response = requests.post(url, headers=headers, json=payload, timeout=30)
        print(f"状态码: {response.status_code}")
        print(f"响应: {response.text[:500]}")
    except Exception as e:
        print(f"错误: {e}")

def test_variant_4():
    """直接API调用（不使用/chat/completions后缀）"""
    print("\n" + "="*60)
    print("测试4: 直接调用base_url")
    print("="*60)

    url = BASE_URL  # 不加后缀
    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "user", "content": "你好"}
        ]
    }

    try:
        response = requests.post(url, headers=headers, json=payload, timeout=30)
        print(f"状态码: {response.status_code}")
        print(f"响应: {response.text[:500]}")
    except Exception as e:
        print(f"错误: {e}")

def test_variant_5():
    """查询小米API文档中可能需要的格式"""
    print("\n" + "="*60)
    print("测试5: 尝试小米特定的参数格式")
    print("="*60)

    # 有些API使用input而不是messages
    url = f"{BASE_URL}/chat/completions"
    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json"
    }

    # 尝试不同的格式
    variants = [
        {
            "model": MODEL,
            "input": "你好，请回复'连接成功'"
        },
        {
            "model": MODEL,
            "query": "你好，请回复'连接成功'"
        },
        {
            "model": MODEL,
            "text": "你好，请回复'连接成功'"
        }
    ]

    for i, payload in enumerate(variants, 1):
        try:
            print(f"\n  变体{i}: {list(payload.keys())}")
            response = requests.post(url, headers=headers, json=payload, timeout=30)
            print(f"  状态码: {response.status_code}")
            if response.status_code == 200:
                print(f"  ✅ 成功! 响应: {response.text[:200]}")
                break
            else:
                print(f"  响应: {response.text[:200]}")
        except Exception as e:
            print(f"  错误: {e}")

if __name__ == "__main__":
    test_variant_1()
    test_variant_2()
    test_variant_3()
    test_variant_4()
    test_variant_5()
