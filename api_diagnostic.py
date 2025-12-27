#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
API连接诊断脚本
检查智普AI的连接状态
"""

import sys
import os

# 添加当前目录到Python路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def check_zhipu_ai():
    """检查智普AI连接"""
    print("=" * 60)
    print("🔍 智普AI连接诊断")
    print("=" * 60)

    from zhipu_ai import ZhipuAI

    # 使用 app.py 中的默认 Key 进行测试
    api_key = "fca9c4acb4044bf2a9aa3148baf5b0b5.nugLPECubOnU6znC"

    try:
        print("1. 初始化智普AI...")
        zhipu_ai = ZhipuAI(api_key=api_key, model="glm-4.6v")

        if zhipu_ai.client is None:
            print("❌ 智普AI初始化失败：客户端为None")
            return False

        print("✅ 智普AI初始化成功")

        print("2. 测试API分析功能...")
        test_content = "订单号: SCXQ202512169, 产品名称: 测试模块, 硬件信息: HW-V1.0"
        result = zhipu_ai.analyze_order_content(
            content=test_content,
            content_type="text",
            prompt="请提取产品名称，并以JSON格式返回：{'产品名称': 'xxx'}"
        )

        if result:
            print("✅ 智普AI API调用成功！")
            print(f"提取到的数据: {result}")
            return True
        else:
            print("❌ 智普AI API调用失败：未返回任何提取结果 (可能是解析 JSON 失败)")
            return False

    except Exception as e:
        error_msg = str(e)
        print(f"❌ 智普AI调用异常: {error_msg}")

        # 分析错误类型
        if "429" in error_msg:
            print("   💰 诊断：可能是余额不足或频率限制")
        elif "401" in error_msg or "unauthorized" in error_msg.lower():
            print("   🔑 诊断：API Key无效或已过期")
        elif "timeout" in error_msg.lower():
            print("   🌐 诊断：网络超时，请检查网络连接")
        else:
            print("   ❓ 诊断：未知错误")

        return False

if __name__ == "__main__":
    check_zhipu_ai()
