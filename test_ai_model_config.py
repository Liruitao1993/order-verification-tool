#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
测试 AI 模型配置功能
"""

import sys
import os
import configparser

def test_config_file():
    """测试配置文件读取"""
    print("=" * 60)
    print("测试 1: 配置文件读取")
    print("=" * 60)
    
    config = configparser.ConfigParser(interpolation=None)
    config.read('config.ini', encoding='utf-8')
    
    if 'AI_MODELS' in config:
        print("✅ AI_MODELS 配置节存在")
        
        step1_model = config.get('AI_MODELS', 'step1_model', fallback='glm-4.6v-flash')
        step2_model = config.get('AI_MODELS', 'step2_model', fallback='glm-4.6v-flash')
        step3_model = config.get('AI_MODELS', 'step3_model', fallback='glm-4.6v-plus')
        
        print(f"  步骤1模型: {step1_model}")
        print(f"  步骤2模型: {step2_model}")
        print(f"  步骤3模型: {step3_model}")
        
        print("✅ 配置文件读取成功")
        return True
    else:
        print("❌ AI_MODELS 配置节不存在")
        return False

def test_zhipu_ai_init():
    """测试 ZhipuAI 初始化"""
    print("\n" + "=" * 60)
    print("测试 2: ZhipuAI 初始化")
    print("=" * 60)
    
    try:
        from zhipu_ai import ZhipuAI
        
        config = configparser.ConfigParser(interpolation=None)
        config.read('config.ini', encoding='utf-8')
        
        api_key = config.get('API', 'zhipu_api_key', fallback='')
        model = config.get('API', 'zhipu_model', fallback='glm-4.6v-flash')
        
        zhipu_ai = ZhipuAI(api_key, model, config=config)
        
        print(f"✅ ZhipuAI 初始化成功")
        print(f"  API Key: {api_key[:20]}...")
        print(f"  默认模型: {model}")
        print(f"  配置对象: {type(zhipu_ai.config)}")
        
        return True
    except Exception as e:
        print(f"❌ ZhipuAI 初始化失败: {e}")
        import traceback
        traceback.print_exc()
        return False

def test_verification_thread():
    """测试 VerificationWorkerThread 初始化"""
    print("\n" + "=" * 60)
    print("测试 3: VerificationWorkerThread 初始化")
    print("=" * 60)
    
    try:
        from verification_thread import VerificationWorkerThread
        from zhipu_ai import ZhipuAI
        
        config = configparser.ConfigParser(interpolation=None)
        config.read('config.ini', encoding='utf-8')
        
        api_key = config.get('API', 'zhipu_api_key', fallback='')
        model = config.get('API', 'zhipu_model', fallback='glm-4.6v-flash')
        
        zhipu_ai = ZhipuAI(api_key, model, config=config)
        
        prompts = {
            'order_html_prompt': config.get('PROMPTS', 'order_html_prompt', fallback=''),
            'config_prompt': config.get('PROMPTS', 'config_prompt', fallback=''),
            'verification_prompt': config.get('PROMPTS', 'verification_prompt', fallback='')
        }
        
        thread = VerificationWorkerThread(
            zhipu_ai,
            order_html_content="<html>test</html>",
            config_text="test config",
            user_serial="1",
            user_name="test",
            prompts=prompts,
            config=config
        )
        
        print(f"✅ VerificationWorkerThread 初始化成功")
        print(f"  配置对象: {type(thread.config)}")
        
        # 测试 _get_model_config 方法
        step1_model = thread._get_model_config('step1_model', 'glm-4.6v-flash')
        step2_model = thread._get_model_config('step2_model', 'glm-4.6v-flash')
        step3_model = thread._get_model_config('step3_model', 'glm-4.6v-plus')
        
        print(f"  步骤1模型: {step1_model}")
        print(f"  步骤2模型: {step2_model}")
        print(f"  步骤3模型: {step3_model}")
        
        return True
    except Exception as e:
        print(f"❌ VerificationWorkerThread 初始化失败: {e}")
        import traceback
        traceback.print_exc()
        return False

def test_gui_imports():
    """测试 GUI 导入"""
    print("\n" + "=" * 60)
    print("测试 4: GUI 导入")
    print("=" * 60)
    
    try:
        from gui_main import AIModelConfigDialog, ConfigManager
        
        config_manager = ConfigManager('config.ini')
        
        print(f"✅ GUI 导入成功")
        print(f"  AIModelConfigDialog: {AIModelConfigDialog}")
        print(f"  ConfigManager: {ConfigManager}")
        
        return True
    except Exception as e:
        print(f"❌ GUI 导入失败: {e}")
        import traceback
        traceback.print_exc()
        return False

def main():
    """主测试函数"""
    print("\n")
    print("╔" + "=" * 58 + "╗")
    print("║" + " " * 10 + "AI 模型配置功能测试" + " " * 26 + "║")
    print("╚" + "=" * 58 + "╝")
    print()
    
    results = []
    
    results.append(("配置文件读取", test_config_file()))
    results.append(("ZhipuAI 初始化", test_zhipu_ai_init()))
    results.append(("VerificationWorkerThread 初始化", test_verification_thread()))
    results.append(("GUI 导入", test_gui_imports()))
    
    print("\n" + "=" * 60)
    print("测试结果汇总")
    print("=" * 60)
    
    for name, result in results:
        status = "✅ 通过" if result else "❌ 失败"
        print(f"  {name}: {status}")
    
    all_passed = all(result for _, result in results)
    
    print("\n" + "=" * 60)
    if all_passed:
        print("🎉 所有测试通过！")
    else:
        print("⚠️  部分测试失败，请检查错误信息")
    print("=" * 60)
    
    return all_passed

if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
