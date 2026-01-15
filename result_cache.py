#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import sqlite3
import json
import time
import hashlib
import os
import logging

logger = logging.getLogger("ResultCache")

class ResultCache:
    """结果缓存系统，使用 SQLite 存储"""

    def __init__(self, db_path="result_cache.db"):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        """初始化数据库表"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS cache (
                    id TEXT PRIMARY KEY,
                    step_id INTEGER,
                    input_hash TEXT,
                    output_json TEXT,
                    timestamp REAL,
                    model_id TEXT,
                    params_hash TEXT
                )
            ''')
            conn.commit()
            conn.close()
            logger.info(f"缓存数据库初始化成功: {self.db_path}")
        except Exception as e:
            logger.error(f"初始化缓存数据库失败: {e}")

    def _generate_key(self, step_id, input_data, params):
        """生成缓存键：基于步骤ID、输入数据和参数的哈希值"""
        input_str = str(input_data)
        params_str = json.dumps(params, sort_keys=True)
        combined = f"step_{step_id}_{input_str}_{params_str}"
        return hashlib.sha256(combined.encode('utf-8')).hexdigest()

    def get(self, step_id, input_data, params, ttl_days=7):
        """获取缓存结果"""
        cache_key = self._generate_key(step_id, input_data, params)
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute(
                "SELECT output_json, timestamp, model_id, params_hash FROM cache WHERE id = ?",
                (cache_key,)
            )
            row = cursor.fetchone()
            conn.close()

            if row:
                output_json, timestamp, model_id, params_hash = row
                # 检查有效期
                if time.time() - timestamp < ttl_days * 24 * 3600:
                    logger.info(f"命中缓存: 步骤 {step_id}")
                    return {
                        "output": json.loads(output_json),
                        "timestamp": timestamp,
                        "model_id": model_id,
                        "params_hash": params_hash,
                        "is_cached": True
                    }
                else:
                    logger.info(f"缓存已过期: 步骤 {step_id}")
            return None
        except Exception as e:
            logger.error(f"读取缓存失败: {e}")
            return None

    def set(self, step_id, input_data, params, output_data, model_id):
        """设置缓存结果"""
        cache_key = self._generate_key(step_id, input_data, params)
        params_hash = hashlib.sha256(json.dumps(params, sort_keys=True).encode('utf-8')).hexdigest()
        input_hash = hashlib.sha256(str(input_data).encode('utf-8')).hexdigest()
        
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute(
                '''INSERT OR REPLACE INTO cache 
                   (id, step_id, input_hash, output_json, timestamp, model_id, params_hash) 
                   VALUES (?, ?, ?, ?, ?, ?, ?)''',
                (cache_key, step_id, input_hash, json.dumps(output_data), time.time(), model_id, params_hash)
            )
            conn.commit()
            conn.close()
            logger.info(f"保存缓存成功: 步骤 {step_id}")
        except Exception as e:
            logger.error(f"保存缓存失败: {e}")

    def clear_expired(self, ttl_days=7):
        """清理过期缓存"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cutoff = time.time() - ttl_days * 24 * 3600
            cursor.execute("DELETE FROM cache WHERE timestamp < ?", (cutoff,))
            count = cursor.rowcount
            conn.commit()
            conn.close()
            if count > 0:
                logger.info(f"已清理 {count} 条过期缓存")
        except Exception as e:
            logger.error(f"清理过期缓存失败: {e}")

    def clear_all(self):
        """清理所有缓存"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute("DELETE FROM cache")
            conn.commit()
            conn.close()
            logger.info("所有缓存已清空")
        except Exception as e:
            logger.error(f"清空缓存失败: {e}")
