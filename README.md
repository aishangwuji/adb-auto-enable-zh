<div align="center">

# 🔧 ADB 自动无线调试（adb-auto-enable 二创汉化版）

</div>

**免 Root 自动在每次开机时开启无线 ADB 调试，并切换至指定固定端口（默认 `5555`）！**

Android 14+ 增强了无线 ADB 安全限制，重启或长时间休眠后会关闭无线调试并随机更换端口。本工具可在系统启动后自动拉起无线调试并固定端口，并提供汉化 Web 控制台与面向 AI Agent 的配套命令行工具 [`cli/aae.py`](cli/README.md)。

> [!WARNING]
> 开启固定端口（默认 `5555`）意味着处于同一受信任网络且已通过 RSA 授权的主机可直接通过 ADB 控制设备。**请仅在受信任的局域网环境使用，切勿将设备暴露在公共 Wi-Fi 或不可信网络中。** Web 控制台（`9093` 端口）通过 6 位访问码保护，但基于明文 HTTP 传输。

## 快速开始

### 环境要求

- Android 14 及以上系统（`minSdk 34`）
- 稳定的 Wi-Fi 连接
- `WRITE_SECURE_SETTINGS` 权限：配对后应用会尝试自动申请；部分 OEM ROM 会拦截自授权，可先在开发者选项打开相关安全开关，或通过有线 ADB 手动授权：
  ```bash
  adb shell pm grant com.tpn.adbautoenable android.permission.WRITE_SECURE_SETTINGS
  ```
- 首次开启无线调试时，需在系统弹窗中勾选 **“始终允许在此网络上进行无线调试”**。

### 1. 编译与安装

```bash
./gradlew assembleDebug
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

> [!IMPORTANT]
> 安装后需在手机上**打开一次应用主界面**以启动后台服务（监听 `9093` 端口），主界面会显示登录 Web 控制台与调用 CLI 所需的 **6 位访问码**。

### 2. 初次配对

1. 在电脑浏览器打开 `http://<设备IP>:9093`（或 USB 转发后打开 `http://127.0.0.1:9093`），输入手机端显示的 6 位访问码登录。
2. 在手机上进入 **设置 → 开发者选项 → 无线调试 → 使用配对码配对设备**。
3. 保持配对码弹窗界面，在网页中填入 **配对码** 与 **配对端口** 并点击 **立即配对**。

### 3. 配套 CLI（面向人类与 AI Agent）

本仓库新增纯 Python 3 零依赖 CLI（详见 [cli/README.md](cli/README.md)），支持 `--json` 结构化输出、确定性退出码与探测超时保护：

```powershell
$env:AAE_ACCESS_CODE = "123456"

# 扫描已连接设备并探测 9093 接口
python cli/aae.py --json discover

# 查询状态（含中文摘要字段）
python cli/aae.py --json --host 192.168.1.100 status

# 一键确保无线 ADB 可达并连接（不通时自动通过 API 切换并轮询等待）
python cli/aae.py --json --serial <设备序列号> ensure-adb
```

## 安全设置权限说明

| 情况 | 开机时的行为 |
|---|---|
| 已授予 `WRITE_SECURE_SETTINGS` | 正常在开机时开启无线调试并禁用授权自动过期 |
| 未授予权限，但无线调试已开启 | 跳过开启开关步骤，继续执行端口探测与切换 |
| 未授予权限，且无线调试处于关闭状态 | 立即停止且不重试 |

## 可选：关闭端口切换

若不需要切换到固定 `5555` 端口，仅希望开机保持无线调试开启：
- 可在手机主界面关闭 **“开机自动切换固定 TCP 端口”**，或在网页端关闭 **“开机端口切换”**，或通过 CLI 执行 `python cli/aae.py switchport off`。

## Web 界面与 HTTP API

Web 服务运行在 `9093` 端口，全部接口均需在请求头携带 `X-Access-Code` 或先通过 `POST /api/login` 获取会话 Cookie。连续 5 次输错访问码将触发阶梯式限流锁定（`429`）。完整接口文档见 [API.md](API.md)。

- 仅允许使用设备局域网 IP 或 `127.0.0.1` / `localhost` 访问，禁止通过域名或反向代理访问。
- 右上角按钮支持在 **自动 / 浅色 / 深色** 主题间切换。

## 排障指令

```bash
# 查看设备端日志
adb logcat "adbd:V ADBAutoEnable:V *:S"

# 检查后台前台服务是否运行
adb shell dumpsys activity services | grep AdbConfigService
```

## 原作者致谢

- 上游项目：[mouldybread/adb-auto-enable](https://github.com/mouldybread/adb-auto-enable)
- 内嵌服务与协议库：[NanoHTTPD](https://github.com/NanoHttpd/nanohttpd)、[libadb-android](https://github.com/MuntashirAkon/libadb-android)
