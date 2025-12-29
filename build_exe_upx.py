#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
订单审核工具 - 客户端打包脚本（优化版）
支持 UPX 压缩以减小 EXE 体积
"""

import os
import sys
import subprocess
import shutil

# 设置控制台输出为 UTF-8
if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

def clean_build_dirs():
    """清理构建目录"""
    dirs_to_clean = ['build', 'dist', '__pycache__']
    for dir_name in dirs_to_clean:
        if os.path.exists(dir_name):
            print(f"清理目录: {dir_name}")
            shutil.rmtree(dir_name)

def check_upx():
    """检查 UPX 是否可用"""
    try:
        result = subprocess.run(['upx', '--version'], capture_output=True, text=True, timeout=5)
        if result.returncode == 0:
            version = result.stdout.split()[1]
            print(f"✓ UPX 已安装 (版本: {version})")
            return True
        else:
            return False
    except:
        print("⚠ UPX 未安装或不在 PATH 中")
        print("  不使用 UPX 压缩，EXE 文件会较大")
        return False

def build_exe_with_upx():
    """使用 PyInstaller 构建 EXE（带 UPX 压缩）"""

    # 检查是否使用 UPX
    use_upx = check_upx()

    # PyInstaller 命令参数
    pyinstaller_args = [
        'gui_main.py',  # 主程序文件
        '--name=订单审核工具',  # 生成的 EXE 文件名
        '--onefile',  # 打包成单个 EXE 文件
        '--windowed',  # 无控制台窗口
        '--icon=assets/icon.ico' if os.path.exists('assets/icon.ico') else '',  # 图标（如果存在）
        '--add-data=config.ini;.',  # 包含配置文件
        '--hidden-import=PySide6.QtWebEngineWidgets',  # 显式导入 WebEngine
        '--hidden-import=zhipuai',
        '--strip',  # 去除调试符号（减小体积）
        '--clean',  # 清理缓存
        '--noconfirm',  # 覆盖输出目录而不询问
    ]

    # 如果 UPX 可用，添加压缩参数
    if use_upx:
        pyinstaller_args.append('--upx')  # 使用 UPX 压缩
        print("\n✓ 将使用 UPX 压缩减小文件体积")
    else:
        pyinstaller_args.append('--noupx')  # 不使用 UPX
        print("\n⚠ 不使用 UPX 压缩，文件体积会较大")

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

        # 获取文件大小
        exe_path = 'dist/订单审核工具.exe'
        if os.path.exists(exe_path):
            file_size = os.path.getsize(exe_path)
            size_mb = file_size / (1024 * 1024)
            print(f"\n生成的 EXE 文件位于: {exe_path}")
            print(f"文件大小: {size_mb:.2f} MB ({file_size:,} 字节)")

            if use_upx:
                print("✓ 文件已使用 UPX 压缩")
            else:
                print("⚠ 文件未压缩（安装 UPX 可进一步减小体积）")

        # 复制必要文件到 dist 目录
        copy_additional_files()

        print("\n使用说明:")
        print("1. 将 dist 文件夹中的所有文件复制到目标计算机")
        print("2. 确保已安装 Visual C++ Redistributable（如果没有）")
        print("3. 双击 '订单审核工具.exe' 启动程序")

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

def install_upx():
    """提供 UPX 安装指引"""
    print("\n" + "=" * 60)
    print("UPX 压缩工具安装指南")
    print("=" * 60)
    print("\nUPX 可以显著减小 EXE 文件体积（通常减少 30-60%）")
    print("\n安装方法：")
    print("\n1. 下载 UPX:")
    print("   https://github.com/upx/upx/releases")
    print("   下载 upx-4.0.2-win64.zip (或最新版本)")
    print("\n2. 解压缩到:")
    print("   C:\\Program Files\\UPX")
    print("\n3. 添加到系统 PATH:")
    print("   - 系统属性 -> 高级系统设置 -> 环境变量")
    print("   - 在 Path 中添加: C:\\Program Files\\UPX")
    print("\n4. 验证安装:")
    print("   upx --version")
    print("\n5. 重新运行打包脚本即可自动使用 UPX 压缩")

def main():
    """主函数"""
    print("\n订单审核工具 - PyInstaller 打包脚本（优化版）")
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
    build_exe_with_upx()

    # 如果没有 UPX，提供安装指引
    if not check_upx():
        install_upx()

    print("\n" + "=" * 60)
    print("打包完成！")
    print("=" * 60)

if __name__ == "__main__":
    main()
