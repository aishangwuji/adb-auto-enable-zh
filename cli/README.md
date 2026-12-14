# `aae` — ADB Auto-Enable 配套 CLI（AI Agent 友好）

纯 Python 3 标准库实现，零外部依赖，强制绕过系统代理直连局域网设备，并提供 `--json` 结构化输出与确定性退出码。

## 快速开始

```powershell
# 1. 推荐通过环境变量传递 6 位访问码（避免明文落盘）
$env:AAE_ACCESS_CODE = "123456"

# 2. 扫描已连接的 ADB 设备并探测 9093 服务
python cli/aae.py --json discover

# 3. 保存非敏感设备别名（禁止在配置中存访问码）
python cli/aae.py profile set phone --host 192.168.1.100 --serial DEVICE_SERIAL_01

# 4. 查询设备状态
python cli/aae.py --json --profile phone status

# 5. 一键确保无线 ADB 5555 可达并连接（不可达时自动调用 API 切换并轮询等待）
python cli/aae.py --json --profile phone ensure-adb
```

## 常用子命令

| 命令 | 说明 |
|---|---|
| `discover` | 列出在线 ADB 设备、获取 `wlan0` IP 并探测 `9093` 存活 |
| `status` | 获取设备状态（JSON 内附带 `lastStatusZh` 中文状态摘要） |
| `logs [--tail 80] [--grep 关键字]` | 读取并过滤设备端日志 |
| `pair --pair-port <端口> --pair-code <6位码>` | 提交无线调试配对 |
| `permission retry` | 重新申请 `WRITE_SECURE_SETTINGS` 权限 |
| `port set <端口>` | 保存目标 TCP 端口 |
| `switch [--target-port <端口>] [--wait]` | 触发切端口（`--wait` 轮询至终态） |
| `test [--wait]` | 触发完整开机配置测试 |
| `switchport on\|off` | 开关开机切换端口功能 |
| `webserver on\|off [--yes]` | 开关 Web 控制台 |
| `reset --yes` | 重置配对凭据（不可逆，需 `--yes`） |
| `keepalive <battery\|vendor>` | 在手机端拉起电池优化弹窗或厂商后台保活页 |
| `ensure-adb [--no-switch]` | 探测 ADB 目标端口，不通则自动切端口后再 `adb connect` |
| `profile list\|set\|remove` | 管理非敏感设备别名 |

## AI Agent 调用约定

- **输出格式**：加上 `--json`（或设 `AAE_OUTPUT=json`），统一返回：
  ```json
  {
    "ok": true,
    "command": "status",
    "target": {"host": "192.168.1.100", "apiPort": 9093, "adbPort": 5555},
    "data": {},
    "error": null
  }
  ```
- **退出码**：
  - `0`：成功
  - `2`：参数/输入边界校验失败
  - `3`：认证失败（401）或触发限流（429），**请勿立即重试**
  - `4`：网络不可达 / 超时 / `adb` 未找到
  - `5`：设备执行失败或轮询等待超时
