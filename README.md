# 订单审核工具

本仓库为基于 Streamlit 的订单审核工具，包含爬虫（Playwright）与智普AI集成，用于从 OA 系统抓取订单详情并与生产配置信息进行核查。

## 快速开始（Windows）

1. 创建并激活虚拟环境：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

2. 安装依赖并下载 Playwright 浏览器：

```powershell
pip install -r requirements.txt
python -m playwright install
```

3. 设置环境变量（可选）：

- 推荐将智普AI的 API Key 放入环境变量 `ZHIPU_API_KEY`，应用会默认从该变量读取，且在 UI 中允许覆盖。

在 PowerShell 中：

```powershell
$env:ZHIPU_API_KEY = "your_api_key_here"
```

或者在 Windows 系统环境变量中永久设置。也可以使用 `.env` 文件配合 `python-dotenv`（若你希望自动加载，请自行扩展代码）。

4. 启动应用（推荐使用启动器 `main.py`）：

```powershell
python main.py
```

Streamlit 默认在端口 `8510` 启动，启动后请在终端或浏览器中打开提示的 URL。

## 调试与爬虫

- 在 UI 中点击“抓取订单信息”会以新控制台窗口运行 `run_crawler.py`，Playwright 会打开浏览器窗口进行抓取（脚本包含自动登录尝试与手动回退）。
- 若想单独运行爬虫：

```powershell
python run_crawler.py --order_number SCXQ202511059 --output_file crawler_result_TEST_ORDER_001.json
```

爬虫运行后会在仓库目录生成 `普通订单_*_detail.html`、`*_data.json`、截图等文件。

## 安全与注意事项

- 请不要将真实 API Key 硬编码在代码中。已将示例 Key 移至环境变量读取。
- Playwright 运行时会打开浏览器窗口，请在操作时保持窗口打开直至爬虫完成。

## 建议改进（可选）

- 使用 `.env` 文件并在应用启动时加载（`python-dotenv`）。
- 将 `requirements.txt` 固定版本并加入 `pip-compile` 或 `poetry` 管理。 
- 添加单元测试和 CI 检查（例如 GitHub Actions）。

----

如需我将 `ZHIPU_API_KEY` 从 `.env` 自动加载或帮你添加一个基本的 CI workflow，请告诉我。

<img width="1920" height="1029" alt="5df139881b8b25e1a46d3d5b5e5f6e8d" src="https://github.com/user-attachments/assets/d2387645-b211-4368-870c-2c10b4726ee5" />
