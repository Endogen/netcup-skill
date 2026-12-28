"""Integration with real ncscp and ssh, synthetic services, and disposable keys.

Run with Python 3.11+, asyncssh and ncscp on PATH. No remote account required.
"""
import asyncio
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib.parse import parse_qs, urlsplit

import asyncssh

SCRIPT = Path(__file__).absolute().parents[1] / "netcup" / "scripts" / "host.py"
SERVER = {"id": 42, "name": "v-test", "nickname": "web",
          "ipv4Addresses": [{"ip": "127.0.0.1"}], "serverLiveInfo": {"state": "RUNNING"}}


class Panel(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def request_data(self):
        url = urlsplit(self.path)
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if url.path.endswith("/openid-connect/token"):
            if parse_qs(body).get(b"refresh_token") == [b"local-fixture"]:
                return 200, {"access_token": "local-only", "expires_in": 300}
        if self.headers.get("Authorization") != "Bearer local-only":
            return 401, {}
        route = url.path.removeprefix("/scp-core/api/v1")
        if route == "/servers" and int(parse_qs(url.query)["limit"][0]) <= 200:
            return 200, [SERVER]
        if route == "/servers/42":
            return 200, SERVER
        if route == "/servers/42/snapshots:dryrun" and body and json.loads(body) == {"onlineSnapshot": True}:
            return 200, []
        if route == "/servers/42/snapshots":
            if self.command == "GET":
                return 200, self.server.snapshots
            if json.loads(body) == {"onlineSnapshot": True, "name": "pre-test"}:
                return 202, {"uuid": "local-task", "state": "PENDING"}
        if route == "/tasks/local-task":
            self.server.snapshots = [{"name": "pre-test", "online": True}]
            return 200, {"uuid": "local-task", "state": "FINISHED"}
        return 400, {"detail": "unexpected request"}

    def do_GET(self):
        status, response = self.request_data()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(response).encode())

    do_POST = do_GET


class SSHServer(asyncssh.SSHServer):
    def __init__(self, client_key):
        self.client_key = client_key

    def public_key_auth_supported(self):
        return True

    def validate_public_key(self, username, key):
        return username == "ops" and key == self.client_key


async def echo(process):
    # Echo the received command without executing any of it on the test host.
    process.stdout.write(json.dumps([process.command, await process.stdin.read()]))
    process.exit(23)


class LoopbackTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        panel = HTTPServer(("127.0.0.1", 0), Panel)
        panel.snapshots = []
        self.addCleanup(panel.server_close)
        threading.Thread(target=panel.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(panel.shutdown)
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.root),
                    "XDG_CONFIG_HOME": str(self.root), "NO_PROXY": "*",
                    "NETCUP_SCP_HOST": f"http://127.0.0.1:{panel.server_port}",
                    "NETCUP_SCP_REFRESH_TOKEN": "local-fixture"}

    async def execute(self, *argv, data=b"", status=0):
        result = await asyncio.to_thread(subprocess.run, argv, input=data, capture_output=True,
                                         env=self.env, cwd=self.root, timeout=15)
        self.assertEqual(result.returncode, status, result.stderr.decode())
        return result.stdout

    async def test_control_panel(self):
        servers = await self.execute("ncscp", "api", "GET", "/api/v1/servers", "-q", "limit=200", "-q", "offset=0")
        self.assertEqual(json.loads(servers), [SERVER])
        check = await self.execute("ncscp", "api", "POST", "/api/v1/servers/42/snapshots:dryrun",
                                   "--data", '{"onlineSnapshot":true}')
        self.assertEqual(json.loads(check), [])
        await self.execute("ncscp", "snapshot", "create", "42", "pre-test")
        snapshots = await self.execute("ncscp", "snapshot", "list", "42", "--json")
        self.assertEqual(json.loads(snapshots)[0]["name"], "pre-test")

    async def test_public_key_login_and_host_key_rejection(self):
        identity = asyncssh.generate_private_key("ssh-ed25519")
        key_path = self.root / "key"
        identity.write_private_key(key_path)
        key_path.chmod(0o600)
        host_key = asyncssh.generate_private_key("ssh-ed25519")
        listener = await asyncssh.listen("127.0.0.1", 0, server_host_keys=[host_key],
                                         server_factory=lambda: SSHServer(identity.convert_to_public()),
                                         process_factory=echo)
        self.addCleanup(listener.close)
        port = listener.get_port()
        config = self.root / "config"
        known_hosts = self.root / "known_hosts"
        config.write_text(f"""Host netcup-42
    HostName 127.0.0.1
    Port {port}
    User ops
    IdentitiesOnly yes
    IdentityAgent none
    IdentityFile "{key_path}"
    UserKnownHostsFile "{known_hosts}"
    GlobalKnownHostsFile none
""")
        invocation = (sys.executable, SCRIPT, "--config", config, "--sudo", "42", "sh", "-se")
        await self.execute(*invocation, status=255)
        label = f"[127.0.0.1]:{port} "
        known_hosts.write_bytes(label.encode() + host_key.export_public_key())
        script = b"printf '%s' test\n"
        received = await self.execute(*invocation, data=script, status=23)
        self.assertEqual(json.loads(received), ["sudo -n -- sh -se", script.decode()])
        known_hosts.write_bytes(label.encode() + identity.export_public_key())
        await self.execute(*invocation, status=255)
