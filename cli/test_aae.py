#!/usr/bin/env python3
"""cli/aae.py 单元与本地集成测试。"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import aae  # noqa: E402


class MockDeviceState:
    def __init__(self) -> None:
        self.access_code = "123456"
        self.is_paired = True
        self.target_port = 5555
        self.switch_port_enabled = True
        self.web_server_enabled = True
        self.port_state = "unknown"
        self.last_known_port = -1
        self.current_port = -1
        self.adb_available = False
        self.last_status = "Not run yet"
        self.logs = "01-01 00:00:00.000  1000  1000 I ADBAutoEnable: Ready\n"
        self.permission_granted = True
        self.wireless_on = True
        self.rate_limited = False
        self.switch_sequence: list[str] = []
        self.status_calls = 0


def make_handler(state: MockDeviceState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # noqa: D401
            return

        def _send_json(self, code: int, obj: dict, headers: dict | None = None):
            body = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            if headers:
                for k, v in headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _check_auth(self) -> bool:
            if state.rate_limited:
                self._send_json(429, {"error": "Too many attempts. Try again in 60 seconds."}, {"Retry-After": "60"})
                return False
            code = self.headers.get("X-Access-Code")
            if code != state.access_code:
                self._send_json(401, {"error": "Wrong access code."})
                return False
            return True

        def _read_form(self) -> dict[str, str]:
            length = int(self.headers.get("Content-Length", "0") or "0")
            raw = self.rfile.read(length).decode("utf-8") if length > 0 else ""
            parsed = urllib.parse.parse_qs(raw, keep_blank_values=True)
            return {k: v[0] for k, v in parsed.items()}

        def do_GET(self):  # noqa: N802
            if not self._check_auth():
                return
            if self.path == "/api/status":
                state.status_calls += 1
                if state.switch_sequence:
                    state.port_state = state.switch_sequence.pop(0)
                    if state.port_state == "switched":
                        state.adb_available = True
                        state.current_port = state.target_port
                        state.last_known_port = state.target_port
                self._send_json(
                    200,
                    {
                        "lastStatus": state.last_status,
                        "currentPort": state.current_port,
                        "isPaired": state.is_paired,
                        "adb5555Available": state.adb_available,
                        "targetPort": state.target_port,
                        "webServerEnabled": state.web_server_enabled,
                        "switchPortEnabled": state.switch_port_enabled,
                        "portState": state.port_state,
                        "lastKnownPort": state.last_known_port,
                        "secureSettingsGranted": state.permission_granted,
                        "wirelessDebuggingOn": state.wireless_on,
                    },
                )
                return
            if self.path == "/api/logs":
                self._send_json(200, {"logs": state.logs})
                return
            self._send_json(404, {"error": "Unknown endpoint"})

        def do_POST(self):  # noqa: N802
            if not self._check_auth():
                return
            form = self._read_form()
            if self.path == "/api/port":
                port = int(form["port"])
                state.target_port = port
                self._send_json(200, {"success": True, "message": f"Target port updated successfully to {port}"})
                return
            if self.path == "/api/switch":
                if not state.switch_port_enabled:
                    self._send_json(200, {"success": False, "message": "Port switching is turned off in settings."})
                    return
                self._send_json(200, {"success": True, "message": "Port switch started."})
                return
            if self.path == "/api/test":
                self._send_json(200, {"success": True, "message": "Boot test started."})
                return
            if self.path == "/api/switchport":
                state.switch_port_enabled = form.get("enabled") == "true"
                self._send_json(200, {"success": True, "switchPortEnabled": state.switch_port_enabled, "message": "ok"})
                return
            if self.path == "/api/reset":
                state.is_paired = False
                self._send_json(200, {"success": True, "message": "Pairing reset successful."})
                return
            if self.path == "/api/keepalive":
                action = form.get("action", "")
                if action not in ("battery", "vendor"):
                    self._send_json(400, {"error": "action must be battery or vendor"})
                    return
                self._send_json(200, {"success": True, "opened": action, "message": f"Opened {action}"})
                return
            self._send_json(404, {"error": "Unknown endpoint"})

    return Handler


class ValidationTests(unittest.TestCase):
    def test_validate_host(self):
        self.assertEqual(aae.validate_host("192.168.1.100"), "192.168.1.100")
        self.assertEqual(aae.validate_host("localhost"), "localhost")
        self.assertEqual(aae.validate_host("[::1]"), "::1")
        with self.assertRaises(aae.CliError) as ctx:
            aae.validate_host("example.com")
        self.assertEqual(ctx.exception.exit_code, aae.EXIT_VALIDATION)
        with self.assertRaises(aae.CliError):
            aae.validate_host("192.168.0.1/evil")

    def test_validate_port_and_code(self):
        self.assertEqual(aae.validate_port("5555"), 5555)
        with self.assertRaises(aae.CliError):
            aae.validate_port(70000)
        self.assertEqual(aae.validate_six_digit_code("123 456"), "123456")
        with self.assertRaises(aae.CliError):
            aae.validate_six_digit_code("12ab56")

    def test_profile_rejects_secret_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            prof_path = Path(tmp) / "profiles.json"
            prof_path.write_text(
                json.dumps({"version": 1, "profiles": {"phone": {"host": "192.168.1.100", "code": "123456"}}}),
                encoding="utf-8",
            )
            with self.assertRaises(aae.CliError) as ctx:
                aae.load_profiles(prof_path)
            self.assertEqual(ctx.exception.code, "FORBIDDEN_SECRET_IN_PROFILE")

    def test_profile_crud_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            prof_path = Path(tmp) / "profiles.json"
            from io import StringIO
            with mock.patch("sys.stdout", StringIO()):
                rc = aae.main([
                    "--json", "--profile-file", str(prof_path),
                    "profile", "set", "phone", "--host", "192.168.1.100", "--serial", "DEVICE_SERIAL_01"
                ])
            self.assertEqual(rc, aae.EXIT_OK)
            loaded = aae.load_profiles(prof_path)
            self.assertEqual(loaded["phone"]["host"], "192.168.1.100")
            self.assertEqual(loaded["phone"]["serial"], "DEVICE_SERIAL_01")


class IntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.state = MockDeviceState()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.state))
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def test_status_and_logs_json(self):
        with mock.patch.dict(os.environ, {"AAE_ACCESS_CODE": "123456"}):
            from io import StringIO
            buf = StringIO()
            with mock.patch("sys.stdout", buf):
                rc = aae.main(["--json", "--host", "127.0.0.1", "--api-port", str(self.port), "status"])
            self.assertEqual(rc, aae.EXIT_OK)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["data"]["lastStatusZh"], "尚未运行")

    def test_auth_failure_and_rate_limit_exit_3_no_leak(self):
        from io import StringIO
        buf = StringIO()
        with mock.patch("sys.stdout", buf):
            rc = aae.main(["--json", "--host", "127.0.0.1", "--api-port", str(self.port), "--code", "999999", "status"])
        self.assertEqual(rc, aae.EXIT_AUTH_OR_RATE_LIMIT)
        self.assertNotIn("999999", buf.getvalue())

        self.state.rate_limited = True
        buf2 = StringIO()
        with mock.patch("sys.stdout", buf2):
            rc2 = aae.main(["--json", "--host", "127.0.0.1", "--api-port", str(self.port), "--code", "123456", "status"])
        self.assertEqual(rc2, aae.EXIT_AUTH_OR_RATE_LIMIT)
        out2 = json.loads(buf2.getvalue())
        self.assertEqual(out2["error"]["code"], "RATE_LIMITED")
        self.assertEqual(out2["data"]["retryAfterSeconds"], 60)

    def test_switch_wait_handles_stale_failed_then_switched(self):
        # 模拟竞态：初始状态是上一轮遗留的 failed，触发后先读到一次 failed，再进入 discovering -> discovered -> switched
        self.state.port_state = "failed"
        self.state.switch_sequence = ["failed", "discovering", "discovered", "switched"]
        clock = {"t": 0.0}

        def fake_monotonic():
            return clock["t"]

        def fake_sleep(sec):
            clock["t"] += sec

        target = aae.TargetConfig(host="127.0.0.1", api_port=self.port)
        client = aae.ApiClient(target, "123456")
        status = aae.poll_until_settled(
            client,
            timeout=15.0,
            expect_switch=True,
            initial_state="failed",
            sleep_fn=fake_sleep,
            monotonic_fn=fake_monotonic,
        )
        self.assertEqual(status["portState"], "switched")
        self.assertTrue(status["adb5555Available"])

    def test_ensure_adb_switches_then_connects(self):
        self.state.switch_sequence = ["discovering", "switched"]
        with mock.patch.dict(os.environ, {"AAE_ACCESS_CODE": "123456"}), \
             mock.patch.object(aae, "tcp_probe", return_value=False), \
             mock.patch.object(aae, "run_adb_command", return_value=(0, "connected to 127.0.0.1:5555", "")) as adb_mock:
            from io import StringIO
            buf = StringIO()
            with mock.patch("sys.stdout", buf):
                rc = aae.main([
                    "--json", "--host", "127.0.0.1", "--api-port", str(self.port),
                    "ensure-adb", "--wait-timeout", "10"
                ])
            self.assertEqual(rc, aae.EXIT_OK)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["data"]["switchedViaApi"])
            self.assertEqual(adb_mock.call_args[0][1], ["connect", "127.0.0.1:5555"])

    def test_reset_requires_yes(self):
        from io import StringIO
        with mock.patch.dict(os.environ, {"AAE_ACCESS_CODE": "123456"}), mock.patch("sys.stdout", StringIO()):
            rc = aae.main(["--json", "--host", "127.0.0.1", "--api-port", str(self.port), "reset"])
            self.assertEqual(rc, aae.EXIT_VALIDATION)

    def test_discover_default_port_and_zero_port_timeout_validation(self):
        from io import StringIO
        buf = StringIO()
        with mock.patch.object(
            aae,
            "run_adb_command",
            side_effect=[
                (0, "List of devices attached\nABC123\tdevice model:Test\n", ""),
                (0, "2: wlan0: <UP>\n    inet 192.168.0.50/24 brd 192.168.0.255 scope global wlan0\n", ""),
            ],
        ), mock.patch.object(aae, "tcp_probe", return_value=True) as probe_mock, mock.patch("sys.stdout", buf):
            rc = aae.main(["--json", "discover"])
        self.assertEqual(rc, aae.EXIT_OK)
        probe_mock.assert_called_once_with("192.168.0.50", aae.DEFAULT_API_PORT, timeout=aae.DEFAULT_PROBE_TIMEOUT)
        out = json.loads(buf.getvalue())
        self.assertTrue(out["data"]["devices"][0]["webApiReachable"])

        with mock.patch("sys.stdout", StringIO()):
            self.assertEqual(aae.main(["--json", "--host", "127.0.0.1", "--api-port", "0", "status"]), aae.EXIT_VALIDATION)
            self.assertEqual(aae.main(["--json", "--http-timeout", "-1", "discover"]), aae.EXIT_VALIDATION)

    def test_keepalive_opens_battery_and_vendor(self):
        from io import StringIO
        buf = StringIO()
        with mock.patch.dict(os.environ, {"AAE_ACCESS_CODE": "123456"}), mock.patch("sys.stdout", buf):
            rc = aae.main(["--json", "--host", "127.0.0.1", "--api-port", str(self.port), "keepalive", "vendor"])
        self.assertEqual(rc, aae.EXIT_OK)
        out = json.loads(buf.getvalue())
        self.assertEqual(out["data"]["opened"], "vendor")


if __name__ == "__main__":
    unittest.main(verbosity=2)
