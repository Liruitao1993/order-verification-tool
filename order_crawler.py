#!/usr/bin/env python3
"""
Order information crawler for SCXQ orders
Supports both regular orders and change orders (with suffix like -1.0)
"""

import asyncio
from playwright.async_api import async_playwright
import json
import time
import re
import os


def is_change_order(order_number):
    """
    Check if the order number is a change order (has suffix like -1.0)

    Args:
        order_number: The order number to check

    Returns:
        bool: True if it's a change order, False otherwise
    """
    # Pattern for change orders: contains dash followed by version number
    pattern = r'-\d+\.\d+$'
    return bool(re.search(pattern, order_number))


def get_order_type(order_number):
    """
    Get the order type description

    Args:
        order_number: The order number

    Returns:
        str: "变更订单" if change order, "普通订单" otherwise
    """
    return "变更订单" if is_change_order(order_number) else "普通订单"


async def simplify_html(raw_html, order_number, order_type):
    """
    Simplify HTML by removing scripts, styles, and keeping only essential content.
    """
    html = raw_html
    
    # Remove script tags and their content
    html = re.sub(r'<script[^>]*>[\s\S]*?</script>', '', html, flags=re.IGNORECASE)
    
    # Remove style tags and their content
    html = re.sub(r'<style[^>]*>[\s\S]*?</style>', '', html, flags=re.IGNORECASE)
    
    # Remove link, meta, noscript, object, embed tags
    html = re.sub(r'<(link|meta|noscript|object|embed)[^>]*>', '', html, flags=re.IGNORECASE)
    
    # Remove inline styles and event handlers
    html = re.sub(r'\s*(style|on\w+)\s*=\s*["\'][^"\']*["\']', '', html, flags=re.IGNORECASE)
    
    # Remove data-* attributes
    html = re.sub(r'\s*data-[\w-]+\s*=\s*["\'][^"\']*["\']', '', html, flags=re.IGNORECASE)
    
    # Remove comments
    html = re.sub(r'<!--[\s\S]*?-->', '', html)
    
    # Remove hidden inputs
    html = re.sub(r'<input[^>]*type=["\']hidden["\'][^>]*>', '', html, flags=re.IGNORECASE)
    
    # Compress whitespace
    html = re.sub(r'\s+', ' ', html)
    html = re.sub(r'> <', '><', html)
    
    return html.strip()


async def extract_all_frames_content(page_or_frame, depth=0, max_depth=3):
    """
    递归提取页面及其所有 iframe 的内容。
    """
    if depth > max_depth:
        return ""
        
    try:
        # 获取当前 frame 的内容
        content = await page_or_frame.content()
        
        # 尝试获取 frame 的标识信息
        frame_info = ""
        try:
            if hasattr(page_or_frame, 'name') and page_or_frame.name:
                frame_info += f" name='{page_or_frame.name}'"
            url = page_or_frame.url
            if url:
                frame_info += f" url='{url[:100]}'"
        except:
            pass
            
        combined_content = [f"\n<!-- START FRAME {depth}{frame_info} -->\n{content}\n<!-- END FRAME {depth} -->\n"]
        
        # 获取子 frame
        frames = []
        if hasattr(page_or_frame, 'child_frames'):
            frames = page_or_frame.child_frames
        elif hasattr(page_or_frame, 'frames'):
            # 对于 Page 对象，frames[0] 是主 frame，其余是子 frame
            frames = page_or_frame.frames[1:] if len(page_or_frame.frames) > 1 else []
            
        for child in frames:
            try:
                # 等待子 frame 加载
                await child.wait_for_load_state('domcontentloaded', timeout=3000)
                # 额外等待动态内容
                await asyncio.sleep(1)
                child_content = await extract_all_frames_content(child, depth + 1, max_depth)
                if child_content:
                    combined_content.append(child_content)
            except Exception as e:
                print(f"  ⚠ 提取子 frame 失败 (depth {depth+1}): {e}")
                
        return "\n".join(combined_content)
    except Exception as e:
        print(f"  ⚠ 提取 frame 内容失败 (depth {depth}): {e}")
        return ""


