#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""测试配置文件加载"""

import configparser
import os

config_file = "config.ini"

if not os.path.exists(config_file):
    print(f"❌ 配置文件不存在: {config_file}")
else:
    try:
        config = configparser.ConfigParser()
        config.read(config_file, encoding='utf-8')

        print("✅ 配置文件加载成功！")
        print(f"\n配置节: {config.sections()}")

        if 'PROMPTS' in config.sections():
            print("\n[PROMPTS] 部分:")
            prompts = config.options('PROMPTS')
            for prompt in prompts:
                value = config.get('PROMPTS', prompt)
                print(f"  - {prompt}: {len(value)} 字符")

            print("\n提示词内容预览:")
            order_html = config.get('PROMPTS', 'order_html_prompt')
            print(f"order_html_prompt (前100字符): {order_html[:100]}...")

        print("\n✅ 所有测试通过！")
    except Exception as e:
        print(f"❌ 配置文件加载失败: {e}")
        import traceback
        traceback.print_exc()
