# -*- coding: utf-8 -*-
"""config.ini 读写（禁用插值，避免 % 被当成插值符）"""

import configparser
import logging
import os

logger = logging.getLogger("GUI_ConfigManager")


class ConfigManager:
    """配置管理器，从 config.ini 加载配置"""

    def __init__(self, config_file: str = "config.ini"):
        self.config_file = config_file
        # 禁用插值，避免 % 字符被解释为插值字符
        self.config = configparser.ConfigParser(interpolation=None)
        self.load_config()

    def load_config(self):
        """加载配置文件"""
        if not os.path.exists(self.config_file):
            logger.error(f"配置文件不存在: {self.config_file}")
            raise FileNotFoundError(f"配置文件不存在: {self.config_file}")

        try:
            self.config.read(self.config_file, encoding='utf-8')
            logger.info(f"配置文件加载成功: {self.config_file}")
        except Exception as e:
            logger.error(f"加载配置文件失败: {e}")
            raise

    def get_zhipu_api_key(self) -> str:
        """获取智普AI API Key"""
        return self.config.get('API', 'zhipu_api_key', fallback='')

    def get_zhipu_model(self) -> str:
        """获取智普AI模型"""
        return self.config.get('API', 'zhipu_model', fallback='glm-4.6v')

    def get_available_models(self) -> list:
        """从配置文件获取可选模型列表"""
        # 默认模型列表
        default_models = [
            "glm-4-flash",
            "glm-4-plus",
            "glm-4.6v-flash",
            "glm-4.6v-plus",
            "glm-4-air",
            "glm-4",
            "glm-4-0520",
            "glm-3-turbo",
        ]
        try:
            models_str = self.config.get('API', 'models', fallback="")
            if models_str:
                # 解析逗号分隔的字符串
                models = [m.strip() for m in models_str.split(',') if m.strip()]
                if models:
                    return models
            return default_models
        except Exception:
            return default_models

    def get_oa_login_url(self) -> str:
        """获取OA登录地址"""
        return self.config.get('OA', 'login_url', fallback='')

    def get_oa_username(self) -> str:
        """获取OA用户名"""
        return self.config.get('OA', 'username', fallback='')

    def get_oa_password(self) -> str:
        """获取OA密码"""
        return self.config.get('OA', 'password', fallback='')

    def save_oa_config(self, login_url: str, username: str, password: str) -> bool:
        """保存OA配置"""
        try:
            if 'OA' not in self.config:
                self.config.add_section('OA')

            self.config.set('OA', 'login_url', login_url)
            self.config.set('OA', 'username', username)
            self.config.set('OA', 'password', password)

            with open(self.config_file, 'w', encoding='utf-8') as f:
                self.config.write(f)

            logger.info("OA配置保存成功")
            return True
        except Exception as e:
            logger.error(f"保存OA配置失败: {e}")
            return False

    def get_server_base_url(self) -> str:
        """获取服务器地址"""
        return self.config.get('SERVER', 'base_url', fallback='http://localhost:8000')

    def get_server_exe_path(self) -> str:
        """获取服务端exe路径"""
        return self.config.get('SERVER', 'server_exe_path', fallback='')

    def get_auto_start_server(self) -> bool:
        """获取是否自动启动服务端"""
        return self.config.getboolean('SERVER', 'auto_start_server', fallback=False)

    def save_server_config(self, base_url: str, server_exe_path: str, auto_start: bool) -> bool:
        """保存服务端配置"""
        try:
            if 'SERVER' not in self.config:
                self.config.add_section('SERVER')

            self.config.set('SERVER', 'base_url', base_url)
            self.config.set('SERVER', 'server_exe_path', server_exe_path)
            self.config.set('SERVER', 'auto_start_server', str(auto_start).lower())

            with open(self.config_file, 'w', encoding='utf-8') as f:
                self.config.write(f)

            logger.info("服务端配置保存成功")
            return True
        except Exception as e:
            logger.error(f"保存服务端配置失败: {e}")
            return False

    def get_order_html_prompt(self) -> str:
        """获取订单HTML分析提示词"""
        return self.config.get('PROMPTS', 'order_html_prompt', fallback='')

    def get_config_prompt(self) -> str:
        """获取配置分析提示词"""
        return self.config.get('PROMPTS', 'config_prompt', fallback='')

    def get_verification_prompt(self) -> str:
        """获取核查比对提示词"""
        return self.config.get('PROMPTS', 'verification_prompt', fallback='')

    def save_prompts(self, order_html_prompt: str, config_prompt: str, verification_prompt: str) -> bool:
        """保存提示词到配置文件"""
        try:
            # 确保 PROMPTS 部分存在
            if 'PROMPTS' not in self.config:
                self.config.add_section('PROMPTS')

            # 更新提示词
            self.config.set('PROMPTS', 'order_html_prompt', order_html_prompt)
            self.config.set('PROMPTS', 'config_prompt', config_prompt)
            self.config.set('PROMPTS', 'verification_prompt', verification_prompt)

            # 写入文件
            with open(self.config_file, 'w', encoding='utf-8') as f:
                self.config.write(f)

            logger.info("提示词保存成功")
            return True
        except Exception as e:
            logger.error(f"保存提示词失败: {e}")
            return False

    def reload_config(self):
        """重新加载配置文件"""
        self.load_config()
    
    def get_theme(self) -> str:
        """获取主题设置"""
        return self.config.get('SETTINGS', 'theme', fallback='dark')
    
    def save_theme(self, theme: str) -> bool:
        """保存主题设置"""
        try:
            if 'SETTINGS' not in self.config:
                self.config.add_section('SETTINGS')
            
            self.config.set('SETTINGS', 'theme', theme)
            
            with open(self.config_file, 'w', encoding='utf-8') as f:
                self.config.write(f)
            
            logger.info(f"主题设置已保存: {theme}")
            return True
        except Exception as e:
            logger.error(f"保存主题设置失败: {e}")
            return False

    def get_developer_mode(self) -> bool:
        """获取开发者模式开关（缺省/非法值都按关闭处理，即默认极简界面）"""
        try:
            return self.config.getboolean('SETTINGS', 'developer_mode', fallback=False)
        except ValueError as e:
            logger.warning(f"developer_mode 取值非法，按关闭处理: {e}")
            return False

    def save_developer_mode(self, enabled: bool) -> bool:
        """保存开发者模式开关"""
        try:
            if 'SETTINGS' not in self.config:
                self.config.add_section('SETTINGS')

            self.config.set('SETTINGS', 'developer_mode', str(bool(enabled)).lower())

            with open(self.config_file, 'w', encoding='utf-8') as f:
                self.config.write(f)

            logger.info(f"开发者模式已保存: {enabled}")
            return True
        except Exception as e:
            logger.error(f"保存开发者模式失败: {e}")
            return False

    def save_ai_config(self, api_key: str, model: str) -> bool:
        """保存AI配置到配置文件"""
        try:
            # 确保 API 部分存在
            if 'API' not in self.config:
                self.config.add_section('API')

            # 更新配置
            self.config.set('API', 'zhipu_api_key', api_key)
            self.config.set('API', 'zhipu_model', model)

            # 写入文件
            with open(self.config_file, 'w', encoding='utf-8') as f:
                self.config.write(f)

            logger.info("AI配置保存成功")
            return True
        except Exception as e:
            logger.error(f"保存AI配置失败: {e}")
            return False
