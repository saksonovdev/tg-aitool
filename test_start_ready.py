"""#21: start succeeds only after an anonymous 401 and verified server/lock.

A live tmux session alone, even with an unrelated HTTP responder, is insufficient.
The commands use a temporary home, simulated time and an isolated socket stub.
"""
import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import account
import diagnostics
import lifecycle
import updater


CLI = Path(lifecycle.__file__).resolve().parent
TOKEN = "fixture-secret-token-" * 2


class StartReady(unittest.TestCase):
    def invoke(self, *, ready=0, status=401, foreign=False, exited=False, occupied=False,
               replaced=False, http_delay=0):
        now = 0
        started = False
        evidence = set()
        output = io.StringIO()
        with contextlib.ExitStack() as stack:
            enter = stack.enter_context
            home = Path(enter(tempfile.TemporaryDirectory())).resolve()
            data = home / ".config/tg-aitool"
            data.mkdir(parents=True)
            (data / "auth.json").write_text('{"api_id":1,"api_hash":"PRIVATE_HASH"}')
            (data / "aitool.session").touch()
            (data / "token").write_text(TOKEN)
            (data / "config.json").write_text(json.dumps({
                'allowed_chat_ids': [-987654321], 'owner_id': 101,
                'token_binding': account.binding(101, TOKEN)}))

            def sleep(seconds):
                nonlocal now
                self.assertGreater(seconds, 0)
                now += seconds
                self.assertLess(now, 120, "unbounded readiness loop")

            def running(*, deadline=None):
                return started and not exited

            def tmux(argv, **kwargs):
                nonlocal started
                self.assertEqual(argv[0], "tmux")
                cmd = argv[1]
                code, text = 0, ""
                if cmd == "new-session":
                    self.assertFalse(started)
                    self.assertIn("tgai", argv)
                    started = True
                elif cmd == "has-session":
                    code = int(not running())
                elif cmd == "list-sessions":
                    text = "tgai-other\n" + ("tgai\n" if running() else "")
                else:
                    self.fail(f"unexpected tmux operation: {cmd}")
                return subprocess.CompletedProcess(argv, code, text, "")

            def server_pane(server, lock, *, deadline=None):
                self.assertEqual(server, CLI.parent / "telegram-mcp/.venv/bin/telegram-mcp")
                self.assertEqual(lock, data / "lock")
                if not running() or foreign or (replaced and '401' in evidence):
                    raise SystemExit("PRIVATE_ERROR")
                evidence.add("owner")
                return "%42"

            def http_status(*args, **kwargs):
                self.assertIn('owner', evidence)
                if http_delay:
                    sleep(http_delay)
                if not running() or now < ready:
                    raise ConnectionRefusedError("PRIVATE_ERROR")
                if status == 401:
                    evidence.add("401")
                return status

            enter(patch.dict(os.environ, {"HOME": str(home), "PATH": str(home)}, clear=True))
            enter(patch.object(sys, "argv", ["tgai", "start"]))
            enter(patch.object(sys, "path", [str(CLI), *sys.path]))
            enter(patch.object(subprocess, "run", tmux))
            enter(patch.object(subprocess, "Popen", side_effect=AssertionError("Popen")))
            enter(patch.object(account, "verify_owner"))
            enter(patch.multiple(updater, STORE=home/'slots', STATE=home/'slots/slots.json'))
            for name in ("kill", "killpg", "execve"):
                enter(patch.object(os, name, side_effect=AssertionError(name)))
            enter(patch.object(time, "monotonic", lambda: now))
            enter(patch.object(time, "sleep", sleep))
            enter(patch.object(lifecycle, "running", running))
            enter(patch.object(lifecycle, "server_pane", server_pane))
            enter(patch.object(lifecycle, "unlocked", lambda path: not running()))
            enter(patch.object(diagnostics, "locked", lambda path: running()))
            enter(patch.object(diagnostics, "http_status", http_status))
            enter(patch.object(socket, "create_connection", side_effect=ConnectionRefusedError))
            sock = enter(patch.object(socket, "socket")).return_value
            sock.__enter__.return_value = sock
            if occupied:
                sock.bind.side_effect = OSError("PRIVATE_ERROR")
            enter(contextlib.redirect_stdout(output))
            enter(contextlib.redirect_stderr(output))
            stack.callback(os.umask, os.umask(0o077))
            code = 0
            try:
                runpy.run_path(str(CLI / "tgai"), run_name="__main__")
            except SystemExit as exc:
                if isinstance(exc.code, str):
                    print(exc.code)
                    code = 1
                else:
                    code = exc.code or 0

        self.assertEqual(started, not occupied, output.getvalue())
        self.assertNotRegex(output.getvalue(), "fixture-secret|PRIVATE|987654321|Traceback")
        if code == 0:
            self.assertEqual(evidence, {"owner", "401"}, output.getvalue())
        else:
            self.assertTrue(output.getvalue().strip())
        return code, now

    def test_immediate(self):
        code, elapsed = self.invoke()
        self.assertEqual(code, 0)
        self.assertLess(elapsed, 2)

    def test_slow_http(self):
        code, elapsed = self.invoke(ready=2.5)
        self.assertEqual(code, 0)
        self.assertGreaterEqual(elapsed, 2.5)

    def test_early_exit(self):
        self.assertNotEqual(self.invoke(exited=True)[0], 0)

    def test_timeout(self):
        code, elapsed = self.invoke(ready=float("inf"))
        self.assertNotEqual(code, 0)
        self.assertAlmostEqual(elapsed, 20, delta=.25)

    def test_wrong_response(self):
        for status in (200, 403, 503):
            with self.subTest(status=status):
                self.assertNotEqual(self.invoke(status=status)[0], 0)

    def test_foreign_pane(self):
        self.assertNotEqual(self.invoke(foreign=True)[0], 0)

    def test_existing_http_server(self):
        self.assertNotEqual(self.invoke(occupied=True)[0], 0)

    def test_owner_lost_during_request(self):
        self.assertNotEqual(self.invoke(replaced=True)[0], 0)

    def test_response_past_deadline(self):
        self.assertNotEqual(self.invoke(http_delay=60)[0], 0)

    def test_slow_tmux_shares_deadline_before_and_after_http(self):
        now = 0

        def spend(seconds):
            nonlocal now
            now += seconds

        def tmux(argv, timeout, **kwargs):
            spend(min(1.9, timeout))
            if timeout < 1.9:
                raise subprocess.TimeoutExpired(argv, timeout)
            return subprocess.CompletedProcess(argv, 0, 'tgai\n', '')

        def slow_response(**kwargs):
            spend(1.9)
            return 401

        with (patch.object(subprocess, 'run', tmux), patch.object(time, 'monotonic', lambda: now),
              patch.object(time, 'sleep', spend), patch.object(diagnostics, 'http_status', slow_response)):
            with self.assertRaises(diagnostics.StartupError):
                diagnostics.wait_ready(None, None, timeout=3)
            self.assertAlmostEqual(now, 3)
            now = 0
            with patch.object(lifecycle, 'wait_for_server', return_value='%1'):
                with self.assertRaises(diagnostics.StartupError):
                    diagnostics.wait_ready(None, None, timeout=3)
            self.assertAlmostEqual(now, 3)

    def test_recovery_refuses_an_existing_listener_before_cli(self):
        occupied = diagnostics.StartupError('occupied')
        with (patch.object(diagnostics, 'check_port', side_effect=occupied),
              patch.object(subprocess, 'run') as command, patch.object(diagnostics, 'wait_ready') as wait):
            with self.assertRaises(diagnostics.StartupError):
                updater.start_checked(Path('previous/cli'))
            command.assert_not_called()
            wait.assert_not_called()

    def test_updater_checks_selected_and_recovery_process(self):
        with tempfile.TemporaryDirectory() as home:
            root = Path(home)
            for cli, status in ((None, 401), (root/'previous/cli', 200)):
                selected = root/'candidate/cli'
                lock = root/'lock'
                with (self.subTest(status=status),
                      patch.object(updater, 'slots', return_value=['candidate', 'previous']),
                      patch.object(updater, 'active', return_value=selected),
                      patch.object(updater, 'LOCK', lock),
                      patch.object(diagnostics, 'check_port') as port,
                      patch.object(subprocess, 'run') as command,
                      patch.object(lifecycle, 'running', return_value=True),
                      patch.object(lifecycle, 'server_pane', return_value='%1') as pane,
                      patch.object(diagnostics, 'http_status', return_value=status) as request):
                    if status == 401:
                        updater.start_checked(cli)
                    else:
                        with self.assertRaises(ValueError):
                            updater.start_checked(cli)
                    target = cli or selected
                    self.assertEqual(command.call_args.args[0][1:], [str(target/'tgai'), 'start'])
                    port.assert_called_once_with()
                    self.assertEqual(pane.call_args.args,
                                     (target.parent/'telegram-mcp/.venv/bin/telegram-mcp', lock))
                    request.assert_called_once()


if __name__ == "__main__":
    unittest.main()
