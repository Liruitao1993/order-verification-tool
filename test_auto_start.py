#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
测试服务端自动启动功能
"""

import os
import sys
import configparser

# 测试配置文件读取
def test_config():
    config_file = "config.ini"
    if not os.path.exists(config_file):
        print(f"❌ 配置文件不存在: {config_file}")
        return False

    config = configparser.ConfigParser(interpolation=None)
    config.read(config_file, encoding='utf-8')

    print("=" * 50)
    print("配置测试")
    print("=" * 50)

    # 测试 SERVER 部分
    if 'SERVER' in config:
        base_url = config.get('SERVER', 'base_url', fallback='未设置')
        server_exe_path = config.get('SERVER', 'server_exe_path', fallback='未设置')
        auto_start = config.getboolean('SERVER', 'auto_start_server', fallback=False)

        print(f"✓ base_url: {base_url}")
        print(f"✓ server_exe_path: {server_exe_path}")
        print(f"✓ auto_start_server: {auto_start}")

        # 检查路径是否存在
        if server_exe_path and server_exe_path != '未设置':
            if os.path.exists(server_exe_path):
                print(f"✓ 服务端exe存在: {os.path.abspath(server_exe_path)}")
            else:
                # 尝试相对路径
                full_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), server_exe_path)
                if os.path.exists(full_path):
                    print(f"✓ 服务端exe存在: {full_path}")
                else:
                    print(f"⚠️ 服务端exe不存在: {server_exe_path}")
                    print(f"   尝试路径: {full_path}")
        return True
    else:
        print("❌ SERVER 部分不存在")
        return False

if __name__ == "__main__":
    success = test_config()
    sys.exit(0 if success else 1)
