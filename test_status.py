"""#22: проверка состояний tmux без доступа к сокету пользователя.

Только точное имя подтверждает активность tmux, готовность MCP неизвестна.
Остановка требует подтверждения: смешанная диагностика, сбой или таймаут
должны дать неизвестный статус, ненулевой код и безопасное сообщение.
"""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import lifecycle


FAKE = r"""#!/bin/sh
case "$CASE" in
    timeout) exec /bin/sleep 5 ;;
    bad_bytes) printf '\377PRIVATE_MARKER\n' >&2; exit 1 ;;
    mixed) echo tgai; echo 'no server running on /synthetic/socket' >&2; exit 1 ;;
    warning) echo 'PRIVATE_MARKER' >&2; exit 0 ;;
    error) echo 'PRIVATE_MARKER: Permission denied' >&2; exit 1 ;;
    ambiguous) echo 'no server running on /synthetic/socket' >&2
               echo 'PRIVATE_MARKER: Permission denied' >&2; exit 1 ;;
    absent) echo 'no server running on /synthetic/socket' >&2; exit 1 ;;
esac
case "$1" in
    list-sessions|ls)
        echo tgai-copy
        if [ "$CASE" = active ]; then echo tgai; fi
        echo other ;;
    has-session|has)
        [ "$CASE" = active ] || [ "$3" = tgai ] ;;
    *) exit 2 ;;
esac
"""


class Status(unittest.TestCase):
    def status(self, case, cmd="status"):
        with tempfile.TemporaryDirectory() as home:
            data = Path(home) / ".config/tg-aitool"
            data.mkdir(parents=True)
            (data / 'aitool.session').touch()
            (data / 'auth.json').write_text('{}')
            if case != "missing":
                fake = Path(home) / "tmux"
                fake.write_text(FAKE)
                fake.chmod(0o700)
            result = subprocess.run(
                [sys.executable, "-B", str(Path(__file__).resolve().with_name("tgai")), cmd],
                cwd=home, env={"HOME": home, "PATH": home, "CASE": case},
                text=True, capture_output=True, timeout=8,
            )
            self.assertFalse((data / 'lock').exists())
        text = (result.stdout + result.stderr).lower()
        self.assertNotRegex(text, r"traceback|private_marker")
        return result.returncode, text

    def test_exact_session(self):
        code, text = self.status("active")
        self.assertEqual(code, 0, text)
        self.assertRegex(text, r"tmux.*(?:актив|запущ|найден|есть)")
        self.assertNotRegex(text, r"остановлен|mcp\s*[:—-]?\s*(?:готов\b|работает|доступен)")

    def test_stopped(self):
        for case in ("prefix_only", "absent"):
            with self.subTest(case=case):
                code, text = self.status(case)
                self.assertEqual(code, 0, text)
                self.assertRegex(text, r"остановлен|не запущен")

    def test_unknown(self):
        for case in ("error", "missing", "ambiguous", "timeout", "mixed", "warning", "bad_bytes"):
            with self.subTest(case=case):
                code, text = self.status(case)
                self.assertNotEqual(code, 0, text)
                self.assertRegex(text, r"неизвест|не удалось|не определ|не подтвержден")
                self.assertNotRegex(text, r"остановлен|не запущен|tmux активен")

    def test_unknown_blocks_session_commands(self):
        for cmd in ("start", "login", "permissions", "config"):
            with self.subTest(cmd=cmd):
                code, text = self.status("error", cmd)
                self.assertNotEqual(code, 0)
                self.assertIn("tmux", text)

    def test_tmux_timeout_budget(self):
        with patch.object(subprocess, 'run', side_effect=subprocess.TimeoutExpired('tmux', 2)) as run:
            with self.assertRaisesRegex(SystemExit, 'не подтверждена'):
                lifecycle.running()
        run.assert_called_once()
        self.assertEqual(run.call_args.kwargs['timeout'], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
