#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
模型配置管理器
管理多个AI模型的配置，支持增删改查和持久化存储
"""

import json
import os
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, asdict
from datetime import datetime
import logging

logger = logging.getLogger("ModelConfigManager")


@dataclass
class ModelConfig:
    """单个模型配置"""
    id: str  # 唯一标识
    name: str  # 显示名称
    provider: str  # 提供商 (OpenAI, 智谱AI, DeepSeek等)
    api_key: str  # API密钥
    base_url: str  # API基础URL
    model: str  # 模型ID
    enabled: bool = True  # 是否启用
    created_at: str = ""  # 创建时间
    last_used: str = ""  # 最后使用时间

    def __post_init__(self):
        """初始化后处理"""
        if not self.created_at:
            self.created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ModelConfig':
        """从字典创建实例"""
        return cls(**data)


class ModelConfigManager:
    """
    模型配置管理器

    管理功能：
    - 添加/删除/修改模型配置
    - 保存/加载配置文件
    - 获取可用的模型列表
    - 按需过滤模型
    """

    def __init__(self, config_file: str = "models_config.json"):
        """
        初始化模型配置管理器

        Args:
            config_file: 配置文件路径
        """
        self.config_file = config_file
        self.models: List[ModelConfig] = []
        self.load_config()

    def load_config(self) -> bool:
        """
        从文件加载配置

        Returns:
            是否加载成功
        """
        try:
            if not os.path.exists(self.config_file):
                logger.info(f"配置文件不存在，创建新配置: {self.config_file}")
                self.models = []
                return True

            with open(self.config_file, 'r', encoding='utf-8') as f:
                data = json.load(f)

            self.models = [ModelConfig.from_dict(item) for item in data]
            logger.info(f"成功加载 {len(self.models)} 个模型配置")
            return True

        except Exception as e:
            logger.error(f"加载配置失败: {e}")
            self.models = []
            return False

    def save_config(self) -> bool:
        """
        保存配置到文件

        Returns:
            是否保存成功
        """
        try:
            data = [model.to_dict() for model in self.models]

            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)

            logger.info(f"成功保存 {len(self.models)} 个模型配置")
            return True

        except Exception as e:
            logger.error(f"保存配置失败: {e}")
            return False

    def add_model(self, model: ModelConfig) -> bool:
        """
        添加模型配置

        Args:
            model: 模型配置对象

        Returns:
            是否添加成功
        """
        try:
            # 检查ID是否重复
            if any(m.id == model.id for m in self.models):
                logger.error(f"模型ID已存在: {model.id}")
                return False

            self.models.append(model)
            logger.info(f"添加模型配置: {model.name} ({model.id})")
            return self.save_config()

        except Exception as e:
            logger.error(f"添加模型配置失败: {e}")
            return False

    def update_model(self, model_id: str, model: ModelConfig) -> bool:
        """
        更新模型配置

        Args:
            model_id: 模型ID
            model: 新的模型配置

        Returns:
            是否更新成功
        """
        try:
            for i, m in enumerate(self.models):
                if m.id == model_id:
                    self.models[i] = model
                    logger.info(f"更新模型配置: {model.name} ({model_id})")
                    return self.save_config()

            logger.error(f"未找到模型ID: {model_id}")
            return False

        except Exception as e:
            logger.error(f"更新模型配置失败: {e}")
            return False

    def delete_model(self, model_id: str) -> bool:
        """
        删除模型配置

        Args:
            model_id: 模型ID

        Returns:
            是否删除成功
        """
        try:
            original_count = len(self.models)
            self.models = [m for m in self.models if m.id != model_id]

            if len(self.models) < original_count:
                logger.info(f"删除模型配置: {model_id}")
                return self.save_config()
            else:
                logger.error(f"未找到模型ID: {model_id}")
                return False

        except Exception as e:
            logger.error(f"删除模型配置失败: {e}")
            return False

    def get_model(self, model_id: str) -> Optional[ModelConfig]:
        """
        获取指定模型配置

        Args:
            model_id: 模型ID

        Returns:
            模型配置对象或None
        """
        for model in self.models:
            if model.id == model_id:
                return model
        return None

    def get_all_models(self) -> List[ModelConfig]:
        """
        获取所有模型配置

        Returns:
            模型配置列表
        """
        return self.models.copy()

    def get_enabled_models(self) -> List[ModelConfig]:
        """
        获取所有启用的模型配置

        Returns:
            启用的模型配置列表
        """
        return [m for m in self.models if m.enabled]

    def get_models_by_provider(self, provider: str) -> List[ModelConfig]:
        """
        按提供商获取模型配置

        Args:
            provider: 提供商名称

        Returns:
            模型配置列表
        """
        return [m for m in self.models if m.provider == provider]

    def get_providers(self) -> List[str]:
        """
        获取所有提供商列表

        Returns:
            提供商名称列表
        """
        providers = set(m.provider for m in self.models)
        return sorted(list(providers))

    def update_last_used(self, model_id: str) -> bool:
        """
        更新模型的最后使用时间

        Args:
            model_id: 模型ID

        Returns:
            是否更新成功
        """
        try:
            for model in self.models:
                if model.id == model_id:
                    model.last_used = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    return self.save_config()
            return False

        except Exception as e:
            logger.error(f"更新最后使用时间失败: {e}")
            return False

    def generate_model_id(self) -> str:
        """
        生成唯一的模型ID

        Returns:
            模型ID
        """
        import uuid
        return str(uuid.uuid4())[:8]

    def export_config(self, file_path: str) -> bool:
        """
        导出配置到文件

        Args:
            file_path: 导出文件路径

        Returns:
            是否导出成功
        """
        try:
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump([m.to_dict() for m in self.models], f, ensure_ascii=False, indent=2)
            logger.info(f"成功导出配置到: {file_path}")
            return True

        except Exception as e:
            logger.error(f"导出配置失败: {e}")
            return False

    def import_config(self, file_path: str, merge: bool = False) -> bool:
        """
        从文件导入配置

        Args:
            file_path: 导入文件路径
            merge: 是否合并（True）还是替换（False）

        Returns:
            是否导入成功
        """
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)

            imported_models = [ModelConfig.from_dict(item) for item in data]

            if merge:
                # 合并模式：添加不存在的模型
                existing_ids = {m.id for m in self.models}
                for model in imported_models:
                    if model.id not in existing_ids:
                        self.models.append(model)
                logger.info(f"合并导入 {len(imported_models)} 个模型配置")
            else:
                # 替换模式
                self.models = imported_models
                logger.info(f"替换导入 {len(imported_models)} 个模型配置")

            return self.save_config()

        except Exception as e:
            logger.error(f"导入配置失败: {e}")
            return False


if __name__ == "__main__":
    # 测试代码
    import logging

    logging.basicConfig(
        level=logging.DEBUG,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

    manager = ModelConfigManager("test_models_config.json")

    # 添加测试模型
    model1 = ModelConfig(
        id="model_001",
        name="智谱GLM-4 Flash",
        provider="智谱AI",
        api_key="test_key_123",
        base_url="https://open.bigmodel.cn/api/paas/v4",
        model="glm-4-flash",
        enabled=True
    )

    model2 = ModelConfig(
        id="model_002",
        name="DeepSeek Chat",
        provider="DeepSeek",
        api_key="sk_test_456",
        base_url="https://api.deepseek.com/v1",
        model="deepseek-chat",
        enabled=True
    )

    manager.add_model(model1)
    manager.add_model(model2)

    # 查询
    print("所有模型:")
    for m in manager.get_all_models():
        print(f"  - {m.name} ({m.provider})")

    print("\n启用的模型:")
    for m in manager.get_enabled_models():
        print(f"  - {m.name}")

    print(f"\n提供商列表: {manager.get_providers()}")
