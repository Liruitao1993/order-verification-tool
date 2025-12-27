import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import numpy as np
import io
import json
import sys
import os
import logging
import requests
import configparser
from tenacity import retry, stop_after_attempt, wait_fixed, retry_if_exception_type

# 定义重试装饰器
@retry(
    stop=stop_after_attempt(3),
    wait=wait_fixed(2),
    retry=retry_if_exception_type(requests.exceptions.RequestException)
)
def safe_post(url, json, timeout=10):
    return requests.post(url, json=json, timeout=timeout)

@retry(
    stop=stop_after_attempt(3),
    wait=wait_fixed(2),
    retry=retry_if_exception_type(requests.exceptions.RequestException)
)
def safe_get(url, timeout=10):
    return requests.get(url, timeout=timeout)
import time
from zhipu_ai import ZhipuAI  # 导入智普AI
from order_crawler import get_order_detail_html, get_order_data, is_change_order, get_order_type  # 导入订单爬虫辅助函数

# 设置页面配置
st.set_page_config(
    page_title="订单审核工具",
    page_icon="📋",
    layout="wide"
)

# 初始化会话状态
if 'order_info' not in st.session_state:
    st.session_state.order_info = None
if 'config_info' not in st.session_state:
    st.session_state.config_info = None
if 'verification_result' not in st.session_state:
    st.session_state.verification_result = None
if 'process_logs' not in st.session_state:
    st.session_state.process_logs = []
if 'crawler_result' not in st.session_state:
    st.session_state.crawler_result = None
if 'crawler_status' not in st.session_state:
    st.session_state.crawler_status = None
if 'crawler_html' not in st.session_state:
    st.session_state.crawler_html = None
if 'input_mode' not in st.session_state:
    st.session_state.input_mode = "订单号爬取"

# 配置日志记录器
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# 添加日志处理器，将日志存储在会话状态中
class StreamlitLogHandler(logging.Handler):
    def emit(self, record):
        log_entry = self.format(record)
        st.session_state.process_logs.append(log_entry)
        # 注意：我们不再使用st.experimental_rerun()，因为它在新版本中不可用

# 创建并添加自定义日志处理器
log_handler = StreamlitLogHandler()
log_handler.setLevel(logging.INFO)
logger.addHandler(log_handler)

# 页面标题
st.title("📋 订单审核工具")

# 侧边栏配置
with st.sidebar:
    st.header("🔧 配置参数")

    # 从 config.ini 读取 API Key
    config = configparser.ConfigParser()
    config_file = "config.ini"
    default_zhipu_key = ""
    
    if os.path.exists(config_file):
        try:
            config.read(config_file, encoding='utf-8')
            if 'API' in config and 'zhipu_api_key' in config['API']:
                default_zhipu_key = config['API']['zhipu_api_key']
        except Exception as e:
            logger.error(f"读取 config.ini 失败: {e}")

    # 如果 config.ini 没读到，尝试从环境变量读取
    if not default_zhipu_key:
        default_zhipu_key = os.environ.get("ZHIPU_API_KEY", "")

    # 添加测试模式选项
    use_test_mode = st.checkbox(
        "🧪 测试模式（不调用AI，使用模拟数据）",
        help="启用后不会调用真实AI服务，而是使用预设的模拟数据进行测试"
    )

    zhipu_api_key = st.text_input("智普AI API Key", value=default_zhipu_key, type="password")
    zhipu_model = st.text_input("智普AI模型", "glm-4.6v")
    
    # 重置按钮
    if st.button("🔄 重置所有数据"):
        st.session_state.order_info = None
        st.session_state.config_info = None
        st.session_state.verification_result = None
        st.session_state.process_logs = []
        st.rerun()

# 主要内容区域
col1, col2 = st.columns(2)

