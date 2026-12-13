#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
模型配置管理器
管理多个AI模型的配置，支持增删改查和持久化存储
"""

import json
import os
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, asdict, fields as dataclass_fields
from datetime import datetime
import logging

logger = logging.getLogger("ModelConfigManager")

# 常见模型的上下文窗口（tokens）。供应商的 /models 接口通常不给这个值，按名字兜底推断；
# 推断不到时记 0（未知），界面上显示「未知」，不瞎猜。
KNOWN_CONTEXT_WINDOWS = (
    (('doubao-seed-2', 'doubao-seed2'), 262144),
    (('doubao',), 131072),
    (('glm-4.6',), 204800),
    (('glm-4.5', 'glm-4'), 131072),
    (('deepseek-v3', 'deepseek-r1', 'deepseek'), 131072),
    (('gpt-4.1', 'gpt-4o'), 128000),
    (('claude',), 200000),
    (('qwen', 'qwq'), 131072),
    (('gemini',), 1048576),
    (('mimo',), 131072),
)


def guess_context_window(model_id: str) -> int:
    """按模型名推断上下文窗口；认不出返回 0"""
    name = str(model_id or '').lower()
    for keywords, window in KNOWN_CONTEXT_WINDOWS:
        if any(keyword in name for keyword in keywords):
            return window
    return 0


def fetch_provider_models(base_url: str, api_key: str, timeout: int = 15) -> Dict[str, Any]:
    """
    拉取 OpenAI 兼容供应商的模型列表（GET {base_url}/models）。

    Returns:
        {"ok": bool, "models": [{"id":..., "context_window": int}], "error": str}
    """
    result: Dict[str, Any] = {'ok': False, 'models': [], 'error': ''}
    base = str(base_url or '').strip().rstrip('/')
    if not base:
        result['error'] = '缺少 base_url'
        return result

    url = base + '/models'
    try:
        import requests

        headers = {'Authorization': f'Bearer {api_key}'} if api_key else {}
        response = requests.get(url, headers=headers, timeout=timeout)
        if response.status_code >= 400:
            result['error'] = f'HTTP {response.status_code}：{response.text[:200]}'
            return result
        payload = response.json()
    except Exception as exc:  # noqa: BLE001
        result['error'] = f'{type(exc).__name__}: {exc}'
        return result

    items = payload.get('data') if isinstance(payload, dict) else payload
    if not isinstance(items, list):
        result['error'] = '返回格式不是 OpenAI 的 {"data": [...]} '
        return result

    models = []
    for item in items:
        if isinstance(item, dict):
            model_id = str(item.get('id') or item.get('model') or '').strip()
            # 个别供应商会带上下文长度（如 meta.n_ctx），有就用，没有按名字推断
            window = 0
            for key in ('context_window', 'context_length', 'max_context_tokens', 'n_ctx'):
                if isinstance(item.get(key), int) and item[key] > 0:
                    window = int(item[key])
                    break
            if not window:
                window = guess_context_window(model_id)
        else:
            model_id = str(item or '').strip()
            window = guess_context_window(model_id)
        if model_id:
            models.append({'id': model_id, 'context_window': window})

    models.sort(key=lambda entry: entry['id'])
    result['ok'] = True
    result['models'] = models
    return result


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
    max_tokens: int = 0  # 输出预算；0 表示使用 zhipu_ai 的默认值（推理模型需留足余量）
    thinking: str = ""  # 思考模式："disabled"=关闭思维链（快且稳定），"enabled"=强制开启，""=用渠道默认
    context_window: int = 0  # 该模型支持的最大上下文（tokens）；0 表示未知

    def __post_init__(self):
        """初始化后处理"""
        if not self.created_at:
            self.created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典（空字段不写入，保持旧配置文件格式不变）"""
        data = asdict(self)
        if not data.get('max_tokens'):
            data.pop('max_tokens', None)
        if not data.get('thinking'):
            data.pop('thinking', None)
        if not data.get('context_window'):
            data.pop('context_window', None)
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ModelConfig':
        """从字典创建实例（忽略未知字段，保证旧/新配置都能读）"""
        known = {f.name for f in dataclass_fields(cls)}
        filtered = {k: v for k, v in data.items() if k in known}
        return cls(**filtered)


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
