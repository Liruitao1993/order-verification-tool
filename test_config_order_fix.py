#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
测试配置信息字段顺序修复效果
"""

import sys
import os

# 添加当前目录到Python路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def test_format_dict_to_string():
    """测试format_dict_to_string方法"""
    
    # 模拟AI提取的配置信息（字段顺序混乱）
    result = {
        '1.序号': '',
        '10.备注': '',
        '2.产品名称': '',
        '3.产品硬件信息': 'PLC390-BM002E-01',
        '4.产品软件信息': 'C427',
        '5.版本信息': '2401 (24-11-11)',
        '6.厂商代码': 'LH',
        '7.芯片代码': '90',
        '8.网省信息': '山东',
        '9.是否南网订单': '否'
    }
    
    # 定义配置信息显示顺序（修复后）
    CONFIG_INFO_ORDER = [
        "1.序号", "2.产品名称", "3.产品硬件信息", "4.产品软件信息", 
        "5.版本信息", "6.厂商代码", "7.芯片代码", "8.网省信息", 
        "9.是否南网订单", "10.备注"
    ]
    
    # 简化版的format_dict_to_string方法
    def format_dict_to_string(data: dict, order_keys: list = None) -> str:
        """将字典格式化为易读的字符串，支持自定义顺序"""
        lines = []
        
        try:
            # 如果提供了顺序，按指定顺序处理；否则按字典原有顺序
            if order_keys is not None:
                keys_to_process = [k for k in order_keys if k in data]
                # 添加剩余的键（保持原有顺序）
                remaining_keys = [k for k in data.keys() if k not in keys_to_process]
                all_keys = keys_to_process + remaining_keys
            else:
                # 强制按数字前缀数值排序
                import re
                def get_numeric_value(key):
                    # 提取键名中的第一个数字
                    numbers = re.findall(r'\d+', key)
                    if numbers:
                        return int(numbers[0])
                    return float('inf')  # 没有数字的放在最后
                
                # 按数值大小排序
                all_keys = sorted(data.keys(), key=get_numeric_value)
            
            # 格式化输出
            for key in all_keys:
                value = data[key]
                lines.append(f"{key}: {value}")
            
            return "\n".join(lines)
        except Exception as e:
            return f"格式化错误: {e}"
    
    # 测试修复后的顺序
    print("=" * 60)
    print("测试修复后的字段顺序")
    print("=" * 60)
    
    formatted = format_dict_to_string(result, order_keys=CONFIG_INFO_ORDER)
    print(formatted)
    
    print("\n" + "=" * 60)
    print("验证结果")
    print("=" * 60)
    
    # 检查字段顺序是否正确
    lines = formatted.split('\n')
    expected_order = CONFIG_INFO_ORDER
    
    print(f"\n期望的字段顺序: {expected_order}")
    print(f"\n实际的字段顺序:")
    for i, line in enumerate(lines):
        print(f"  {i+1}. {line}")
    
    # 验证每个字段是否在正确的位置
    print("\n" + "=" * 60)
    print("字段顺序验证")
    print("=" * 60)
    
    all_correct = True
    for i, expected_key in enumerate(expected_order):
        if i < len(lines):
            actual_line = lines[i]
            if actual_line.startswith(expected_key):
                print(f"✅ 位置 {i+1}: {expected_key} - 正确")
            else:
                print(f"❌ 位置 {i+1}: 期望 {expected_key}, 实际 {actual_line.split(':')[0]}")
                all_correct = False
        else:
            print(f"❌ 位置 {i+1}: {expected_key} - 缺失")
            all_correct = False
    
    print("\n" + "=" * 60)
    if all_correct:
        print("✅ 所有字段顺序正确！")
    else:
        print("❌ 部分字段顺序不正确")
    print("=" * 60)
    
    return all_correct

if __name__ == "__main__":
    success = test_format_dict_to_string()
    sys.exit(0 if success else 1)
