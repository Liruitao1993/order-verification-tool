#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
订单审核工具 - 打包脚本
使用 PyInstaller 将 GUI 程序打包成独立的 EXE 文件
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
                print(f"  警告: 清理 {dir_name} 失败: {e}")
    
    # 对于 dist 目录，只删除 EXE 文件，保留其他文件
    if os.path.exists('dist'):
        print("清理 dist 目录中的旧 EXE 文件...")
        try:
            exe_path = os.path.join('dist', '订单审核工具.exe')
            if os.path.exists(exe_path):
                os.remove(exe_path)
                print(f"  已删除: {exe_path}")
        except Exception as e:
            print(f"  警告: 删除旧 EXE 失败: {e}")

def build_exe():
    """使用 PyInstaller 构建 EXE"""

    # PyInstaller 命令参数
    pyinstaller_args = [
        'gui_main.py',  # 主程序文件
        '--name=订单审核工具',  # 生成的 EXE 文件名
        '--onefile',  # 打包成单个 EXE 文件
        '--windowed',  # 无控制台窗口
        '--icon=assets/icon.ico' if os.path.exists('assets/icon.ico') else '',  # 图标（如果存在）
        '--add-data=config.ini;.',  # 包含配置文件
        '--add-data=models_config.json;.' if os.path.exists('models_config.json') else '',  # 包含模型配置文件
        '--hidden-import=PySide6.QtWebEngineWidgets',  # 显式导入 WebEngine
        '--hidden-import=PySide6.QtWebEngineCore',
        '--hidden-import=zhipuai',
        '--hidden-import=playwright',
        '--hidden-import=verification_thread',  # 核查线程模块
        '--hidden-import=single_step_thread',  # 单步骤线程模块
        '--hidden-import=model_config_manager',  # 模型配置管理器
        '--hidden-import=model_config_dialog',  # 模型配置对话框
        '--hidden-import=universal_ai_client',  # 通用AI客户端
        '--hidden-import=result_cache',  # 结果缓存模块
        '--hidden-import=zhipu_ai',  # 智谱AI模块
        '--hidden-import=requests',
        '--hidden-import=sqlite3',
        '--hidden-import=json',
        '--hidden-import=configparser',
        '--collect-all=playwright',  # 收集 Playwright 的所有依赖
        '--collect-all=zhipuai',  # 收集 ZhipuAI 的所有依赖
        '--noupx',  # 不使用 UPX 压缩（避免某些杀毒软件误报）
        '--clean',  # 清理缓存
        '--noconfirm',  # 覆盖输出目录而不询问
    ]

    # 过滤掉空参数
    pyinstaller_args = [arg for arg in pyinstaller_args if arg]

    print("=" * 60)
    print("开始打包订单审核工具...")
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
        print(f"\n生成的 EXE 文件位于: dist/订单审核工具.exe")

        # 复制必要文件到 dist 目录
        copy_additional_files()

        print("\n使用说明:")
        print("1. 将 dist 文件夹中的所有文件复制到目标计算机")
        print("2. 确保已安装 Visual C++ Redistributable（如果没有）")
        print("3. 双击 '订单审核工具.exe' 启动程序")
        print("4. 首次运行会自动创建 config.ini 配置文件")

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

def copy_additional_files():
    """复制额外的必要文件到 dist 目录"""
    files_to_copy = [
        'config.ini',
        'models_config.json',
        'README_GUI.md',
    ]

    print("\n复制额外文件到 dist 目录...")
    for file_name in files_to_copy:
        if os.path.exists(file_name):
            dest_path = os.path.join('dist', file_name)
            shutil.copy2(file_name, dest_path)
            print(f"  ✓ 已复制: {file_name}")
        else:
            print(f"  ⚠ 跳过（不存在）: {file_name}")

    # 创建 assets 目录（如果需要）
    if os.path.exists('assets'):
        dest_assets = os.path.join('dist', 'assets')
        if os.path.exists(dest_assets):
            shutil.rmtree(dest_assets)
        shutil.copytree('assets', dest_assets)
        print(f"  ✓ 已复制: assets/")
    
    # 创建必要的空目录
    dirs_to_create = ['json_error_logs', 'html_cache']
    for dir_name in dirs_to_create:
        dest_dir = os.path.join('dist', dir_name)
        if not os.path.exists(dest_dir):
            os.makedirs(dest_dir)
            print(f"  ✓ 已创建目录: {dir_name}/")

def main():
    """主函数"""
    print("\n订单审核工具 - PyInstaller 打包脚本")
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
    if not os.path.exists('gui_main.py'):
        print("❌ 找不到主程序文件 gui_main.py")
        sys.exit(1)

    # 开始构建
    build_exe()

    print("\n" + "=" * 60)
    print("打包完成！")
    print("=" * 60)

if __name__ == "__main__":
    main()
