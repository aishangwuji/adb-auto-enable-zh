---
covered_paths:
  - "app/src/main/java/com/tpn/adbautoenable/"
  - "app/src/main/assets/web/"
  - "cli/"
last_verified_commit: "2de5c4f89d5252a215555e4b22a68adc7cc6fe0e"
last_verified: "2026-12-14T16:27:00+08:00"
---

# ADB Auto-Enable 业务域全景与系统认知

## 系统定位与核心目标

面向 Android 14+（`minSdk 34`, `targetSdk 35`）免 Root 设备，在开机或手动触发时自动开启无线调试并可选切换至固定 TCP 端口（默认 `5555`），并提供本地 Web 控制台（端口 `9093`）及面向 AI Agent 的配套 CLI。

## 核心入口点与模块边界

### Android 原生端
- `BootReceiver`：监听 `BOOT_COMPLETED` / `LOCKED_BOOT_COMPLETED`，拉起前台服务 `AdbConfigService`。
- `MainActivity`：展示设备当前 Web 访问地址、6 位访问码、重新生成访问码按钮、“开机启动 Web 控制台 / 开机自动切换固定 TCP 端口”开关，以及后台保活引导区（电池优化豁免检测/跳转、厂商后台页面直达与极简操作路径）。
- `VendorPolicy` / `VendorKeepAlive`：按 `Build.MANUFACTURER` / `Build.BRAND` 识别荣耀/华为/小米/vivo/OPPO/三星，提供对应的 `Intent` 组件路由（优先厂商页、不可用时回退应用详情页）及单一数据源的极简引导路径。
- `AdbConfigService`：前台服务，托管 `WebServer`，按顺序执行早期开启 `adb_wifi_enabled`、等待 Wi-Fi、系统稳定等待、mDNS/端口扫描探测及 `tcpip:<targetPort>` 切换（通知栏文案已全量汉化）。
- `WebServer`：基于 NanoHTTPD 的本地 HTTP 服务（端口 `9093`），对外提供静态页面与 `/api/*` 控制端点（含 `/api/keepalive`）。

### Web 控制台前端
- `app/src/main/assets/web/`：`login.html` / `login.js`（访问码登录）、`index.html` / `app.js`（状态展示、配对、权限重试、端口配置、测试与实时日志）、`session.js`（401 自动重载与登出）、`style.css`（浅色/深色主题变量）。
- 汉化原则：前端展示层完成中文映射与界面汉化，保持后端 HTTP API 契约与状态机字段不变，避免前端堆砌冗余解释性注释文本。

### AI Agent 配套 CLI
- `cli/aae.py`：纯 Python 3 标准库实现的命令行工具，封装全部 `/api/*` 端点、基于 `adb` 的设备发现与无线连接复合流程（`ensure-adb`），提供 `--json` 结构化输出、明确退出码与探测超时控制。

## 核心状态机与业务规则

### 端口配置状态机（`portState`）
- `unknown`：尚未运行、或超过 2 分钟未刷新的 `discovering` / 跨重启残留状态。
- `discovering`：开机配置或手动切端口正在探测执行中。
- `discovered`：关闭端口切换（`switchPortEnabled=false`）时仅探测到无线调试端口后的终态。
- `switched`：成功执行 `tcpip:<targetPort>` 且目标端口探测连通。
- `failed`：探测不到端口、切换失败或目标端口未起来。

### 安全与认证边界
- **访问控制**：除 `/api/login` 与登录页静态资源外，所有 `/api/*` 均需有效 `adb_session` Cookie 或 `X-Access-Code` 请求头（6 位数字访问码）。
- **防爆破限流**：单 IP 连续 5 次错码锁定 1 分钟（指数退避至 1 小时）；10 分钟内全局 20 次错码触发全局限流并返回 `429` + `Retry-After`。
- **请求头守卫（`RequestGuard`）**：仅允许 `Host` 为设备当前 IP 或环回地址（`127.0.0.1` / `localhost` / `[::1]`）及端口 `9093`；非 GET/HEAD 请求校验同源 `Origin`/`Referer`；请求体限制 `< 1024` 字节。
- **CLI 安全红线**：访问码不落盘、不写入配置别名文件、不在日志或 JSON 输出中明文回显；所有 `adb` 调用均参数化执行并强制超时。
