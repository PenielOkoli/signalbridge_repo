"""Exercise the real CLI from a temporary, synthetic installation."""
import http.client
from http.cookies import SimpleCookie
import re
from urllib.parse import urlencode
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager


V2 = Path(__file__).resolve().parents[1]
PACKAGE = "signalbridge_v2"

# Runs before the package import. Record even attempts subsequently swallowed
# by application code. Windows asyncio creates a loopback socket pair at boot.
MONITOR = r"""
import os, sys, runpy
sys.path.insert(0, os.getcwd())
blocked = set('main api_server auth_manager bot_runtime config_manager trader '
              'signal_context signal_parser history_replay workspace_services '
              'ccxt telethon openai groq anthropic dotenv'.split())
def observe(event, args):
    if event == 'import':
        if args[0].split('.')[0] not in blocked:
            return
    elif event == 'open':
        if not isinstance(args[0], (str, bytes)):
            return
        name = os.path.basename(os.fsdecode(args[0])).lower()
        if not (name.startswith('.env') or '.session' in name or
                name in {'master.key', 'config.json', 'users.json', 'activity.log'}):
            return
    elif event in ('socket.connect', 'socket.bind'):
        addr = args[1]
        if isinstance(addr, tuple) and addr[0] in ('127.0.0.1', '::1'):
            if event == 'socket.bind' and addr[1] != 0:
                # The real launcher must already be guarded when it listens.
                # Simulate a local client connection without opening one.
                try:
                    sys.audit('socket.connect', None, ('127.0.0.1', 9999))
                except PermissionError:
                    return
                raise AssertionError('missing process guard')
            return
    elif event == 'socket.getaddrinfo':
        if args[0] in ('127.0.0.1', '::1'):
            return
    elif event not in ('socket.sendto', 'socket.sendmsg', 'socket.gethostbyname',
                        'subprocess.Popen', 'os.system', 'test.legacy_read'):
        return
    with open('violation.txt', 'a') as stream:
        stream.write(event + '\n')
    raise AssertionError('unexpected sensitive access: ' + event)
sys.addaudithook(observe)
legacy_names = {'SIGNALBRIDGE_WORKSPACE_ROOT', 'SIGNALBRIDGE_HOST',
                'BOT_SHOULD_RUN', 'EXCHANGE_MODE', 'BYBIT_API_KEY',
                'MEXC_API_SECRET', 'GROQ_API_KEY', 'OPENAI_API_KEY', 'DATABASE_URL'}
lookup = type(os.environ).__getitem__
def guarded_lookup(env, key):
    if key in legacy_names:
        sys.audit('test.legacy_read')
    return lookup(env, key)
type(os.environ).__getitem__ = guarded_lookup
"""
LAUNCH = MONITOR + "runpy.run_module('signalbridge_v2', run_name='__main__', alter_sys=True)"


def local_request(port, url, method="GET", host=None, *, headers=None, body=None):
    client = http.client.HTTPConnection("127.0.0.1", port, timeout=6)
    try:
        client.request(method, url, body=body, headers={"Host": host} if host else headers or {})
        response = client.getresponse()
        return response.status, response.read().decode(), response.headers
    finally:
        client.close()


PASSWORD = "synthetic test phrase 783!"


class Browser:
    def __init__(self, port):
        self.port = port
        self.cookies = SimpleCookie()
        self.csrf = ""

    def request(self, path, data=None, origin=None):
        headers = {"Cookie": self.cookies.output(header="", sep="; ").strip()}
        body = None
        if data is not None:
            headers["Origin"] = origin or f"http://127.0.0.1:{self.port}"
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            body = urlencode({"csrf": self.csrf, **data})
        code, text, reply = local_request(self.port, path, "POST" if body else "GET",
                                          headers=headers, body=body)
        for cookie in reply.get_all("Set-Cookie", []):
            self.cookies.load(cookie)
        match = re.search(r'name="csrf" value="([^"]+)"', text)
        if match:
            self.csrf = match[1]
        return code, text, reply

    def login(self, password=PASSWORD):
        self.request("/login")
        return self.request("/login", {"password": password})