async def crawl_order_info(order_number, login_url, username="lirt", password="Liruitao234897", cancel_flag=None):
    """
    Crawl order information by order number

    Args:
        order_number: The order number to search for (e.g., "SCXQ202511059")
        login_url: The login URL
        username: Username for login (default: "lirt")
        password: Password for login (default: "Liruitao234897")
        cancel_flag: Optional callable that returns True if task should be cancelled

    Returns:
        dict: Order information or None if not found
    """
    
    def _generate_clean_form_html(order_num, form_data, form_text):
        """
        Generate a clean HTML file with only data structure, no CSS/JS
        """
        html_parts = []
        html_parts.append('<!DOCTYPE html>')
        html_parts.append('<html lang="zh-CN">')
        html_parts.append('<head>')
        html_parts.append('<meta charset="UTF-8">')
        html_parts.append(f'<title>订单详情 - {order_num}</title>')
        html_parts.append('<style>')
        html_parts.append('body { font-family: Arial, "Microsoft YaHei", sans-serif; margin: 20px; line-height: 1.6; }')
        html_parts.append('h1 { color: #333; border-bottom: 2px solid #4CAF50; padding-bottom: 10px; }')
        html_parts.append('h2 { color: #555; margin-top: 30px; border-left: 4px solid #4CAF50; padding-left: 10px; }')
        html_parts.append('.field { margin: 10px 0; padding: 8px; background: #f5f5f5; border-radius: 4px; }')
        html_parts.append('.label { font-weight: bold; color: #333; display: inline-block; min-width: 150px; }')
        html_parts.append('.value { color: #666; }')
        html_parts.append('table { border-collapse: collapse; width: 100%; margin: 20px 0; }')
        html_parts.append('th, td { border: 1px solid #ddd; padding: 12px; text-align: left; }')
        html_parts.append('th { background-color: #4CAF50; color: white; font-weight: bold; }')
        html_parts.append('tr:nth-child(even) { background-color: #f9f9f9; }')
        html_parts.append('tr:hover { background-color: #f5f5f5; }')
        html_parts.append('</style>')
        html_parts.append('</head>')
        html_parts.append('<body>')
        html_parts.append(f'<h1>市场生产需求单 - {order_num}</h1>')
        
        # Add sections
        if form_data.get('sections'):
            for section in form_data['sections']:
                html_parts.append(f'<h2>{section}</h2>')
        
        # Add fields
        if form_data.get('fields'):
            html_parts.append('<div class="fields-section">')
            for field in form_data['fields']:
                label = field.get('label', '')
                value = field.get('value', '')
                if label and value:  # Only add non-empty fields
                    html_parts.append('<div class="field">')
                    html_parts.append(f'<span class="label">{label}:</span> ')
                    html_parts.append(f'<span class="value">{value}</span>')
                    html_parts.append('</div>')
            html_parts.append('</div>')
        
        # Add tables
        if form_data.get('tables'):
            for table_info in form_data['tables']:
                table_index = table_info.get('table_index', 0)
                rows = table_info.get('rows', [])
                if rows:
                    html_parts.append(f'<h2>表格 {table_index}</h2>')
                    html_parts.append('<table>')
                    for row_idx, row in enumerate(rows):
                        html_parts.append('<tr>')
                        tag = 'th' if row_idx == 0 else 'td'  # First row as header
                        for cell in row:
                            html_parts.append(f'<{tag}>{cell}</{tag}>')
                        html_parts.append('</tr>')
                    html_parts.append('</table>')
        
        html_parts.append('</body>')
        html_parts.append('</html>')
        
        return '\n'.join(html_parts)
    
    async with async_playwright() as p:
        # 尝试多种浏览器启动方式，增强兼容性
        browser = None
        launch_errors = []
        
        # 候选浏览器配置列表
        browser_configs = [
            {"channel": "msedge", "name": "Microsoft Edge"},
            {"channel": "chrome", "name": "Google Chrome"},
            {"channel": None, "name": "Bundled Chromium"}
        ]
        
        for config in browser_configs:
            try:
                print(f"尝试启动浏览器: {config['name']}...")
                launch_args = {
                    "headless": False,
                    "args": [
                        '--start-maximized',
                        '--no-sandbox',
                        '--disable-setuid-sandbox',
                        '--disable-dev-shm-usage',
                        '--disable-blink-features=AutomationControlled',
                    ]
                }
                if config["channel"]:
                    launch_args["channel"] = config["channel"]
                
                browser = await p.chromium.launch(**launch_args)
                print(f"成功启动浏览器: {config['name']}")
                break
            except Exception as e:
                error_msg = str(e)
                launch_errors.append(f"{config['name']}: {error_msg}")
                print(f"启动 {config['name']} 失败: {error_msg}")
                continue
        
        if not browser:
            error_details = "\n".join(launch_errors)
            raise Exception(f"无法启动任何浏览器。请确保已安装 Edge 或 Chrome，或者运行 'playwright install chromium'。\n错误详情:\n{error_details}")
        page = await browser.new_page()

        # Set viewport size for better page display
        await page.set_viewport_size({"width": 1920, "height": 1080})

        # Set page zoom to 80% for consistent display
        print("✓ Setting page zoom to 80% for better visibility...")
        await page.evaluate("""
            () => {
                document.body.style.zoom = '0.8';
                document.documentElement.style.zoom = '0.8';
            }
        """)
        print("✓ Page zoom set to 80%")

        # Refresh page to apply zoom properly
        print("⚠ Refreshing page to apply 80% zoom...")
        await page.reload(wait_until='domcontentloaded')
        await page.wait_for_timeout(2000)
        print("✓ Page refreshed at 80% zoom")

        # Re-apply 80% zoom after reload to ensure it sticks
        await page.evaluate("""
            () => {
                document.body.style.zoom = '0.8';
                document.documentElement.style.zoom = '0.8';
            }
        """)
        print("✓ 80% zoom confirmed - will maintain this ratio throughout")

        try:
            # 检查取消标志
            if cancel_flag and cancel_flag():
                print("⚠ 任务已取消，停止爬虫")
                await browser.close()
                return None

            # Navigate to login page
            print(f"Navigating to {login_url}")
            await page.goto(login_url)

            # Wait for login form
            print("Waiting for login form...")
            try:
                await page.wait_for_load_state('networkidle', timeout=60000)
            except Exception as e:
                print(f"⚠ Network idle timeout (normal): {e}")
                await page.wait_for_load_state('domcontentloaded', timeout=10000)

            # Take screenshot for debugging
            # await page.screenshot(path='login_page.png')
            # print("Screenshot saved as login_page.png")

            # Try automatic login first
            print("\n=== ATTEMPTING AUTOMATIC LOGIN ===")
            print(f"Username: {username}")
            print("Password: ********")

            # Find username field - prioritize by ID from actual HTML
            username_selectors = [
                'input[id="login_username"]',  # Most specific - from actual HTML
            ]

            # Find password field - prioritize by ID from actual HTML
            password_selectors = [
                'input[id="login_password1"]',  # Most specific - from actual HTML
            ]

            username_field = None
            password_field = None

            # Try to find username field
            print("\nSearching for username field...")
            for selector in username_selectors:
                try:
                    username_field = await page.query_selector(selector)
                    if username_field:
                        print(f"✓ Found username field: {selector}")
                        break
                except:
                    continue

            # Try to find password field
            print("Searching for password field...")
            for selector in password_selectors:
                try:
                    password_field = await page.query_selector(selector)
                    if password_field:
                        print(f"✓ Found password field: {selector}")
                        break
                except:
                    continue

            # If we found both fields, attempt automatic login
            if username_field and password_field:
                print("\nFilling login form automatically...")

                # Fill username
                await username_field.click()
                await username_field.fill('')
                await username_field.type(username, delay=50)
                print(f"✓ Entered username: {username}")

                # Fill password
                await password_field.click()
                await password_field.fill('')
                await password_field.type(password, delay=50)
                print("✓ Entered password")

                # Find and click login button - prioritize by ID from actual HTML
                login_button_selectors = [
                    'button[id="login_button"]',  # Also check if it's a button
                ]

                login_button = None
                print("Searching for login button...")
                for selector in login_button_selectors:
                    try:
                        login_button = await page.query_selector(selector)
                        if login_button:
                            print(f"✓ Found login button: {selector}")
                            break
                    except:
                        continue

                if login_button:
                    print("Clicking login button...")
                    await login_button.click()
                    print("✓ Login button clicked")
                    try:
                        await page.wait_for_load_state('networkidle', timeout=60000)
                    except Exception as e:
                        print(f"⚠ Network idle timeout (normal): {e}")
                        await page.wait_for_load_state('domcontentloaded', timeout=10000)
                    await page.wait_for_timeout(500)
                else:
                    print("No login button found, trying Enter key...")
                    await page.keyboard.press('Enter')
                    await page.wait_for_timeout(500)

                # Verify login success
                print("\nVerifying login status...")
                try:
                    await page.wait_for_selector('a, .menu, .sidebar, [class*="menu"], [class*="nav"]', timeout=10000)
                    print("✓ Login successful!")

                    # Take screenshot after successful login
                    # await page.screenshot(path='after_login.png')
                    # print("Screenshot saved as after_login.png")
                except:
                    print("⚠ Login may have failed or requires manual intervention")
                    print("\n" + "="*60)
                    print("AUTOMATIC LOGIN FAILED")
                    print("="*60)
                    print("Please log in manually in the browser window")
                    print("After successful login, the script will continue automatically")
                    print("="*60 + "\n")

                    # Fallback to manual login wait
                    print("\nWaiting for manual login (timeout: 5 minutes)...")
                    try:
                        await page.wait_for_selector('a, .menu, .sidebar, [class*="menu"], [class*="nav"]', timeout=300000)
                        print("Login detected! Proceeding with order search...")
                        # await page.screenshot(path='after_login.png')
                        # print("Screenshot saved as after_login.png")
                    except:
                        print("\nLogin timeout. Please ensure you're logged in and try again.")
                        print("You can manually continue by closing this script and running it again after login.")
                        return None
            else:
                print("\n⚠ Could not find login form fields automatically")
                print("Falling back to manual login...")
                print("\n" + "="*60)
                print("Please log in manually in the browser window")
                print("After successful login, the script will continue automatically")
                print("="*60 + "\n")

                # Wait for user to login (check for a element that indicates successful login)
                print("\nWaiting for login detection...")
                print("The script will wait up to 5 minutes for you to log in.")
                print("After login, the script will automatically detect it and proceed.\n")

                try:
                    await page.wait_for_selector('a, .menu, .sidebar, [class*="menu"], [class*="nav"]', timeout=300000)
                    print("Login detected! Proceeding with order search...")
                    # await page.screenshot(path='after_login.png')
                    # print("Screenshot saved as after_login.png")
                except:
                    print("\nLogin timeout. Please ensure you're logged in and try again.")
                    print("You can manually continue by closing this script and running it again after login.")
                    return None

            # 检查取消标志
            if cancel_flag and cancel_flag():
                print("⚠ 任务已取消，停止爬虫")
                await browser.close()
                return None

            # Navigate to order report page
            print("\nNavigating to '市场需求协同' menu...")

            # Priority: First click navigation button to expand the menu bar
            print("\n=== Step 1: Clicking navigation button to expand menu ===")

            # Try multiple navigation selectors in priority order
            nav_selectors = [
                "/html/body/div[1]/div[2]/div[3]/div/ul[2]/li[2]",  # Most specific - XPath absolute path
                "li[id='topNavNext'] i[class='vportal vp-arrow-right-serif']",  # Most specific - original selector
                "li[id='topNavNext']",  # Try parent element
                "[id='topNavNext']",  # Try ID directly
                ".vportal.vp-arrow-right-serif",  # Try class combination
                ".vp-arrow-right-serif",  # Try partial class
                "i[class*='arrow-right']",  # Try partial class match
                "li",  # Try all li elements
                "button",  # Try all buttons
                "[class*='nav']",  # Try navigation class
                "[class*='arrow']",  # Try arrow class
                "i[class*='arrow']",  # Try arrow icon
                ".vportal",  # Try vportal class
                "div[title='下一页']",  # Try title attribute
                "span[title='下一页']"  # Try span with title
            ]

            nav_button = None

            # First, wait for page to fully load and scroll to top
            print("⚠ Waiting for page to fully load...")
            await page.wait_for_timeout(3000)
            await page.evaluate("window.scrollTo(0, 0)")
            print("✓ Scrolled to top of page")

            # Try to find any visible clickable elements as debugging
            print("\n=== DEBUG: Scanning for all clickable elements ===")
            try:
                all_clickable = await page.query_selector_all('button, a, li, div[onclick], [role="button"], .btn, [class*="button"], [class*="nav"]')
                print(f"Found {len(all_clickable)} clickable elements on page")
                for i, elem in enumerate(all_clickable[:20]):  # Show first 20
                    try:
                        text = await elem.inner_text()
                        title = await elem.get_attribute('title') or ''
                        class_attr = await elem.get_attribute('class') or ''
                        id_attr = await elem.get_attribute('id') or ''
                        print(f"  [{i+1}] Text: '{text[:30]}...' Title: '{title}' Class: '{class_attr}' ID: '{id_attr}'")
                    except Exception:
                        print(f"  [{i+1}] Error getting element info")
                        continue
            except Exception:
                print(f"⚠ Debug scan failed")

            print("\n=== Step 1: Clicking navigation button to expand menu ===")

            for selector in nav_selectors:
                try:
                    print(f"Trying navigation selector: {selector}")
                    nav_button = await page.query_selector(selector)
                    if nav_button:
                        print(f"✓ Found navigation button with selector: {selector}")
                        # Verify element is visible and clickable
                        try:
                            is_visible = await nav_button.is_visible()
                            is_enabled = await nav_button.is_enabled()
                            print(f"  Element visible: {is_visible}, enabled: {is_enabled}")
                            if is_visible or is_enabled:
                                break
                            else:
                                print(f"  Element found but not visible/enabled, trying next selector...")
                                nav_button = None
                        except Exception:
                            print(f"  Could not verify element state")
                            break
                except Exception:
                    print(f"⚠ Error with selector {selector}")
                    continue

            if nav_button:
                try:
                    print("✓ Found '下一页' (Next Page) navigation button, preparing to click...")
                    # Enhanced highlighting with multiple visual cues
                    await page.evaluate("""
                        (element) => {
                            // Primary highlight: Yellow background with pulsing effect
                            element.style.backgroundColor = '#FFFF00';
                            element.style.border = '4px solid #FF0000';
                            element.style.borderRadius = '8px';
                            element.style.boxShadow = '0 0 20px #FF0000, 0 0 40px #FF0000';
                            element.style.position = 'relative';
                            element.style.zIndex = '10000';
                            element.style.padding = '8px';
                            element.style.margin = '4px';

                            // Add a glowing text indicator
                            const indicator = document.createElement('div');
                            indicator.textContent = '🔴 点击这里展开菜单 - Next Page Button';
                            indicator.style.position = 'absolute';
                            indicator.style.top = '-35px';
                            indicator.style.left = '0';
                            indicator.style.backgroundColor = '#FF0000';
                            indicator.style.color = 'white';
                            indicator.style.padding = '4px 8px';
                            indicator.style.borderRadius = '4px';
                            indicator.style.fontSize = '12px';
                            indicator.style.fontWeight = 'bold';
                            indicator.style.zIndex = '10001';
                            indicator.style.whiteSpace = 'nowrap';
                            element.appendChild(indicator);

                            // Animate pulsing border
                            element.style.animation = 'pulse-border 1s infinite';
                        }
                    """, nav_button)

                    # Add CSS animation for pulsing effect
                    await page.evaluate("""
                        () => {
                            if (!document.getElementById('nav-button-pulse-style')) {
                                const style = document.createElement('style');
                                style.id = 'nav-button-pulse-style';
                                style.textContent = `
                                    @keyframes pulse-border {
                                        0% { box-shadow: 0 0 20px #FF0000, 0 0 40px #FF0000; }
                                        50% { box-shadow: 0 0 30px #FF0000, 0 0 60px #FF0000, 0 0 80px #FF6600; }
                                        100% { box-shadow: 0 0 20px #FF0000, 0 0 40px #FF0000; }
                                    }
                                `;
                                document.head.appendChild(style);
                            }
                        }
                    """)

                    print("🔴 '下一页' button highlighted with pulsating red border and yellow background")
                    print("📍 Button location marked with red indicator text above the element")

                    # Move mouse to the element position first
                    await nav_button.hover()
                    print("🖱️ Mouse moved to '下一页' button position")

                    # Extended delay to let the enhanced highlighting take effect
                    await page.wait_for_timeout(1000)

                    # Now click the element with 5-second timeout
                    print("🖱️ Clicking '下一页' button to expand menu...")
                    await nav_button.click(timeout=5000)
                    await page.wait_for_timeout(300)
                    print("✓ '下一页' button clicked - menu should be expanded")

                    # Remove highlighting and indicator after click
                    await page.evaluate("""
                        (element) => {
                            // Remove all styles
                            element.style.backgroundColor = '';
                            element.style.border = '';
                            element.style.borderRadius = '';
                            element.style.boxShadow = '';
                            element.style.position = '';
                            element.style.zIndex = '';
                            element.style.padding = '';
                            element.style.margin = '';
                            element.style.animation = '';

                            // Remove the indicator text
                            const indicator = element.querySelector('div');
                            if (indicator && indicator.textContent.includes('点击这里')) {
                                indicator.remove();
                            }
                        }
                    """, nav_button)
                    print("✓ Highlighting and indicator removed")

                except Exception as e:
                    print(f"⚠ Failed to click '下一页' button: {e}")
                    # Enhanced cleanup: Remove all highlighting and indicators
                    try:
                        await page.evaluate("""
                            (element) => {
                                // Remove all styles
                                element.style.backgroundColor = '';
                                element.style.border = '';
                                element.style.borderRadius = '';
                                element.style.boxShadow = '';
                                element.style.position = '';
                                element.style.zIndex = '';
                                element.style.padding = '';
                                element.style.margin = '';
                                element.style.animation = '';

                                // Remove the indicator text
                                const indicator = element.querySelector('div');
                                if (indicator && indicator.textContent.includes('点击这里')) {
                                    indicator.remove();
                                }
                            }
                        """, nav_button)

                        # Remove the animation style if it exists
                        await page.evaluate("""
                            () => {
                                const style = document.getElementById('nav-button-pulse-style');
                                if (style) {
                                    style.remove();
                                }
                            }
                        """)

                        print("✓ Highlighting and indicators cleaned up after failure")
                    except Exception as cleanup_e:
                        print(f"⚠ Failed to clean up highlighting after error: {cleanup_e}")
                    nav_button = None
            else:
                print("⚠ Could not find navigation button with any selector")
                print("⚠ Adjusting zoom to 50% to make navigation button visible...")
                
                # Set zoom to 50% (0.5) when navigation button is not found
                try:
                    await page.evaluate("document.body.style.zoom = '0.5'")
                    await page.evaluate("document.documentElement.style.zoom = '0.5'")
                    print("✓ Page zoom set to 50%")
                    
                    # Refresh page to apply zoom
                    print("⚠ Refreshing page to apply 50% zoom...")
                    await page.reload(wait_until='domcontentloaded')
                    await page.wait_for_timeout(2000)
                    print("✓ Page refreshed at 50% zoom")
                    
                    # Re-apply 50% zoom after reload to ensure it sticks
                    await page.evaluate("document.body.style.zoom = '0.5'")
                    await page.evaluate("document.documentElement.style.zoom = '0.5'")
                    print("✓ 50% zoom confirmed - will maintain this ratio throughout")
                    
                except Exception as zoom_e:
                    print(f"⚠ Failed to adjust zoom: {zoom_e}")

            # Wait for menu to fully expand
            await page.wait_for_timeout(300)

            # Now search for '市场需求协同' after menu expansion
            print("\n=== Step 2: Searching for '市场需求协同' menu after expansion ===")
            market_demand_menu = None

            # Method 1: Try the precise selector provided by user
            print("Method 1: Using precise selector: div[title='市场需求协同'] div:nth-child(1)")
            try:
                market_demand_menu = await page.query_selector("div[title='市场需求协同'] div:nth-child(1)")
                if market_demand_menu:
                    print("✓ Found '市场需求协同' using precise selector")
                    # Get the text to verify
                    text = await market_demand_menu.inner_text()
                    print(f"  Menu text: '{text[:50]}...'")
                else:
                    print("⚠ Precise selector not found")
            except Exception as e:
                print(f"⚠ Precise selector search failed: {e}")

            # Method 1.5: Try XPath if precise selector not found
            if not market_demand_menu:
                print("\nMethod 1.5: Using XPath: /html/body/div[1]/div[2]/div[3]/div/ul[2]/li[2]")
                try:
                    market_demand_menu = await page.query_selector("/html/body/div[1]/div[2]/div[3]/div/ul[2]/li[2]")
                    if market_demand_menu:
                        print("✓ Found '市场需求协同' using XPath")
                        # Get the text to verify
                        text = await market_demand_menu.inner_text()
                        print(f"  Menu text: '{text[:50]}...'")
                    else:
                        print("⚠ XPath not found")
                except Exception as e:
                    print(f"⚠ XPath search failed: {str(e)}")

            # Method 2: If not found, try generic search
            if not market_demand_menu:
                print("\nMethod 2: Trying generic element search...")
                menu_items = await page.query_selector_all('a, .menu-item, [class*="menu-item"], [class*="nav"], span, div')

                for item in menu_items:
                    try:
                        text = await item.inner_text()
                        if text and ('市场需求协同' in text or ('市场' in text and '协同' in text)):
                            print(f"✓ Found '市场需求协同' menu: '{text[:50]}...'")
                            market_demand_menu = item
                            break
                    except:
                        continue

            # If still not found, try alternative navigation approaches
            if not market_demand_menu:
                print("⚠ '市场需求协同' not found, trying fallback navigation...")
                try:
                    # Try multiple clicks on navigation button
                    for i in range(3):
                        nav_button = await page.query_selector("li[id='topNavNext'] i[class='vportal vp-arrow-right-serif']")
                        if nav_button:
                            print(f"Clicking navigation button again (attempt {i+1})...")
                            await nav_button.click()
                            await page.wait_for_timeout(300)
                        else:
                            break

                    # Re-search after multiple clicks
                    print("\n=== Step 3: Re-searching after fallback navigation ===")
                    await page.wait_for_timeout(300)
                    menu_items = await page.query_selector_all('a, .menu-item, [class*="menu-item"], [class*="nav"], span, div')

                    for item in menu_items:
                        try:
                            text = await item.inner_text()
                            if text and ('市场需求协同' in text or ('市场' in text and '协同' in text)):
                                print(f"✓ Found '市场需求协同' after fallback: '{text[:50]}...'")
                                market_demand_menu = item
                                break
                        except:
                            continue
                except Exception as e:
                    print(f"⚠ Fallback navigation failed: {e}")

            # Wait for submenu to appear
            await page.wait_for_timeout(300)

            # Click on '市场需求协同' to activate it
            if market_demand_menu:
                print("\n=== Clicking on '市场需求协同' to activate ===")
                try:
                    await market_demand_menu.click()
                    print("✓ Clicked on '市场需求协同'")
                    await page.wait_for_timeout(300)
                    print("✓ Menu activated")

                    # Take screenshot after click
                    # await page.screenshot(path='after_click_menu.png')
                    # print("📸 Screenshot saved: after_click_menu.png")

                except Exception as e:
                    print(f"⚠ Failed to click menu: {e}")
                    # Try alternative click method
                    try:
                        await page.evaluate('(el) => el.click()', market_demand_menu)
                        print("✓ Clicked via JavaScript")
                        await page.wait_for_timeout(1500)
                    except Exception as e2:
                        print(f"⚠ Alternative click also failed: {e2}")
            else:
                print("⚠ Could not find '市场需求协同' menu to click")

            # Navigate to submenu efficiently based on order type
            print("\n=== Navigating to Submenu ===")

            # Check if this is a change order
            # 检查取消标志
            if cancel_flag and cancel_flag():
                print("⚠ 任务已取消，停止爬虫")
                await browser.close()
                return None

            if is_change_order(order_number):
                print(f"\n🔄 检测到变更订单号: {order_number}")
                print("📍 将导航到变更订单报表页面")
                print("   路径: 市场需求协同 → 市场生产类报表 → 市场生产需求单变更报表")
            else:
                print(f"\n📋 检测到普通订单号: {order_number}")
                print("📍 将导航到普通订单报表页面")
                print("   路径: 市场需求协同 → 市场生产类报表 → 市场生产需求单报表")

            print("\nStep 1: Hovering over '市场需求协同'...")
            if market_demand_menu:
                try:
                    await market_demand_menu.hover()
                    print("✓ Hovered on '市场需求协同'")
                    await page.wait_for_timeout(300)  # Brief wait for submenu
                except Exception as e:
                    print(f"⚠ Hover failed: {e}")

            # Navigate based on order type
            if is_change_order(order_number):
                # Change order path: 市场需求协同 → 市场生产类报表 → 市场生产需求单变更报表

                # Step 2: Look for "市场生产类报表" submenu item
                print("\nStep 2: Looking for '市场生产类报表'...")
                try:
                    # Try the user-provided XPath first using evaluate
                    xpath_result = await page.evaluate("""
                        () => {
                            const result = document.evaluate(
                                "/html/body/div[1]/div[2]/div[3]/div/ul[1]/li[17]/div[2]/ul/li[4]",
                                document,
                                null,
                                XPathResult.FIRST_ORDERED_NODE_TYPE,
                                null
                            );
                            return result.singleNodeValue;
                        }
                    """)
                    
                    if xpath_result:
                        print("✓ Found '市场生产类报表' using user-provided XPath")
                        # Simulate mouse hover
                        await page.evaluate("""
                            (element) => {
                                const event = new MouseEvent('mouseover', {
                                    view: window,
                                    bubbles: true,
                                    cancelable: true
                                });
                                element.dispatchEvent(event);
                            }
                        """, xpath_result)
                        print("✓ Simulated mouse hover on '市场生产类报表'")
                    else:
                        # Fallback to text selector if XPath not found
                        print("⚠ User-provided XPath not found, trying text selector...")
                        production_report_menu = await page.query_selector('text=市场生产类报表')
                        if production_report_menu:
                            print("✓ Found '市场生产类报表' using text selector")
                            # Simulate mouse hover
                            await production_report_menu.hover()
                            print("✓ Hovered on '市场生产类报表'")
                        else:
                            print("⚠ '市场生产类报表' not found with any method")
                except Exception as e:
                    print(f"⚠ Error finding '市场生产类报表': {e}")

                # Step 3: Look for "市场生产需求单变更报表" and click it
                print("\nStep 3: Looking for '市场生产需求单变更报表'...")
                try:
                    target_menu = await page.query_selector('text=市场生产需求单变更报表')
                    if target_menu:
                        print("✓ Found '市场生产需求单变更报表', clicking...")
                        await target_menu.click(timeout=5000)
                        print("✅ Successfully navigated to 变更报表页面!")
                        await page.wait_for_timeout(500)  # Brief wait for page load
                    else:
                        print("'市场生产需求单变更报表' not found directly, searching...")
                        # Search for it in all elements
                        all_elements = await page.query_selector_all('a, span, div, li, .menu-item, .submenu-item')
                        print(f"Searching through {len(all_elements)} elements...")
                        found = False
                        for el in all_elements:
                            try:
                                text = await el.inner_text()
                                if text and ('市场生产需求单变更报表' in text or ('变更报表' in text and '需求单' in text)):
                                    print(f"✓ Found '市场生产需求单变更报表' in element: {text[:30]}...")
                                    await el.click(timeout=5000)
                                    print("✅ Successfully navigated to 变更报表页面!")
                                    found = True
                                    break
                            except:
                                continue

                        if not found:
                            print("⚠ Could not find '市场生产需求单变更报表' in any element")
                except Exception as e:
                    print(f"⚠ Error navigating to 变更报表: {e}")

            else:
                # Regular order path: 市场需求协同 → 市场生产类报表 → 市场生产需求单报表

                # Step 2: Look for "市场生产类报表" submenu item first
                print("\nStep 2: Looking for '市场生产类报表'...")
                try:
                    # Try the user-provided XPath first using evaluate
                    xpath_result = await page.evaluate("""
                        () => {
                            const result = document.evaluate(
                                "/html/body/div[1]/div[2]/div[3]/div/ul[1]/li[17]/div[2]/ul/li[4]",
                                document,
                                null,
                                XPathResult.FIRST_ORDERED_NODE_TYPE,
                                null
                            );
                            return result.singleNodeValue;
                        }
                    """)
                    
                    if xpath_result:
                        print("✓ Found '市场生产类报表' using user-provided XPath")
                        # Simulate mouse hover
                        await page.evaluate("""
                            (element) => {
                                const event = new MouseEvent('mouseover', {
                                    view: window,
                                    bubbles: true,
                                    cancelable: true
                                });
                                element.dispatchEvent(event);
                            }
                        """, xpath_result)
                        print("✓ Simulated mouse hover on '市场生产类报表'")
                    else:
                        # Fallback to text selector if XPath not found
                        print("⚠ User-provided XPath not found, trying text selector...")
                        production_report_menu = await page.query_selector('text=市场生产类报表')
                        if production_report_menu:
                            print("✓ Found '市场生产类报表' using text selector")
                            # Simulate mouse hover
                            await production_report_menu.hover()
                            print("✓ Hovered on '市场生产类报表'")
                        else:
                            print("⚠ '市场生产类报表' not found with any method")
                except Exception as e:
                    print(f"⚠ Error finding '市场生产类报表': {e}")

                # Step 3: Look for "市场生产需求单报表" and click it
                print("\nStep 3: Looking for '市场生产需求单报表'...")
                try:
                    target_menu = await page.query_selector('text=市场生产需求单报表')
                    if target_menu:
                        print("✓ Found '市场生产需求单报表', clicking...")
                        await target_menu.click(timeout=5000)
                        print("✅ Successfully navigated to 普通报表页面!")
                        await page.wait_for_timeout(500)  # Brief wait for page load
                    else:
                        print("'市场需求单报表' not found directly, searching...")
                        # Search for it in all elements
                        all_elements = await page.query_selector_all('a, span, div, li, .menu-item, .submenu-item')
                        print(f"Searching through {len(all_elements)} elements...")
                        found = False
                        for el in all_elements:
                            try:
                                text = await el.inner_text()
                                if text and '市场需求单报表' in text:
                                    print(f"✓ Found '市场需求单报表' in element: {text[:30]}...")
                                    await el.click(timeout=5000)
                                    print("✅ Successfully navigated to 普通报表页面!")
                                    found = True
                                    break
                            except:
                                continue

                        if not found:
                            print("⚠ Could not find '市场需求单报表' in any element")
                except Exception as e:
                    print(f"⚠ Error navigating to 普通报表: {e}")

            # Continue with iframe and input processing
            print("\n=== Step 5: Processing input fields and extracting data ===")

            # =====================================================================
            # NESTED IFRAME HIERARCHY HANDLING
            # =====================================================================
            # The input_field element is located in a nested iframe structure:
            #   Page -> mainIframe -> data-iframe -> input_field
            # 
            # This code performs the following steps:
            # 1. Identify and access mainIframe from the main page
            # 2. Search for nested data-iframe within mainIframe's content
            # 3. Access input_field within the data-iframe
            # 
            # Variables:
            #   - mainIframe_frame: Content frame of the main iframe
            #   - data_iframe_frame: Content frame of the nested data-iframe (if found)
            #   - frame: The final frame to use for element queries (points to data-iframe or mainIframe)
            # =====================================================================
            
            # Get iframe with enhanced detection for nested iframe structure
            # Structure: mainIframe -> data-iframe -> input_field
            print("\n=== Step 1: Getting nested iframe content ===")
            frame = None
            mainIframe_frame = None
            data_iframe_frame = None
            frame_source = "main page"

            # Method 1: Find mainIframe first, then look for data-iframe in its content
            print("Method 1: Finding mainIframe and checking for nested data-iframe...")

            def contains_main_content_keywords(attr_value):
                """Check if attribute value contains 'main' or 'content' keywords"""
                if not attr_value:
                    return False, ""
                attr_lower = attr_value.lower()
                if 'main' in attr_lower:
                    return True, f"contains 'main'"
                elif 'content' in attr_lower:
                    return True, f"contains 'content'"
                return False, ""

            try:
                print("  Step 1: Getting all iframes from main page...")
                all_iframes = await page.query_selector_all('iframe')
                print(f"  Found {len(all_iframes)} iframes on main page")

                if not all_iframes:
                    print("  ⚠ No iframes found on page")
                else:
                    print("  Step 2: Identifying mainIframe...")
                    mainIframe = None
                    for idx, iframe in enumerate(all_iframes):
                        # Parallel attribute retrieval for efficiency
                        attrs = await asyncio.gather(
                            iframe.get_attribute('id'),
                            iframe.get_attribute('class'),
                            iframe.get_attribute('name'),
                            iframe.get_attribute('data-iframe'),
                            iframe.get_attribute('src'),
                            iframe.bounding_box(),
                            return_exceptions=True
                        )

                        id_attr, class_attr, name_attr, data_attr, src_attr, bbox_result = attrs

                        # Safely handle bounding box
                        bbox = bbox_result if not isinstance(bbox_result, Exception) else None
                        is_visible = bbox and bbox.get('width', 0) > 0 and bbox.get('height', 0) > 0 if bbox else False
                        width = bbox.get('width', 0) if bbox else 0

                        # Identify mainIframe using keyword matching
                        is_main = False
                        reason = ""

                        # Check attributes in priority order
                        for attr_name, attr_value in [('id', id_attr), ('class', class_attr), ('name', name_attr)]:
                            if not is_main and attr_value:
                                matches, match_reason = contains_main_content_keywords(attr_value)
                                if matches:
                                    is_main = True
                                    reason = f"{attr_name} {match_reason}: '{attr_value}'"
                                    break

                        # Fallback: check size if no attribute match
                        if not is_main and width > 1000 and is_visible:
                            is_main = True
                            reason = f"large size: {int(width)}x{int(bbox['height'])}"

                        if is_main:
                            mainIframe = iframe
                            mainIframe = {
                                'index': idx + 1,
                                'id': id_attr,
                                'class': class_attr,
                                'name': name_attr,
                                'data-iframe': data_attr,
                                'src': src_attr,
                                'bbox': bbox,
                                'reason': reason
                            }
                            print(f"  ✓ Found mainIframe at index {idx+1}: {reason}")
                            break

                    # Process mainIframe if found
                    if not mainIframe:
                        print("  ⚠ Could not identify mainIframe")
                    else:
                        print("  Step 3: Getting content frame from mainIframe...")
                        print(f"  DEBUG: mainIframe type: {type(mainIframe)}")
                        print(f"  DEBUG: mainIframe content: {mainIframe}")
                        
                        # Check if mainIframe is a dict (which means we need to get the actual frame)
                        if isinstance(mainIframe, dict):
                            print("  ⚠ mainIframe is a dict, need to get actual frame element")
                            # Get the actual iframe element from the page using stored array
                            iframe_index = mainIframe.get('index', 1) - 1  # Convert to 0-based index
                            if iframe_index < len(all_iframes):
                                actual_iframe = all_iframes[iframe_index]
                                print(f"  ✓ Got actual iframe element at index {iframe_index}")
                                mainIframe_frame = await actual_iframe.content_frame()
                                print(f"  ✓ Successfully obtained mainIframe content frame: {type(mainIframe_frame)}")
                            else:
                                print(f"  ⚠ Could not get iframe at index {iframe_index}")
                                mainIframe_frame = None
                        else:
                            # Original logic for Frame objects
                            mainIframe_frame = await mainIframe.content_frame()
                            print(f"  ✓ Successfully obtained mainIframe content frame: {type(mainIframe_frame)}")

                if not mainIframe_frame:
                    print("  ⚠ Could not get content frame from mainIframe")
                else:
                    print("  ✓ Successfully got mainIframe content frame")
                    print("  Step 4: Looking for nested data-iframe in mainIframe content...")

                    try:
                        # First, check for data-iframe attributes on elements
                        data_iframe_elements = await mainIframe_frame.query_selector_all('[data-iframe]')

                        if data_iframe_elements:
                            print(f"  ✓ Found {len(data_iframe_elements)} elements with data-iframe")

                            # Analyze each element
                            for j, elem in enumerate(data_iframe_elements):
                                elem_attrs = await asyncio.gather(
                                    elem.get_attribute('data-iframe'),
                                    elem.get_attribute('id'),
                                    elem.get_attribute('class'),
                                    return_exceptions=True
                                )

                                elem_data_attr = elem_attrs[0] if not isinstance(elem_attrs[0], Exception) else None
                                elem_id = elem_attrs[1] if not isinstance(elem_attrs[1], Exception) else None
                                elem_class = elem_attrs[2] if not isinstance(elem_attrs[2], Exception) else None

                                print(f"    [{j+1}] data-iframe='{elem_data_attr}', id='{elem_id}', class='{elem_class}'")

                                # Identify main content element
                                if elem_data_attr:
                                    matches, _ = contains_main_content_keywords(elem_data_attr)
                                    if matches:
                                        print(f"    ✓ This appears to be the main content element")
                                        frame_source = f"main_iframe content -> element with data-iframe='{elem_data_attr}'"
                                        break
                        else:
                            print("  ⚠ No elements with data-iframe found in main_iframe content")
                            
                            # Additional check: Look for nested iframes within the mainIframe content
                            print("  Step 5: Checking for nested iframes (data-iframe) in mainIframe content...")
                            nested_iframes = await mainIframe_frame.query_selector_all('iframe')
                            if nested_iframes:
                                print(f"  ✓ Found {len(nested_iframes)} nested iframes in mainIframe content")
                                for idx, nested_iframe in enumerate(nested_iframes):
                                    try:
                                        # Get iframe attributes for debugging
                                        iframe_attrs = await asyncio.gather(
                                            nested_iframe.get_attribute('id'),
                                            nested_iframe.get_attribute('class'),
                                            nested_iframe.get_attribute('name'),
                                            nested_iframe.get_attribute('src'),
                                            nested_iframe.get_attribute('data-iframe'),
                                            return_exceptions=True
                                        )
                                        iframe_id = iframe_attrs[0] if not isinstance(iframe_attrs[0], Exception) else None
                                        iframe_class = iframe_attrs[1] if not isinstance(iframe_attrs[1], Exception) else None
                                        iframe_name = iframe_attrs[2] if not isinstance(iframe_attrs[2], Exception) else None
                                        iframe_src = iframe_attrs[3] if not isinstance(iframe_attrs[3], Exception) else None
                                        iframe_data_attr = iframe_attrs[4] if not isinstance(iframe_attrs[4], Exception) else None
                                        
                                        src_display = iframe_src[:50] + '...' if iframe_src and len(iframe_src) > 50 else iframe_src
                                        print(f"    Nested iframe[{idx+1}]: id='{iframe_id}', class='{iframe_class}', name='{iframe_name}', data-iframe='{iframe_data_attr}', src='{src_display}'")
                                        
                                        nested_frame = await nested_iframe.content_frame()
                                        if nested_frame:
                                            # Wait for nested frame to load with retry logic
                                            print(f"    ⏳ Waiting for nested iframe[{idx+1}] to load...")
                                            try:
                                                await nested_frame.wait_for_load_state('domcontentloaded', timeout=10000)
                                                print(f"    ✓ Nested iframe[{idx+1}] DOM loaded")
                                                
                                                # Wait and retry if content is too short (not fully loaded)
                                                html_content = ""
                                                for retry in range(5):  # Up to 5 retries
                                                    await asyncio.sleep(2)  # Wait 2 seconds between retries
                                                    html_content = await nested_frame.content()
                                                    print(f"    📄 Nested iframe[{idx+1}] HTML length: {len(html_content)} characters (attempt {retry+1})")
                                                    
                                                    # If content is substantial, proceed
                                                    if len(html_content) > 50000:  # Expect at least 50KB for full content
                                                        print(f"    ✓ Content appears fully loaded")
                                                        break
                                                    elif retry < 4:
                                                        print(f"    ⏳ Content seems incomplete, waiting more...")
                                                
                                                # Test if this nested frame has input fields
                                                test_inputs = await nested_frame.query_selector_all('input[type="text"], input[type="search"], input')
                                                print(f"    🔍 Found {len(test_inputs)} input element(s) in nested iframe[{idx+1}]")
                                                
                                                if test_inputs:
                                                    print(f"  ✓ Found {len(test_inputs)} input field(s) in nested iframe[{idx+1}] - this is the data-iframe")
                                                    print(f"    ✓ Nested iframe structure confirmed: mainIframe -> data-iframe (nested iframe[{idx+1}]) -> input_field")
                                                    data_iframe_frame = nested_frame
                                                    frame = data_iframe_frame
                                                    frame_source = f"data-iframe (nested iframe[{idx+1}] in mainIframe)"
                                                    break
                                                else:
                                                    print(f"  ⚠ No input fields found in nested iframe[{idx+1}]")
                                                    # Show all elements for debugging
                                                    all_elements = await nested_frame.query_selector_all('*')
                                                    print(f"    📊 Total elements in nested iframe[{idx+1}]: {len(all_elements)}")
                                                    # Check for common element types
                                                    buttons = await nested_frame.query_selector_all('button')
                                                    divs = await nested_frame.query_selector_all('div')
                                                    spans = await nested_frame.query_selector_all('span')
                                                    print(f"    📊 Element breakdown: {len(buttons)} buttons, {len(divs)} divs, {len(spans)} spans")
                                            except Exception as load_e:
                                                print(f"  ⚠ Error waiting for nested iframe[{idx+1}] to load: {load_e}")
                                                # Even if load fails, try to check for input fields
                                                test_inputs = await nested_frame.query_selector_all('input')
                                                if test_inputs:
                                                    print(f"  ✓ Despite load error, found {len(test_inputs)} input(s) in nested iframe[{idx+1}]")
                                                    data_iframe_frame = nested_frame
                                                    frame = data_iframe_frame
                                                    frame_source = f"data-iframe (nested iframe[{idx+1}] in mainIframe)"
                                                    break
                                        else:
                                            print(f"  ⚠ Could not get content frame from nested iframe[{idx+1}]")
                                    except Exception as nested_e:
                                        print(f"  ⚠ Error accessing nested iframe[{idx+1}]: {nested_e}")
                                        continue
                                        
                                # If no suitable data-iframe found, fallback to mainIframe content
                                if not data_iframe_frame:
                                    print("  ⚠ No suitable data-iframe found among nested iframes, using mainIframe content as fallback")
                                    frame = mainIframe_frame
                                    frame_source = f"mainIframe content frame (index {mainIframe['index']})"
                            else:
                                print("  ⚠ No nested iframes found in mainIframe content, using mainIframe content as fallback")
                                frame = mainIframe_frame
                                frame_source = f"mainIframe content frame (index {mainIframe['index']})"

                        # Final frame selection summary
                        if data_iframe_frame:
                            print(f"  ✅ Final frame selection: Using data-iframe (nested in mainIframe)")
                            print(f"      Frame hierarchy: mainIframe -> data-iframe -> input_field")
                        elif mainIframe_frame:
                            print(f"  ⚠ Final frame selection: Using mainIframe content (no data-iframe found)")
                            print(f"      Frame hierarchy: mainIframe -> input_field")

                    except Exception as content_e:
                        print(f"  ⚠ Error checking data-iframe in content: {content_e}")
                        print("  ✓ Using main_iframe content frame (without data-iframe check)")
                        frame_source = f"main_iframe content frame (index {mainIframe['index']})"

            except Exception as e:
                print(f"  ⚠ Error in main_iframe detection: {e}")
                frame = None
                frame_source = "main page"

            # Method 2: Check for nested iframes (support for multiple levels)
            if not frame:
                print("\nMethod 2: Checking for nested iframes...")
                try:
                    # Look for iframe that contains another iframe
                    outer_iframes = await page.query_selector_all('iframe')
                    for outer_iframe in outer_iframes:
                        outer_frame = await outer_iframe.content_frame()
                        if outer_frame:
                            try:
                                # Check if this outer frame contains another iframe
                                inner_iframes = await outer_frame.query_selector_all('iframe')
                                if inner_iframes:
                                    print(f"  Found nested iframe with {len(inner_iframes)} child iframes")

                                    # Try the first child iframe
                                    for j, inner_iframe in enumerate(inner_iframes):
                                        inner_frame = await inner_iframe.content_frame()
                                        if inner_frame:
                                            try:
                                                await inner_frame.wait_for_load_state('domcontentloaded', timeout=2000)
                                                test_input = await inner_frame.query_selector('input[type="text"], input[type="search"], input')
                                                if test_input:
                                                    print(f"  ✓ Found input field in nested iframe[{j+1}]")
                                                    frame = inner_frame
                                                    frame_source = f"nested iframe[{j+1}]"
                                                    break
                                            except Exception as nested_e:
                                                print(f"  ⚠ Nested iframe[{j+1}] not accessible: {nested_e}")
                                        if frame:
                                            break
                                if frame:
                                    break
                            except Exception as nested_e:
                                print(f"  ⚠ Error checking nested iframes: {nested_e}")
                        if frame:
                            break
                except Exception as e:
                    print(f"  ⚠ Error in nested iframe check: {e}")

            # Final result
            if frame:
                print(f"\n✓ Successfully switched to iframe: {frame_source}")
            else:
                print("\n⚠ Failed to get iframe content frame")
                print("⚠ Will try to input without iframe (on main page)...")

            # Step 2: Look for input field
            print("\n=== Step 2: Looking for input field ===")

            input_selectors = [
                "input[type='text']",
                "input[type='search']",
                "input[placeholder*='流水号']",
                "input[placeholder*='订单号']",
                "input",
                "textarea"
            ]

            input_field = None
            found_selector = None
            found_in_frame = None

            print(f"  Searching in: {frame_source if frame else 'main page'}")
            print(f"  Frame hierarchy: {'mainIframe -> data-iframe -> input_field' if data_iframe_frame else 'mainIframe -> input_field' if mainIframe_frame else 'main page -> input_field'}")
            print(f"  Available selectors: {len(input_selectors)}")

            for selector in input_selectors:
                try:
                    print(f"  Trying selector: '{selector}'...")
                    if frame:
                        # Searching in the nested frame (data-iframe if found, otherwise mainIframe)
                        frame_type = "data-iframe" if data_iframe_frame else "mainIframe"
                        print(f"    Searching in {frame_type}...")
                        input_field = await frame.query_selector(selector)
                        if input_field:
                            found_in_frame = True
                            print(f"    ✓ Found in {frame_type}")
                    if not input_field:
                        print(f"    Searching in main page (fallback)...")
                        input_field = await page.query_selector(selector)
                        if input_field:
                            found_in_frame = False
                            print(f"    ✓ Found in main page")

                    if input_field:
                        # Get more info about the input field
                        try:
                            tag_name = await input_field.evaluate('el => el.tagName')
                            input_type = await input_field.get_attribute('type') or 'N/A'
                            placeholder = await input_field.get_attribute('placeholder') or 'N/A'
                            id_attr = await input_field.get_attribute('id') or 'N/A'
                            class_attr = await input_field.get_attribute('class') or 'N/A'
                            is_visible = await input_field.is_visible()
                            bbox = await input_field.bounding_box()

                            print(f"    ✓ Found input field!")
                            print(f"       Selector: '{selector}'")
                            print(f"       Tag: {tag_name}")
                            print(f"       Type: {input_type}")
                            print(f"       Placeholder: {placeholder}")
                            print(f"       ID: {id_attr}")
                            print(f"       Class: {class_attr}")
                            print(f"       Visible: {is_visible}")
                            if bbox:
                                print(f"       Position: ({int(bbox['x'])}, {int(bbox['y'])}) Size: {int(bbox['width'])}x{int(bbox['height'])}")
                            # Display frame hierarchy
                            if found_in_frame:
                                if data_iframe_frame:
                                    print(f"       Found in: data-iframe (nested in mainIframe)")
                                    print(f"       Hierarchy: mainIframe -> data-iframe -> input_field")
                                elif mainIframe_frame:
                                    print(f"       Found in: mainIframe")
                                    print(f"       Hierarchy: mainIframe -> input_field")
                            else:
                                print(f"       Found in: main page")
                                print(f"       Hierarchy: main page -> input_field")

                            found_selector = selector
                            break
                        except Exception as info_e:
                            location = "data-iframe" if data_iframe_frame else "mainIframe" if mainIframe_frame else "main page"
                            print(f"    ✓ Found input field in {location} (could not get details: {info_e})")
                            found_selector = selector
                            break
                except Exception as e:
                    print(f"    ⚠ Error with selector {selector}: {e}")
                    continue

            if input_field:
                hierarchy = "mainIframe -> data-iframe -> input_field" if data_iframe_frame else "mainIframe -> input_field" if mainIframe_frame else "main page -> input_field"
                print(f"\n✅ Final selection: Using selector '{found_selector}'")
                print(f"   Frame hierarchy: {hierarchy}")
                print(f"   Located in: {frame_source}")
            else:
                print(f"\n⚠ No input field found with any selector")
                print(f"   Searched in: {frame_source if frame else 'main page'}")

            # Step 3: Input order number with enhanced error handling
            # Note: Input field is in data-iframe, use frame context to ensure stability
            if input_field and found_selector:
                print(f"\n=== Step 3: Inputting order number '{order_number}' ===")

                # Check if we're in the right frame
                if frame:
                    print("📍 Currently in iframe context")
                    print(f"   Frame type: {'data-iframe' if data_iframe_frame else 'mainIframe'}")
                else:
                    print("📍 Not in iframe context")

                try:
                    # Method 1: Use frame context to fill input directly (more stable than using ElementHandle)
                    if frame:
                        print("  Method 1: Using frame.fill() for stability...")
                        try:
                            # Wait for input field to be present in the frame
                            await frame.wait_for_selector(found_selector, state='attached', timeout=5000)
                            
                            # Fill the input field directly through the frame
                            await frame.fill(found_selector, order_number)
                            await page.wait_for_timeout(500)
                            print(f"✓ Successfully input order number using frame.fill(): {order_number}")
                            
                            # Press Enter to trigger search (no need to find filter button)
                            print("  Pressing Enter to trigger search...")
                            await frame.press(found_selector, 'Enter')
                            await page.wait_for_timeout(1000)
                            print("✓ Enter key pressed successfully")
                            
                        except Exception as frame_e:
                            print(f"  ⚠ Frame.fill() failed: {frame_e}")
                            raise  # Re-raise to try alternative method
                    else:
                        # Fallback: Use page context if no frame
                        print("  Using page.fill() (no frame context)...")
                        await page.fill(found_selector, order_number)
                        await page.wait_for_timeout(500)
                        await page.press(found_selector, 'Enter')
                        await page.wait_for_timeout(1000)
                        print(f"✓ Successfully input order number and pressed Enter: {order_number}")

                except Exception as e:
                    print(f"⚠ Error with direct input method: {e}")
                    print("  Trying alternative: Keyboard input...")
                    try:
                        # Alternative: Use keyboard to type
                        await page.keyboard.press('Tab')  # Focus on input field
                        await page.wait_for_timeout(200)
                        await page.keyboard.type(order_number, delay=50)
                        await page.wait_for_timeout(500)
                        print(f"✓ Successfully typed order number via keyboard: {order_number}")
                        
                        # Press Enter to trigger search
                        print("  Pressing Enter to trigger search...")
                        await page.keyboard.press('Enter')
                        await page.wait_for_timeout(1000)
                        print("✓ Enter key pressed successfully")
                        
                    except Exception as kb_e:
                        print(f"⚠ Keyboard input also failed: {kb_e}")
                        # Last resort: Just press Enter (field might already have focus)
                        try:
                            await page.keyboard.press('Enter')
                            await page.wait_for_timeout(1000)
                            print("✓ Pressed Enter as last resort")
                        except Exception as enter_e:
                            print(f"⚠ Final Enter press failed: {enter_e}")
            else:
                print(f"\n=== Step 3: Skipped (no input field found) ===")
                print("⚠ Cannot input order number - input field not found")

            # Step 4: Wait for search results
            # Note: No need to find filter button - Enter key already triggered the search
            print(f"\n=== Step 4: Waiting for search results ===")
            print("⏳ Waiting for results to load...")
            await page.wait_for_timeout(3000)
            print("✓ Results should be loaded")

            # Get order type
            order_type = get_order_type(order_number)

            # Step 5: Find and click the order number in the search results
            print(f"\n=== Step 5: Finding order '{order_number}' in results ===")
            
            order_clicked = False
            detail_html_saved = False
            
            # Re-acquire the frame (may have changed after search)
            if data_iframe_frame:
                try:
                    # Re-get the nested iframe
                    nested_iframes = await mainIframe_frame.query_selector_all('iframe')
                    for nested_iframe in nested_iframes:
                        iframe_id = await nested_iframe.get_attribute('id')
                        if iframe_id == 'data-iframe':
                            data_iframe_frame = await nested_iframe.content_frame()
                            frame = data_iframe_frame
                            print("✓ Re-acquired data-iframe frame")
                            break
                except Exception as e:
                    print(f"⚠ Error re-acquiring frame: {e}")
            
            # Search for the order number link in the results
            try:
                # Method 1: Look for exact text match in the table
                order_selectors = [
                    f"a:has-text('{order_number}')",
                    f"td:has-text('{order_number}')",
                    f"span:has-text('{order_number}')",
                    f"div:has-text('{order_number}')",
                    f"*:has-text('{order_number}')"
                ]
                
                order_element = None
                target_frame = frame if frame else page
                
                for selector in order_selectors:
                    try:
                        print(f"  Trying selector: {selector}...")
                        elements = await target_frame.query_selector_all(selector)
                        
                        if elements:
                            print(f"    Found {len(elements)} element(s)")
                            
                            # Find the most specific element (preferably a clickable one)
                            for elem in elements:
                                text = await elem.text_content()
                                if text and order_number in text:
                                    # Check if it's clickable (a, button, or has onclick)
                                    tag = await elem.evaluate('el => el.tagName.toLowerCase()')
                                    is_clickable = tag in ['a', 'button'] or await elem.get_attribute('onclick')
                                    
                                    # Prefer shorter text (more specific match)
                                    if is_clickable or tag == 'td':
                                        order_element = elem
                                        print(f"    ✓ Found clickable element: <{tag}> with text: '{text[:50]}...'")
                                        break
                                    elif not order_element:
                                        order_element = elem
                        
                        if order_element:
                            break
                    except Exception as sel_e:
                        print(f"    ⚠ Selector error: {sel_e}")
                        continue
                
                if order_element:
                    print(f"\n=== Step 6: Clicking on order '{order_number}' ===")
                    
                    # Wait for element to be visible
                    try:
                        is_visible = await order_element.is_visible()
                        print(f"  Element visibility: {is_visible}")
                        
                        if not is_visible:
                            print("  Scrolling element into view...")
                            await order_element.scroll_into_view_if_needed(timeout=3000)
                    except Exception as vis_e:
                        print(f"  ⚠ Visibility check error: {vis_e}")
                    
                    # Click the order element
                    try:
                        await order_element.click(timeout=5000)
                        print("✓ Clicked on order element")
                        order_clicked = True
                    except Exception as click_e:
                        print(f"  ⚠ Regular click failed: {click_e}")
                        # Try JavaScript click
                        try:
                            await order_element.evaluate('el => el.click()')
                            print("✓ JavaScript click successful")
                            order_clicked = True
                        except Exception as js_e:
                            print(f"  ⚠ JavaScript click also failed: {js_e}")
                    
                    if order_clicked:
                        # Wait for detail page to load
                        print("\n=== Step 7: Waiting for detail page to load ===")
                        print("⏳ Waiting for page navigation...")
                        await page.wait_for_timeout(3000)
                        
                        # Check for new popup window or iframe
                        try:
                            # Check if a new page/tab opened
                            all_pages = page.context.pages
                            if len(all_pages) > 1:
                                detail_page = all_pages[-1]  # Get the newest page
                                print(f"✓ New page detected, switching to detail page")
                                await detail_page.wait_for_load_state('domcontentloaded', timeout=15000)
                                # Wait more for dynamic content
                                await detail_page.wait_for_timeout(3000)
                            else:
                                detail_page = page
                                print("✓ Detail loaded in same page/iframe")
                            
                            # Take screenshot of detail page
                            await detail_page.screenshot(path=f'{order_type}_{order_number}_detail.png')
                            print(f"✓ Detail screenshot saved as {order_type}_{order_number}_detail.png")
                            
                            # Step 8: Extract and save simplified HTML
                            print("\n=== Step 8: Extracting simplified HTML ===")
                            
                            try:
                                # 使用递归函数提取所有 iframe 内容，确保信息完整（如软件信息）
                                all_raw_content = await extract_all_frames_content(detail_page)
                                
                                # 简化 HTML 内容
                                simplified_html = await simplify_html(all_raw_content, order_number, order_type)
                                
                                # 保存 HTML
                                html_filename = f'{order_type}_{order_number}_detail.html'
                                with open(html_filename, 'w', encoding='utf-8') as f:
                                    f.write(simplified_html)
                                print(f"✓ Simplified HTML saved as {html_filename}")
                                detail_html_saved = True
                                
                            except Exception as html_e:
                                print(f"  ⚠ HTML extraction failed: {html_e}")
                                # Final fallback
                                try:
                                    raw_html = await detail_page.content()
                                    simplified_html = await simplify_html(raw_html, order_number, order_type)
                                    html_filename = f'{order_type}_{order_number}_detail.html'
                                    with open(html_filename, 'w', encoding='utf-8') as f:
                                        f.write(simplified_html)
                                    detail_html_saved = True
                                except:
                                    print("  ⚠ Final fallback also failed")
                            
                        except Exception as detail_e:
                            print(f"⚠ Error extracting detail page: {detail_e}")
                            import traceback
                            traceback.print_exc()
                else:
                    print(f"⚠ Could not find order '{order_number}' in results")
                    
            except Exception as e:
                print(f"⚠ Error finding/clicking order: {e}")
                import traceback
                traceback.print_exc()
            
            # Step 9: Save final results
            print("\n=== Step 9: Saving final results ===")
            
            await page.screenshot(path=f'{order_type}_{order_number}_result.png')
            print(f"✓ Screenshot saved as {order_type}_{order_number}_result.png")

            # Compile order data
            order_data = {
                'order_number': order_number,
                'type': order_type,
                'status': 'query_completed',
                'order_clicked': order_clicked,
                'detail_html_saved': detail_html_saved,
                'result_screenshot': f'{order_type}_{order_number}_result.png'
            }
            
            if detail_html_saved:
                order_data['detail_html'] = f'{order_type}_{order_number}_detail.html'
                order_data['detail_screenshot'] = f'{order_type}_{order_number}_detail.png'

            # Save order data
            json_filename = f'{order_type}_{order_number}_data.json'
            with open(json_filename, 'w', encoding='utf-8') as f:
                json.dump(order_data, f, ensure_ascii=False, indent=2)
            print(f"\n✓ Order data saved to {json_filename}")

            print("\n" + "="*60)
            print(f"{order_type} INFORMATION SUMMARY:")
            print("="*60)
            print(json.dumps(order_data, ensure_ascii=False, indent=2))
            print("="*60)

            # Close browser
            print(f"\n🔄 Closing browser after successful {order_type} data extraction...")
            try:
                await page.close()
                browser_context = page.context
                all_pages = browser_context.pages
                for page_obj in all_pages:
                    if page_obj != page:
                        try:
                            await page_obj.close()
                        except:
                            continue
                await browser_context.close()
                await browser.close()
                print("✓ Browser closed successfully")
            except Exception:
                print(f"⚠ Error closing browser")

            print(f"✅ {order_type} query completed successfully!")
            return order_data

        except Exception as e:
            print(f"Error during crawling: {e}")
            import traceback
            traceback.print_exc()
            return None


