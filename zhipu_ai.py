#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
智普AI GLM模型集成
用于分析订单HTML内容，提取订单关键信息
使用智普AI官方SDK
"""

import json
import re
import sys
import os
from datetime import datetime
from typing import Optional, Dict, Any

# 默认输出预算：推理模型的思维链同样计入 max_tokens。
# 实测步骤 1（清理后 185KB HTML）在 8192 预算下思维链会吃满、正文为空，
# 16384 可稳定出结果，故默认取 16384（只是上限，不会因此多花钱）。
DEFAULT_MAX_TOKENS = 16384

# 输出预算上限与自动抬升次数：正文为空（finish_reason=length）时按 预算 -> 2x -> 4x 重试，
# 逐步适配推理模型在复杂输入上动辄上万 token 的思维链。
MAX_OUTPUT_TOKENS = 32768
MAX_BUDGET_ATTEMPTS = 3

# 三方言渠道单次请求超时（秒）：推理模型 + 大预算时响应常超过 2 分钟
UNIVERSAL_API_TIMEOUT = 300

# 全局回调函数，用于将输出发送到 GUI
_log_callback = None

def set_log_callback(callback):
    """设置日志回调函数"""
    global _log_callback
    _log_callback = callback

def _print_log(message):
    """打印日志到控制台和GUI（通过回调函数）"""
    # 保留控制台输出用于调试，使用UTF-8编码避免GBK编码错误
    try:
        # 尝试直接打印
        print(message)
    except UnicodeEncodeError:
        # 如果遇到编码错误，使用UTF-8编码并忽略错误
        try:
            print(message.encode('utf-8', errors='ignore').decode('utf-8'))
        except Exception:
            # 兜底方案：移除所有非ASCII字符
            safe_message = ''.join(c if ord(c) < 128 else '?' for c in str(message))
            print(safe_message)
    
    # 如果设置了回调函数，则同时发送到GUI
    if _log_callback:
        try:
            _log_callback(message)
        except Exception as e:
            print(f"日志回调失败: {e}")

def _save_error_json(json_str: str, raw_content: str, error_msg: str):
    """保存错误的 JSON 到日志文件"""
    try:
        # 创建错误日志目录（使用程序所在目录）
        if getattr(sys, 'frozen', False):
            # 打包后的 EXE，使用 EXE 所在目录
            program_dir = os.path.dirname(sys.executable)
        else:
            # Python 脚本，使用当前工作目录
            program_dir = os.getcwd()
        error_log_dir = os.path.join(program_dir, "json_error_logs")
        if not os.path.exists(error_log_dir):
            os.makedirs(error_log_dir)

        # 生成文件名（带时间戳）
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"json_error_{timestamp}.txt"
        filepath = os.path.join(error_log_dir, filename)

        # 写入错误信息
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(f"=" * 60 + "\n")
            f.write(f"JSON 解析错误日志\n")
            f.write(f"时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"=" * 60 + "\n\n")
            f.write(f"错误信息:\n{error_msg}\n\n")
            f.write(f"=" * 60 + "\n")
            f.write(f"提取的 JSON 字符串:\n")
            f.write(f"=" * 60 + "\n")
            f.write(json_str)
            f.write("\n\n")
            f.write(f"=" * 60 + "\n")
            f.write(f"AI 原始响应内容:\n")
            f.write(f"=" * 60 + "\n")
            f.write(raw_content)
            f.write("\n\n")

        # 只打印到控制台，不调用 _log_callback 避免线程问题
        print(f"✅ 错误 JSON 已保存到: {filepath}")
        # 不要在这里调用 _log_callback，因为它会调用 GUI 的 append_log
        # 如果需要通知 GUI，应该通过信号机制而不是直接调用

        return filepath
    except Exception as e:
        print(f"⚠️ 保存错误 JSON 失败: {e}")
        # 同样不要在这里调用 _log_callback
        return None


class ZhipuAI:
    """智普AI GLM AI助手 - 支持SDK和通用OpenAI兼容API"""

    def __init__(self, api_key: str, model: str = "glm-4.6v", config=None):
        """
        初始化智普AI GLM AI

        Args:
            api_key: 智普AI API Key
            model: 默认模型名称，默认为glm-4.6v
            config: 配置对象（ConfigParser），用于读取不同步骤的模型配置
        """
        self.api_key = api_key
        self.model = model
        self.config = config

        # 初始化模型配置管理器（用于通用API调用）
        try:
            from model_config_manager import ModelConfigManager
            self.model_config_manager = ModelConfigManager()
        except Exception as e:
            _print_log(f"警告: 无法加载模型配置管理器: {e}")
            self.model_config_manager = None

        try:
            import zhipuai
            # 使用官方SDK
            self.client = zhipuai.ZhipuAI(api_key=api_key)
        except ImportError:
            _print_log("警告: 未安装zhipuai库，通用API调用仍可用，但SDK模式不可用")
            self.client = None

    def _clean_html(self, html: str) -> str:
        """
        清理 HTML 内容，移除脚本、样式等非文本内容，减少 Token 消耗
        
        Args:
            html: 原始 HTML 字符串
            
        Returns:
            清理后的 HTML 字符串
        """
        # 移除 <script> 标签及其内容
        html = re.sub(r'<script\b[^>]*>([\s\S]*?)<\/script>', '', html, flags=re.IGNORECASE)
        # 移除 <style> 标签及其内容
        html = re.sub(r'<style\b[^>]*>([\s\S]*?)<\/style>', '', html, flags=re.IGNORECASE)
        # 移除 HTML 注释
        html = re.sub(r'<!--([\s\S]*?)-->', '', html)
        # 移除 SVG 标签及其内容
        html = re.sub(r'<svg\b[^>]*>([\s\S]*?)<\/svg>', '', html, flags=re.IGNORECASE)
        
        # 移除一些常见的无用属性，如 class, style, id 等，以进一步减少 token 数
        html = re.sub(r'\s+style="[^"]*"', '', html, flags=re.IGNORECASE)
        html = re.sub(r'\s+class="[^"]*"', '', html, flags=re.IGNORECASE)
        html = re.sub(r'\s+id="[^"]*"', '', html, flags=re.IGNORECASE)
        html = re.sub(r'\s+data-[^=]*="[^"]*"', '', html, flags=re.IGNORECASE)
        
        # 压缩多余的空白字符
        html = re.sub(r'\n\s*\n', '\n', html)
        html = re.sub(r' +', ' ', html)
        
        return html.strip()

    def analyze_order_content(
        self,
        content: str,
        content_type: str = "html",
        prompt: Optional[str] = None,
        model: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """
        分析订单内容（支持HTML或文本）

        Args:
            content: 要分析的内容
            content_type: 内容类型 ("html" 或 "text")
            prompt: 自定义提示词 (可选)
            model: 指定使用的模型 (可选，如未提供则使用默认模型或从配置读取)

        Returns:
            提取的订单信息字典
        """
        try:
            if not self.client:
                _print_log("错误: 智普AI客户端未初始化")
                return None

            # 确定使用的模型
            if model is None:
                # 如果未指定模型，使用默认模型
                model = self.model
            _print_log(f"使用模型: {model}")
            
            # 如果是 HTML，先进行清理
            if content_type == "html":
                original_len = len(content)
                content = self._clean_html(content)
                _print_log(f"HTML 清理完成: {original_len} -> {len(content)} 字符")

            _print_log("=" * 60)
            _print_log(f"开始分析订单{content_type}内容...")
            _print_log("=" * 60)
            
            # 构建提示词
            if not prompt:
                if content_type == "html":
                    prompt = """你是一个专业的订单数据分析师。请分析提供的订单详情 HTML 内容，并提取以下关键字段。
                    
                    提取要求：
                    1. 序号：提取产品序号（通常是一个数字）
                    2. 产品名称：提取完整的产品名称
                    3. 产品硬件信息：提取完整的硬件编码或硬件描述信息
                    4. 产品软件信息：提取软件版本、程序版本或固件版本信息
                    5. 版本信息：提取如 Vxxxx-xxxxxx 格式的版本号
                    6. 厂商代码：提取厂商标识或代码（如 LH, ZW 等）
                    7. 芯片代码：提取芯片相关的代码（通常是两位数字，如 90, 15 等）
                    8. 网省信息：提取所属省份或网省信息（通常在“省局”或“网省”字段中）

                    输出格式：
                    请直接输出一个合法的 JSON 字典，包含上述 8 个字段作为 Key。如果某个字段在 HTML 中未找到，请将其值设为空字符串。
                    不要输出任何解释性文字，只输出 JSON，如果遇到多个产品，请将每个产品的信息作为一个字典，最后用方括号括起来。
                    """
                else:
                    prompt = """请从提供的文本中提取订单关键信息，并以 JSON 格式输出：序号、产品名称、产品硬件信息、产品软件信息、版本信息、厂商代码、芯片代码、网省信息。"""

            # 构建消息
            # 注意：对于SDK模式，使用简单的字符串格式；对于多模态才使用数组格式
            messages = [
                {
                    "role": "user",
                    "content": f"以下是订单的{content_type}内容：\n\n{content}\n\n{prompt}"
                }
            ]
            
            # 调用智普AI API
            _print_log("调用智普AI API...")
            raw_content = self._call_api(messages, model=model)

            if raw_content:
                # ========== 打印原始响应用于调试 ==========
                _print_log("=" * 80)
                _print_log("【AI 原始响应内容】")
                _print_log(f"响应长度: {len(raw_content)} 字符")
                _print_log("-" * 80)
                _print_log(raw_content)
                _print_log("=" * 80)
                # ========== 调试信息结束 ==========

                # 尝试解析 JSON
                try:
                    # 1. 预处理：去除首尾空白
                    clean_content = raw_content.strip()

                    # 2. 查找 JSON 边界
                    # 优先处理 markdown 代码块
                    json_match = re.search(r'```json\s*(.*?)\s*```', clean_content, re.DOTALL)
                    if json_match:
                        _print_log("✓ 检测到 Markdown JSON 代码块")
                        json_str = json_match.group(1).strip()
                        _print_log(f"提取的 JSON 字符串长度: {len(json_str)}")
                    else:
                        _print_log("✓ 未检测到 Markdown 代码块，尝试查找 JSON 边界")
                        # 寻找第一个 { 或 [
                        start_indices = []
                        for char in ['{', '[']:
                            idx = clean_content.find(char)
                            if idx >= 0:
                                start_indices.append((idx, char))

                        # 寻找最后一个 } 或 ]
                        end_indices = []
                        for char in ['}', ']']:
                            idx = clean_content.rfind(char)
                            if idx >= 0:
                                end_indices.append((idx, char))

                        _print_log(f"  找到的起始位置: {start_indices}")
                        _print_log(f"  找到的结束位置: {end_indices}")

                        if start_indices and end_indices:
                            json_start = min(idx for idx, _ in start_indices)
                            json_end = max(idx for idx, _ in end_indices) + 1
                            json_str = clean_content[json_start:json_end]
                            _print_log(f"  提取的 JSON 范围: [{json_start}:{json_end}]")
                        else:
                            json_str = None

                    if json_str:
                        _print_log(f"准备解析 JSON，长度: {len(json_str)}")
                        try:
                            data = json.loads(json_str)
                            if isinstance(data, list):
                                _print_log(f"✓ JSON 解析成功（列表），提取到 {len(data)} 个产品信息")
                            else:
                                _print_log(f"✓ JSON 解析成功（字典），提取到 {len(data)} 个字段")
                            return data
                        except json.JSONDecodeError as je:
                            # 如果直接解析失败，尝试修复一些常见的 JSON 错误
                            _print_log(f"✗ JSON 解析失败: {je}")
                            _print_log(f"  JSON 内容前200字符: {json_str[:200]}")

                            # 保存错误 JSON 到日志文件
                            _save_error_json(json_str, raw_content, str(je))

                            # 1. 尝试修复格式错误的 JSON（包括缺失的逗号等）
                            try:
                                _print_log("  尝试修复1: 修复格式错误的 JSON（缺失逗号、单引号等）...")
                                fixed_json = self._repair_malformed_json(json_str)
                                data = json.loads(fixed_json)
                                _print_log("  ✓ 格式修复成功")
                                return data
                            except Exception as e1:
                                _print_log(f"  ✗ 格式修复失败: {e1}")

                            # 2. 尝试修复截断的 JSON (处理缺失的闭合括号)
                            try:
                                _print_log("  尝试修复2: 修复截断的 JSON...")
                                fixed_json = self._repair_truncated_json(json_str)
                                data = json.loads(fixed_json)
                                _print_log("  ✓ 截断 JSON 修复成功")
                                return data
                            except Exception as repair_err:
                                _print_log(f"  ✗ 修复截断 JSON 失败: {repair_err}")
                                _print_log(f"  提取到的内容为: {json_str[:500]}")
                                _print_log(f"  原始响应内容前500字符: {raw_content[:500]}")
                                _print_log(f"  ⚠️ 所有 JSON 修复尝试均失败，已将错误内容保存到日志文件")
                                return None
                    else:
                        _print_log(f"✗ 未能在响应中找到 JSON 结构")
                        _print_log(f"  响应内容前500字符: {raw_content[:500]}")
                        # 如果没有找到 JSON 结构，但内容看起来像纯文本，尝试简单封装（兜底逻辑）
                        if len(clean_content) > 0 and len(clean_content) < 500:
                            _print_log("  尝试将纯文本内容封装为订单名称...")
                            return {"产品名称": clean_content}
                        return None
                except Exception as e:
                    _print_log(f"✗ 提取 JSON 过程出错: {e}")
                    import traceback
                    traceback.print_exc()
                    return None
            else:
                _print_log("API 未返回任何内容")
                return None

        except Exception as e:
            _print_log(f"分析订单内容失败: {e}")
            _print_log(f"错误类型: {type(e).__name__}")
            import traceback
            _print_log("开始打印堆栈跟踪...")
            traceback.print_exc()
            _print_log("堆栈跟踪打印完成")
            return None

    def _repair_truncated_json(self, json_str: str) -> str:
        """
        修复截断的 JSON 字符串（补齐缺失的括号和引号）
        """
        json_str = json_str.strip()

        # 处理末尾可能的未闭合引号
        if json_str.count('"') % 2 != 0:
            # 如果最后一个字符不是双引号，且双引号数量为奇数，补一个双引号
            if not json_str.endswith('"'):
                json_str += '"'

        # 统计层级
        stack = []
        for char in json_str:
            if char == '{':
                stack.append('}')
            elif char == '[':
                stack.append(']')
            elif char == '}':
                if stack and stack[-1] == '}':
                    stack.pop()
            elif char == ']':
                if stack and stack[-1] == ']':
                    stack.pop()

        # 补齐缺失的闭合括号
        while stack:
            json_str += stack.pop()

        return json_str

    def _repair_malformed_json(self, json_str: str) -> str:
        """
        修复格式错误的 JSON 字符串

        处理以下常见问题：
        1. 缺失的逗号（在键值对之间、数组元素之间）
        2. 多余的逗号（在闭合括号前）
        3. 未加引号的键
        4. 单引号代替双引号
        5. 控制字符和特殊字符
        """
        if not json_str:
            return json_str

        # 移除 BOM 和不可见字符
        json_str = json_str.strip('\ufeff').strip()

        # 策略1: 替换单引号为双引号
        json_str = json_str.replace("'", '"')

        # 策略2: 处理未加引号的键 (例如: {key: "value"} -> {"key": "value"})
        # 匹配模式: 字母/数字/下划线/中文 后跟冒号
        def quote_unquoted_keys(match):
            key = match.group(1)
            return f'"{key}":'

        json_str = re.sub(r'([a-zA-Z0-9_\u4e00-\u9fff]+)\s*:', quote_unquoted_keys, json_str)

        # 策略3: 修复缺失的逗号
        # 这个比较复杂，需要仔细处理各种情况

        # 3a. 在对象中修复: "key": "value" "key2": "value2" -> "key": "value", "key2": "value2"
        # 匹配: 引号或数字或右括号 后面有空格 然后是引号(新键)
        # 但要避免在 ] 或 } 后面添加

        # 首先标记所有字符串字面量，避免在字符串内部修复
        string_literals = []
        def preserve_string(match):
            string_literals.append(match.group(0))
            return f"__STRING_{len(string_literals)-1}__"

        # 保存所有字符串字面量
        json_str = re.sub(r'"(?:[^"\\]|\\.)*"', preserve_string, json_str)

        # 3b. 修复对象中缺失的逗号
        # 模式: 值 "key" -> 值, "key" (其中值可以是字符串、数字、布尔值、null、嵌套对象/数组)
        # 正则解释: (结束符) + 空白 + " (新键开始)
        json_str = re.sub(
            r'(["\d\]\}tnfals|])\s+(?="__)',  # ]} 后面不应加逗号，其他值后面需要
            lambda m: m.group(1) + ',' if m.group(1) not in [']', '}'] else m.group(0),
            json_str
        )

        # 更精确的模式: 在值后面跟新键之前添加逗号
        # 匹配: "value" 或 123 或 true 或 false 或 null 或 ] 或 } 后面跟着 "key"
        def add_comma_before_key(match):
            value_end = match.group(1)
            # 如果是 } 或 ]，不添加逗号（它们是结束符）
            if value_end in ['}', ']']:
                return match.group(0)
            # 否则添加逗号
            return f"{value_end}, " + match.group(2)

        # 这个正则匹配: (字符串|数字|布尔值|null|数组|对象) 空白+ "key"
        # 使用负向回顾避免重复处理
        json_str = re.sub(
            r'(["\d\]\}]|true|false|null)\s+"(?=__)',
            add_comma_before_key,
            json_str
        )

        # 3c. 修复数组中缺失的逗号
        # 模式: 值 值 -> 值, 值
        json_str = re.sub(
            r'([^\s,\[\{\}])\s+(?=[^\s,\]\}])',
            r'\1, ',
            json_str
        )

        # 恢复字符串字面量
        for i, literal in enumerate(string_literals):
            json_str = json_str.replace(f"__STRING_{i}__", literal)

        # 策略4: 移除多余的逗号（在闭合括号前的逗号）
        # } 前的逗号: {..., } -> {...}
        json_str = re.sub(r',\s*([}\]])', r'\1', json_str)

        # 策略5: 处理注释（虽然标准 JSON 不支持注释，但 AI 有时会输出）
        # 移除 // 单行注释
        json_str = re.sub(r'//.*?(?=\n|$)', '', json_str)
        # 移除 /* */ 多行注释
        json_str = re.sub(r'/\*.*?\*/', '', json_str, flags=re.DOTALL)

        # 策略6: 处理 JavaScript 风格的字面量（如果存在）
        json_str = json_str.replace('true', 'true').replace('false', 'false')

        return json_str
    
    def _call_api(self, messages: list, model: Optional[str] = None) -> Optional[str]:
        """
        调用AI API，返回原始文本内容
        支持两种模式：
        1. SDK模式：使用智谱AI官方SDK (model格式: "sdk:model_name" 或纯模型名)
        2. 通用API模式：使用OpenAI兼容API (model格式: "config:model_id")

        Args:
            messages: 消息列表
            model: 使用的模型标识符 (可选，如未提供则使用默认模型)

        Returns:
            API响应文本或None
        """
        try:
            # 确定使用的模型
            if model is None:
                model = self.model

            _print_log(f"准备调用AI API...")
            _print_log(f"模型标识符: {model}")

            # 判断使用哪种调用方式
            if isinstance(model, str) and model.startswith("config:"):
                # 使用通用OpenAI兼容API
                return self._call_via_universal_api(messages, model)
            else:
                # 使用智谱AI SDK
                return self._call_via_sdk(messages, model)

        except Exception as e:
            _print_log(f"调用AI API失败: {e}")
            import traceback
            traceback.print_exc()
            return None

    def _call_via_sdk(self, messages: list, model: str) -> Optional[str]:
        """
        使用智谱AI官方SDK调用API

        Args:
            messages: 消息列表
            model: 模型名称（可能带"sdk:"前缀）

        Returns:
            API响应文本或None
        """
        try:
            # 移除sdk:前缀（如果有）
            if model.startswith("sdk:"):
                model = model.split(":", 1)[1]

            if not self.client:
                _print_log("错误: 智谱AI SDK客户端未初始化，无法使用SDK模式")
                _print_log("提示: 请安装zhipuai库: pip install zhipuai")
                return None

            _print_log(f"使用智谱AI SDK调用，模型: {model}")

            # 使用智普AI SDK调用API
            response = self.client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=0.1,  # 进一步降低温度以获得更稳定的结果
                max_tokens=DEFAULT_MAX_TOKENS  # 推理模型思维链也占预算，需留足余量防截断
            )

            _print_log(f"API响应状态: 成功")

            # 提取响应内容
            if response.choices and len(response.choices) > 0:
                content = response.choices[0].message.content
                _print_log(f"响应内容长度: {len(content)} 字符")
                return content
            else:
                _print_log("API返回空响应")
                return None

        except Exception as e:
            _print_log(f"调用智谱AI SDK失败: {e}")
            import traceback
            traceback.print_exc()
            return None

    def _call_via_universal_api(self, messages: list, model_config: str) -> Optional[str]:
        """
        使用通用OpenAI兼容API调用

        Args:
            messages: 消息列表
            model_config: 模型配置标识符（格式: "config:model_id"）

        Returns:
            API响应文本或None
        """
        try:
            # 解析模型配置ID
            if not model_config.startswith("config:"):
                _print_log(f"错误: 无效的模型配置格式: {model_config}")
                return None

            model_id = model_config.split(":", 1)[1]

            # 从模型配置管理器获取模型配置
            if not self.model_config_manager:
                _print_log("错误: 模型配置管理器未初始化")
                return None

            model_cfg = self.model_config_manager.get_model(model_id)
            if not model_cfg:
                _print_log(f"错误: 未找到模型配置ID: {model_id}")
                return None

            if not model_cfg.enabled:
                _print_log(f"错误: 模型已禁用: {model_cfg.name}")
                return None

            _print_log(f"使用通用API调用: {model_cfg.name} ({model_cfg.provider})")
            _print_log(f"API Base URL: {model_cfg.base_url}")
            _print_log(f"Model: {model_cfg.model}")

            # 创建通用AI客户端
            from universal_ai_client import UniversalAIClient

            client = UniversalAIClient(
                api_key=model_cfg.api_key,
                base_url=model_cfg.base_url,
                model=model_cfg.model,
                # 推理模型在 16K 预算下单次响应可能超过 2 分钟（实测步骤 1 约 110s），
                # 超时留足余量，避免「预算够了但连接先被掐断」
                timeout=UNIVERSAL_API_TIMEOUT
            )

            # 转换消息格式（将内部格式转换为OpenAI格式）
            openai_messages = []
            for msg in messages:
                if isinstance(msg, dict):
                    if "role" in msg:
                        openai_messages.append(msg)
                    elif "type" in msg and msg["type"] == "text":
                        # 处理多模态消息
                        openai_messages.append({
                            "role": "user",
                            "content": msg.get("text", "")
                        })
                    else:
                        # 其他格式，转为user角色
                        openai_messages.append({
                            "role": "user",
                            "content": str(msg)
                        })

            # 调用API
            # 推理模型的思维链与正文共用 max_tokens：预算不够时正文为空
            # （finish_reason=length、reasoning 用满预算）。策略：
            #   1) 按 预算 -> 2x -> 4x 逐级抬升；
            #   2) 仍为空则关闭思考模式再试一次（火山渠道实测 93s/9k 推理 token -> 6s/0，结果结构一致）。
            base_budget = getattr(model_cfg, 'max_tokens', 0) or DEFAULT_MAX_TOKENS
            base_budget = min(base_budget, MAX_OUTPUT_TOKENS)

            thinking_mode = str(getattr(model_cfg, 'thinking', '') or '').strip().lower()
            base_extra = {}
            if thinking_mode in ('disabled', 'enabled'):
                base_extra['thinking'] = {'type': thinking_mode}

            plans = []
            budget = base_budget
            for _ in range(MAX_BUDGET_ATTEMPTS):
                plans.append((budget, dict(base_extra)))
                if budget >= MAX_OUTPUT_TOKENS:
                    break
                budget = min(budget * 2, MAX_OUTPUT_TOKENS)

            if base_extra.get('thinking', {}).get('type') != 'disabled':
                plans.append((base_budget, {'thinking': {'type': 'disabled'}}))

            for index, (budget, extra) in enumerate(plans, start=1):
                # 单次调用（retries=1），重试策略由本层负责，避免两层重试互相放大
                content = client.chat(
                    messages=openai_messages,
                    temperature=0.1,
                    max_tokens=budget,
                    retries=1,
                    reject_truncated=True,  # 截断的 JSON 不可用，交给本层抬预算重试
                    **extra
                )
                if content:
                    note = f"max_tokens={budget}"
                    if extra.get('thinking'):
                        note += f"，thinking={extra['thinking']['type']}"
                    _print_log(f"通用API响应成功，内容长度: {len(content)} 字符（{note}）")
                    return content

                if index < len(plans):
                    nxt_budget, nxt_extra = plans[index]
                    reason = "抬高输出预算" if nxt_budget != budget else "关闭思考模式"
                    _print_log(f"⚠️ 未拿到正文，{reason}后重试: max_tokens={nxt_budget}"
                               f"{'，thinking=disabled' if nxt_extra.get('thinking', {}).get('type') == 'disabled' else ''}")

            _print_log("通用API返回空响应（已抬预算并尝试关闭思考）")
            return None

        except Exception as e:
            _print_log(f"调用通用API失败: {e}")
            import traceback
            traceback.print_exc()
            return None
