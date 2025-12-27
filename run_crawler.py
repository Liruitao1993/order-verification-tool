#!/usr/bin/env python3
"""
独立的订单爬虫运行脚本
用于在 Streamlit 环境中通过 subprocess 调用，避免 asyncio 冲突
"""

import sys
import json
import argparse
from order_crawler import query_order, get_order_detail_html, get_order_data


def main():
    parser = argparse.ArgumentParser(description='订单爬虫运行脚本')
    parser.add_argument('--order_number', type=str, required=True, help='订单号')
    parser.add_argument('--login_url', type=str, default='https://oa.leaguerme.com/', help='OA登录地址')
    parser.add_argument('--username', type=str, default='lirt', help='用户名')
    parser.add_argument('--password', type=str, default='Liruitao234897', help='密码')
    parser.add_argument('--output_file', type=str, default='crawler_result.json', help='输出文件路径')
    
    args = parser.parse_args()
    
    try:
        # 调用爬虫
        result = query_order(
            order_number=args.order_number,
            login_url=args.login_url,
            username=args.username,
            password=args.password
        )
        
        if result:
            # 将结果保存到文件
            output_data = {
                'success': True,
                'data': result,
                'order_number': args.order_number
            }
        else:
            output_data = {
                'success': False,
                'error': '爬虫返回空结果',
                'order_number': args.order_number
            }
            
    except Exception as e:
        output_data = {
            'success': False,
            'error': str(e),
            'order_number': args.order_number
        }
    
    # 保存结果到文件
    with open(args.output_file, 'w', encoding='utf-8') as f:
        json.dump(output_data, f, ensure_ascii=False, indent=2)
    
    # 同时输出到标准输出
    print(json.dumps(output_data, ensure_ascii=False))
    
    return 0 if output_data.get('success') else 1


if __name__ == '__main__':
    sys.exit(main())