def main():
    """Main function to run the crawler from command line"""
    import sys

    if len(sys.argv) < 2:
        print("使用方法: python main.py <订单号>")
        print("示例:")
        print("  python main.py SCXQ202511059         # 查询普通订单")
        print("  python main.py SCXQ202511153-1.0     # 查询变更订单")
        return

    order_number = sys.argv[1]

    # Check if it's a change order
    order_type = get_order_type(order_number)
    if order_type == "变更订单":
        print(f"✓ 检测到变更订单号: {order_number}")
        print("📍 将自动导航到变更订单报表页面")
    else:
        print(f"✓ 检测到普通订单号: {order_number}")
        print("📍 将自动导航到普通订单报表页面")

    login_url = "https://oa.leaguerme.com/"

    print(f"\n{'='*60}")
    print(f"开始查询{order_type}: {order_number}")
    print(f"登录地址: {login_url}")
    print(f"{'='*60}\n")

    # Run the crawler
    order_data = asyncio.run(crawl_order_info(order_number, login_url))

    if order_data:
        print(f"\n✅ {order_type}查询完成!")
        print(f"订单号: {order_number}")
        print(f"类型: {order_type}")
        json_filename = f"{order_type}_{order_number}_data.json"
        print(f"数据文件: {json_filename}")
    else:
        print(f"\n⚠ {order_type}查询失败")
        print(f"请检查订单号是否正确: {order_number}")


