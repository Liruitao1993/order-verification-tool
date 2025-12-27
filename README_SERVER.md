# 订单审核服务 - 后台服务部署指南

## 概述

`订单审核服务.exe` 是独立的后台服务程序，集成了 FastAPI、Playwright 爬虫引擎，可在任何 Windows 电脑上双击运行，无需安装 Python 和任何依赖。

## 打包方法

### 方法一：使用批处理脚本（推荐）

双击运行 `build_server.bat`，脚本会自动：
1. 检查并安装依赖
2. 安装 Playwright 浏览器
3. 执行打包
4. 复制必要文件

### 方法二：手动打包

```bash
# 1. 安装依赖
pip install fastapi uvicorn playwright[all]

# 2. 安装 Playwright 浏览器
playwright install chromium

# 3. 执行打包
python build_server_exe.py

# 或使用 PyInstaller 直接打包
pyinstaller build_server_exe.spec
```

## 部署方法

### 开发环境

直接运行 Python 脚本：
```bash
python crawler_service.py
```

服务将在 `http://localhost:8000` 启动。

### 生产环境（打包后）

1. **复制文件到目标服务器**
   ```
   将整个 dist 文件夹复制到目标服务器
   ```

2. **首次运行：安装 Playwright 浏览器**
   ```bash
   # 在目标服务器上打开命令行，进入 dist 目录
   cd dist

   # 安装浏览器（需要网络连接）
   playwright install chromium
   ```

   或者，如果目标机器无法联网：
   - 在开发机器上运行 `playwright install chromium`
   - 将浏览器文件复制到目标机器：
     ```
     开发机器: C:\Users\<用户名>\AppData\Local\ms-playwright
     目标机器: C:\Users\<用户名>\AppData\Local\ms-playwright
     ```

3. **启动服务**
   ```bash
   # 双击运行
   订单审核服务.exe

   # 或命令行运行（可以看到日志）
   订单审核服务.exe
   ```

4. **验证服务**
   ```bash
   # 浏览器访问
   http://localhost:8000/health

   # 或使用 curl
   curl http://localhost:8000/health
   ```

## 服务配置

### 修改监听地址和端口

编辑 `crawler_service.py` 的最后一行：
```python
# 默认监听所有网络接口的 8000 端口
uvicorn.run(app, host="0.0.0.0", port=8000)

# 修改为仅监听本地
uvicorn.run(app, host="127.0.0.1", port=8000)

# 修改端口
uvicorn.run(app, host="0.0.0.0", port=8080)
```

重新打包后生效。

### 配置文件

服务会读取同目录下的 `config.ini` 文件（如果客户端需要）。

## API 接口

### 1. 启动爬虫任务

```
POST /crawl/start
Content-Type: application/json

{
  "order_number": "SCXQ202511059",
  "login_url": "http://...",
  "username": "lirt",
  "password": "***"
}

响应：
{
  "task_id": "uuid-string",
  "status": "started",
  "message": "爬虫任务已启动"
}
```

### 2. 查询任务状态

```
GET /crawl/status/{task_id}

响应：
{
  "task_id": "uuid-string",
  "status": "completed",  // running, completed, failed
  "result": {
    "html_content": "...",
    "form_data": {...}
  },
  "message": "任务完成"
}
```

### 3. 健康检查

```
GET /health

响应：
{
  "status": "healthy",
  "timestamp": 1234567890.123
}
```

## 开机自启动

### 方法一：使用任务计划程序

1. 打开"任务计划程序"
2. 创建基本任务
3. 触发器：计算机启动时
4. 操作：启动程序
   - 程序：`C:\path\to\订单审核服务.exe`
   - 起始于：`C:\path\to\dist\`

### 方法二：使用注册表

```bash
# 添加到注册表自启动
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "订单审核服务" /t REG_SZ /d "C:\path\to\dist\订单审核服务.exe"
```

### 方法三：创建 Windows 服务（高级）

使用工具如 [NSSM](https://nssm.cc/) 将 EXE 注册为 Windows 服务：
```bash
nssm install 订单审核服务 "C:\path\to\dist\订单审核服务.exe"
nssm start 订单审核服务
```

## 日志和调试

### 日志位置

服务运行时会在同目录下生成：
- `crawler_service.log` - 服务日志
- 控制台输出 - 实时日志

### 查看日志

```bash
# 实时查看日志（需要 tail 命令或类似工具）
tail -f crawler_service.log

