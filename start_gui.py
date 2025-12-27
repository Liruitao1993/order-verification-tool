#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
启动 GUI 客户端
"""

import sys
import os

# 确保可以导入项目模块
current_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, current_dir)

# 添加到 path 以便导入 order_crawler 等模块
if current_dir not in sys.path:
    sys.path.append(current_dir)

from gui_main import main

if __name__ == "__main__":
    main()
