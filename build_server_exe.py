#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
订单审核工具 - 后台服务打包脚本
将 FastAPI 爬虫服务打包成独立的 EXE 文件
"""

import os
import sys
import subprocess
import shutil

def clean_build_dirs():
    """清理构建目录"""
    dirs_to_clean = ['build', '__pycache__']
    for dir_name in dirs_to_clean:
        if os.path.exists(dir_name):
            print(f"清理目录: {dir_name}")
            try:
                shutil.rmtree(dir_name)
            except Exception as e:
                print(f"  ⚠ 无法清理 {dir_name}: {e}")
    # 只清理dist中的旧EXE，保留日志
    if os.path.exists('dist'):
        print("清理 dist 中的旧EXE文件...")
        for file in os.listdir('dist'):
            if file.endswith('.exe'):
                try:
                    os.remove(os.path.join('dist', file))
                    print(f"  ✓ 已删除: {file}")
                except Exception as e:
                    print(f"  ⚠ 无法删除 {file}: {e}")

def build_server_exe():
    """使用 PyInstaller 构建后台服务 EXE"""

    # PyInstaller 命令参数
    pyinstaller_args = [
        'crawler_service.py',  # 主程序文件
        '--name=订单审核服务',  # 生成的 EXE 文件名
        '--onefile',  # 打包成单个 EXE 文件
        '--icon=assets/icon.ico' if os.path.exists('assets/icon.ico') else '',  # 图标
        '--add-data=config.ini;.',  # 包含配置文件
        '--hidden-import=uvicorn',
        '--hidden-import=uvicorn.logging',
        '--hidden-import=uvicorn.loops',
        '--hidden-import=uvicorn.loops.auto',
        '--hidden-import=uvicorn.protocols',
        '--hidden-import=uvicorn.protocols.http.auto',
        '--hidden-import=uvicorn.protocols.websockets.auto',
        '--hidden-import=uvicorn.lifespan.on',
        '--collect-submodules=uvicorn',  # uvicorn 的 auto 子模块必须显式收集
        '--collect-submodules=anyio',
        '--hidden-import=fastapi',
        '--hidden-import=starlette',
        '--hidden-import=playwright',
        '--hidden-import=playwright.sync_api',
        '--hidden-import=pydantic',
        '--collect-all=playwright',  # 关键：收集 Playwright 的所有文件
        '--collect-all=playwright.driver',  # 收集浏览器驱动
        # 环境里同时存在 PyQt5/PyQt6 时 PyInstaller 会直接中止，
        # 服务端只用 PySide6（甚至完全不用 Qt），这里显式排除其它 Qt 绑定
        '--exclude-module=PyQt5',
        '--exclude-module=PyQt6',
        '--exclude-module=PySide2',
        '--exclude-module=matplotlib',
        '--noupx',  # 不使用 UPX 压缩
        '--clean',  # 清理缓存
        '--noconfirm',  # 覆盖输出目录而不询问
    ]

    # 过滤掉空参数
    pyinstaller_args = [arg for arg in pyinstaller_args if arg]

    print("=" * 60)
    print("开始打包后台服务...")
    print("=" * 60)

    # 清理旧的构建目录
    clean_build_dirs()

    # 执行 PyInstaller
    try:
        print(f"\n执行命令: pyinstaller {' '.join(pyinstaller_args)}\n")
        subprocess.run([sys.executable, '-m', 'PyInstaller'] + pyinstaller_args, check=True)
        print("\n" + "=" * 60)
        print("✅ 打包成功！")
        print("=" * 60)
        print(f"\n生成的 EXE 文件位于: dist/订单审核服务.exe")

        # 复制必要文件到 dist 目录
        copy_server_files()

        # 安装 Playwright 浏览器（如果需要）
        install_playwright_browsers()

        print("\n使用说明:")
        print("1. 将 dist 文件夹复制到目标服务器")
        print("2. 双击 '订单审核服务.exe' 启动后台服务")
        print("3. 服务将在 http://localhost:8000 启动")
        print("4. 客户端可以连接到该地址进行爬虫调用")

    except subprocess.CalledProcessError as e:
        print("\n" + "=" * 60)
        print("❌ 打包失败！")
        print("=" * 60)
        print(f"错误信息: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ 发生未知错误: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

def copy_server_files():
    """复制服务端必要文件"""
    files_to_copy = [
        'config.ini',
        'README_SERVER.md',
    ]

    print("\n复制额外文件到 dist 目录...")
    for file_name in files_to_copy:
        if os.path.exists(file_name):
            dest_path = os.path.join('dist', file_name)
            shutil.copy2(file_name, dest_path)
            print(f"  ✓ 已复制: {file_name}")
        else:
            print(f"  ⚠ 跳过（不存在）: {file_name}")

def install_playwright_browsers():
    """提示安装 Playwright 浏览器"""
    print("\n" + "=" * 60)
    print("Playwright 浏览器安装")
    print("=" * 60)
    print("\n⚠ 重要提示：")
    print("Playwright 需要浏览器驱动才能工作。")
    print("\n在目标机器上首次运行前，需要执行:")
    print("  playwright install chromium")
    print("\n或者，在打包前运行以下命令将浏览器打包进去:")
    print("  playwright install chromium")
    print("\n浏览器驱动将安装到:")
    print("  C:\\Users\\<用户名>\\AppData\\Local\\ms-playwright")

def main():
    """主函数"""
    print("\n订单审核工具 - 后台服务打包脚本")
    print("=" * 60)

    # 检查 PyInstaller 是否已安装
    try:
        import PyInstaller
        print(f"✓ PyInstaller 已安装 (版本: {PyInstaller.__version__})")
    except ImportError:
        print("❌ PyInstaller 未安装！")
        print("\n请先安装 PyInstaller:")
        print("  pip install pyinstaller")
        sys.exit(1)

    # 检查主程序文件是否存在
    if not os.path.exists('crawler_service.py'):
        print("❌ 找不到主程序文件 crawler_service.py")
        sys.exit(1)

    # 检查 Playwright 是否已安装
    try:
        import playwright
        # Playwright 没有直接的 __version__ 属性，使用 importlib 获取版本
        try:
            import importlib.metadata
            version = importlib.metadata.version('playwright')
            print(f"✓ Playwright 已安装 (版本: {version})")
        except:
            print("✓ Playwright 已安装")
    except ImportError:
        print("❌ Playwright 未安装！")
        print("\n请先安装 Playwright:")
        print("  pip install playwright")
        print("  playwright install")
        sys.exit(1)

    # 开始构建
    build_server_exe()

    print("\n" + "=" * 60)
    print("打包完成！")
    print("=" * 60)

if __name__ == "__main__":
    main()