# ============================================================
# 外部调用接口 - External API for other modules
# ============================================================

def query_order(order_number: str, login_url: str = "https://oa.leaguerme.com/", 
                 username: str = "lirt", password: str = "Liruitao234897") -> dict:
    """
    查询订单信息的同步接口（供外部文件调用）
    
    Args:
        order_number: 订单号 (如 "SCXQ202511059" 或 "SCXQ202511153-1.0")
        login_url: OA系统登录地址 (默认: "https://oa.leaguerme.com/")
        username: 登录用户名 (默认: "lirt")
        password: 登录密码 (默认: "Liruitao234897")
    
    Returns:
        dict: 订单信息字典，包含以下字段:
            - order_number: 订单号
            - type: 订单类型 ("普通订单" 或 "变更订单")
            - status: 查询状态 ("query_completed" 表示成功)
            - order_clicked: 是否成功点击进入详情页
            - detail_html_saved: 是否保存了详情HTML
            - detail_html: 详情HTML文件名 (如果保存成功)
            - detail_screenshot: 详情页截图文件名 (如果保存成功)
            - result_screenshot: 结果页截图文件名
        
        失败时返回 None
    
    Example:
        >>> from main import query_order
        >>> result = query_order("SCXQ202511059")
        >>> if result:
        ...     print(f"订单类型: {result['type']}")
        ...     print(f"详情文件: {result.get('detail_html', '未保存')}")
    """
    order_type = get_order_type(order_number)
    print(f"\n{'='*60}")
    print(f"开始查询{order_type}: {order_number}")
    print(f"登录地址: {login_url}")
    print(f"{'='*60}\n")
    
    # 运行异步爬虫
    result = asyncio.run(crawl_order_info(order_number, login_url, username, password))
    
    if result:
        print(f"\n✅ {order_type}查询完成!")
    else:
        print(f"\n⚠ {order_type}查询失败")
    
    return result