# 或在 Windows PowerShell 中
Get-Content crawler_service.log -Wait
```

### 调试模式

如果遇到问题，可以：

1. 使用控制台模式运行查看详细输出
2. 检查 `crawler_service.log`
3. 使用浏览器访问 `http://localhost:8000/docs` 查看 API 文档
4. 测试健康检查接口 `http://localhost:8000/health`

## 防火墙配置

如果需要从其他机器访问服务：

### Windows 防火墙

```bash
# 添加防火墙规则
netsh advfirewall firewall add rule name="订单审核服务" dir=in action=allow protocol=TCP localport=8000
```

### 或手动添加

1. 打开"Windows Defender 防火墙" -> "允许应用通过防火墙"
2. 点击"更改设置" -> "允许其他应用"
3. 浏览并选择 `订单审核服务.exe`
4. 勾选"专用"和"公用"

## 客户端连接

### 客户端配置

修改客户端 `config.ini` 中的服务器地址：

```ini
[SERVER]
# 本地连接
base_url = http://localhost:8000

# 局域网连接
base_url = http://192.168.1.100:8000

# 公网连接（需要配置路由器端口转发）
base_url = http://your-server-ip:8000
```

### 测试连接

```bash
# 在客户端机器上测试
curl http://server-ip:8000/health
```

## 性能优化

### 1. 调整 Worker 数量

编辑 `crawler_service.py`：
```python
if __name__ == "__main__":
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8000,
        workers=4  # 根据 CPU 核心数调整
    )
```

### 2. 启用 Gzip 压缩

```python
from fastapi.middleware.gzip import GZipMiddleware

app.add_middleware(GZipMiddleware, minimum_size=1000)
```

### 3. 限制并发任务数

在代码中添加信号量或队列控制并发爬虫数量。

## 故障排除

### 问题1：EXE 文件无法启动

**原因**：缺少 VC++ 运行库

**解决方案**：
- 下载安装 [VC++ Redistributable](https://aka.ms/vs/17/release/vc_redist.x64.exe)

### 问题2：Playwright 浏览器无法启动

**原因**：浏览器驱动未安装

**解决方案**：
```bash
playwright install chromium
```

### 问题3：客户端无法连接

**原因**：防火墙阻止或地址配置错误

**解决方案**：
1. 检查服务是否正常启动：访问 `http://localhost:8000/health`
2. 检查防火墙设置
3. 确认客户端配置的服务器地址正确
4. 使用 `ping` 测试网络连通性

### 问题4：爬虫任务失败

**原因**：OA 系统不可访问或登录信息错误

**解决方案**：
1. 检查服务日志
2. 确认 OA 系统地址可访问
3. 验证用户名和密码
4. 查看 API 文档 `http://localhost:8000/docs`

### 问题5：端口被占用

**原因**：8000 端口已被其他程序使用

**解决方案**：
```bash
# 查看端口占用
netstat -ano | findstr :8000

# 修改服务端口或停止占用端口的程序
```

## 安全建议

1. **生产环境部署**
   - 不要将服务暴露到公网，或使用 VPN
   - 使用 HTTPS（需要配置 SSL 证书）
   - 添加 API 认证（JWT Token 或 API Key）

2. **访问控制**
   - 限制允许访问的 IP 地址
   - 配置防火墙规则
   - 使用反向代理（如 Nginx）

3. **日志管理**
   - 定期清理日志文件
   - 设置日志级别（生产环境使用 WARNING 或 ERROR）
   - 敏感信息脱敏

## 更新和维护

### 更新服务

1. 停止旧版本服务
2. 替换 `订单审核服务.exe`
3. 重新启动服务

### 卸载

1. 停止服务
2. 删除 dist 文件夹
3. 删除自启动配置（如果设置了）
4. 删除防火墙规则

## 技术支持

- 查看 API 文档：`http://localhost:8000/docs`
- 服务日志：`crawler_service.log`
- GitHub Issues：（如果代码托管在 GitHub）

## 许可证

内部使用项目
