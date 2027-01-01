"""#24: ошибочные права блокируют запуск и Telegram, но не ручную правку."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import access
from account import binding
from test_owner_flow import install_telegram


class ConfigValidation(unittest.TestCase):
    def test_partial_list_and_malformed_json(self):
        for data in (b'\xff', b'', b'{"a":NaN}', b'{"a":-Infinity}', b'{"a":1e999}', br'{"a":"\ud800"}',
                     b'{"allowed_chat_ids":[1,2,null]}', b'{"write_chat_ids":[-42,"3"]}'):
            with self.subTest(data=data), self.assertRaises(access.ConfigError):
                access.parse_config(data)

    def test_missing_first_file_and_unreadable_path(self):
        with tempfile.TemporaryDirectory() as home:
            path = Path(home) / 'config.json'
            self.assertEqual(access.load_config(path), (None, {}))
            path.mkdir()
            with self.assertRaisesRegex(access.ConfigError, 'tgai config'):
                access.load_config(path)
            path.rmdir()
            os.mkfifo(path)
            with self.assertRaisesRegex(access.ConfigError, 'tgai config'):
                access.load_config(path)

    def test_invalid_number_cannot_be_written(self):
        with tempfile.TemporaryDirectory() as home:
            path = Path(home) / 'config.json'
            with self.assertRaises(ValueError):
                access.save_config(path, None, {'extra': float('inf')})
            self.assertEqual(list(path.parent.iterdir()), [])


def executable(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(0o700)


class ConfigErrors(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = self.home = Path(tmp.name)
        cli = home / ".local/share/tgai/slot/cli"
        (cli / ".venv/bin").mkdir(parents=True)
        (cli / ".venv/bin/python").symlink_to(sys.executable)
        src = Path(__file__).resolve().parent
        for file in [src / "tgai", *src.glob("*.py")]:
            if not file.name.startswith("test_"):
                shutil.copyfile(file, cli / file.name)
        self.cli = cli / "tgai"
        data = home / ".config/tg-aitool"
        data.mkdir(parents=True)
        self.config = data / "config.json"
        (data / "auth.json").write_text('{"api_id":1,"api_hash":"fake"}')
        (data / "aitool.session").touch()
        (data / "token").write_text("x" * 32)
        self.effect = home / "effect"
        executable(home / "tmux", '''
case "$1" in
    has-session) test -f "$HOME/effect" ;;
    list-sessions) if test -f "$HOME/effect"; then echo tgai; fi ;;
    *) echo "$1" > "$HOME/effect" ;;
esac
''')
        executable(cli.parent / "telegram-mcp/.venv/bin/telegram-mcp",
                   'echo "MCP:$TELEGRAM_ALLOWED_CHAT_IDS" > "$HOME/effect"')
        (home / "sitecustomize.py").write_text("""
import sys
sys.stdin.isatty = sys.stdout.isatty = lambda: True
""")
        (cli / "telethon").mkdir()
        (cli / "telethon/__init__.py").write_text("functions = types = utils = None")
        (cli / "telethon/sync.py").write_text("""
from pathlib import Path
def TelegramClient(*args, **kwargs):
    (Path.home() / 'effect').write_text('Telegram')
    raise SystemExit(90)
""")

    def invoke(self, cmd):
        self.effect.unlink(missing_ok=True)
        return subprocess.run(
            [sys.executable, self.cli, cmd], cwd=self.home, timeout=10,
            env=dict(HOME=str(self.home), PATH=str(self.home),
                     PYTHONPATH=str(self.home), EDITOR="editor"),
            stdin=subprocess.DEVNULL, capture_output=True, text=True)

    def rejected(self, cmd, raw):
        self.config.write_text(raw)
        result = self.invoke(cmd)
        output = result.stdout + result.stderr
        self.assertEqual(self.config.read_text(), raw)
        if self.effect.exists():
            self.fail(self.effect.read_text())
        self.assertGreater(result.returncode, 0)
        self.assertNotRegex(output, "Traceback|PRIVATE|987654321")
        self.assertIn("tgai config", output)
        self.assertLess(len(output), 300)

    def test_bad_config(self):
        cases = ['{"PRIVATE":', '["PRIVATE"]', 'null', '{"allowed_chat_ids":[1],"extra":1e999}',
                 '{"allowed_chat_ids":[],"allowed_chat_ids":[987654321]}']
        for field in ("allowed_chat_ids", "write_chat_ids"):
            for invalid in ("PRIVATE", [True], [1.0], ["987654321"], [0], [777000]):
                cfg = dict(allowed_chat_ids=[987654321], write_chat_ids=[], note="PRIVATE")
                cfg[field] = invalid
                cases.append(json.dumps(cfg))
        for cmd in ("start", "_run", "permissions"):
            for raw in cases:
                with self.subTest(cmd=cmd, raw=raw):
                    self.rejected(cmd, raw)

    def test_write_only(self):
        for cmd in ("start", "_run"):
            with self.subTest(cmd=cmd):
                self.rejected(cmd, '{"allowed_chat_ids":[],"write_chat_ids":[987654321]}')

    def test_dangling_config_does_not_open_telegram(self):
        self.config.symlink_to(self.home / 'PRIVATE')
        result = self.invoke('permissions')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.effect.exists())
        self.assertTrue(self.config.is_symlink())
        self.assertIn('tgai config', result.stderr)
        self.assertNotRegex(result.stderr, "Traceback|PRIVATE")
        repair = self.invoke('config')
        self.assertNotEqual(repair.returncode, 0)
        self.assertIn('ссылк', repair.stderr)
        self.assertNotRegex(repair.stderr, 'Traceback|PRIVATE')
        self.assertFalse(self.config.exists())
        self.assertTrue(self.config.is_symlink())

    def test_repair(self):
        self.config.write_text('{"PRIVATE":')
        repaired = dict(allowed_chat_ids=[-42], write_chat_ids=[73], owner_id=101,
                        token_binding=binding(101, 'x' * 32))
        executable(self.home/'editor', f"""echo '{json.dumps(repaired)}' > "$1" """)
        # A separate venv probe ignores PYTHONPATH and checks the confirmed account.
        install_telegram(self.cli.parent)
        (self.config.parent/'aitool.session').write_text('101')
        # This shell stub has no pane. test_stop exercises real /proc and tmux.
        with (self.cli.parent/'lifecycle.py').open('a') as out:
            out.write("\ndef server_pane(server, lock, *, deadline=None): return '%1'\n")
        with (self.cli.parent/'diagnostics.py').open('a') as out:
            out.write("\ndef check_port(): pass\ndef http_status(timeout): return 401\n")
        for cmd in ("config", "start", "_run"):
            result = self.invoke(cmd)
            self.assertEqual(result.returncode, 0, result.stderr)
            if cmd == "start":
                self.assertEqual(self.effect.read_text().strip(), "new-session")
        self.assertEqual(self.effect.read_text().strip(), "MCP:-42")


if __name__ == "__main__":
    unittest.main()
