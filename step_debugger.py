#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
单步骤调试工具
用于单独执行三步核查流程中的每个步骤
"""

import sys
import os
import json
import configparser
from zhipu_ai import ZhipuAI
from result_cache import ResultCache

class StepDebugger:
    """单步骤调试器"""

    def __init__(self):
        self.config = self._load_config()
        self.zhipu_ai = self._init_ai()
        self.cache = ResultCache()

    def _load_config(self):
        """加载配置文件"""
        config = configparser.ConfigParser()
        config_file = "config.ini"

        if os.path.exists(config_file):
            config.read(config_file, encoding='utf-8')
            print(f"✅ 已加载配置文件: {config_file}")
        else:
            print(f"⚠️ 配置文件不存在: {config_file}")

        return config

    def _init_ai(self):
        """初始化AI服务"""
        try:
            api_key = self.config.get('API', 'zhipu_api_key', fallback='')
            model = self.config.get('API', 'zhipu_model', fallback='glm-4.6v-flash')

            if not api_key:
                print("⚠️ 未找到API Key，请在config.ini中配置")
                return None

            zhipu_ai = ZhipuAI(api_key=api_key, model=model, config=self.config)
            print(f"✅ AI服务初始化成功 (模型: {model})")
            return zhipu_ai

        except Exception as e:
            print(f"❌ AI服务初始化失败: {e}")
            return None

    def _get_prompt(self, prompt_name):
        """从配置文件获取提示词"""
        try:
            prompt = self.config.get('PROMPTS', prompt_name, fallback='')
            if not prompt:
                print(f"⚠️ 未找到提示词: {prompt_name}")
            return prompt
        except Exception as e:
            print(f"⚠️ 读取提示词失败: {e}")
            return ''

    def step1_extract_order(self, html_content, force_refresh=False):
        """
        步骤1: 提取订单信息

        Args:
            html_content: 订单HTML内容
            force_refresh: 是否强制刷新缓存

        Returns:
            dict: 提取的订单信息
        """
        print("\n" + "="*60)
        print("🚀 步骤1: 提取订单信息")
        print("="*60)

        if not self.zhipu_ai:
            print("❌ AI服务未初始化，无法执行")
            return None

        # 获取提示词
        prompt = self._get_prompt('order_html_prompt')
        if not prompt:
            print("❌ 未找到订单提取提示词，无法执行")
            return None

        # 检查缓存
        if not force_refresh:
            cached = self.cache.get(1, html_content, {"prompt": prompt[:50]})
            if cached:
                print("⚡ 使用缓存结果")
                print(f"✅ 步骤1完成，提取到 {len(cached['output'])} 个字段")
                return cached['output']

        # 调用AI
        print("🤖 调用AI提取订单信息...")
        try:
            result = self.zhipu_ai.analyze_order_content(
                html_content,
                content_type="html",
                prompt=prompt
            )

            if result:
                # 保存缓存
                self.cache.set(1, html_content, {"prompt": prompt[:50]}, result, "glm-4")
                print(f"✅ 步骤1完成，提取到 {len(result)} 个字段")
                print(f"📋 字段列表: {list(result.keys())}")
                return result
            else:
                print("❌ AI返回空结果")
                return None

        except Exception as e:
            print(f"❌ AI调用失败: {e}")
            return None

    def step2_extract_config(self, config_text, force_refresh=False):
        """
        步骤2: 提取配置信息

        Args:
            config_text: 生产配置文本
            force_refresh: 是否强制刷新缓存

        Returns:
            dict: 提取的配置信息
        """
        print("\n" + "="*60)
        print("🚀 步骤2: 提取配置信息")
        print("="*60)

        if not self.zhipu_ai:
            print("❌ AI服务未初始化，无法执行")
            return None

        # 获取提示词
        prompt = self._get_prompt('config_prompt')
        if not prompt:
            print("❌ 未找到配置提取提示词，无法执行")
            return None

        # 检查缓存
        if not force_refresh:
            cached = self.cache.get(2, config_text, {"prompt": prompt[:50]})
            if cached:
                print("⚡ 使用缓存结果")
                print(f"✅ 步骤2完成，提取到 {len(cached['output'])} 个字段")
                return cached['output']

        # 调用AI
        print("🤖 调用AI提取配置信息...")
        try:
            result = self.zhipu_ai.analyze_order_content(
                config_text,
                content_type="text",
                prompt=prompt
            )

            if result:
                # 保存缓存
                self.cache.set(2, config_text, {"prompt": prompt[:50]}, result, "glm-4")
                print(f"✅ 步骤2完成，提取到 {len(result)} 个字段")
                print(f"📋 字段列表: {list(result.keys())}")
                # 检查是否包含南网相关字段
                if '是否南网订单' in result:
                    print(f"🔍 南网订单判断: {result['是否南网订单']}")
                if '备注' in result and result['备注']:
                    print(f"📝 备注信息: {result['备注'][:100]}...")
                return result
            else:
                print("❌ AI返回空结果")
                return None

        except Exception as e:
            print(f"❌ AI调用失败: {e}")
            return None

    def step3_verify(self, order_info, config_info, force_refresh=False):
        """
        步骤3: 核查比对

        Args:
            order_info: 订单信息字典
            config_info: 配置信息字典
            force_refresh: 是否强制刷新缓存

        Returns:
            dict: 核查结果
        """
        print("\n" + "="*60)
        print("🚀 步骤3: 核查比对")
        print("="*60)

        if not self.zhipu_ai:
            print("❌ AI服务未初始化，无法执行")
            return None

        if not order_info or not config_info:
            print("❌ 缺少订单信息或配置信息")
            return None

        # 获取提示词
        prompt = self._get_prompt('verification_prompt')
        if not prompt:
            print("❌ 未找到核查提示词，无法执行")
            return None

        # 构建输入
        verification_input = f"订单关键信息：{order_info} 生产配置关键信息：{config_info}"

        # 检查缓存
        if not force_refresh:
            cached = self.cache.get(3, verification_input, {"prompt": prompt[:50]})
            if cached:
                print("⚡ 使用缓存结果")
                print(f"✅ 步骤3完成")
                return cached['output']

        # 调用AI
        print("🤖 调用AI进行核查比对...")
        try:
            result = self.zhipu_ai.analyze_order_content(
                verification_input,
                content_type="text",
                prompt=prompt
            )

            if result:
                # 保存缓存
                self.cache.set(3, verification_input, {"prompt": prompt[:50]}, result, "glm-4")
                print(f"✅ 步骤3完成")
                print(f"📊 总体结论: {result.get('总体结论', 'N/A')}")
                return result
            else:
                print("❌ AI返回空结果")
                return None

        except Exception as e:
            print(f"❌ AI调用失败: {e}")
            return None


def print_menu():
    """打印菜单"""
    print("\n" + "="*60)
    print("📋 订单审核工具 - 单步骤调试器")
    print("="*60)
    print("\n选项:")
    print("  1️⃣  执行步骤1 - 提取订单信息")
    print("  2️⃣  执行步骤2 - 提取配置信息")
    print("  3️⃣  执行步骤3 - 核查比对")
    print("  4️⃣  执行完整流程")
    print("  5️⃣  清除缓存")
    print("  0️⃣  退出")
    print("-"*60)


def load_input_files():
    """加载输入文件"""
    files = {
        'html': None,
        'config': None
    }

    # 查找HTML文件
    html_files = [f for f in os.listdir('.') if f.endswith('_detail.html')]
    if html_files:
        files['html'] = html_files[0]
        print(f"📄 找到HTML文件: {html_files[0]}")

    # 查找配置文件
    config_files = [f for f in os.listdir('.') if 'config' in f.lower() and f.endswith('.txt')]
    if config_files:
        files['config'] = config_files[0]
        print(f"📄 找到配置文件: {config_files[0]}")

    return files


def main():
    """主函数"""
    print("\n🔧 正在初始化调试器...")

    # 初始化调试器
    debugger = StepDebugger()

    if not debugger.zhipu_ai:
        print("\n❌ AI服务初始化失败，请检查:")
        print("  1. config.ini 文件是否存在")
        print("  2. API Key 是否正确配置")
        print("  3. 网络连接是否正常")
        input("\n按Enter键退出...")
        return

    # 加载输入文件
    print("\n📂 正在查找输入文件...")
    files = load_input_files()

    # 主循环
    while True:
        print_menu()
        choice = input("\n请选择操作 (0-5): ").strip()

        if choice == '0':
            print("\n👋 再见!")
            break

        elif choice == '1':
            # 执行步骤1
            if not files['html']:
                html_path = input("请输入HTML文件路径: ").strip()
                if not os.path.exists(html_path):
                    print(f"❌ 文件不存在: {html_path}")
                    continue
            else:
                html_path = files['html']

            print(f"\n📄 正在读取HTML文件: {html_path}")
            with open(html_path, 'r', encoding='utf-8') as f:
                html_content = f.read()
            print(f"✅ 已读取 {len(html_content)} 字符")

            force = input("是否强制刷新缓存? (y/n, 默认n): ").strip().lower() == 'y'

            result = debugger.step1_extract_order(html_content, force_refresh=force)

            if result:
                print("\n" + "="*60)
                print("📊 步骤1执行结果:")
                print("="*60)
                print(json.dumps(result, ensure_ascii=False, indent=2))

                # 保存结果
                save = input("\n是否保存结果到文件? (y/n, 默认y): ").strip().lower()
                if save != 'n':
                    output_file = f"step1_result_{int(time.time())}.json"
                    with open(output_file, 'w', encoding='utf-8') as f:
                        json.dump(result, f, ensure_ascii=False, indent=2)
                    print(f"✅ 结果已保存到: {output_file}")
            else:
                print("\n❌ 步骤1执行失败")

        elif choice == '2':
            # 执行步骤2
            if not files['config']:
                config_path = input("请输入配置文件路径: ").strip()
                if not os.path.exists(config_path):
                    print(f"❌ 文件不存在: {config_path}")
                    continue
            else:
                config_path = files['config']

            print(f"\n📄 正在读取配置文件: {config_path}")
            with open(config_path, 'r', encoding='utf-8') as f:
                config_text = f.read()
            print(f"✅ 已读取 {len(config_text)} 字符")

            force = input("是否强制刷新缓存? (y/n, 默认n): ").strip().lower() == 'y'

            result = debugger.step2_extract_config(config_text, force_refresh=force)

            if result:
                print("\n" + "="*60)
                print("📊 步骤2执行结果:")
                print("="*60)
                print(json.dumps(result, ensure_ascii=False, indent=2))

                # 保存结果
                save = input("\n是否保存结果到文件? (y/n, 默认y): ").strip().lower()
                if save != 'n':
                    output_file = f"step2_result_{int(time.time())}.json"
                    with open(output_file, 'w', encoding='utf-8') as f:
                        json.dump(result, f, ensure_ascii=False, indent=2)
                    print(f"✅ 结果已保存到: {output_file}")
            else:
                print("\n❌ 步骤2执行失败")

        elif choice == '3':
            # 执行步骤3
            print("\n📋 步骤3需要步骤1和步骤2的结果")

            # 询问输入方式
            input_method = input("请选择输入方式:\n1. 从文件加载步骤1和步骤2的结果\n2. 手动输入JSON\n选择 (1/2): ").strip()

            order_info = None
            config_info = None

            if input_method == '1':
                # 从文件加载
                step1_file = input("步骤1结果文件路径 (留空使用 step1_result_*.json): ").strip()
                step2_file = input("步骤2结果文件路径 (留空使用 step2_result_*.json): ").strip()

                # 自动查找最新的结果文件
                if not step1_file:
                    import glob
                    files = glob.glob("step1_result_*.json")
                    if files:
                        step1_file = max(files, key=os.path.getctime)
                        print(f"自动选择步骤1结果: {step1_file}")

                if not step2_file:
                    import glob
                    files = glob.glob("step2_result_*.json")
                    if files:
                        step2_file = max(files, key=os.path.getctime)
                        print(f"自动选择步骤2结果: {step2_file}")

                # 加载文件
                try:
                    if step1_file and os.path.exists(step1_file):
                        with open(step1_file, 'r', encoding='utf-8') as f:
                            order_info = json.load(f)
                        print(f"✅ 已加载步骤1结果: {step1_file}")
                    else:
                        print(f"⚠️ 未找到步骤1结果文件")

                    if step2_file and os.path.exists(step2_file):
                        with open(step2_file, 'r', encoding='utf-8') as f:
                            config_info = json.load(f)
                        print(f"✅ 已加载步骤2结果: {step2_file}")
                    else:
                        print(f"⚠️ 未找到步骤2结果文件")

                except Exception as e:
                    print(f"❌ 加载文件失败: {e}")

            elif input_method == '2':
                # 手动输入JSON
                print("\n请输入订单信息JSON (输入空行结束):")
                order_lines = []
                while True:
                    line = input()
                    if not line:
                        break
                    order_lines.append(line)

                if order_lines:
                    try:
                        order_info = json.loads('\n'.join(order_lines))
                        print("✅ 订单信息解析成功")
                    except Exception as e:
                        print(f"❌ JSON解析失败: {e}")

                print("\n请输入配置信息JSON (输入空行结束):")
                config_lines = []
                while True:
                    line = input()
                    if not line:
                        break
                    config_lines.append(line)

                if config_lines:
                    try:
                        config_info = json.loads('\n'.join(config_lines))
                        print("✅ 配置信息解析成功")
                    except Exception as e:
                        print(f"❌ JSON解析失败: {e}")

            # 执行步骤3
            if not order_info or not config_info:
                print("❌ 缺少必要的输入信息，无法执行步骤3")
                continue

            force = input("是否强制刷新缓存? (y/n, 默认n): ").strip().lower() == 'y'

            result = debugger.step3_verify(order_info, config_info, force_refresh=force)

            if result:
                print("\n" + "="*60)
                print("📊 步骤3执行结果:")
                print("="*60)
                print(json.dumps(result, ensure_ascii=False, indent=2))

                # 保存结果
                save = input("\n是否保存结果到文件? (y/n, 默认y): ").strip().lower()
                if save != 'n':
                    output_file = f"step3_result_{int(time.time())}.json"
                    with open(output_file, 'w', encoding='utf-8') as f:
                        json.dump(result, f, ensure_ascii=False, indent=2)
                    print(f"✅ 结果已保存到: {output_file}")
            else:
                print("\n❌ 步骤3执行失败")

        elif choice == '4':
            # 执行完整流程
            print("\n🚀 执行完整三步流程")
            print("="*60)

            # 检查输入文件
            if not files['html']:
                print("❌ 未找到HTML文件，请先执行步骤1或准备HTML文件")
                continue
            if not files['config']:
                print("❌ 未找到配置文件，请先执行步骤2或准备配置文件")
                continue

            # 读取文件
            with open(files['html'], 'r', encoding='utf-8') as f:
                html_content = f.read()
            with open(files['config'], 'r', encoding='utf-8') as f:
                config_text = f.read()

            force = input("是否强制刷新缓存? (y/n, 默认n): ").strip().lower() == 'y'

            # 执行步骤1
            order_info = debugger.step1_extract_order(html_content, force_refresh=force)
            if not order_info:
                print("❌ 步骤1失败，终止流程")
                continue

            # 执行步骤2
            config_info = debugger.step2_extract_config(config_text, force_refresh=force)
            if not config_info:
                print("❌ 步骤2失败，终止流程")
                continue

            # 执行步骤3
            result = debugger.step3_verify(order_info, config_info, force_refresh=force)
            if not result:
                print("❌ 步骤3失败")
                continue

            # 保存完整结果
            full_result = {
                'order_info': order_info,
                'config_info': config_info,
                'verification_result': result
            }

            output_file = f"full_result_{int(time.time())}.json"
            with open(output_file, 'w', encoding='utf-8') as f:
                json.dump(full_result, f, ensure_ascii=False, indent=2)

            print("\n" + "="*60)
            print("✅ 完整流程执行成功！")
            print(f"📁 结果已保存到: {output_file}")
            print("="*60)

        elif choice == '5':
            # 清除缓存
            print("\n🗑️ 正在清除缓存...")
            try:
                debugger.cache.conn.execute("DELETE FROM cache_entries")
                debugger.cache.conn.commit()
                print("✅ 缓存已清除")
            except Exception as e:
                print(f"❌ 清除缓存失败: {e}")
        else:
            print("\n❌ 无效选项，请重新选择")


if __name__ == "__main__":
    import time
    main()