async def query_order_async(order_number: str, login_url: str = "https://oa.leaguerme.com/",
                            username: str = "lirt", password: str = "Liruitao234897") -> dict:
    """
    查询订单信息的异步接口（供异步代码调用）
    
    Args:
        order_number: 订单号
        login_url: OA系统登录地址
        username: 登录用户名
        password: 登录密码
    
    Returns:
        dict: 订单信息字典，失败时返回 None
    
    Example:
        >>> import asyncio
        >>> from main import query_order_async
        >>> result = asyncio.run(query_order_async("SCXQ202511059"))
    """
    return await crawl_order_info(order_number, login_url, username, password)


def get_order_detail_html(order_number: str) -> str:
    """
    获取已保存的订单详情HTML文件内容
    
    Args:
        order_number: 订单号
    
    Returns:
        str: HTML文件内容，文件不存在则返回 None
    """
    order_type = get_order_type(order_number)
    html_filename = f'{order_type}_{order_number}_detail.html'
    
    if os.path.exists(html_filename):
        with open(html_filename, 'r', encoding='utf-8') as f:
            return f.read()
    return None


def get_order_data(order_number: str) -> dict:
    """
    获取已保存的订单数据JSON
    
    Args:
        order_number: 订单号
    
    Returns:
        dict: 订单数据字典，文件不存在则返回 None
    """
    order_type = get_order_type(order_number)
    json_filename = f'{order_type}_{order_number}_data.json'
    
    if os.path.exists(json_filename):
        with open(json_filename, 'r', encoding='utf-8') as f:
            return json.load(f)
    return None


if __name__ == "__main__":
    result = asyncio.run(query_order_async("SCXQ202511059"))
