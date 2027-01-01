"""#18: только подтверждённый владелец получает свои R и токен.

Даже при совпадении ID диалогов подмена сессии и отмена выбора
не разрешают запуск. Новый выбор меняет токен, повторный вход — нет.
"""
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


TELETHON = """
import getpass, json, os
from pathlib import Path
from types import SimpleNamespace as NS

getpass.getpass = lambda *a: '12345'
functions = NS(messages=NS(GetDialogFiltersRequest=object),
               account=NS(GetAuthorizationsRequest=object))
types = utils = NS()

class TelegramClient:
    def __init__(self, session, *args, **kwargs):
        self.path = Path(session)
        self.session = NS()
    def connect(self): self.connected = True
    def disconnect(self): self.connected = False
    def is_connected(self): return self.connected
    def is_user_authorized(self): return self.path.is_file()
    def send_code_request(self, phone): return NS(phone_code_hash='fake')
    def sign_in(self, **kwargs):
        self.path.write_text(os.environ['LOGIN_AS'])
        return self.get_me()
    def log_out(self):
        self.path.unlink()
        return True
    def get_me(self):
        owner = json.loads(self.path.read_text())
        if owner == 'offline': raise OSError('PRIVATE')
        home = Path.home()
        if (home/'delay_second').exists() and (home/'checked').exists():
            import time
            time.sleep(3)
            (home/'refused').touch()
            raise OSError('PRIVATE')
        if (self.path.parent/'swap').exists():
            (self.path.parent/'swap').replace(self.path)
        if (self.path.parent/'revoke').exists():
            (self.path.parent/'config.json').unlink()
        Path.home().joinpath('checked').write_text(str(owner))
        return NS(id=owner) if owner is not None else None
    def __call__(self, request): return NS(filters=[])
    def iter_dialogs(self, **kwargs):
        for i in range(11, 17):
            yield NS(id=i, name=str(i), entity=NS(), date=None,
                     is_group=False, is_channel=False)
"""


def install_telegram(cli):
    fake = cli/'telethon'
    fake.mkdir(exist_ok=True)
    (fake/'__init__.py').write_text(TELETHON)
    (fake/'sync.py').write_text('from . import TelegramClient, functions\n')
    (fake/'errors.py').write_text('class SessionPasswordNeededError(Exception): pass\n')


PICKER = """
def fake_run(self):
    import os, json
    from pathlib import Path
    home = Path.home()
    (home/'menu').write_text(json.dumps([sorted(self.chosen), sorted(self.writes),
                                         (home/'checked').read_text()]))
    choice = json.loads(os.environ['CHOICE'])
    if choice is not None:
        return tuple(map(set, choice))
Picker.run = fake_run
"""

TMUX = """
import shlex, subprocess, sys
from pathlib import Path
if sys.argv[1] == 'new-session':
    subprocess.run(shlex.split(sys.argv[-1]))
elif sys.argv[1] == 'has-session':
    sys.exit(not (Path.home()/'started').exists())
elif sys.argv[1] != 'list-sessions':
    sys.exit(2)
"""

MCP = """
import json, os
from pathlib import Path
home = Path.home()
(home/'started').touch()
assert os.getenv('PYTHON_DOTENV_DISABLED') == '1'
assert not any(k.startswith('TELEGRAM_SESSION_') and k != 'TELEGRAM_SESSION_NAME' for k in os.environ)
key = (home/'.config/tg-aitool/token').read_text().strip()
(home/'started').write_text(json.dumps([
    os.getenv('TELEGRAM_ALLOWED_CHAT_IDS'),
    bool(key) and os.getenv('TELEGRAM_MCP_HTTP_TOKEN') == key]))
"""


