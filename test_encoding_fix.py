#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
测试编码修复 - 验证 _print_log 函数能否正确处理特殊 Unicode 字符
"""

import sys
import os

# 设置标准输出编码为 UTF-8
if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

# 添加当前目录到路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# 导入需要测试的函数
from zhipu_ai import _print_log

def safe_print(message):
    """安全打印函数，处理编码错误"""
    try:
        print(message)
    except UnicodeEncodeError:
        try:
            print(message.encode('utf-8', errors='ignore').decode('utf-8'))
        except Exception:
            safe_message = ''.join(c if ord(c) < 128 else '?' for c in str(message))
            print(safe_message)

def test_encoding_fix():
    """测试编码修复"""
    safe_print("=" * 80)
    safe_print("开始测试编码修复...")
    safe_print("=" * 80)
    
    # 测试用例1: 包含特殊 Unicode 字符的消息
    test_messages = [
        "✓ JSON 解析成功",
        "✗ JSON 解析失败",
        "⚠️ 所有 JSON 修复尝试均失败",
        "分析订单内容失败: 'gbk' codec can't encode character '\\u2717' in position 0: illegal multibyte sequence",
        "✓ 检测到 Markdown JSON 代码块",
        "✗ 未能在响应中找到 JSON 结构",
    ]
    
    for i, message in enumerate(test_messages, 1):
        safe_print(f"\n测试用例 {i}: {message}")
        try:
            _print_log(message)
            safe_print(f"✓ 测试用例 {i} 通过")
        except Exception as e:
            safe_print(f"✗ 测试用例 {i} 失败: {e}")
    
    safe_print("\n" + "=" * 80)
    safe_print("编码修复测试完成")
    safe_print("=" * 80)

if __name__ == "__main__":
    test_encoding_fix()