# 左侧：订单号输入区域
with col1:
    st.header("📋 订单号输入")
    
    # 订单号输入框
    order_number_input = st.text_input(
        "请输入订单号：",
        placeholder="请输入订单号，如：SCXQ202511059 或 SCXQ202511059-1.0",
        key="order_number_input",
        help="普通订单号格式: SCXQ202511059\n变更订单号格式: SCXQ202511059-1.0"
    )
    
    # 显示订单类型
    if order_number_input:
        order_type_display = get_order_type(order_number_input)
        if is_change_order(order_number_input):
            st.warning(f"🔄 检测到变更订单: {order_type_display}")
        else:
            st.info(f"📋 检测到普通订单: {order_type_display}")
        st.session_state.current_order_number = order_number_input
    
    # OA系统登录配置（可折叠）
    with st.expander("🔧 OA系统登录配置", expanded=False):
        oa_login_url = st.text_input(
            "OA登录地址",
            value="http://218.18.232.26:8888/seeyon/main.do?method=main",
            key="oa_login_url"
        )
        oa_username = st.text_input(
            "OA用户名",
            value="lirt",
            key="oa_username"
        )
        oa_password = st.text_input(
            "OA密码",
            value="Liruitao234897",
            type="password",
            key="oa_password"
        )
    
    # 爬虫抓取按钮
    if st.button("🔍 抓取订单信息", type="secondary", use_container_width=True):
        if not order_number_input:
            st.error("请先输入订单号！")
        else:
            # 显示提示信息
            st.info("🚀 即将启动浏览器进行订单抓取，请在弹出的浏览器窗口中操作...")
            st.warning("注意：抓取过程中请勿关闭浏览器窗口，完成后窗口会自动关闭")
            
            try:
                logger.info(f"请求爬虫服务抓取订单信息: {order_number_input}")
                st.session_state.process_logs.append(f"请求爬虫服务: {order_number_input}")
                
                # 爬虫服务地址
                CRAWLER_SERVICE_URL = "http://localhost:8000"
                
                # 发送启动任务请求
                response = safe_post(
                    f"{CRAWLER_SERVICE_URL}/crawl/start",
                    json={
                        "order_number": order_number_input,
                        "login_url": oa_login_url,
                        "username": oa_username,
                        "password": oa_password
                    },
                    timeout=10
                )
                
                if response.status_code == 200:
                    task_data = response.json()
                    task_id = task_data.get("task_id")
                    st.session_state.crawler_task_id = task_id
                    st.session_state.crawler_process_started = True
                    
                    # 自动轮询任务状态
                    with st.status("🔍 正在抓取订单信息，请稍候...", expanded=True) as status_container:
                        st.write("⏳ 任务已提交，等待爬虫启动...")
                        
                        max_retries = 300  # 最多等待 5 分钟 (300 * 1秒)
                        for i in range(max_retries):
                            try:
                                status_response = safe_get(f"{CRAWLER_SERVICE_URL}/crawl/status/{task_id}", timeout=5)
                                if status_response.status_code == 200:
                                    task_status = status_response.json()
                                    current_status = task_status.get("status")
                                    
                                    if current_status == "completed":
                                        crawler_result = task_status.get("result", {})
                                        st.session_state.crawler_result = crawler_result
                                        st.session_state.crawler_status = "success"
                                        
                                        # 如果 API 返回了 HTML 内容，直接存储到 session_state
                                        if "html_content" in crawler_result:
                                            st.session_state.order_html_content = crawler_result["html_content"]
                                            logger.info("从 API 结果中加载了 HTML 内容")
                                        
                                        # 提取订单信息到 order_info
                                        if 'form_data' in crawler_result:
                                            form_data = crawler_result['form_data']
                                            extracted_info = {}
                                            if 'fields' in form_data:
                                                for field in form_data['fields']:
                                                    label = field.get('label', '')
                                                    value = field.get('value', '')
                                                    if label and value:
                                                        extracted_info[label] = value
                                            st.session_state.order_info = extracted_info
                                        
                                        status_container.update(label="✅ 订单抓取成功！", state="complete", expanded=False)
                                        st.success(f"✅ 订单抓取完成！已自动加载详情。")
                                        logger.info(f"订单抓取自动加载成功")
                                        st.session_state.process_logs.append(f"订单抓取自动加载成功")
                                        st.session_state.crawler_process_started = False
                                        st.rerun()  # 强制刷新页面以显示结果
                                        break
                                    elif current_status == "failed":
                                        error = task_status.get("message", "未知错误")
                                        st.session_state.crawler_status = "failed"
                                        status_container.update(label=f"❌ 抓取失败: {error}", state="error")
                                        st.error(f"❌ 订单抓取失败: {error}")
                                        logger.error(f"订单抓取失败: {error}")
                                        st.session_state.process_logs.append(f"订单抓取失败: {error}")
                                        st.session_state.crawler_process_started = False
                                        break
                                    else:
                                        # 正在处理中
                                        if i % 5 == 0:  # 每 5 秒更新一次提示
                                            st.write(f"🔄 爬虫正在运行中 (已等待 {i} 秒)...")
                                            
                                    time.sleep(1)  # 每秒轮询一次
                            except Exception as poll_e:
                                logger.warning(f"轮询状态时发生错误: {poll_e}")
                                time.sleep(2)
                        else:
                            status_container.update(label="⌛ 任务超时", state="error")
                            st.error("❌ 抓取任务超时，请检查爬虫服务状态")
                            st.session_state.crawler_process_started = False
                else:
                    st.error(f"❌ 启动爬虫服务失败: {response.text}")
                    
            except Exception as e:
                st.session_state.crawler_status = "error"
                error_msg = f"连接爬虫服务时发生错误: {str(e)}"
                st.error(error_msg)
                logger.error(error_msg)
                st.session_state.process_logs.append(error_msg)
                import traceback
                logger.error(f"详细错误: {traceback.format_exc()}")
    
    # 加载抓取结果按钮已移除，现在使用自动轮询
    
    # 显示抓取结果预览
    if st.session_state.crawler_result:
        st.subheader("📄 抓取结果预览")
        
        # 显示系统抓取的HTML详情
        order_num = st.session_state.get('crawler_order_number', '')
        html_content = st.session_state.get('order_html_content', '')
        
        if html_content:
            with st.expander("🌐 查看订单详情 HTML (从 API 加载)", expanded=True):
                components.html(html_content, height=600, scrolling=True)
                st.download_button(
                    label="📥 下载订单 HTML",
                    data=html_content,
                    file_name=f"order_{order_num}.html" if order_num else "order_detail.html",
                    mime="text/html"
                )
        elif order_num:
            order_type_prefix = "变更订单" if is_change_order(order_num) else "普通订单"
            html_file_name = f"{order_type_prefix}_{order_num}_detail.html"
            script_dir = os.path.dirname(os.path.abspath(__file__))
            html_file_path = os.path.join(script_dir, html_file_name)
            
            if os.path.exists(html_file_path):
                with st.expander("🌐 查看订单详情 HTML (从本地文件加载)", expanded=True):
                    try:
                        with open(html_file_path, 'r', encoding='utf-8') as f:
                            html_content = f.read()
                        # 使用 streamlit components 显示 HTML
                        components.html(html_content, height=600, scrolling=True)
                        st.download_button(
                            label="📥 下载订单 HTML",
                            data=html_content,
                            file_name=html_file_name,
                            mime="text/html"
                        )
                    except Exception as e:
                        st.error(f"加载 HTML 文件失败: {str(e)}")

        with st.expander("查看抓取的订单数据 (JSON)", expanded=False):
            st.json(st.session_state.crawler_result)