class OwnerFlow(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        slot = self.home/'.local/share/tgai/v0.1.3-new'
        self.cli = cli = slot/'tg-aitool'
        cli.mkdir(parents=True)
        root = Path(__file__).resolve().parent
        for src in [root/'tgai', *root.glob('*.py')]:
            if not src.name.startswith('test_'):
                shutil.copyfile(src, cli/src.name)
        (cli/'.venv/bin').mkdir(parents=True)
        python = cli/'.venv/bin/python'
        python.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} "$@"\n')
        python.chmod(0o700)
        (cli/'sitecustomize.py').write_text(
            'import sys\nsys.stdin.isatty = sys.stdout.isatty = lambda: True\n')
        install_telegram(cli)
        with (cli/'diagnostics.py').open('a') as out:
            out.write("\nADDRESS = ('127.0.0.1', 0)\n")
        with (cli/'picker.py').open('a') as out:
            out.write(PICKER)
        for path, code in [(cli/'tmux', TMUX), (slot/'telegram-mcp/.venv/bin/telegram-mcp', MCP)]:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f'#!{sys.executable}\n' + code)
            path.chmod(0o700)

        base = self.home/'.config/tg-aitool'
        base.mkdir(parents=True)
        (base/'auth.json').write_text(json.dumps(dict(api_id=123, api_hash='a'*32)))
        self.session = base/'aitool.session'
        self.session.write_text('101')
        self.config = base/'config.json'
        self.config.write_text('{"allowed_chat_ids":[11],"write_chat_ids":[12]}')
        self.token = base/'token'
        self.token.write_text('x'*43)
        self.token.chmod(0o600)
        self.started = self.home/'started'
        self.menu = self.home/'menu'

    def command(self, cmd, *, owner=101, choice=None, answer=b'y\n'):
        for marker in (self.started, self.menu, self.home/'checked'):
            marker.unlink(missing_ok=True)
        env = dict(HOME=str(self.home), PATH=str(self.cli), PYTHONPATH=str(self.cli),
                   TELEGRAM_SESSION_STRING='PRIVATE', TELEGRAM_SESSION_NAME_EXTRA='PRIVATE',
                   PYTHONNOUSERSITE='1', LOGIN_AS=str(owner), CHOICE=json.dumps(choice))
        result = subprocess.run([sys.executable, self.cli/'tgai', *cmd.split()], cwd=self.home,
                                env=env, input=answer, capture_output=True, timeout=15)
        self.assertFalse(any(s in result.stderr for s in (b'Traceback', b'PRIVATE', b'101', b'202')), cmd)
        if result.returncode or cmd not in ('mcptoken', 'mcptoken renew'):
            self.assertFalse(b'Bearer ' in result.stdout + result.stderr)
            if self.token.exists():
                self.assertFalse(self.token.read_bytes() in result.stdout + result.stderr)
        self.output = result.stdout
        self.error = result.stderr
        self.assertGreaterEqual(result.returncode, 0)
        if cmd not in ('start', '_run'):
            self.assertFalse(self.started.exists())
        return result.returncode

    def denied(self):
        for cmd in ('_run', 'start'):
            with self.subTest(command=cmd):
                status = self.command(cmd)
                self.assertFalse(self.started.exists(), 'MCP launched')
                self.assertNotEqual(status, 0)

    def save(self, read=13, write=14):
        self.assertEqual(self.command('permissions', choice=[[read], [write]]), 0)
        self.rights(read, write)

    def rights(self, read, write):
        data = json.loads(self.config.read_text())
        self.assertEqual(data['allowed_chat_ids'], [read])
        self.assertEqual(data['write_chat_ids'], [write])

    def launched(self, read):
        saved = self.token.read_bytes()
        self.assertEqual(self.command('_run'), 0)
        self.assertEqual(json.loads(self.started.read_text()), [str(read), True])
        self.assertTrue(self.token.read_bytes() == saved)

    def rotated(self, previous):
        self.assertEqual(self.token.stat().st_mode & 0o777, 0o600)
        key = self.token.read_text().strip()
        self.assertTrue(len(key) >= 32 and key != previous, 'Expected a fresh token')

    def relogin(self, owner):
        self.assertEqual(self.command('logout'), 0)
        self.assertFalse(self.session.exists())
        self.assertEqual(self.command('login', owner=owner), 0)
        self.assertEqual(self.session.read_text(), str(owner))

    def test_legacy_denied(self):
        self.denied()

    def test_first_selection(self):
        old = self.token.read_text().strip()
        self.save()
        with self.subTest(check='initial selection'):
            self.assertEqual(json.loads(self.menu.read_text()), [[], [], '101'])
        with self.subTest(check='rotation'):
            self.rotated(old)
        self.launched(13)

    def test_same_owner(self):
        self.save()
        old = self.token.read_bytes()
        self.relogin(101)
        self.rights(13, 14)
        self.assertTrue(self.token.read_bytes() == old)
        self.launched(13)
        self.save(15, 16)
        self.assertEqual(json.loads(self.menu.read_text()), [[13], [14], '101'])
        self.assertTrue(self.token.read_bytes() == old)

    def test_token_display_rotation_and_owner_check(self):
        self.save()
        old = self.token.read_bytes()
        self.assertEqual(self.command('mcptoken'), 0)
        self.assertTrue(b'Authorization: Bearer ' + old in self.output)
        self.assertEqual(self.command('mcptoken renew', answer=b'n\n'), 0)
        self.assertTrue(old == self.token.read_bytes())
        self.assertFalse(b'Bearer ' in self.output)
        self.assertEqual(self.command('mcptoken renew'), 0)
        self.rotated(old.decode())
        self.launched(13)
        current = self.token.read_bytes()
        self.session.write_text('202')
        for cmd in ('mcptoken', 'token', 'mcptoken renew'):
            self.assertNotEqual(self.command(cmd), 0)
            self.assertTrue(current == self.token.read_bytes())

    def test_session_replaced_without_login(self):
        self.save()
        self.session.write_text('202')
        self.denied()

    def test_external_change_during_account_check(self):
        self.save()
        (self.session.parent/'swap').write_text('202')
        self.assertNotEqual(self.command('_run'), 0)
        self.assertFalse(self.started.exists())
        self.assertEqual(self.session.read_text(), '202')
        self.session.write_text('101')
        (self.session.parent/'revoke').touch()
        self.assertNotEqual(self.command('_run'), 0)
        self.assertFalse(self.started.exists())
        self.assertFalse(self.config.exists())

    def test_unknown_owner(self):
        self.save()
        self.session.write_text('null')
        self.assertNotEqual(self.command('permissions', choice=[[15], [16]]), 0)
        self.assertFalse(self.menu.exists())
        self.denied()

    def test_error_or_invalid_id(self):
        self.save()
        before = self.config.read_bytes(), self.token.read_bytes()
        for value in (True, 101.0, '101', 0, -1, 'offline'):
            with self.subTest(value=value):
                self.session.write_text(json.dumps(value))
                self.assertNotEqual(self.command('_run'), 0)
                self.assertFalse(self.started.exists())
                self.assertNotEqual(self.command('permissions', choice=[[15], [16]]), 0)
                self.assertFalse(self.menu.exists())
                self.assertTrue(before == (self.config.read_bytes(), self.token.read_bytes()))

    def test_running_update_does_not_adopt_legacy_permissions(self):
        import updater as u
        store = self.home/'.local/share/tgai'
        old, target = 'v0.1.2-old', 'v0.1.3-new'
        before = self.config.read_bytes(), self.token.read_bytes()
        results = []

        def start(cli=None):
            slot = u.slots()[0]
            status = self.command('start') if slot == target else 0
            results.append((slot, status, self.started.exists(), b'tgai permissions' in self.error if status else False))
            if status:
                raise subprocess.CalledProcessError(status, ['tgai', 'start'])

        with (patch.multiple(u, STORE=store, STATE=store/'slots.json',
                             LOCK=self.config.parent/'lock', start_checked=start),
              patch.object(u, 'verify'), patch.object(u.lifecycle, 'stop'),
              patch.object(u.lifecycle, 'running', side_effect=[True, False, False, False])):
            u.activate(old, None)
            with self.assertRaises(ValueError):
                u.switch(target, old, None)
            self.assertEqual(results, [(target, 1, False, True), (old, 0, False, False)])
            self.assertEqual(u.slots(), [old, None])
            u.switch(target, old, None)
            self.assertEqual(u.slots(), [target, old])
            self.assertEqual(len(results), 2)
        self.assertTrue(before == (self.config.read_bytes(), self.token.read_bytes()))

    def test_other_owner_cancel_then_save(self):
        self.save()
        previous = self.token.read_text().strip()
        self.relogin(202)
        self.denied()
        before = self.config.read_bytes() if self.config.exists() else None
        self.assertEqual(self.command('permissions'), 0)
        with self.subTest(check='cancel'):
            self.assertEqual(json.loads(self.menu.read_text()), [[], [], '202'])
            self.assertTrue((self.config.read_bytes() if self.config.exists() else None) == before)
        self.denied()
        self.save(15, 16)
        with self.subTest(check='rotation'):
            self.rotated(previous)
        self.launched(15)


if __name__ == '__main__':
    unittest.main()
