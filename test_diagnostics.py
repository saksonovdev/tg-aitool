import fcntl
import io
import os
import subprocess
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import diagnostics


SECRET = 'synthetic-only-doctor-secret'


class DoctorTests(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, HOME=str(home)))
        self.cli = home / 'tg-aitool'
        self.server = home / 'telegram-mcp' / '.venv/bin/telegram-mcp'
        self.config = home / 'config'
        self.cli.mkdir()
        self.server.parent.mkdir(parents=True)
        self.config.mkdir(mode=0o700)
        token = self.config / 'token'
        token.touch(mode=0o600)
        token.write_text(SECRET)
        self.lock = self.enterContext((self.config / 'lock').open('a'))
        fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

        self.running = self.enterContext(patch('diagnostics.lifecycle.running', return_value=True))
        self.pane = self.enterContext(patch('diagnostics.lifecycle.server_pane', return_value='%2'))
        result = subprocess.CompletedProcess(['tmux'], 0, stdout='123', stderr=SECRET)
        self.tmux = self.enterContext(patch('diagnostics.lifecycle.tmux', return_value=result))
        self.http = self.enterContext(patch('diagnostics.http_status', return_value=401))

    def check_doctor(self, expected):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            result = diagnostics.doctor(self.cli, self.config)
        self.assertNotIn(SECRET, output.getvalue())
        self.assertIs(result, expected)

    def test_healthy(self):
        self.check_doctor(True)
        self.running.assert_called_once_with()
        self.pane.assert_called_once_with(self.server, self.config / 'lock')
        self.assertIn('%2', self.tmux.call_args.args)
        self.http.assert_called_once_with()

    def test_stopped_with_busy_lock(self):
        self.running.return_value = False
        self.check_doctor(False)
        self.http.assert_not_called()

    def test_free_lock(self):
        fcntl.flock(self.lock, fcntl.LOCK_UN)
        self.check_doctor(False)

    def test_foreign_pane(self):
        self.pane.side_effect = SystemExit(SECRET)
        self.check_doctor(False)
        self.http.assert_not_called()

    def test_http_accepts_anonymous_request(self):
        self.http.return_value = 200
        self.check_doctor(False)
        self.http.assert_called_once_with()

    def test_http_timeout(self):
        self.http.side_effect = TimeoutError(SECRET)
        self.check_doctor(False)


class AnonymousProbe(unittest.TestCase):
    def test_partial_headers_cannot_prolong_the_read(self):
        closed = threading.Event()
        with patch.object(diagnostics.http.client, 'HTTPConnection') as connect:
            connection = connect.return_value
            connection.sock.shutdown.side_effect = lambda how: closed.set()
            connection.getresponse.side_effect = lambda: closed.wait(2) and connection
            with self.assertRaises(TimeoutError):
                diagnostics.http_status(timeout=.05)
            self.assertTrue(closed.is_set())
            connection.request.assert_called_once_with(
                'POST', '/mcp', '{}', {'Content-Type': 'application/json'})
            connection.close.assert_called_once_with()


class RevisionIsolation(unittest.TestCase):
    def test_revision_ignores_external_git_dir(self):
        import os, subprocess, tempfile
        from pathlib import Path
        from unittest.mock import patch
        import diagnostics
        root=Path(__file__).resolve().parent
        env={k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
        want=subprocess.check_output(['git','rev-parse','--short=12','HEAD'],cwd=root,env=env,text=True).strip()
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{'GIT_DIR':tmp}):
            self.assertEqual(diagnostics.revision(root),want)
            self.assertEqual(diagnostics.revision(root/'docs'),'недоступна')


if __name__ == '__main__':
    unittest.main()
