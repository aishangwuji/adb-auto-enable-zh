# HTTP API 参考

应用内置 Web 服务监听设备 `9093` 端口。网页控制台与配套 CLI（[`cli/aae.py`](cli/README.md)）均基于本组接口工作。

示例约定设备地址为 `your-device-ip`，访问码为 `123456`：

```bash
curl -H 'X-Access-Code: 123456' http://your-device-ip:9093/api/status
curl -X POST -H 'X-Access-Code: 123456' http://your-device-ip:9093/api/switch
```

## 认证与限流

除 `POST /api/login` 及登录页静态资源外，所有接口均需通过以下任一方式认证：

1. **请求头携带**：每次请求发送 `X-Access-Code: 123456`
2. **会话 Cookie**：先调用 `POST /api/login`（表单字段 `code`）获取 `adb_session` Cookie（`HttpOnly`、`SameSite=Strict`，有效期 1 年；手机端重置访问码后立即失效）

### 防爆破限流

- 单一来源 IP 连续输错 5 次访问码锁定 1 分钟，后续每次锁定等待时间翻倍，最高 1 小时。
- 10 分钟内全网累计 20 次错误将触发全局锁定，返回 `429` 与 `Retry-After` 响应头（秒）。
- 已持有有效 `adb_session` Cookie 的请求不受未登录错码限流影响。

## 安全守卫校验

| 校验项 | 未通过状态码 |
|---|---|
| `Host` 头必须是设备当前 IP、`127.0.0.1`、`localhost` 或 `[::1]` 搭配端口 `9093` | `403` |
| 非 `GET`/`HEAD` 请求若携带 `Origin` 或 `Referer`，必须与服务端同源 | `403` |
| 请求体大于等于 1024 字节 | `413` |
| `OPTIONS` 或 `/api/` 外非 `GET`/`HEAD` 方法 | `405` |

## 请求与响应格式

- 请求参数采用表单编码（`application/x-www-form-urlencoded`）。
- 成功返回 `{"success":true,"message":"..."}`，错误返回 `{"error":"..."}`。

| HTTP 状态码 | 含义 |
|---|---|
| `200` | 成功（`/api/switch` 与 `/api/permission` 在业务拒绝/已关闭时也会返回 `200` 与 `"success":false`） |
| `400` | 缺少参数或格式非法 |
| `401` | 未提供访问码、访问码错误或会话失效 |
| `403` | `Host` 或 `Origin` 校验拒绝 |
| `404` | `/api/` 下未知路径 |
| `405` | 请求方法不支持 |
| `413` | 请求体过大 |
| `429` | 错误次数过多触发限流，或 3 秒内重复触发配对 |
| `500` | 服务端内部异常（具体堆栈仅记录于设备 `logcat`） |

## 接口列表

| 端点 | 用途 | 表单参数 |
|---|---|---|
| `POST /api/login` | 使用访问码登录并下发 Cookie | `code` |
| `POST /api/logout` | 注销当前会话并清除 Cookie | — |
| `GET /api/status` | 获取设备当前状态与端口状态机 | — |
| `POST /api/pair` | 与本机无线调试配对 | `port`, `code` |
| `POST /api/permission` | 同步重试申请 `WRITE_SECURE_SETTINGS` | — |
| `POST /api/reset` | 清除配对标志与本地 ADB 密钥 | — |
| `POST /api/port` | 仅保存目标 TCP 端口（不触发切换） | `port` |
| `POST /api/switchport` | 开启或关闭开机自动切端口 | `enabled`（`true`/`false`） |
| `POST /api/switch` | 异步发起端口切换 | — |
| `POST /api/test` | 异步触发完整开机配置流程测试 | — |
| `GET /api/logs` | 读取 `logcat -d -s ADBAutoEnable:*` | — |
| `POST /api/webserver` | 保存 Web 服务开关（设 `false` 将延时停止服务） | `enabled`（`true`/`false`） |
| `POST /api/keepalive` | 在手机端拉起电池优化弹窗或厂商后台保活页面 | `action`（`battery` / `vendor`） |

### `GET /api/status` 字段说明

| 字段 | 类型 | 说明 |
|---|---|---|
| `lastStatus` | string | 最近一次开机配置的原始状态字符串 |
| `currentPort` | number | 当前可连通端口（目标端口或最近已知端口），不可达时为 `-1` |
| `isPaired` | boolean | 是否已完成配对 |
| `adb5555Available` | boolean | 当前配置的目标端口是否可连通 |
| `targetPort` | number | 已保存的目标 TCP 端口 |
| `webServerEnabled` | boolean | Web 服务开机启用开关 |
| `switchPortEnabled` | boolean | 开机切换端口开关 |
| `portState` | string | 端口配置状态机：`unknown` / `discovering` / `discovered` / `switched` / `failed` |
| `lastKnownPort` | number | 最近一次探测到的端口（不做实时连通性校验），未知时为 `-1` |
| `secureSettingsGranted` | boolean | 是否持有 `WRITE_SECURE_SETTINGS` 权限 |
| `wirelessDebuggingOn` | boolean | 系统当前无线调试开关状态 |
| `batteryExempt` | boolean | 是否已被系统忽略电池优化 |
| `vendor` | string | 厂商标识（`honor` / `huawei` / `xiaomi` / `vivo` / `oppo` / `samsung` / `generic`） |
| `vendorName` | string | 厂商系统展示名称 |
| `keepAliveButton` | string | 厂商保活跳转按钮文案 |
| `keepAliveGuide` | string | 厂商保活极简操作路径 |
