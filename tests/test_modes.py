"""Automatic local and remote routing, with synthetic enrollment only."""
import contextlib
import io
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).absolute().parents[1] / "netcup" / "scripts"))
import host


class ModeTest(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.file = root / ".config" / "netcup-skill" / "local.json"
        self.machine = root / "machine-id"
        self.machine.write_text("deadcafe" * 4 + "\n")
        stack.enter_context(patch.object(host, "LOCAL_FILE", self.file, create=True))
        stack.enter_context(patch.object(host, "MACHINE_ID", self.machine, create=True))
        self.out = stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        self.err = stack.enter_context(contextlib.redirect_stderr(io.StringIO()))

    def bind(self, id="42"):
        self.assertEqual(host.main(["--bind-local", id]), 0, self.err.getvalue())
        self.out.truncate(0)
        self.out.seek(0)

    def test_controller_detection_is_offline(self):
        with patch("subprocess.run") as launch:
            self.assertEqual(host.main(["--mode"]), 0)
            self.assertEqual(json.loads(self.out.getvalue()), {"mode": "remote"})
            launch.assert_not_called()
        self.assertFalse(self.file.exists())

    def test_guest_installation_never_becomes_a_controller(self):
        marker = self.machine.parent / "local-only"
        marker.touch()
        with patch.object(host, "LOCAL_ONLY", marker, create=True), patch("subprocess.run") as launch:
            self.assertNotEqual(host.main(["--mode"]), 0)
            self.assertNotEqual(host.main(["42", "hostname"]), 0)
            launch.assert_not_called()
            self.bind()
            self.assertEqual(host.main(["--mode"]), 0)
            self.assertEqual(json.loads(self.out.getvalue())["mode"], "local")

    def test_binding_repeat_safe_and_private(self):
        self.bind()
        record = self.file.read_text()
        self.assertNotIn("deadcafe" * 4, record)
        self.bind()
        self.assertNotEqual(host.main(["--bind-local", "7"]), 0)
        self.assertEqual(self.file.read_text(), record)
        self.assertEqual(host.main(["--mode"]), 0)
        self.assertEqual(json.loads(self.out.getvalue()),
                         {"mode": "local", "id": 42, "hostname": socket.gethostname()})

    def test_local_execution_keeps_argument_boundaries_and_exit(self):
        self.bind()
        result = self.file.parent / "value"
        arg = "space ' quote ; $USER"
        script = "import pathlib,sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2]); sys.exit(13)"
        with patch.dict("os.environ", {"PATH": ""}):
            self.assertEqual(host.main(["42", sys.executable, "-c", script, str(result), arg]), 13)
        self.assertEqual(result.read_text(), arg)

    def test_sudo_goes_to_the_local_machine(self):
        self.bind()
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 17)) as launch:
            self.assertEqual(host.main(["--sudo", "42", "id", "-u"]), 17)
            launch.assert_called_once_with(["sudo", "-n", "--", "id", "-u"])

    def test_cannot_redirect_an_enrolled_host(self):
        self.bind()
        with patch("subprocess.run") as launch:
            for args in (["43", "id"], ["--host", "web", "42", "id"],
                         ["--config", "config", "42", "id"], ["--config", "", "42", "id"]):
                with self.subTest(args=args):
                    self.assertNotEqual(host.main(args), 0)
            launch.assert_not_called()

    def test_changed_machine_or_hostname_cannot_execute(self):
        self.bind()
        with patch("subprocess.run") as launch:
            with patch("socket.gethostname", return_value="other"):
                self.assertNotEqual(host.main(["42", "id"]), 0)
            self.machine.write_text("a" * 32)
            self.assertNotEqual(host.main(["42", "id"]), 0)
            self.assertNotEqual(host.main(["--mode"]), 0)
            self.assertNotEqual(host.main(["--bind-local", "42"]), 0)
            self.machine.unlink()
            self.assertNotEqual(host.main(["42", "id"]), 0)
            launch.assert_not_called()

    def test_broken_registration_never_falls_back_to_ssh(self):
        self.bind()
        with patch("subprocess.run") as launch:
            for data in ("not json", "{}", "[]", '{"id":0}', '{"id":"42"}'):
                self.file.write_text(data)
                self.assertNotEqual(host.main(["42", "id"]), 0)
            self.file.unlink()
            self.assertNotEqual(host.main(["42", "id"]), 0)
            launch.assert_not_called()

    def test_refuse_missing_or_invalid_machine_identity(self):
        for value in ("", "uninitialized", "0" * 32):
            self.machine.write_text(value)
            self.assertNotEqual(host.main(["--bind-local", "42"]), 0)
            self.assertFalse(self.file.exists())

    def test_modes_reject_extra_arguments(self):
        for args in (["--bind-local", "0"], ["--bind-local", "-1"], ["--bind-local", "42", "id"],
                     ["--mode", "42", "id"], ["--mode", "--bind-local", "42"]):
            with self.subTest(args=args), self.assertRaises(SystemExit) as result:
                host.main(args)
            self.assertEqual(result.exception.code, 2)
        self.assertFalse(self.file.exists())