# 右侧：生产配置信息输入区域
with col2:
    st.header("⚙️ 生产配置信息")
    
    # 1. 产品信息输入 (原 info_col 内容)
    st.subheader("产品信息")
    # 产品序号输入框
    product_serial = st.text_input(
        "产品序号：",
        placeholder="请输入产品序号，如：SN123456789",
        key="product_serial_input"
    )
    
    # 产品名称输入框
    product_name = st.text_input(
        "产品名称：",
        placeholder="请输入产品名称",
        key="product_name_input"
    )
    
    if product_serial:
        st.session_state.product_serial = product_serial
        st.info(f"当前产品序号: {product_serial}")
        
    if product_name:
        st.session_state.product_name = product_name
        st.info(f"当前产品名称: {product_name}")
    
    st.markdown("---")
    
    # 2. 生产配置文本输入 (原 config_col 内容)
    config_text = st.text_area(
        "请输入生产配置信息：",
        height=300,
        placeholder="在此粘贴生产配置信息..."
    )
    
    if config_text:
        st.session_state.config_text = config_text
        st.success("生产配置信息已保存")

# 功能按钮区域
st.markdown("---")
if st.button("🚀 开始核查", type="primary"):
    # 测试模式：使用模拟数据
    if use_test_mode:
        logger.info("启用测试模式，使用模拟数据")
        st.info("🧪 测试模式已启用，使用模拟数据进行分析")

        # 使用模拟的订单信息
        st.session_state.order_info = {
            "序号": "1",
            "产品名称": "单相通信模块",
            "产品硬件信息": "TXLDH13-LDX3960B(LDX390B-GPR004A-08)",
            "产品软件信息": "LDSX3960B1_HSGW698(HN)AMR(STD) 3533(2M POE_Z0_251118_1619)_B100F.bin",
            "版本信息": "V4303-251113",
            "厂商代码": "LH（力合微）",
            "芯片代码": "90",
            "网省信息": "山东"
        }

        # 使用模拟的配置信息
        st.session_state.config_info = {
            "产品硬件信息": "PLC390B-BM021D61",
            "产品软件信息": "程序总版本   C422",
            "版本信息": "V4303-251113",
            "厂商代码": "LH（力合微）",
            "芯片代码": "90",
            "省局信息": "山东"
        }

        # 模拟核查结果
        st.session_state.verification_result = {
            "序号": "1",
            "产品名称": "单相通信模块",
            "产品硬件信息": {
                "订单值": "TXLDH13-LDX3960B(LDX390B-GPR004A-08)",
                "配置值": "PLC390B-BM021D61",
                "是否匹配": "是",
                "差异说明": "硬件编码部分匹配"
            },
            "产品软件信息": {
                "订单值": "LDSX3960B1_HSGW698(HN)AMR(STD) 3533(2M POE_Z0_251118_1619)_B100F.bin",
                "配置值": "程序总版本   C422",
                "是否匹配": "是",
                "差异说明": "固件版本号C422匹配"
            },
            "版本信息": {
                "订单值": "V4303-251113",
                "配置值": "V4303-251113",
                "是否匹配": "是",
                "差异说明": "完全匹配"
            },
            "厂商代码": {
                "订单值": "LH（力合微）",
                "配置值": "LH（力合微）",
                "是否匹配": "是",
                "差异说明": "完全匹配"
            },
            "芯片代码": {
                "订单值": "90",
                "配置值": "90",
                "是否匹配": "是",
                "差异说明": "完全匹配"
            },
            "省局信息": {
                "订单值": "山东",
                "配置值": "山东",
                "是否匹配": "是",
                "差异说明": "完全匹配"
            },
            "总体结论": "匹配成功",
            "不匹配项": []
        }

        st.success("✅ 测试模式完成！请查看右侧的核查结果。")
        st.balloons()

    # 正常模式：调用AI服务
    elif 'config_text' not in st.session_state or not st.session_state.config_text:
        st.warning("请先输入生产配置信息")
    elif not order_number_input:
        st.warning("请先输入订单号")
    else:
        try:
            # 清空之前的日志
            st.session_state.process_logs = []
            
            # 优先使用 session_state 中的 HTML 内容，如果没有则从文件读取
            order_html_content = st.session_state.get('order_html_content', '')
            
            if not order_html_content:
                # 根据订单号查找本地HTML文件
                script_dir = os.path.dirname(os.path.abspath(__file__))
                order_type_prefix = "变更订单" if is_change_order(order_number_input) else "普通订单"
                html_file_path = os.path.join(script_dir, f"{order_type_prefix}_{order_number_input}_detail.html")
                
                # 检查HTML文件是否存在
                if not os.path.exists(html_file_path):
                    st.error(f"❌ 未找到订单详情文件: {order_type_prefix}_{order_number_input}_detail.html")
                    st.info("请先点击'抓取订单信息'按钮获取订单数据")
                    st.stop()
                
                # 读取HTML文件内容
                logger.info(f"从本地HTML文件读取订单信息: {html_file_path}")
                st.info(f"📄 从本地文件读取订单信息: {order_type_prefix}_{order_number_input}_detail.html")
                
                with open(html_file_path, 'r', encoding='utf-8') as f:
                    order_html_content = f.read()
            else:
                logger.info("使用已加载的 HTML 内容进行核查")
                st.info("📄 使用已抓取的订单详情进行分析")
            
            logger.info(f"HTML内容准备就绪，内容长度: {len(order_html_content)} 字符")
            st.session_state.order_html_content = order_html_content
            
            # 初始化AI服务
            zhipu_ai = None
            
            try:
                zhipu_ai = ZhipuAI(zhipu_api_key, zhipu_model)
                logger.info("智普AI初始化成功")
            except Exception as e:
                logger.error(f"智普AI初始化失败: {e}")
                st.error("智普AI服务初始化失败，请检查API Key")
                st.stop()
            
            # 提取订单信息
            with st.spinner("正在分析订单 HTML 内容..."):
                # 尝试使用智普AI提取订单信息
                ai_results = None
                ai_service_used = ""
                ai_error_messages = []

                if zhipu_ai:
                    try:
                        # 使用新的 analyze_order_content 方法分析 HTML
                        ai_results = zhipu_ai.analyze_order_content(
                            order_html_content,
                            content_type="html"
                        )
                        ai_service_used = "智普AI (HTML 分析)"
                        logger.info(f"智普AI返回的订单信息结果: {ai_results}")
                    except Exception as e:
                        error_msg = str(e)
                        ai_error_messages.append(f"智普AI错误: {error_msg}")
                        logger.error(f"智普AI调用失败: {e}")

                if ai_results:
                    # 处理返回列表的情况（多个产品）
                    if isinstance(ai_results, list):
                        logger.info(f"AI返回了{len(ai_results)}个产品信息，尝试匹配用户输入...")
                        selected_result = None
                        
                        # 1. 尝试匹配序号
                        user_serial = st.session_state.get('product_serial')
                        if user_serial:
                            for item in ai_results:
                                if str(item.get('序号')) == str(user_serial):
                                    selected_result = item
                                    logger.info(f"匹配到序号为 {user_serial} 的产品")
                                    break
                        
                        # 2. 如果没匹配到序号，尝试匹配产品名称
                        if not selected_result:
                            user_name = st.session_state.get('product_name')
                            if user_name:
                                for item in ai_results:
                                    if user_name in str(item.get('产品名称')):
                                        selected_result = item
                                        logger.info(f"匹配到包含名称 '{user_name}' 的产品")
                                        break
                        
                        # 3. 仍未匹配到，默认选第一个
                        if not selected_result and len(ai_results) > 0:
                            selected_result = ai_results[0]
                            logger.info("未匹配到特定产品，默认选择第一个")
                        
                        ai_results = selected_result

                    st.session_state.order_info = ai_results
                    logger.info(f"使用{ai_service_used}成功提取订单信息")

                    # 如果用户手动输入了产品序号和产品名称，则优先使用用户输入的
                    if 'product_serial' in st.session_state and st.session_state.product_serial:
                        st.session_state.order_info['序号'] = st.session_state.product_serial
                        logger.info(f"使用用户输入的产品序号: {st.session_state.product_serial}")

                    if 'product_name' in st.session_state and st.session_state.product_name:
                        st.session_state.order_info['产品名称'] = st.session_state.product_name
                        logger.info(f"使用用户输入的产品名称: {st.session_state.product_name}")
                else:
                    error_msg = "AI服务调用失败！\n\n"
                    error_msg += "详细信息：\n"
                    for msg in ai_error_messages:
                        error_msg += f"• {msg}\n"
                    st.error(error_msg)
                    logger.error(f"AI服务调用失败，详细错误: {ai_error_messages}")
                    st.session_state.order_info = {}
            
            # 提取生产配置信息
            with st.spinner("正在分析生产配置信息..."):
                logger.info(f"开始提取生产配置信息，配置文本长度: {len(st.session_state.config_text) if 'config_text' in st.session_state else 0}")
                
                config_output = None
                try:
                    if zhipu_ai:
                        # 使用专门针对配置信息的提示词
                        config_prompt = """你是一个专业的生产配置分析师。请从提供的生产配置文本中提取以下关键信息：
                        1. 序号：提取产品序号（通常是一个数字）
                        2. 产品名称：提取完整的产品名称
                        3. 产品硬件信息：提取硬件型号或编码（如 PLC390B-BM021D61）
                        4. 产品软件信息：提取软件版本、程序版本或固件版本（如 程序总版本 C422）
                        5. 版本信息：提取如 Vxxxx-xxxxxx 格式的版本号。
                           特别注意：如果看到类似“信息条目[05]：...外部版本日期 25-07-29”和“信息条目[06]：...外部版本号 2507”的内容，
                           请将“外部版本号”和“外部版本日期”组合作为版本信息（例如：2507 (25-07-29)）。
                        6. 厂商代码：提取厂商标识或代码（如 LH, ZW, 力合微等）是外部厂商代码（如果有）
                        7. 芯片代码：提取芯片相关的两位代码（如 90, 15 等）
                        8. 网省信息：提取所属省份或网省信息（如 山东, 广东等）

                        输出格式：
                        请直接输出一个合法的 JSON 字典，包含上述 8 个字段作为 Key。如果某个字段未找到，请将其值设为空字符串。
                        不要输出任何解释性文字，只输出 JSON。
                        """
                        
                        config_output = zhipu_ai.analyze_order_content(
                            st.session_state.config_text, 
                            content_type="text",
                            prompt=config_prompt
                        )
                        logger.info(f"智普AI返回的配置信息结果: {config_output}")
                except Exception as e:
                    logger.error(f"智普AI配置信息提取失败: {e}")

                if config_output:
                    # 处理返回列表的情况
                    if isinstance(config_output, list):
                        logger.info(f"AI返回了{len(config_output)}个配置信息，尝试匹配用户输入...")
                        selected_config = None
                        
                        user_serial = st.session_state.get('product_serial')
                        if user_serial:
                            for item in config_output:
                                if str(item.get('序号')) == str(user_serial):
                                    selected_config = item
                                    break
                        
                        if not selected_config:
                            user_name = st.session_state.get('product_name')
                            if user_name:
                                for item in config_output:
                                    if user_name in str(item.get('产品名称')):
                                        selected_config = item
                                        break
                        
                        if not selected_config and len(config_output) > 0:
                            selected_config = config_output[0]
                        
                        config_output = selected_config

                    st.session_state.config_info = config_output
                    
                    # 强制使用用户输入的序号和产品名称覆盖 AI 提取的结果
                    if 'product_serial' in st.session_state and st.session_state.product_serial:
                        st.session_state.config_info['序号'] = st.session_state.product_serial
                        logger.info(f"配置信息：使用用户输入的序号覆盖: {st.session_state.product_serial}")
                    
                    if 'product_name' in st.session_state and st.session_state.product_name:
                        st.session_state.config_info['产品名称'] = st.session_state.product_name
                        logger.info(f"配置信息：使用用户输入的产品名称覆盖: {st.session_state.product_name}")

                    logger.info(f"最终配置信息: {st.session_state.config_info}")
                else:
                    st.error("配置信息提取失败")
                    if 'config_info' not in st.session_state or st.session_state.config_info is None:
                        st.session_state.config_info = {}
                logger.info("生产配置信息提取完成")
            
            # 执行核查
            with st.spinner("正在进行信息核查..."):
                if st.session_state.order_info and st.session_state.config_info:
                    logger.info(f"开始信息核查，订单信息: {st.session_state.order_info}, 配置信息: {st.session_state.config_info}")
                    verification_prompt = """
                    请根据我提供的订单关键信息和生产配置关键信息，进行详细的一一匹配核对，并输出每个项目的对比结果。
                    
                    核对要求：
                    1. 对比订单信息和生产配置信息中的每个字段
                    2. 明确指出每个字段是否匹配
                    3. 如果不匹配，说明具体差异
                    4. 最后给出总体匹配结论
                    5. 如果存在不匹配项，请列明具体字段和差异
                    6. 如果订单内容中包含多个产品，请核对对应产品的信息
                    核对原则：
                    严格按照核对规则及要求进行核对，规则如下：
                    1. 匹配产品硬件信息，核对()内的型号信息，如订单当中产品硬件信息: （PLC390B-BM021D-61），与生产配置中的硬件信息进行匹配，确保型号一致，相似度大于90%
                    2. 匹配产品软件信息，核对订单中的软件信息，中的固件版本号，如产品软件信息: _C422_中间的内容，与生产配置中的固件版本号进行匹配，确保版本一致，相似度大于90%
                    3. 匹配版本信息，核对订单中的版本信息，如版本信息: V4303-251113，与生产配置中的版本信息进行匹配，确保版本一致，相似度大于90%
                    4. 匹配厂商代码，核对订单中的厂商代码，如厂商代码: LH（力合微）, 核心代码与生产配置中的厂商代码进行匹配，确保厂商一致，相似度大于90%
                    5. 匹配芯片代码，核对订单中的芯片代码，如芯片代码: 90, 核心代码与生产配置中的芯片代码进行匹配，确保芯片一致，相似度大于90%
                    6. 匹配网省信息，核对订单中的网省信息，如网省信息: 山东, 省份字段与生产配置中的网省信息进行匹配，确保网省一致，相似度大于90%
                    
                    输出格式要求：
                    请严格按照以下JSON格式输出：
                    {
                        "序号": "1",
                        "产品名称": "xxx",
                        "产品硬件信息": {
                            "订单值": "xxx",
                            "配置值": "xxx",
                            "是否匹配": "是/否",
                            "差异说明": "如果存在差异，请说明"
                        },
                        "产品软件信息": {
                            "订单值": "xxx",
                            "配置值": "xxx",
                            "是否匹配": "是/否",
                            "差异说明": "如果存在差异，请说明"
                        },
                        "版本信息": {
                            "订单值": "xxx",
                            "配置值": "xxx",
                            "是否匹配": "是/否",
                            "差异说明": "如果存在差异，请说明"
                        },
                        "厂商代码": {
                            "订单值": "xxx",
                            "配置值": "xxx",
                            "是否匹配": "是/否",
                            "差异说明": "如果存在差异，请说明"
                        },
                        "芯片代码": {
                            "订单值": "xxx",
                            "配置值": "xxx",
                            "是否匹配": "是/否",
                            "差异说明": "如果存在差异，请说明"
                        },
                        "网省信息": {
                            "订单值": "xxx",
                            "配置值": "xxx",
                            "是否匹配": "是/否",
                            "差异说明": "如果存在差异，请说明"
                        },
                        "总体结论": "匹配成功/存在不匹配项",
                        "不匹配项": ["列出所有不匹配的字段"]
                    }
                    """
                    
                    verification_input = f"订单关键信息：{st.session_state.order_info} 生产配置关键信息：{st.session_state.config_info}"
                    logger.info(f"核查输入: {verification_input}")
                    
                    # 尝试使用智普AI进行信息核查
                    verification_result = None
                    verification_ai_service_used = ""
                    verification_error_messages = []

                    try:
                        if zhipu_ai:
                            # 统一使用 analyze_order_content 进行核查
                            verification_result = zhipu_ai.analyze_order_content(
                                verification_input, 
                                content_type="text",
                                prompt=verification_prompt
                            )
                            verification_ai_service_used = "智普AI"
                            logger.info(f"智普AI返回的核查结果: {verification_result}")
                    except Exception as e:
                        error_msg = str(e)
                        verification_error_messages.append(f"智普AI错误: {error_msg}")
                        logger.error(f"智普AI信息核查失败: {e}")

                    if verification_result:
                        st.session_state.verification_result = verification_result
                        logger.info(f"使用{verification_ai_service_used}的最终核查结果: {st.session_state.verification_result}")
                    else:
                        if verification_error_messages:
                            error_msg = "信息核查失败！\n\n详细信息：\n"
                            for msg in verification_error_messages:
                                error_msg += f"• {msg}\n"
                            st.error(error_msg)
                        else:
                            st.error("AI信息核查失败")
                        logger.error("所有AI服务核查都返回None结果")
                    logger.info("信息核查完成")
                else:
                    st.error("缺少必要的信息进行核查")
                    logger.error("缺少必要的信息进行核查")
                    logger.error(f"订单信息: {st.session_state.order_info}")
                    logger.error(f"配置信息: {st.session_state.config_info}")
        
        except Exception as e:
            st.error(f"处理过程中发生错误: {str(e)}")
            logger.error(f"处理过程中发生错误: {str(e)}")
            import traceback
            logger.error(traceback.format_exc())

# 结果展示区域
st.markdown("---")
st.header("📊 核查结果")

# 三个输出框
log_col1, log_col2, log_col3 = st.columns(3)

with log_col1:
    st.subheader("📋 订单信息")
    if st.session_state.order_info:
        st.json(st.session_state.order_info)
    else:
        st.info("等待订单信息提取...")

with log_col2:
    st.subheader("⚙️ 配置信息")
    if st.session_state.config_info:
        st.json(st.session_state.config_info)
    else:
        st.info("等待配置信息提取...")

with log_col3:
    st.subheader("🔍 核查结果")
    if st.session_state.verification_result:
        st.json(st.session_state.verification_result)
    else:
        st.info("等待核查结果...")

# 过程日志输出框
st.markdown("---")
st.subheader("📝 过程日志")
if st.session_state.process_logs:
    log_text = "\n".join(st.session_state.process_logs)
    st.text_area("详细日志信息：", value=log_text, height=200, key="log_area")
else:
    st.info("暂无处理日志")

# 页脚
st.markdown("---")
st.caption("订单审核工具 v1.0 | 基于Streamlit构建")