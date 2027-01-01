"""#19: config must exclude MCP and competing commands throughout editing."""
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().with_name("tgai")
TMUX = """#!/bin/sh
case "$STATE" in
    running) printf 'other\\ntgai\\ntgai-dev\\n' ;;
    error) echo 'permission denied' >&2; exit 1 ;;
    library) echo 'tmux: failed to load library: No such file or directory' >&2; exit 1 ;;
    missing) echo 'error connecting to /fake/socket (No such file or directory)' >&2; exit 1 ;;
    stopped) echo 'no server running on /fake/socket' >&2; exit 1 ;;
    similar)
        if [ "$*" = "has-session -t =tgai" ]; then
            echo "can't find session: tgai" >&2
            exit 1
        fi
        echo 'tgai-dev' ;;
esac
"""
EDITOR = """#!/bin/sh
printf '%s\\n' "$1" >> "$HOME/opened"
if [ "$PROBE" = hold ]; then
    echo ready >&2
    read -r reply
fi
if [ "$PROBE" = child ]; then
    exec 9<&0
    (echo ready >&2; read -r reply <&9) &
fi
if [ "$PROBE" = yes ]; then
    PROBE=no RESULT=0 "$PYTHON" -B "$CLI" config
    echo "$?" > "$HOME/parallel"
    "$PYTHON" -B -c '
import fcntl, sys
with open(sys.argv[1], "a") as lock:
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("held")
' "$HOME/.config/tg-aitool/lock" > "$HOME/lock-state"
fi
exit "$RESULT"
"""


class ConfigLockTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.data = self.home / ".config/tg-aitool"
        self.data.mkdir(parents=True)
        self.config = self.data / "config.json"
        self.lock = self.data / "lock"
        self.opened = self.home / "opened"
        for name, script in (("tmux", TMUX), ("editor", EDITOR)):
            path = self.home / name
            path.write_text(script)
            path.chmod(0o700)
        self.tty_master, self.tty = pty.openpty()
        self.addCleanup(os.close, self.tty_master)
        self.addCleanup(os.close, self.tty)

    def config_command(self, state, probe="no", result=0):
        env = dict(HOME=str(self.home), PATH=str(self.home), STATE=state,
                   EDITOR=str(self.home / "editor"), PROBE=probe, RESULT=str(result),
                   PYTHON=sys.executable, CLI=str(CLI))
        proc = subprocess.run([sys.executable, "-B", str(CLI), "config"],
                              env=env, cwd=self.home, stdin=self.tty, timeout=10,
                              capture_output=True, text=True)
        self.assertNotIn("Traceback", proc.stderr)
        return proc

    def test_refusal_has_no_side_effects(self):
        for state in ("running", "error", "library", "locked"):
            for existing in (False, True):
                with self.subTest(state=state, existing=existing):
                    self.opened.unlink(missing_ok=True)
                    self.config.unlink(missing_ok=True)
                    if existing:
                        self.config.write_bytes(b'{"allowed_chat_ids":[123456]}\n')
                    before = self.snapshot()
                    with self.lock.open("a") as lock:
                        if state == "locked":
                            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        proc = self.config_command("stopped" if state == "locked" else state)
                    self.assertEqual((proc.returncode > 0, self.opened.exists(), self.snapshot()),
                                     (True, False, before), proc.stderr)

    def snapshot(self):
        if self.config.exists():
            stat = self.config.stat()
            return self.config.read_bytes(), stat.st_ino, stat.st_mtime_ns

    def test_locked_session_blocks_both_start_paths_before_reading_edits(self):
        (self.data / "auth.json").write_text("{}")
        (self.data / "aitool.session").touch()
        self.config.write_text("{")
        env = dict(HOME=str(self.home), PATH=str(self.home), STATE="stopped")
        with self.lock.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            for command in ("start", "_run"):
                with self.subTest(command=command):
                    result = subprocess.run([sys.executable, "-B", str(CLI), command],
                                            env=env, cwd=self.home, capture_output=True,
                                            text=True, timeout=5)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("Сессия занята", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
        self.assertFalse((self.data / "token").exists())

    def check_editor(self, state, result):
        proc = self.config_command(state, "yes", result)
        if result:
            self.assertGreater(proc.returncode, 0)
        else:
            self.assertEqual(proc.returncode, 0, proc.stderr)
        with self.lock.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.assertEqual(json.loads(self.config.read_text())["allowed_chat_ids"], [])
        self.assertEqual((self.opened.read_text().splitlines(),
                          (self.home / "parallel").read_text().strip() != "0",
                          (self.home / "lock-state").read_text().strip()),
                         ([str(self.config)], True, "held"))

    def test_stopped(self):
        self.check_editor("stopped", 0)

    def test_missing_socket(self):
        self.check_editor("missing", 0)

    def test_editor_keeps_lock_if_cli_exits_early(self):
        self.check_lifetime("hold")

    def test_editor_helper_does_not_keep_lock_after_editor_exit(self):
        self.check_lifetime("child")

    def check_lifetime(self, probe):
        env = dict(HOME=str(self.home), PATH=str(self.home), STATE="stopped",
                   EDITOR=str(self.home / "editor"), PROBE=probe, RESULT="0")
        with subprocess.Popen([sys.executable, "-B", str(CLI), "config"], cwd=self.home,
                              env=env, stdin=self.tty, stdout=subprocess.DEVNULL,
                              stderr=subprocess.PIPE) as parent:
            try:
                self.assertTrue(select.select([parent.stderr], [], [], 5)[0])
                self.assertEqual(parent.stderr.readline(), b"ready\n")
                if probe == "hold":
                    parent.terminate()
                parent.wait(timeout=5)
                with self.lock.open("a") as lock:
                    if probe == "hold":
                        with self.assertRaises(BlockingIOError):
                            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    else:
                        self.assertEqual(parent.returncode, 0)
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            finally:
                os.write(self.tty_master, b"done\n")
                self.assertTrue(select.select([parent.stderr], [], [], 5)[0])
                self.assertEqual(parent.stderr.read(1), b"")
        with self.lock.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_similar_session_and_editor_failure(self):
        self.check_editor("similar", 7)


if __name__ == "__main__":
    unittest.main()
