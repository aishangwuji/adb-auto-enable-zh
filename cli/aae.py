#!/usr/bin/env python3
"""ADB Auto-Enable 配套命令行工具（面向人类运维与 AI Agent）。

设计目标：
1. 纯 Python 3 标准库实现，零第三方依赖，兼容 Windows / WSL / Linux / Termux。
2. 所有请求绕过系统代理直连局域网设备，严格遵守服务端 Host / Origin / 超时约束。
3. 提供 `--json` 结构化输出与确定性退出码，方便 AI Agent 稳定解析与编排。
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

CLI_VERSION = "1.0.0"
DEFAULT_API_PORT = 9093
DEFAULT_ADB_PORT = 5555
DEFAULT_HTTP_TIMEOUT = 10.0
DEFAULT_WAIT_TIMEOUT = 60.0
DEFAULT_TEST_TIMEOUT = 90.0
DEFAULT_PROBE_TIMEOUT = 2.0
MAX_POLL_INTERVAL = 3.0

EXIT_OK = 0
EXIT_INTERNAL = 1
EXIT_VALIDATION = 2
EXIT_AUTH_OR_RATE_LIMIT = 3
EXIT_NETWORK = 4
EXIT_DEVICE_FAILURE = 5

_SERIAL_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_PROFILE_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_CODE_RE = re.compile(r"^[0-9]{6}$")
_FORBIDDEN_PROFILE_KEYS = frozenset({"code", "access_code", "password", "token", "cookie", "secret"})

_STATUS_REASON_ZH = {
    "Secure Settings permission unavailable and wireless debugging is off": "缺少安全设置权限且无线调试未开启",
    "port not found": "未找到无线调试端口",
    "could not switch port": "无法切换目标端口",
    "target port not reachable": "目标端口不可达",
    "permission denied": "权限被拒绝",
    "no valid IP address": "无有效 IP 地址",
    "Android turned wireless debugging off": "系统已关闭无线调试",
    "interrupted": "执行被中断",
}


class CliError(Exception):
    """带明确分类与退出码的 CLI 异常。"""

    def __init__(
        self,
        code: str,
        message: str,
        exit_code: int,
        hint: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = exit_code
        self.hint = hint
        self.details = details or {}


@dataclass(frozen=True)
class TargetConfig:
    """经过边界校验的目标设备连接参数。"""

    host: str
    api_port: int = DEFAULT_API_PORT
    adb_port: int = DEFAULT_ADB_PORT
    serial: Optional[str] = None


def validate_host(raw_host: str) -> str:
    """校验目标主机地址，仅允许 IPv4、IPv6 或 localhost。

    Business Rule: 服务端 RequestGuard 仅放行设备本机 IP 或环回主机名，
    其余域名均会被 403 拒绝；同时禁止 URL 特殊字符以防注入。
    """
    if not raw_host or not isinstance(raw_host, str):
        raise CliError("INVALID_HOST", "主机地址不能为空", EXIT_VALIDATION)
    host = raw_host.strip()
    if any(ch in host for ch in ("/", "\\", "?", "#", "@", " ", "\r", "\n", "\t")):
        raise CliError("INVALID_HOST", f"非法主机地址: {host}", EXIT_VALIDATION)
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    if host.lower() == "localhost":
        return "localhost"
    try:
        ip = ipaddress.ip_address(host)
        return str(ip)
    except ValueError as exc:
        raise CliError(
            "INVALID_HOST",
            f"主机地址必须是合法 IP 或 localhost: {raw_host}",
            EXIT_VALIDATION,
            hint="服务端拒绝普通域名，请使用设备局域网 IP 或 127.0.0.1",
        ) from exc


def validate_port(raw_port: Any, label: str = "端口") -> int:
    """校验 TCP 端口号是否在 1..65535 范围内。"""
    try:
        port = int(str(raw_port).strip())
    except (TypeError, ValueError) as exc:
        raise CliError("INVALID_PORT", f"{label}必须是整数: {raw_port}", EXIT_VALIDATION) from exc
    if port < 1 or port > 65535:
        raise CliError("INVALID_PORT", f"{label}超出范围 (1-65535): {port}", EXIT_VALIDATION)
    return port


def validate_six_digit_code(raw_code: Optional[str], label: str = "访问码") -> str:
    """校验 6 位数字访问码或配对码，允许用户输入带空格格式。"""
    if raw_code is None:
        raise CliError(
            "MISSING_CODE",
            f"缺少{label}",
            EXIT_VALIDATION,
            hint="请通过 --code、--code-file 或环境变量 AAE_ACCESS_CODE 提供",
        )
    normalized = re.sub(r"\s+", "", str(raw_code))
    if not _CODE_RE.match(normalized):
        raise CliError("INVALID_CODE", f"{label}必须为 6 位数字", EXIT_VALIDATION)
    return normalized


def validate_serial(raw_serial: str) -> str:
    """校验 ADB 设备序列号格式，防止命令参数异常。"""
    serial = (raw_serial or "").strip()
    if not _SERIAL_RE.match(serial):
        raise CliError("INVALID_SERIAL", f"非法 ADB 序列号: {raw_serial}", EXIT_VALIDATION)
    return serial


def validate_profile_name(raw_name: str) -> str:
    """校验设备别名格式。"""
    name = (raw_name or "").strip()
    if not _PROFILE_RE.match(name):
        raise CliError(
            "INVALID_PROFILE_NAME",
            f"别名仅允许字母、数字、点、下划线与连字符: {raw_name}",
            EXIT_VALIDATION,
        )
    return name


def validate_positive_timeout(raw_val: Any, label: str = "超时时间") -> float:
    """校验正数秒级超时值。"""
    try:
        val = float(raw_val)
    except (TypeError, ValueError) as exc:
        raise CliError("INVALID_TIMEOUT", f"{label}必须是数字: {raw_val}", EXIT_VALIDATION) from exc
    if val <= 0:
        raise CliError("INVALID_TIMEOUT", f"{label}必须大于 0: {val}", EXIT_VALIDATION)
    return val


def default_profile_path() -> Path:
    """返回非敏感设备别名配置文件路径。"""
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else (Path.home() / ".config")
    return base / "adb-auto-enable" / "profiles.json"


def _validate_profile_record(name: str, record: Any) -> Dict[str, Any]:
    """对持久化的设备别名条目做边界 Schema 校验，严禁包含任何凭据字段。"""
    validate_profile_name(name)
    if not isinstance(record, dict):
        raise CliError("INVALID_PROFILE", f"别名 {name} 配置格式无效", EXIT_VALIDATION)
    forbidden = _FORBIDDEN_PROFILE_KEYS.intersection({str(k).lower() for k in record.keys()})
    if forbidden:
        raise CliError(
            "FORBIDDEN_SECRET_IN_PROFILE",
            f"配置文件禁止保存凭据字段: {', '.join(sorted(forbidden))}",
            EXIT_VALIDATION,
            hint="访问码请改用环境变量 AAE_ACCESS_CODE 或 --code-file",
        )
    host = validate_host(str(record.get("host", "")))
    api_port = validate_port(record.get("api_port", DEFAULT_API_PORT), "API 端口")
    adb_port = validate_port(record.get("adb_port", DEFAULT_ADB_PORT), "ADB 端口")
    out: Dict[str, Any] = {"host": host, "api_port": api_port, "adb_port": adb_port}
    serial = record.get("serial")
    if serial is not None and str(serial).strip():
        out["serial"] = validate_serial(str(serial))
    return out


def load_profiles(path: Path) -> Dict[str, Dict[str, Any]]:
    """读取并校验设备别名文件；文件不存在时返回空字典。"""
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CliError("PROFILE_READ_ERROR", f"读取设备别名文件失败: {exc}", EXIT_VALIDATION) from exc
    if not isinstance(raw, dict):
        raise CliError("INVALID_PROFILE_FILE", "别名文件顶层必须为 JSON 对象", EXIT_VALIDATION)
    profiles = raw.get("profiles", raw)
    if not isinstance(profiles, dict):
        raise CliError("INVALID_PROFILE_FILE", "profiles 字段必须为 JSON 对象", EXIT_VALIDATION)
    return {str(k): _validate_profile_record(str(k), v) for k, v in profiles.items()}


def save_profiles(path: Path, profiles: Dict[str, Dict[str, Any]]) -> None:
    """持久化非敏感设备别名配置（Schema version 1）。"""
    validated = {k: _validate_profile_record(k, v) for k, v in profiles.items()}
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": 1, "profiles": validated}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def translate_boot_status_zh(status: str) -> str:
    """将服务端英文 lastStatus 转换为便于阅读的中文摘要。"""
    if not status or status == "Not run yet":
        return "尚未运行"
    progress = {
        "Boot configuration starting...": "正在启动开机配置...",
        "Discovering ADB port...": "正在探测无线调试端口...",
        "mDNS failed, scanning ports...": "mDNS 未发现端口，正在扫描...",
        "Verifying wireless debugging...": "正在校验无线调试状态...",
    }
    if status in progress:
        return progress[status]
    if status == "Success - wireless debugging enabled (port switch off)":
        return "成功 - 无线调试已开启（已关闭端口切换）"
    match = re.match(r"^Switching to port (\d+)\.\.\.$", status)
    if match:
        return f"正在切换至端口 {match.group(1)}..."
    match = re.match(r"^Success - ADB on port (\d+)$", status)
    if match:
        return f"成功 - ADB 已切换至端口 {match.group(1)}"
    match = re.match(r"^Success - ADB at (.+):(\d+)$", status)
    if match:
        return f"成功 - ADB 已运行在 {match.group(1)}:{match.group(2)}"
    match = re.match(r"^Success - port (\d+) is available(?: \(attempt reported: (.+)\))?$", status)
    if match:
        suffix = f"（上次记录: {_STATUS_REASON_ZH.get(match.group(2), match.group(2))}）" if match.group(2) else ""
        return f"成功 - 端口 {match.group(1)} 已可用{suffix}"
    match = re.match(r"^Failed after (\d+) attempts(?: \(last: (.+)\))?$", status)
    if match:
        reason = f"，原因: {_STATUS_REASON_ZH.get(match.group(2), match.group(2))}" if match.group(2) else ""
        return f"失败（已重试 {match.group(1)} 次{reason}）"
    if status.startswith("Failed - "):
        raw_reason = status[len("Failed - "):]
        return f"失败 - {_STATUS_REASON_ZH.get(raw_reason, raw_reason)}"
    return status


class ApiClient:
    """直连设备的 HTTP API 客户端（强制绕过代理并附带超时控制）。"""

    def __init__(self, target: TargetConfig, access_code: str, timeout: float = DEFAULT_HTTP_TIMEOUT) -> None:
        self.target = target
        self._access_code = access_code
        self.timeout = validate_positive_timeout(timeout, "HTTP 超时")
        # Reason: 避免本机 Clash/TUN 或 HTTP_PROXY 环境变量劫持局域网直连请求导致 403/502。
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    @property
    def base_url(self) -> str:
        host_part = f"[{self.target.host}]" if ":" in self.target.host else self.target.host
        return f"http://{host_part}:{self.target.api_port}"

    def request(self, method: str, path: str, form: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        """向设备 HTTP API 发送单个请求并按状态码分类错误。"""
        url = f"{self.base_url}{path}"
        headers = {"X-Access-Code": self._access_code, "Accept": "application/json"}
        data_bytes: Optional[bytes] = None
        if form is not None:
            encoded = urllib.parse.urlencode(form).encode("utf-8")
            if len(encoded) >= 1024:
                raise CliError("PAYLOAD_TOO_LARGE", "请求体超出服务端 1024 字节限制", EXIT_VALIDATION)
            data_bytes = encoded
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        elif method.upper() == "POST":
            data_bytes = b""

        req = urllib.request.Request(url=url, data=data_bytes, headers=headers, method=method.upper())
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                raw_body = resp.read().decode("utf-8", errors="replace")
                return self._parse_json_body(raw_body, path)
        except urllib.error.HTTPError as exc:
            raw_err = exc.read().decode("utf-8", errors="replace")
            parsed_err = self._try_parse_json(raw_err)
            err_msg = parsed_err.get("error") or parsed_err.get("message") or f"HTTP {exc.code}"
            if exc.code == 401:
                raise CliError(
                    "AUTH_FAILED",
                    f"认证失败: {err_msg}",
                    EXIT_AUTH_OR_RATE_LIMIT,
                    hint="请核对手机端显示的新访问码",
                ) from exc
            if exc.code == 429:
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                raise CliError(
                    "RATE_LIMITED",
                    f"触发限流保护: {err_msg}",
                    EXIT_AUTH_OR_RATE_LIMIT,
                    hint=f"请等待 {retry_after} 秒后再重试" if retry_after else "请稍后再试",
                    details={"retryAfterSeconds": int(retry_after)} if retry_after and retry_after.isdigit() else {},
                ) from exc
            if exc.code == 400:
                raise CliError("BAD_REQUEST", f"参数错误: {err_msg}", EXIT_VALIDATION) from exc
            if exc.code == 403:
                raise CliError(
                    "FORBIDDEN",
                    f"请求被安全守卫拒绝: {err_msg}",
                    EXIT_NETWORK,
                    hint="请使用设备真实局域网 IP 或 127.0.0.1（勿走域名或反代）",
                ) from exc
            raise CliError("HTTP_ERROR", f"服务端返回 HTTP {exc.code}: {err_msg}", EXIT_DEVICE_FAILURE) from exc
        except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
            raise CliError(
                "NETWORK_UNREACHABLE",
                f"无法连接设备接口 {self.base_url}{path}: {exc}",
                EXIT_NETWORK,
                hint="请确认设备在线、已打开过 ADB Auto-Enable 且处于同一网段",
            ) from exc

    @staticmethod
    def _try_parse_json(text: str) -> Dict[str, Any]:
        try:
            obj = json.loads(text)
            return obj if isinstance(obj, dict) else {}
        except json.JSONDecodeError:
            return {}

    @staticmethod
    def _parse_json_body(text: str, path: str) -> Dict[str, Any]:
        try:
            obj = json.loads(text)
        except json.JSONDecodeError as exc:
            raise CliError("INVALID_RESPONSE", f"接口 {path} 返回非 JSON 响应", EXIT_DEVICE_FAILURE) from exc
        if not isinstance(obj, dict):
            raise CliError("INVALID_RESPONSE", f"接口 {path} 返回格式非 JSON 对象", EXIT_DEVICE_FAILURE)
        return obj


def tcp_probe(host: str, port: int, timeout: float = DEFAULT_PROBE_TIMEOUT) -> bool:
    """在指定探测时间内检查 TCP 端口是否可连通。"""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def run_adb_command(
    adb_bin: str,
    args: Sequence[str],
    serial: Optional[str] = None,
    timeout: float = DEFAULT_HTTP_TIMEOUT,
) -> Tuple[int, str, str]:
    """以参数化方式执行 adb 命令并强制设置超时。"""
    cmd: List[str] = [adb_bin]
    if serial:
        cmd.extend(["-s", validate_serial(serial)])
    cmd.extend(args)
    try:
        proc = subprocess.run(
            cmd,
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except FileNotFoundError as exc:
        raise CliError("ADB_NOT_FOUND", f"未找到 adb 可执行文件: {adb_bin}", EXIT_NETWORK) from exc
    except subprocess.TimeoutExpired as exc:
        raise CliError("ADB_TIMEOUT", f"adb 命令执行超时 ({timeout}s): {' '.join(args)}", EXIT_NETWORK) from exc


def parse_adb_devices(output: str) -> List[Dict[str, str]]:
    """解析 `adb devices -l` 输出。"""
    devices: List[Dict[str, str]] = []
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("List of devices") or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        item: Dict[str, str] = {"serial": parts[0], "state": parts[1]}
        for token in parts[2:]:
            if ":" in token:
                key, val = token.split(":", 1)
                item[key] = val
        devices.append(item)
    return devices


def extract_wlan0_ip(ip_output: str) -> Optional[str]:
    """从 `ip -4 addr show wlan0` 输出提取 IPv4 地址。"""
    match = re.search(r"\binet\s+(\d{1,3}(?:\.\d{1,3}){3})/\d+", ip_output)
    if not match:
        return None
    return validate_host(match.group(1))


def resolve_ip_from_adb(adb_bin: str, serial: str, timeout: float) -> str:
    """通过已连接的 ADB 通道查询设备当前局域网 wlan0 IP。"""
    code, out, err = run_adb_command(adb_bin, ["shell", "ip -4 addr show wlan0"], serial=serial, timeout=timeout)
    if code != 0:
        raise CliError("ADB_QUERY_FAILED", f"查询设备 IP 失败: {err or out}", EXIT_NETWORK)
    ip = extract_wlan0_ip(out)
    if not ip:
        raise CliError("NO_WLAN_IP", f"设备 {serial} 未获取到 wlan0 IPv4 地址", EXIT_DEVICE_FAILURE)
    return ip


def poll_until_settled(
    client: ApiClient,
    timeout: float,
    expect_switch: bool,
    initial_state: Optional[str] = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    monotonic_fn: Callable[[], float] = time.monotonic,
) -> Dict[str, Any]:
    """轮询 `/api/status` 直到端口配置结束或超时。

    Business Rule:
    1. 异步任务启动存在短暂窗口，若触发前状态本就是 failed/switched，首轮若仍读到旧状态，
       允许短时间（1.5s 内）继续观察一次，避免误判旧状态为本次失败。
    2. 退避间隔从 1.0s 递增至 3.0s，绝不无限死等；认证/限流异常会直接向上抛出，不重试。
    """
    deadline = monotonic_fn() + validate_positive_timeout(timeout, "等待超时")
    started = monotonic_fn()
    interval = 1.0
    sleep_fn(min(0.5, max(0.05, deadline - monotonic_fn())))

    while True:
        status = client.request("GET", "/api/status")
        port_state = str(status.get("portState", "unknown"))
        elapsed = monotonic_fn() - started

        if port_state == "switched":
            return status
        if port_state == "discovered" and not expect_switch:
            return status
        if port_state == "failed":
            # 防止刚触发后台线程、状态尚未写入 discovering 时读到上一轮遗留的 failed
            if initial_state == "failed" and elapsed < 1.5 and monotonic_fn() < deadline:
                pass
            else:
                raise CliError(
                    "OPERATION_FAILED",
                    f"设备操作失败 (portState=failed, lastStatus={status.get('lastStatus', '')})",
                    EXIT_DEVICE_FAILURE,
                    details={"status": status},
                )

        remaining = deadline - monotonic_fn()
        if remaining <= 0:
            raise CliError(
                "WAIT_TIMEOUT",
                f"等待设备完成超时 ({timeout}s)，当前 portState={port_state}",
                EXIT_DEVICE_FAILURE,
                details={"status": status},
            )
        sleep_fn(min(interval, remaining))
        interval = min(MAX_POLL_INTERVAL, interval + 0.5)


def resolve_access_code(args: argparse.Namespace) -> str:
    """按 CLI 参数 -> 文件 -> 环境变量顺序解析 6 位访问码。"""
    if getattr(args, "code", None):
        return validate_six_digit_code(args.code, "访问码")
    if getattr(args, "code_file", None):
        path = Path(args.code_file)
        try:
            content = path.read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise CliError("CODE_FILE_ERROR", f"读取访问码文件失败: {exc}", EXIT_VALIDATION) from exc
        return validate_six_digit_code(content, "访问码")
    env_code = os.environ.get("AAE_ACCESS_CODE") or os.environ.get("AAE_CODE")
    return validate_six_digit_code(env_code, "访问码")


def _first_not_none(*values: Any) -> Any:
    """返回首个非 None 且非空字符串的值，避免整数 0 被当作缺失值吞掉。"""
    for val in values:
        if val is not None and val != "":
            return val
    return None


def resolve_target(args: argparse.Namespace, allow_host_missing: bool = False) -> Optional[TargetConfig]:
    """解析目标主机、端口与 ADB 序列号（支持别名与自动从 ADB 查 IP）。"""
    profile_data: Optional[Dict[str, Any]] = None
    if getattr(args, "profile", None):
        profiles = load_profiles(Path(args.profile_file))
        name = validate_profile_name(args.profile)
        if name not in profiles:
            raise CliError("PROFILE_NOT_FOUND", f"未找到设备别名: {name}", EXIT_VALIDATION)
        profile_data = profiles[name]

    api_port = validate_port(
        _first_not_none(
            getattr(args, "api_port", None),
            profile_data["api_port"] if profile_data else None,
            os.environ.get("AAE_API_PORT"),
            DEFAULT_API_PORT,
        ),
        "API 端口",
    )
    adb_port = validate_port(
        _first_not_none(
            getattr(args, "adb_port", None),
            profile_data["adb_port"] if profile_data else None,
            os.environ.get("AAE_ADB_PORT"),
            DEFAULT_ADB_PORT,
        ),
        "ADB 端口",
    )
    raw_serial = getattr(args, "serial", None) or (profile_data.get("serial") if profile_data else None) or os.environ.get("AAE_SERIAL")
    serial = validate_serial(raw_serial) if raw_serial else None

    raw_host = getattr(args, "host", None) or (profile_data["host"] if profile_data else None) or os.environ.get("AAE_HOST")
    if not raw_host and serial:
        raw_host = resolve_ip_from_adb(args.adb_bin, serial, args.http_timeout)

    if not raw_host:
        if allow_host_missing:
            return None
        raise CliError(
            "MISSING_HOST",
            "缺少目标设备 IP",
            EXIT_VALIDATION,
            hint="请传入 --host <IP>、--serial <ADB序列号>、--profile <别名> 或设置 AAE_HOST",
        )
    return TargetConfig(host=validate_host(raw_host), api_port=api_port, adb_port=adb_port, serial=serial)


def enrich_status(status: Dict[str, Any]) -> Dict[str, Any]:
    """为状态返回补充中文摘要字段（不修改原始协议字段）。"""
    enriched = dict(status)
    enriched["lastStatusZh"] = translate_boot_status_zh(str(status.get("lastStatus", "")))
    return enriched


def handle_discover(args: argparse.Namespace) -> Dict[str, Any]:
    api_port = validate_port(
        _first_not_none(getattr(args, "api_port", None), os.environ.get("AAE_API_PORT"), DEFAULT_API_PORT),
        "API 端口",
    )
    code, out, err = run_adb_command(args.adb_bin, ["devices", "-l"], timeout=args.http_timeout)
    if code != 0:
        raise CliError("ADB_FAILED", f"执行 adb devices 失败: {err or out}", EXIT_NETWORK)
    devices = parse_adb_devices(out)
    results: List[Dict[str, Any]] = []
    for dev in devices:
        entry: Dict[str, Any] = dict(dev)
        if dev["state"] == "device":
            try:
                ip = resolve_ip_from_adb(args.adb_bin, dev["serial"], min(args.http_timeout, 5.0))
                entry["wlanIp"] = ip
                entry["webApiReachable"] = tcp_probe(ip, api_port, timeout=DEFAULT_PROBE_TIMEOUT)
            except CliError as exc:
                entry["wlanIp"] = None
                entry["webApiReachable"] = False
                entry["probeError"] = exc.message
        results.append(entry)
    return {"devices": results, "count": len(results), "apiPort": api_port}


def handle_profile(args: argparse.Namespace) -> Dict[str, Any]:
    path = Path(args.profile_file)
    profiles = load_profiles(path)
    action = args.profile_action
    if action == "list":
        return {"path": str(path), "profiles": profiles}
    if action == "set":
        name = validate_profile_name(args.name)
        record = _validate_profile_record(
            name,
            {
                "host": args.host,
                "api_port": args.api_port,
                "adb_port": args.adb_port,
                "serial": args.serial,
            },
        )
        profiles[name] = record
        save_profiles(path, profiles)
        return {"path": str(path), "name": name, "profile": record}
    if action == "remove":
        name = validate_profile_name(args.name)
        existed = name in profiles
        if existed:
            del profiles[name]
            save_profiles(path, profiles)
        return {"path": str(path), "name": name, "removed": existed}
    raise CliError("INVALID_ACTION", f"未知 profile 子命令: {action}", EXIT_VALIDATION)


def handle_ensure_adb(args: argparse.Namespace, target: TargetConfig) -> Dict[str, Any]:
    """确保目标设备无线 ADB 可用并执行 adb connect。"""
    probe_timeout = validate_positive_timeout(args.probe_timeout, "探测超时")
    target_port = validate_port(_first_not_none(getattr(args, "adb_port", None), target.adb_port), "ADB 端口")
    endpoint = f"{target.host}:{target_port}"

    already_open = tcp_probe(target.host, target_port, timeout=probe_timeout)
    switched_via_api = False
    status_snapshot: Optional[Dict[str, Any]] = None

    if not already_open:
        if args.no_switch:
            raise CliError(
                "ADB_PORT_UNREACHABLE",
                f"目标无线 ADB 端口 {endpoint} 不可达",
                EXIT_NETWORK,
                hint="移除 --no-switch 以自动通过 9093 API 切换端口",
            )
        code = resolve_access_code(args)
        client = ApiClient(target, code, timeout=args.http_timeout)
        pre_status = client.request("GET", "/api/status")
        if pre_status.get("targetPort") != target_port:
            client.request("POST", "/api/port", {"port": str(target_port)})
        switch_resp = client.request("POST", "/api/switch")
        if switch_resp.get("success") is False:
            raise CliError(
                "SWITCH_REJECTED",
                str(switch_resp.get("message") or "设备拒绝端口切换"),
                EXIT_DEVICE_FAILURE,
            )
        status_snapshot = enrich_status(
            poll_until_settled(
                client,
                timeout=args.wait_timeout,
                expect_switch=True,
                initial_state=str(pre_status.get("portState", "")),
            )
        )
        switched_via_api = True

    rc, out, err = run_adb_command(args.adb_bin, ["connect", endpoint], timeout=args.http_timeout)
    connected = rc == 0 and ("connected to" in out.lower() or "already connected" in out.lower())
    if not connected:
        raise CliError(
            "ADB_CONNECT_FAILED",
            f"adb connect {endpoint} 失败: {err or out}",
            EXIT_DEVICE_FAILURE,
        )
    return {
        "endpoint": endpoint,
        "alreadyOpen": already_open,
        "switchedViaApi": switched_via_api,
        "adbOutput": out,
        "status": status_snapshot,
    }


def dispatch_command(args: argparse.Namespace) -> Tuple[Optional[TargetConfig], Dict[str, Any]]:
    """根据子命令路由执行并返回 (target, data)。"""
    validate_positive_timeout(args.http_timeout, "HTTP 超时")
    cmd = args.command
    if cmd == "discover":
        return None, handle_discover(args)
    if cmd == "profile":
        return None, handle_profile(args)

    target = resolve_target(args)
    assert target is not None

    if cmd == "ensure-adb":
        return target, handle_ensure_adb(args, target)

    code = resolve_access_code(args)
    client = ApiClient(target, code, timeout=args.http_timeout)

    if cmd == "status":
        return target, enrich_status(client.request("GET", "/api/status"))

    if cmd == "logs":
        resp = client.request("GET", "/api/logs")
        lines = str(resp.get("logs", "")).splitlines()
        if getattr(args, "grep", None):
            needle = args.grep.lower()
            lines = [ln for ln in lines if needle in ln.lower()]
        if args.tail > 0:
            lines = lines[-args.tail:]
        return target, {"lineCount": len(lines), "lines": lines, "logs": "\n".join(lines)}

    if cmd == "pair":
        pair_port = validate_port(args.pair_port, "配对端口")
        pair_code = validate_six_digit_code(args.pair_code, "配对码")
        resp = client.request("POST", "/api/pair", {"port": str(pair_port), "code": pair_code})
        return target, resp

    if cmd == "permission":
        if args.permission_action == "retry":
            resp = client.request("POST", "/api/permission")
            if resp.get("success") is False:
                raise CliError(
                    "PERMISSION_REFUSED",
                    str(resp.get("message") or "安全设置权限申请未通过"),
                    EXIT_DEVICE_FAILURE,
                    details=resp,
                )
            return target, resp
        raise CliError("INVALID_ACTION", f"未知 permission 子命令: {args.permission_action}", EXIT_VALIDATION)

    if cmd == "port":
        if args.port_action == "set":
            port = validate_port(args.port_value, "目标端口")
            return target, client.request("POST", "/api/port", {"port": str(port)})
        raise CliError("INVALID_ACTION", f"未知 port 子命令: {args.port_action}", EXIT_VALIDATION)

    if cmd == "switch":
        pre_status = client.request("GET", "/api/status")
        if getattr(args, "target_port", None) is not None:
            port = validate_port(args.target_port, "目标端口")
            client.request("POST", "/api/port", {"port": str(port)})
        resp = client.request("POST", "/api/switch")
        if resp.get("success") is False:
            raise CliError("SWITCH_REJECTED", str(resp.get("message") or "端口切换未启动"), EXIT_DEVICE_FAILURE)
        result: Dict[str, Any] = {"trigger": resp}
        if args.wait:
            result["status"] = enrich_status(
                poll_until_settled(
                    client,
                    timeout=args.wait_timeout,
                    expect_switch=True,
                    initial_state=str(pre_status.get("portState", "")),
                )
            )
        return target, result

    if cmd == "test":
        pre_status = client.request("GET", "/api/status")
        resp = client.request("POST", "/api/test")
        result = {"trigger": resp}
        if args.wait:
            expect_switch = bool(pre_status.get("switchPortEnabled", True))
            result["status"] = enrich_status(
                poll_until_settled(
                    client,
                    timeout=args.wait_timeout,
                    expect_switch=expect_switch,
                    initial_state=str(pre_status.get("portState", "")),
                )
            )
        return target, result

    if cmd == "switchport":
        enabled = "true" if args.state == "on" else "false"
        return target, client.request("POST", "/api/switchport", {"enabled": enabled})

    if cmd == "webserver":
        if args.state == "off" and not args.yes:
            raise CliError(
                "CONFIRMATION_REQUIRED",
                "关闭 Web 服务后无法继续远程调用接口，请传入 --yes 确认",
                EXIT_VALIDATION,
            )
        enabled = "true" if args.state == "on" else "false"
        return target, client.request("POST", "/api/webserver", {"enabled": enabled})

    if cmd == "reset":
        if not args.yes:
            raise CliError(
                "CONFIRMATION_REQUIRED",
                "重置配对属于不可逆操作，请传入 --yes 确认",
                EXIT_VALIDATION,
            )
        return target, client.request("POST", "/api/reset")

    if cmd == "keepalive":
        resp = client.request("POST", "/api/keepalive", {"action": args.action})
        if resp.get("success") is False:
            raise CliError(
                "KEEPALIVE_OPEN_FAILED",
                str(resp.get("message") or "无法在手机端打开设置页面"),
                EXIT_DEVICE_FAILURE,
                details=resp,
            )
        return target, resp

    raise CliError("UNKNOWN_COMMAND", f"未知子命令: {cmd}", EXIT_VALIDATION)


def build_parser() -> argparse.ArgumentParser:
    """构建 CLI 参数解析器。"""
    parser = argparse.ArgumentParser(
        prog="aae",
        description="ADB Auto-Enable 配套 CLI（支持人类交互与 AI Agent JSON 调用）",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {CLI_VERSION}")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON（也可设置 AAE_OUTPUT=json）")
    parser.add_argument("--host", help="目标设备局域网 IP 或 localhost（默认读 AAE_HOST）")
    parser.add_argument("--api-port", type=int, help=f"Web API 端口（默认 {DEFAULT_API_PORT}）")
    parser.add_argument("--adb-port", type=int, help=f"无线 ADB 目标端口（默认 {DEFAULT_ADB_PORT}）")
    parser.add_argument("--serial", help="ADB 设备序列号（未指定 --host 时自动读取 wlan0 IP）")
    parser.add_argument("--profile", help="使用已保存的设备别名")
    parser.add_argument("--profile-file", default=str(default_profile_path()), help="设备别名配置文件路径")
    parser.add_argument("--code", help="6 位访问码（建议优先使用环境变量 AAE_ACCESS_CODE）")
    parser.add_argument("--code-file", help="从文件读取 6 位访问码")
    parser.add_argument("--adb-bin", default=os.environ.get("AAE_ADB_BIN", "adb"), help="adb 可执行文件路径")
    parser.add_argument("--http-timeout", type=float, default=DEFAULT_HTTP_TIMEOUT, help="单次请求与 adb 超时秒数")

    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("discover", help="扫描在线 ADB 设备并探测 9093 接口")
    sub.add_parser("status", help="获取设备运行状态")

    p_logs = sub.add_parser("logs", help="读取设备端 ADBAutoEnable 日志")
    p_logs.add_argument("--tail", type=int, default=80, help="仅返回最后 N 行（0 表示全部）")
    p_logs.add_argument("--grep", help="按关键字过滤日志行")

    p_pair = sub.add_parser("pair", help="使用配对码与配对端口完成初次配对")
    p_pair.add_argument("--pair-port", required=True, type=int, help="无线调试配对端口")
    p_pair.add_argument("--pair-code", required=True, help="6 位无线调试配对码")

    p_perm = sub.add_parser("permission", help="安全设置权限操作")
    perm_sub = p_perm.add_subparsers(dest="permission_action", required=True)
    perm_sub.add_parser("retry", help="重新申请 WRITE_SECURE_SETTINGS 权限")

    p_port = sub.add_parser("port", help="目标端口配置")
    port_sub = p_port.add_subparsers(dest="port_action", required=True)
    p_port_set = port_sub.add_parser("set", help="保存目标端口（不立即切换）")
    p_port_set.add_argument("port_value", type=int, help="目标端口号 (1-65535)")

    p_switch = sub.add_parser("switch", help="立即切换 ADB 至目标端口")
    p_switch.add_argument("--target-port", type=int, help="可选：先更新目标端口再切换")
    p_switch.add_argument("--wait", action="store_true", help="轮询等待切换完成")
    p_switch.add_argument("--wait-timeout", type=float, default=DEFAULT_WAIT_TIMEOUT, help="轮询超时秒数")

    p_test = sub.add_parser("test", help="触发完整开机配置测试流程")
    p_test.add_argument("--wait", action="store_true", help="轮询等待测试流程完成")
    p_test.add_argument("--wait-timeout", type=float, default=DEFAULT_TEST_TIMEOUT, help="轮询超时秒数")

    p_sp = sub.add_parser("switchport", help="开启或关闭开机切换端口功能")
    p_sp.add_argument("state", choices=["on", "off"], help="on 或 off")

    p_ws = sub.add_parser("webserver", help="开启或关闭 Web 服务设置")
    p_ws.add_argument("state", choices=["on", "off"], help="on 或 off")
    p_ws.add_argument("--yes", action="store_true", help="确认关闭 Web 服务")

    p_reset = sub.add_parser("reset", help="重置设备配对凭据")
    p_reset.add_argument("--yes", action="store_true", help="确认执行不可逆重置")

    p_ka = sub.add_parser("keepalive", help="在手机端拉起电池优化或厂商后台保活设置页")
    p_ka.add_argument("action", choices=["battery", "vendor"], help="battery 或 vendor")

    p_ensure = sub.add_parser("ensure-adb", help="确保无线 ADB 端口可用并执行 adb connect")
    p_ensure.add_argument("--wait-timeout", type=float, default=DEFAULT_WAIT_TIMEOUT, help="切换等待超时秒数")
    p_ensure.add_argument("--probe-timeout", type=float, default=DEFAULT_PROBE_TIMEOUT, help="TCP 探测超时秒数")
    p_ensure.add_argument("--no-switch", action="store_true", help="仅探测并连接，不自动调用 9093 切端口")

    p_prof = sub.add_parser("profile", help="管理非敏感设备别名配置")
    prof_sub = p_prof.add_subparsers(dest="profile_action", required=True)
    prof_sub.add_parser("list", help="列出设备别名")
    p_prof_set = prof_sub.add_parser("set", help="保存或更新设备别名")
    p_prof_set.add_argument("name", help="别名")
    p_prof_set.add_argument("--host", required=True, help="设备 IP")
    p_prof_set.add_argument("--api-port", type=int, default=DEFAULT_API_PORT, help="Web API 端口")
    p_prof_set.add_argument("--adb-port", type=int, default=DEFAULT_ADB_PORT, help="ADB 端口")
    p_prof_set.add_argument("--serial", help="可选 ADB 序列号")
    p_prof_rm = prof_sub.add_parser("remove", help="删除设备别名")
    p_prof_rm.add_argument("name", help="别名")

    return parser


def format_human_output(command: str, target: Optional[TargetConfig], data: Dict[str, Any]) -> str:
    """将结果渲染为简洁的人类可读文本。"""
    if command == "status":
        lines = [
            f"设备: {target.host}:{target.api_port}" if target else "",
            f"配对状态: {'已配对' if data.get('isPaired') else '未配对'}",
            f"目标端口({data.get('targetPort')}): {'可连接' if data.get('adb5555Available') else '不可达'}",
            f"端口状态机: {data.get('portState')} | 最近已知端口: {data.get('lastKnownPort')} | 当前可达端口: {data.get('currentPort')}",
            f"安全设置权限: {'已授权' if data.get('secureSettingsGranted') else '未授权'} | 无线调试: {'开启' if data.get('wirelessDebuggingOn') else '关闭'}",
            f"电池优化忽略: {'是' if data.get('batteryExempt') else '否'} | 设备系统: {data.get('vendorName', data.get('vendor', '-'))}",
            f"保活指引: {data.get('keepAliveGuide', '-')}" if data.get("keepAliveGuide") else "",
            f"上次开机状态: {data.get('lastStatusZh', data.get('lastStatus'))}",
        ]
        return "\n".join(ln for ln in lines if ln)
    if command == "logs":
        return data.get("logs") or "暂无日志"
    return json.dumps(data, ensure_ascii=False, indent=2)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI 主入口。"""
    # Reason: Windows 控制台默认可能为 GBK，强制 UTF-8 输出避免 AI Agent/管道读取中文乱码。
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else EXIT_VALIDATION

    use_json = bool(args.json or os.environ.get("AAE_OUTPUT", "").lower() == "json")
    command = args.command
    target: Optional[TargetConfig] = None

    try:
        target, data = dispatch_command(args)
        if use_json:
            envelope = {
                "ok": True,
                "command": command,
                "target": {"host": target.host, "apiPort": target.api_port, "adbPort": target.adb_port} if target else None,
                "data": data,
                "error": None,
            }
            print(json.dumps(envelope, ensure_ascii=False))
        else:
            print(format_human_output(command, target, data))
        return EXIT_OK
    except CliError as exc:
        if use_json:
            envelope = {
                "ok": False,
                "command": command,
                "target": {"host": target.host, "apiPort": target.api_port, "adbPort": target.adb_port} if target else None,
                "data": exc.details or None,
                "error": {"code": exc.code, "message": exc.message, "hint": exc.hint},
            }
            print(json.dumps(envelope, ensure_ascii=False))
        else:
            print(f"[{exc.code}] {exc.message}", file=sys.stderr)
            if exc.hint:
                print(f"建议: {exc.hint}", file=sys.stderr)
        return exc.exit_code
    except Exception as exc:
        if use_json:
            envelope = {
                "ok": False,
                "command": command,
                "target": None,
                "data": None,
                "error": {"code": "INTERNAL_ERROR", "message": str(exc), "hint": None},
            }
            print(json.dumps(envelope, ensure_ascii=False))
        else:
            print(f"[INTERNAL_ERROR] {exc}", file=sys.stderr)
        return EXIT_INTERNAL


if __name__ == "__main__":
    raise SystemExit(main())