class IsolatedInstallation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.work = self.root / "v2"
        self.work.mkdir()
        self.assertTrue((V2 / PACKAGE).is_dir(), "missing dedicated V2 package")
        shutil.copytree(V2 / PACKAGE, self.work / PACKAGE,
                        ignore=shutil.ignore_patterns("__pycache__"))
        self.env = {k: os.environ[k] for k in
                    ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH") if k in os.environ}
        self.env.update({
            "SIGNALBRIDGE_WORKSPACE_ROOT": str(self.root / "workspaces"),
            "SIGNALBRIDGE_HOST": "0.0.0.0",
            "BOT_SHOULD_RUN": "true", "EXCHANGE_MODE": "mainnet",
            "BYBIT_API_KEY": "synthetic-only", "MEXC_API_SECRET": "synthetic-only",
            "GROQ_API_KEY": "synthetic-only", "OPENAI_API_KEY": "synthetic-only",
            "DATABASE_URL": "synthetic-only",
        })
        self.fixtures = {}
        for folder in [self.root, self.work, self.root / "workspaces" / "owner"]:
            folder.mkdir(parents=True, exist_ok=True)
            for name in (".env", ".env.local", "config.json", "master.key",
                         "users.json", "synthetic.session", "activity.log"):
                value = b'{"bot_should_run":true,"exchange":{"mode":"mainnet"}}'
                if name.startswith(".env"):
                    value = b"SIGNALBRIDGE_V2_LIVE_EXECUTION=true"
                (folder / name).write_bytes(value)
                self.fixtures[folder / name] = value
        self.addCleanup(self.check_isolation)

    def check_isolation(self):
        record = self.work / "violation.txt"
        if record.exists():
            self.fail("forbidden activity: " + record.read_text())
        for path, expected in self.fixtures.items():
            self.assertEqual(path.read_bytes(), expected)

    def command(self, *args):
        return [sys.executable, "-I", "-B", "-c", LAUNCH, *args]

    @contextmanager
    def running(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        proc = subprocess.Popen(self.command("--port", str(port)), env=self.env,
                                cwd=self.work, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True)
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    self.fail("V2 exited during startup: " + proc.communicate()[0])
                try:
                    status, body, _ = local_request(port, "/health")
                except OSError:
                    time.sleep(0.05)
                    continue
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body)["status"], "healthy")
                break
            else:
                self.fail("V2 did not become healthy")
            yield port
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.communicate(timeout=5)

    @property
    def database(self):
        return self.work / ".state" / "signalbridge.sqlite3"

    def cli(self, *args, success=True):
        result = subprocess.run(self.command(*args), env=self.env, cwd=self.work,
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode == 0, success, result.stderr)
        return result.stdout.strip()

    def setup_owner(self, port):
        code = self.cli("bootstrap")
        client = Browser(port)
        self.assertEqual(client.request("/setup")[0], 200)
        result = client.request("/setup", {"code": code, "password": PASSWORD, "confirm": PASSWORD})
        self.assertEqual(result[0], 303)
        client.request("/")
        return client


