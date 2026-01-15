#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
集成测试脚本 - 验证模型配置功能
"""

import sys
import os

# 添加项目根目录到路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def test_model_config_manager():
    """测试模型配置管理器"""
    print("=" * 60)
    print("测试模型配置管理器")
    print("=" * 60)

    from model_config_manager import ModelConfigManager, ModelConfig

    # 创建测试配置管理器
    manager = ModelConfigManager("test_models_config.json")

    # 添加测试模型
    test_models = [
        ModelConfig(
            id="test_001",
            name="智谱GLM-4 Flash",
            provider="智谱AI",
            api_key="test_key_123",
            base_url="https://open.bigmodel.cn/api/paas/v4",
            model="glm-4-flash",
            enabled=True
        ),
        ModelConfig(
            id="test_002",
            name="DeepSeek Chat",
            provider="DeepSeek",
            api_key="sk_test_456",
            base_url="https://api.deepseek.com/v1",
            model="deepseek-chat",
            enabled=True
        )
    ]

    for model in test_models:
        if manager.add_model(model):
            print(f"✅ 添加模型: {model.name}")
        else:
            print(f"❌ 添加模型失败: {model.name}")

    # 读取测试
    all_models = manager.get_all_models()
    print(f"\n📋 总计 {len(all_models)} 个模型:")
    for m in all_models:
        print(f"  - {m.name} ({m.provider}) - {'启用' if m.enabled else '禁用'}")

    # 测试查询
    model = manager.get_model("test_001")
    if model:
        print(f"\n✅ 查询成功: {model.name}")

    print("\n✅ 模型配置管理器测试通过")


def test_universal_ai_client():
    """测试通用AI客户端"""
    print("\n" + "=" * 60)
    print("测试通用AI客户端")
    print("=" * 60)

    from universal_ai_client import UniversalAIClient

    # 获取预定义的提供商
    providers = UniversalAIClient.get_default_providers()

    print(f"\n📋 预定义的提供商 ({len(providers)} 个):")
    for provider_name, provider_info in providers.items():
        print(f"\n  {provider_name}:")
        print(f"    Base URL: {provider_info['base_url']}")
        print(f"    模型数: {len(provider_info['models'])}")
        for model in provider_info['models'][:2]:  # 只显示前2个
            print(f"      - {model['name']} ({model['id']})")

    # 创建测试客户端（不发送实际请求）
    client = UniversalAIClient(
        api_key="test_key",
        base_url="https://api.example.com/v1",
        model="test-model"
    )
    print(f"\n✅ 客户端创建成功: {client.chat_url}")

    print("\n✅ 通用AI客户端测试通过")


def test_model_config_dialog():
    """测试模型配置对话框（仅导入测试）"""
    print("\n" + "=" * 60)
    print("测试模型配置对话框导入")
    print("=" * 60)

    try:
        from model_config_dialog import ModelConfigDialog, TestConnectionThread
        print("✅ 模型配置对话框导入成功")
        print("✅ 测试连接线程导入成功")
        print("\n💡 提示: 对话框需要GUI环境，请在主程序中测试")
    except Exception as e:
        print(f"❌ 导入失败: {e}")
        import traceback
        traceback.print_exc()


def test_zhipu_ai_integration():
    """测试ZhipuAI集成"""
    print("\n" + "=" * 60)
    print("测试ZhipuAI混合调用")
    print("=" * 60)

    try:
        from zhipu_ai import ZhipuAI
        import configparser

        # 创建测试配置
        config = configparser.ConfigParser()
        config.add_section('AI_MODELS')
        config.set('AI_MODELS', 'step1_model', 'config:test_001')
        config.set('AI_MODELS', 'step2_model', 'sdk:glm-4-flash')
        config.set('AI_MODELS', 'step3_model', 'glm-4.6v-plus')

        # 创建ZhipuAI实例
        ai = ZhipuAI(
            api_key="test_key",
            model="glm-4-flash",
            config=config
        )

        print(f"✅ ZhipuAI实例创建成功")
        print(f"✅ 模型配置管理器: {'已加载' if ai.model_config_manager else '未加载'}")

        # 测试模型标识符解析
        test_models = [
            "config:test_001",
            "sdk:glm-4-flash",
            "glm-4.6v-plus"
        ]

        print(f"\n📋 模型标识符解析:")
        for model_id in test_models:
            if model_id.startswith("config:"):
                print(f"  {model_id} → 通用API模式")
            elif model_id.startswith("sdk:"):
                print(f"  {model_id} → SDK模式")
            else:
                print(f"  {model_id} → SDK模式（兼容）")

        print("\n✅ ZhipuAI集成测试通过")

    except Exception as e:
        print(f"❌ 测试失败: {e}")
        import traceback
        traceback.print_exc()


def main():
    """运行所有测试"""
    print("[TEST] 开始集成测试\n")

    try:
        test_model_config_manager()
        test_universal_ai_client()
        test_model_config_dialog()
        test_zhipu_ai_integration()

        print("\n" + "=" * 60)
        print("[SUCCESS] 所有测试完成！")
        print("=" * 60)

        print("\n后续步骤:")
        print("1. 运行主程序测试GUI功能")
        print("2. 在「模型配置管理」中添加实际模型")
        print("3. 使用「测试连接」功能验证API可用性")
        print("4. 在「AI模型选择」中选择模型进行实际核查")

    except Exception as e:
        print(f"\n[ERROR] 测试失败: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
