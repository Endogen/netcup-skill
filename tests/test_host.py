"""Contract tests. No network, user config, or real credentials."""
import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).absolute().parents[1] / "netcup" / "scripts"))
import host


class OutputTest(unittest.TestCase):
    def test_command_output_is_text_and_failure_is_fatal(self):
        self.assertEqual(host.output([sys.executable, "-c", "print(42)"]), "42\n")
        with self.assertRaises(subprocess.CalledProcessError):
            host.output([sys.executable, "-c", "raise SystemExit(4)"])


class HostTest(unittest.TestCase):
    def setUp(self):
        # Cover the imported module and the CLI entry point loaded via runpy.
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {"HOME": home}))
        self.enterContext(patch.object(host, "LOCAL_FILE", Path(home) / "mock" / "local.json"))
        self.server = {
            "id": 42,
            "ipv4Addresses": [{"ip": "192.0.2.4"}, {"ip": "192.0.2.5"}],
            "ipv6Addresses": [{"networkPrefix": "2001:db8:1::", "networkPrefixLength": 64}],
        }
        self.ip = "192.0.2.5"
        self.commands = []
        self.failure = None
        self.err = io.StringIO()
        redirect = contextlib.redirect_stderr(self.err)
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)
        launch = patch("subprocess.run", side_effect=self.launch)
        launch.start()
        self.addCleanup(launch.stop)

    def launch(self, argv, **kwargs):
        if self.failure:
            raise self.failure
        if argv[0] == "ncscp":
            self.assertEqual(argv[1:], ["server", "show", str(self.expected_id), "--json"])
            return subprocess.CompletedProcess(argv, 0, json.dumps(self.server))
        self.assertEqual(argv[0], "ssh")
        if "-G" in argv:
            config = f"user ops\nhostname {self.ip}\nport 2222\nidentityfile some file\n"
            return subprocess.CompletedProcess(argv, 0, config)
        self.commands.append(argv)
        return subprocess.CompletedProcess(argv, 17)

    expected_id = 42

    def test_first_valid_id_as_cli(self):
        self.expected_id = self.server["id"] = 1
        with patch.object(sys, "argv", ["host.py", "1", "id"]), self.assertRaises(SystemExit) as result:
            runpy.run_path(host.__file__, run_name="__main__")
        self.assertEqual(result.exception.code, 17)
        self.assertEqual(self.commands[0][-2:], ["netcup-1", "id"])

    def test_exact_arguments_privilege_and_remote_status(self):
        command = ["printf", "%s", "it's $HOME", "; echo hi", "", "--help"]
        status = host.main(["--sudo", "42", *command])
        self.assertEqual(status, 17)
        ssh, = self.commands
        self.assertEqual(ssh[-2], "netcup-42")
        self.assertEqual(shlex.split(ssh[-1]), ["sudo", "-n", "--", *command])
        for arg in ("-T", "-a", "-x", "BatchMode=yes", "StrictHostKeyChecking=yes",
                    "VerifyHostKeyDNS=no", "ClearAllForwardings=yes", "ControlPath=none",
                    "Hostname=192.0.2.5"):
            self.assertIn(arg, ssh)

    def test_custom_ssh_alias_with_assigned_ipv6(self):
        self.ip = "2001:db8:1::ab"
        self.assertEqual(host.main(["--config", "my file", "--host", "web-1", "42", "id", "-u"]), 17)
        ssh, = self.commands
        self.assertEqual(ssh[-2:], ["web-1", "id -u"])
        self.assertEqual(ssh[ssh.index("-F") + 1], "my file")
        self.assertIn(f"Hostname={self.ip}", ssh)

    def test_binding_errors_prevent_ssh(self):
        for value in ("192.0.2.6", "2001:db8:2::1", "web.example", ""):
            with self.subTest(value=value):
                self.ip = value
                self.assertNotEqual(host.main(["42", "id"]), 0)
        self.assertEqual(self.commands, [])

    def test_missing_ssh_alias_reports_how_to_connect(self):
        self.ip = "netcup-42"
        self.assertNotEqual(host.main(["42", "id"]), 0)
        self.assertIn("HostName", self.err.getvalue())
        self.assertIn("--host", self.err.getvalue())
        self.assertEqual(self.commands, [])

    def test_wrong_server_even_with_same_ip(self):
        self.server["id"] = 43
        self.assertNotEqual(host.main(["42", "id"]), 0)
        self.assertEqual(self.commands, [])

    def test_absent_addresses(self):
        self.server = {"id": 42}
        self.assertNotEqual(host.main(["42", "id"]), 0)
        self.assertEqual(self.commands, [])

    def test_invalid_cli_inputs(self):
        for args in (["0", "id"], ["-1", "id"], ["2x", "id"], ["42"], ["--su", "42", "id"],
                     ["--host=-V", "42", "id"], ["--host", "x y", "42", "id"]):
            with self.subTest(args=args), self.assertRaises(SystemExit) as result:
                host.main(args)
            self.assertEqual(result.exception.code, 2)
        self.assertEqual(self.commands, [])

    def test_dependency_errors_do_not_start_ssh(self):
        for error in (FileNotFoundError("ncscp"), subprocess.CalledProcessError(1, ["ncscp"])):
            self.failure = error
            self.assertNotEqual(host.main(["42", "id"]), 0)
        self.assertEqual(self.commands, [])

    def test_rescue_is_a_different_os(self):
        self.server["rescueSystemActive"] = True
        self.assertNotEqual(host.main(["42", "id"]), 0)
        self.assertEqual(self.commands, [])
