#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
订单审核工具 - 爬虫服务启动脚本
"""

import os
import sys

# 确保可以导入项目模块
current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)

if __name__ == "__main__":
    from crawler_service import run_service

    # 端口可用环境变量覆盖（默认 8000），方便在同一台机器上跑测试实例
    port = int(os.environ.get("CRAWLER_PORT", "8000"))
    # run_service 负责：日志文件（UTF-8）+ print 桥 + uvicorn 日志并入同一文件，
    # 这样客户端「日志」页签通过 /logs/tail 能看到抓取全过程，而不是只有任务级几行
    run_service(host="0.0.0.0", port=port)
