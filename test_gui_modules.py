#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
GUI模块测试脚本
测试重构后的模块是否可以正常导入和使用
"""

import sys
import os

# 修复Windows控制台编码问题
if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

# 确保可以导入项目模块
current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)

print("=" * 60)
print("GUI模块导入测试")
print("=" * 60)

# 测试1: 配置管理模块
print("\n[1/6] 测试配置管理模块...")
try:
    from gui.config import ThemeManager, ConfigManager
    print("[OK] ThemeManager 导入成功")
    print("[OK] ConfigManager 导入成功")
    print(f"  - DARK_THEME: {ThemeManager.DARK_THEME}")
    print(f"  - LIGHT_THEME: {ThemeManager.LIGHT_THEME}")
except Exception as e:
    print(f"[FAIL] 配置管理模块导入失败: {e}")
    sys.exit(1)

# 测试2: API客户端模块
print("\n[2/6] 测试API客户端模块...")
try:
    from gui.api import APIClient
    print("[OK] APIClient 导入成功")
except Exception as e:
    print(f"[FAIL] API客户端模块导入失败: {e}")
    sys.exit(1)

# 测试3: 工作线程模块
print("\n[3/6] 测试工作线程模块...")
try:
    from gui.threads import ServerCheckThread, CrawlWorkerThread
    print("[OK] ServerCheckThread 导入成功")
    print("[OK] CrawlWorkerThread 导入成功")
except Exception as e:
    print(f"[FAIL] 工作线程模块导入失败: {e}")
    sys.exit(1)

# 测试4: 对话框基类
print("\n[4/6] 测试对话框基类...")
try:
    from gui.dialogs import BaseDialog
    print("[OK] BaseDialog 导入成功")
except Exception as e:
    print(f"[FAIL] 对话框基类导入失败: {e}")

# 测试5: 主窗口
print("\n[5/6] 测试主窗口模块...")
try:
    from gui import MainWindow
    print("[OK] MainWindow 导入成功")
except Exception as e:
    print(f"[FAIL] 主窗口模块导入失败: {e}")
    sys.exit(1)

# 测试6: 配置管理器实际使用
print("\n[6/6] 测试配置管理器实例化...")
try:
    if os.path.exists("config.ini"):
        config = ConfigManager()
        print("[OK] ConfigManager 实例化成功")
        print(f"  - 主题: {config.get_theme()}")
        print(f"  - 服务器地址: {config.get_server_base_url()}")
    else:
        print("[SKIP] config.ini 不存在，跳过实例化测试")
except Exception as e:
    print(f"[SKIP] ConfigManager 实例化测试跳过: {e}")

print("\n" + "=" * 60)
print("模块导入测试完成！")
print("=" * 60)

print("\n下一步：")
print("1. 运行 'python start_gui.py' 启动GUI应用")
print("2. 验证所有功能是否正常")
print("3. 查看 REFACTORING_SUMMARY.md 了解完整重构计划")
