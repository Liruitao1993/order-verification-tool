#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
订单审核工具 - GUI客户端启动脚本（重构版）
使用模块化的GUI架构
"""

import sys
import os

# 确保可以导入项目模块
current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)

# 导入重构后的GUI模块
from gui.app import main

if __name__ == "__main__":
    main()