class ContainmentTests(IsolatedInstallation):
    def test_restart_ignores_v1_intent_and_reserves_only_v2_storage(self):
        before = set(self.root.rglob("*"))
        for attempt in range(2):
            with self.running() as port:
                if not attempt:
                    client = self.setup_owner(port)
                client.port = port
                if attempt:
                    self.assertEqual(client.request("/status")[0],401)
                    self.assertEqual(client.login()[0],303)
                status = json.loads(client.request("/status")[1])
                self.assertTrue(status["paper_only"])
                self.assertEqual(status["execution"], "disabled")
                self.assertEqual(status["data_source"], "synthetic")
                self.assertEqual(status["exchanges"], {"Bybit": "offline", "MEXC": "offline"})
                self.assertEqual(status["ai"], {"mode": "disabled", "spent_usd": "0.00",
                                                "budget_usd": "0.00"})
        self.assertEqual(set(self.root.rglob("*")) - before, {self.work / ".state", self.database})

    def test_refresh_is_read_only_and_needs_no_external_resources(self):
        with self.running() as port:
            client = self.setup_owner(port)
            for _ in range(3):
                code, page, headers = client.request("/")
                self.assertEqual(code, 200)
                self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
                self.assertIn("no-store", headers["Cache-Control"])
                self.assertIn("Paper only", page)
                self.assertIn("$100.00", page)
                self.assertIn("Africa/Lagos", page)
                self.assertNotIn("synthetic-only", page)
                self.assertNotRegex(page, r'(?:src|href)="(?:https?:)?//')
                self.assertEqual(local_request(port, "/dashboard.css")[0], 200)
                self.assertEqual(client.request("/status")[0], 200)
            self.assertEqual(local_request(port, "/", host="untrusted.invalid")[0], 400)

    def test_no_legacy_or_mutating_endpoints(self):
        with self.running() as port:
            for path in ("/bot/start", "/config", "/exchange/state", "/telegram/chats",
                         "/api/bridge/bot/start", "/orders", "/docs", "/openapi.json"):
                for method in ("POST", "GET"):
                    self.assertEqual(local_request(port, path, method)[0], 404, path)
            self.assertEqual(local_request(port, "/status", "POST")[0], 405)

    def test_status_distinguishes_limits_from_enforcement(self):
        with self.running() as port:
            status = json.loads(self.setup_owner(port).request("/status")[1])
            self.assertEqual(status["paper_capital_usd"], "100.00")
            self.assertEqual(status["display_timezone"], "Africa/Lagos")
            self.assertTrue(status["version"].startswith("2."))
            self.assertFalse(status["risk_enforced"])
            self.assertEqual(status["risk_percent"], {
                "core_asset": "0.5", "small_cap": "0.25", "combined_open": "1",
                "daily_loss": "1.5", "weekly_loss": "3",
                "review_drawdown": "5", "suspension_drawdown": "10",
            })

    def test_exact_capital_override(self):
        self.env["SIGNALBRIDGE_V2_PAPER_CAPITAL_USD"] = "123.09"
        with self.running() as port:
            client = self.setup_owner(port)
            self.assertIn("$123.09", client.request("/")[1])
            self.assertEqual(json.loads(client.request("/status")[1])["paper_capital_usd"],
                             "123.09")

    def test_percentage_examples_round_half_cents_in_decimal(self):
        self.env["SIGNALBRIDGE_V2_PAPER_CAPITAL_USD"] = "201.00"
        with self.running() as port:
            body = self.setup_owner(port).request("/")[1]
            self.assertIn("$1.01", body)  # 0.5% is exactly 1.005 USD.
            self.assertIn("$3.02", body)  # 1.5% is exactly 3.015 USD.

    def test_cannot_request_public_bind(self):
        result = subprocess.run(self.command("--host", "0.0.0.0"), env=self.env,
                                cwd=self.work, text=True, capture_output=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unrecognized arguments", result.stderr)

    def assert_refused(self, **extra):
        result = subprocess.run(self.command("--port", "18127"), cwd=self.work,
                                env={**self.env, **extra}, capture_output=True,
                                text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("V2 refused", result.stderr)
        self.assertNotIn("synthetic-only", result.stdout + result.stderr)

    def test_unsafe_v2_configuration_is_rejected_without_echoing_values(self):
        for key in ("LIVE_EXECUTION", "TESTNET", "AI_BUDGET", "BYBIT_API_KEY",
                    "OPENAI_API_KEY", "STORAGE_ROOT", "BOT_SHOULD_RUN", "NETWORK"):
            with self.subTest(key=key):
                self.assert_refused(**{"SIGNALBRIDGE_V2_" + key: "synthetic-only"})

    def test_malformed_capital_rejected(self):
        for value in ("0", "-1", "NaN", "1e3", "0.001", "Infinity"):
            with self.subTest(value=value):
                self.assert_refused(SIGNALBRIDGE_V2_PAPER_CAPITAL_USD=value)

    def test_existing_legacy_state_is_never_adopted(self):
        state = self.work / ".state"
        state.mkdir()
        (state / "config.json").write_bytes(b'{"bot_should_run":true}')
        self.assert_refused()

    def test_monitor_detects_even_swallowed_network_attempts(self):
        # Negative control. No sockets are opened and no DNS query is made.
        script = MONITOR + """
try:
    sys.audit('socket.getaddrinfo', 'synthetic.invalid')
except AssertionError:
    pass
"""
        subprocess.run([sys.executable, "-I", "-B", "-c", script], env=self.env,
                       cwd=self.work, check=True, timeout=10)
        record = self.work / "violation.txt"
        self.assertEqual(record.read_text().splitlines(), ["socket.getaddrinfo"])
        record.unlink()

    def test_process_guard_rejects_outbound_events(self):
        # Simulated audit events exercise the barrier without sending packets.
        program = """
import sys, os
sys.path.insert(0, os.getcwd())
from signalbridge_v2.offline import install_guard
install_guard()
for name, args in [
    ('socket.bind', (None, ('0.0.0.0', 8020))),
    ('socket.connect', (None, ('127.0.0.1', 9999))),
    ('socket.connect', (None, ('192.0.2.1', 443))),
    ('socket.getaddrinfo', ('provider.invalid',)),
    ('socket.sendto', (None, ('192.0.2.1', 53))),
    ('subprocess.Popen', ('synthetic',)),
]:
    try:
        sys.audit(name, *args)
    except PermissionError:
        continue
    raise AssertionError(name)
"""
        result = subprocess.run([sys.executable, "-I", "-B", "-c", program],
                                env=self.env, cwd=self.work, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
