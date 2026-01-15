#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
简单集成测试 - 验证核心模块导入
"""

import sys
import os

# 添加项目根目录到路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def test_imports():
    """测试所有模块导入"""
    print("=" * 60)
    print("Testing Module Imports")
    print("=" * 60)

    try:
        print("[1/4] Importing model_config_manager...")
        from model_config_manager import ModelConfigManager, ModelConfig
        print("OK - model_config_manager imported")

        print("[2/4] Importing universal_ai_client...")
        from universal_ai_client import UniversalAIClient
        print("OK - universal_ai_client imported")

        print("[3/4] Importing model_config_dialog...")
        from model_config_dialog import ModelConfigDialog, TestConnectionThread
        print("OK - model_config_dialog imported")

        print("[4/4] Importing zhipu_ai...")
        from zhipu_ai import ZhipuAI
        print("OK - zhipu_ai imported")

        print("\n" + "=" * 60)
        print("SUCCESS - All modules imported successfully!")
        print("=" * 60)

        # 测试模型配置管理器
        print("\nTesting ModelConfigManager...")
        manager = ModelConfigManager("test_models.json")
        print(f"OK - Manager created, {len(manager.get_all_models())} models found")

        # 测试通用客户端
        print("\nTesting UniversalAIClient...")
        providers = UniversalAIClient.get_default_providers()
        print(f"OK - {len(providers)} providers loaded:")
        for name in providers.keys():
            print(f"  - {name}")

        print("\n" + "=" * 60)
        print("All tests passed!")
        print("=" * 60)

        return True

    except Exception as e:
        print(f"\nERROR: {e}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    success = test_imports()
    sys.exit(0 if success else 1)
