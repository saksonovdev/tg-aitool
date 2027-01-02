import fcntl
import os
from pathlib import Path
import pty
import select
import shutil
import struct
import subprocess
import sys
import tempfile
import termios
import time
import unittest
from unittest.mock import patch

import install_launcher


ROOT = Path(__file__).resolve().parent
PROMPT = b'[\xd0\xb4\xd0\xb0/N] '
MODULES = ('tgai', 'uninstall.py', 'install_launcher.py', 'launcher.py',
           'updater.py', 'diagnostics.py', 'lifecycle.py')


class UninstallBase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.bin = self.home / 'prefix/bin'
        self.bin.mkdir(parents=True)
        self.source = self.home / 'tgai-020/tg-aitool'
        self.source.mkdir(parents=True)
        for name in MODULES:
            shutil.copyfile(ROOT / name, self.source / name)
        (self.source / 'tgai').chmod(0o700)
        for name, content in (
            ('VERSION', '0.2.0\n'),
            ('bootstrap.py', '# fixture\n'),
            ('release.json', '{"schema":1,"version":"0.2.0","telegram_mcp":"' + 'a' * 40 + '"}\n'),
        ):
            (self.source / name).write_text(content)
        (self.source / '.git').mkdir()
        self.source_env = self.source / '.venv'
        self.source_env.mkdir()
        (self.source_env / 'marker').write_text('source')
        self.server = self.source.parent / 'telegram-mcp'
        self.server.mkdir()
        (self.server / 'pyproject.toml').write_text(
            '[project]\nname = "telegram-mcp"\nversion = "3.5.96"\n')
        (self.server / '.git').mkdir()
        (self.server / 'telegram_mcp').mkdir()
        (self.server / 'telegram_mcp/__init__.py').write_text('')
        self.server_env = self.server / '.venv'
        self.server_env.mkdir()
        (self.server_env / 'marker').write_text('server')
        self.config = self.home / '.config/tg-aitool'
        self.config.mkdir(parents=True)
        self.token = self.config / 'token'
        self.token.write_text('synthetic-secret-token-value')
        (self.config / 'auth.json').write_text('{"api_id":1,"api_hash":"synthetic-hash"}')
        (self.config / 'aitool.session').write_text('synthetic-session')
        (self.config / 'config.json').write_text('{"allowed_chat_ids":[-1000000001001]}')
        self.store = self.home / '.local/share/tgai'
        slot = self.store / 'v0.2.0-test' / 'tg-aitool'
        slot.mkdir(parents=True)
        (slot / 'marker').write_text('slot')
        (self.store / 'v0.2.0-test' / 'telegram-mcp/.venv').mkdir(parents=True)
        self.launcher = self.bin / 'tgai'
        self.launcher.write_bytes(install_launcher.payload(self.source))
        self.launcher.chmod(0o700)
        self.tmux = self.bin / 'tmux'
        self.tmux.write_text("#!/bin/sh\n"
                             "touch \"$HOME/tmux-called\"\n"
                             "echo 'no server running on /tmp/tgai-fixture' >&2\n"
                             "exit 1\n")
        self.tmux.chmod(0o700)
        self.keep = self.bin / 'keep.txt'
        self.keep.write_text('keep')
        base = dict(os.environ)
        for key in list(base):
            if key.startswith(('PYTHON', 'TELEGRAM_', 'MCP_', 'TGAI_')) or key in ('VIRTUAL_ENV', 'TMPDIR'):
                base.pop(key, None)
            if key.startswith('GIT_'):
                base.pop(key)
        base.update(HOME=str(self.home), PATH=str(self.bin) + ':/usr/bin:/bin', LANG='en_US.UTF-8')
        self.env = base

    def run_pty(self, args=(), answers=(), *, cwd=None, env=None, command=None):
        master, slave = pty.openpty()
        try:
            import fcntl as _fcntl
            _fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 40, 120, 0, 0))
        except OSError:
            pass
        argv = command or [sys.executable, str(self.launcher), *args]
        proc = subprocess.Popen(
            argv, cwd=str(cwd or self.home), env=env or self.env,
            stdin=slave, stdout=slave, stderr=slave, close_fds=True, start_new_session=True,
        )
        os.close(slave)
        pending = [answer.encode() for answer in answers]
        sent = 0
        output = b''
        deadline = time.monotonic() + 15
        try:
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise AssertionError('uninstall timed out: ' + output.decode(errors='replace')[-1000:])
                ready, _, _ = select.select([master], [], [], min(0.05, remaining))
                if ready:
                    try:
                        chunk = os.read(master, 4096)
                    except OSError:
                        chunk = b''
                    if chunk:
                        output += chunk
                    elif proc.poll() is not None:
                        break
                while sent < len(pending) and output.count(PROMPT) > sent:
                    os.write(master, pending[sent] + b'\n')
                    sent += 1
                if proc.poll() is not None:
                    while select.select([master], [], [], 0.02)[0]:
                        try:
                            chunk = os.read(master, 4096)
                        except OSError:
                            chunk = b''
                        if not chunk:
                            break
                        output += chunk
                    break
            code = proc.wait(timeout=3)
        except BaseException:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            raise
        finally:
            os.close(master)
        return code, output.decode(errors='replace')

    def run_plain(self, args=()):
        return subprocess.run([sys.executable, str(self.launcher), *args], cwd=self.home,
                              env=self.env, capture_output=True, text=True, timeout=10)

    def assert_unchanged(self):
        self.assertTrue(self.launcher.is_file())
        self.assertIn('synthetic-secret-token-value', self.token.read_text())
        self.assertTrue((self.config / 'config.json').is_file())
        self.assertTrue((self.store / 'v0.2.0-test/tg-aitool/marker').is_file())
        self.assertTrue((self.source / 'tgai').is_file())
        self.assertTrue((self.source_env / 'marker').is_file())
        self.assertTrue((self.server / 'pyproject.toml').is_file())
        self.assertTrue((self.server_env / 'marker').is_file())
        self.assertTrue(self.keep.is_file())

    def test_help_lists_uninstall_once(self):
        result = self.run_plain(['help'])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count('uninstall [--purge]'), 1)

    def test_legacy_launcher_template_matches_v012(self):
        import hashlib
        _, legacy = install_launcher._templates()
        self.assertEqual(hashlib.sha256(legacy.encode()).hexdigest(),
                         'f9a3800debd72b77861b93334a6fab9ec60c8b5c2a21150635b0f426a66a9226')

    def test_noninteractive_and_invalid_arguments_do_nothing(self):
        plain = self.run_plain(['uninstall'])
        self.assertNotEqual(plain.returncode, 0)
        self.assertIn('Только в терминале', plain.stderr)
        self.assert_unchanged()
        code, output = self.run_pty(['uninstall', '--bogus'])
        self.assertNotEqual(code, 0)
        self.assertIn('Использование: tgai uninstall [--purge]', output)
        self.assertNotIn('[да/N]', output)
        self.assert_unchanged()
        code, output = self.run_pty(['uninstall'], ['n'])
        self.assertEqual(code, 0, output)
        self.assertIn('Без изменений', output)
        self.assert_unchanged()
        self.assertFalse((self.home / 'tmux-called').exists())

    def test_purge_from_installation_directory_refused_before_prompt(self):
        code, output = self.run_pty(['uninstall', '--purge'], cwd=self.source)
        self.assertNotEqual(code, 0)
        self.assertIn('--purge', output)
        self.assertNotIn('[да/N]', output)
        self.assert_unchanged()

    def test_normal_uninstall_removes_runtime_and_reinstall_works(self):
        self.backup = self.bin / 'tgai.before-stable'
        self.backup.write_bytes(install_launcher.OLD_WRAPPER)
        code, output = self.run_pty(['uninstall'], ['да'])
        self.assertEqual(code, 0, output)
        self.assertIn('Установка tgai удалена', output)
        self.assertIn('Исходные копии сохранены', output)
        for secret in ('synthetic-secret-token-value', 'synthetic-hash', 'synthetic-session'):
            self.assertNotIn(secret, output)
        for gone in (self.launcher, self.backup, self.config, self.store,
                     self.source_env, self.server_env, self.bin / '.tgai-install.lock'):
            self.assertFalse(os.path.lexists(gone), gone)
        self.assertTrue(self.keep.is_file())
        for kept in (self.source / 'tgai', self.source / 'VERSION', self.source / '.git',
                     self.server / 'pyproject.toml', self.server / '.git'):
            self.assertTrue(os.path.lexists(kept), kept)
        self.assertTrue(self.source.parent.is_dir())
        install_launcher.publish(self.source, self.launcher)
        self.assertTrue(install_launcher.owned(self.source, self.launcher))
        reinstall = subprocess.run([sys.executable, str(self.launcher), 'version'],
                                   cwd=self.home, env=self.env, capture_output=True,
                                   text=True, timeout=10)
        self.assertEqual(reinstall.returncode, 0, reinstall.stderr)
        self.assertIn('tgai-tool dev (цель 0.2.0)', reinstall.stdout)
        self.assertIn('telegram-mcp git-aaaaaaaaaaaa', reinstall.stdout)

    def test_legacy_launcher_and_symlink_backup_are_recognized(self):
        template, legacy = install_launcher._templates()
        data = install_launcher._render(legacy, self.source)
        self.launcher.write_bytes(data)
        self.assertTrue(install_launcher.owned(self.source, self.launcher))
        self.backup = self.bin / 'tgai.before-stable'
        self.backup.symlink_to(self.source / 'tgai')
        code, output = self.run_pty(['uninstall'], ['да'])
        self.assertEqual(code, 0, output)
        self.assertFalse(os.path.lexists(self.launcher))
        self.assertFalse(os.path.lexists(self.backup))
        self.assertFalse(os.path.lexists(self.config))
        self.assertFalse(os.path.lexists(self.source_env))

    def test_purge_removes_source_pair_and_empty_parent(self):
        code, output = self.run_pty(['uninstall', '--purge'], ['да', 'да'])
        self.assertEqual(code, 0, output)
        self.assertIn('Исходные копии и окружения удалены', output)
        self.assertFalse(os.path.lexists(self.source))
        self.assertFalse(os.path.lexists(self.server))
        self.assertFalse(os.path.lexists(self.source.parent))
        self.assertFalse(os.path.lexists(self.launcher))
        self.assertFalse(os.path.lexists(self.config))
        self.assertTrue(self.keep.is_file())
        self.assertNotIn('synthetic-secret-token-value', output)

    def test_purge_second_confirmation_declined_keeps_source(self):
        code, output = self.run_pty(['uninstall', '--purge'], ['да', 'n'])
        self.assertEqual(code, 0, output)
        self.assertIn('Исходные копии останутся', output)
        self.assertTrue((self.source / 'tgai').is_file())
        self.assertTrue((self.server / 'pyproject.toml').is_file())
        self.assertFalse(os.path.lexists(self.source_env))
        self.assertFalse(os.path.lexists(self.server_env))
        self.assertFalse(os.path.lexists(self.launcher))
        self.assertFalse(os.path.lexists(self.config))
        self.assertFalse(os.path.lexists(self.store))

    def test_purge_keeps_nonempty_parent(self):
        note = self.source.parent / 'notes.txt'
        note.write_text('keep me')
        code, output = self.run_pty(['uninstall', '--purge'], ['да', 'да'])
        self.assertEqual(code, 0, output)
        self.assertFalse(os.path.lexists(self.source))
        self.assertFalse(os.path.lexists(self.server))
        self.assertTrue(note.is_file())
        self.assertEqual(note.read_text(), 'keep me')

    def test_foreign_launcher_refused_without_changes(self):
        self.launcher.write_text('#!/bin/sh\necho foreign\n')
        code, output = self.run_pty(
            command=[sys.executable, str(self.source / 'tgai'), 'uninstall'])
        self.assertNotEqual(code, 0)
        self.assertIn('не принадлежит установке', output)
        self.assertNotIn('[да/N]', output)
        self.assertEqual(self.launcher.read_text(), '#!/bin/sh\necho foreign\n')
        self.assertTrue(self.token.is_file())

    def test_foreign_backup_refused_without_changes(self):
        (self.bin / 'tgai.before-stable').write_text('foreign backup')
        code, output = self.run_pty(['uninstall'])
        self.assertNotEqual(code, 0)
        self.assertIn('Резервная копия tgai.before-stable не распознана', output)
        self.assertNotIn('[да/N]', output)
        self.assert_unchanged()

    def test_foreign_backup_symlink_refused(self):
        target = self.home / 'other/tg-aitool/tgai'
        target.parent.mkdir(parents=True)
        target.write_text('other')
        backup = self.bin / 'tgai.before-stable'
        backup.symlink_to(target)
        code, output = self.run_pty(['uninstall'])
        self.assertNotEqual(code, 0)
        self.assertIn('указывает на посторонний файл', output)
        self.assertTrue(backup.is_symlink())
        self.assertEqual(target.read_text(), 'other')
        self.assert_unchanged()

    def test_broken_server_pyproject_refused(self):
        (self.server / 'pyproject.toml').write_text('project = "notatable"\n')
        code, output = self.run_pty(['uninstall'])
        self.assertNotEqual(code, 0)
        self.assertIn('не является исходной копией telegram-mcp', output)
        self.assertNotIn('Traceback', output)
        self.assertTrue(self.launcher.is_file())
        self.assertTrue((self.source_env / 'marker').is_file())

    def test_symlink_session_lock_refused_without_touching_target(self):
        victim = self.home / 'victim-lock-new'
        (self.config / 'lock').symlink_to(victim)
        code, output = self.run_pty(['uninstall'], ['да'])
        self.assertNotEqual(code, 0)
        self.assertIn('Блокировка сессии', output)
        self.assertNotIn('[да/N]', output)
        self.assertFalse(victim.exists())
        self.assertTrue((self.config / 'lock').is_symlink())
        self.assert_unchanged()

    def test_legacy_symlink_launcher_removes_only_link(self):
        self.launcher.unlink()
        self.launcher.symlink_to(self.source / 'tgai')
        code, output = self.run_pty(['uninstall'], ['да'])
        self.assertEqual(code, 0, output)
        self.assertFalse(os.path.lexists(self.launcher))
        self.assertTrue((self.source / 'tgai').is_file())
        self.assertFalse(os.path.lexists(self.config))
        self.assertFalse(os.path.lexists(self.store))

    def test_old_wrapper_launcher_recognized_at_default_source(self):
        default = self.home / 'devel/projects/gh/saksonovdev/tg-aitool'
        default.parent.mkdir(parents=True)
        shutil.move(str(self.source), str(default))
        shutil.move(str(self.server), str(default.parent / 'telegram-mcp'))
        self.source = default
        self.server = default.parent / 'telegram-mcp'
        self.source_env = default / '.venv'
        self.server_env = self.server / '.venv'
        self.launcher.write_bytes(install_launcher.OLD_WRAPPER)
        with patch.dict(os.environ, {'HOME': str(self.home)}):
            self.assertTrue(install_launcher.owned(self.source, self.launcher))
        alias = self.home / 'alias-home'
        alias.symlink_to(self.home, target_is_directory=True)
        with patch.dict(os.environ, {'HOME': str(alias)}):
            self.assertTrue(install_launcher.owned(self.source, self.launcher))
        code, output = self.run_pty(['uninstall'], ['да'])
        self.assertEqual(code, 0, output)
        self.assertFalse(os.path.lexists(self.launcher))
        self.assertTrue((self.source / 'tgai').is_file())
        self.assertFalse(os.path.lexists(self.source_env))

    def test_corrupt_slots_direct_uninstall_does_not_traceback(self):
        (self.store / 'slots.json').write_text('not json')
        code, output = self.run_pty(
            command=[sys.executable, str(self.source / 'tgai'), 'uninstall'], answers=['да'])
        self.assertEqual(code, 0, output)
        self.assertFalse(os.path.lexists(self.store))
        self.assertFalse(os.path.lexists(self.launcher))
        self.assertTrue((self.source / 'tgai').is_file())

    def test_partial_purge_server_failure_keeps_source_and_recovers(self):
        locked = self.server / 'locked'
        locked.mkdir()
        (locked / 'file').write_text('keep')
        locked.chmod(0o500)
        def restore():
            if locked.exists():
                locked.chmod(0o700)
        self.addCleanup(restore)
        code, output = self.run_pty(['uninstall', '--purge'], ['да', 'да'])
        self.assertNotEqual(code, 0)
        self.assertIn('telegram-mcp', output)
        self.assertTrue((self.source / 'tgai').is_file())
        self.assertTrue(self.launcher.is_file())
        help_result = subprocess.run([sys.executable, str(self.launcher), 'help'],
                                     cwd=self.home, env=self.env, capture_output=True,
                                     text=True, timeout=10)
        self.assertEqual(help_result.returncode, 0, help_result.stderr)
        locked.chmod(0o700)
        shutil.rmtree(self.server)
        code, output = self.run_pty(['uninstall', '--purge'], ['да', 'да'])
        self.assertEqual(code, 0, output)
        self.assertFalse(os.path.lexists(self.source))
        self.assertFalse(os.path.lexists(self.launcher))
        self.assertFalse(os.path.lexists(self.config))
        self.assertFalse(os.path.lexists(self.store))

    def test_partial_purge_failure_keeps_launcher_for_retry(self):
        locked = self.config / 'locked'
        locked.mkdir()
        (locked / 'file').write_text('keep')
        locked.chmod(0o500)
        def restore():
            if locked.exists():
                locked.chmod(0o700)
        self.addCleanup(restore)
        code, output = self.run_pty(['uninstall', '--purge'], ['да', 'да'])
        self.assertNotEqual(code, 0)
        self.assertIn('Каталог настроек', output)
        self.assertTrue((self.source / 'tgai').is_file())
        self.assertTrue((self.server / 'pyproject.toml').is_file())
        self.assertTrue(self.launcher.is_file())
        locked.chmod(0o700)
        code, output = self.run_pty(['uninstall', '--purge'], ['да', 'да'])
        self.assertEqual(code, 0, output)
        self.assertFalse(os.path.lexists(self.launcher))
        self.assertFalse(os.path.lexists(self.source))
        self.assertFalse(os.path.lexists(self.config))
        self.assertFalse(os.path.lexists(self.store))

    def test_declining_in_clean_home_does_not_create_config_directory(self):
        shutil.rmtree(self.config)
        plain = self.run_plain(['uninstall'])
        self.assertNotEqual(plain.returncode, 0)
        self.assertFalse(os.path.lexists(self.config))
        code, output = self.run_pty(['uninstall'], ['n'])
        self.assertEqual(code, 0, output)
        self.assertFalse(os.path.lexists(self.config))
        self.assertFalse((self.home / 'tmux-called').exists())

    def test_broken_config_symlink_refused_without_changes(self):
        victim = self.home / 'missing-config-target'
        shutil.rmtree(self.config)
        self.config.symlink_to(victim, target_is_directory=True)
        code, output = self.run_pty(['uninstall'])
        self.assertNotEqual(code, 0)
        self.assertIn('обычным каталогом', output)
        self.assertTrue(self.config.is_symlink())
        self.assertFalse(victim.exists())
        self.assertTrue((self.store / 'v0.2.0-test/tg-aitool/marker').is_file())
        self.assertTrue((self.source_env / 'marker').is_file())

    def test_symlink_config_refused_without_changing_target(self):
        victim = self.home / 'victim'
        victim.mkdir()
        (victim / 'important').write_text('keep')
        shutil.rmtree(self.config)
        self.config.symlink_to(victim, target_is_directory=True)
        code, output = self.run_pty(['uninstall'])
        self.assertNotEqual(code, 0)
        self.assertIn('обычным каталогом', output)
        self.assertEqual((victim / 'important').read_text(), 'keep')
        self.assertTrue((self.store / 'v0.2.0-test/tg-aitool/marker').is_file())
        self.assertTrue((self.source_env / 'marker').is_file())

    def test_symlink_source_venv_refused_without_following(self):
        victim = self.home / 'victim-env'
        victim.mkdir()
        (victim / 'important').write_text('keep')
        shutil.rmtree(self.source_env)
        self.source_env.symlink_to(victim, target_is_directory=True)
        code, output = self.run_pty(['uninstall'])
        self.assertNotEqual(code, 0)
        self.assertIn('обычным каталогом', output)
        self.assertEqual((victim / 'important').read_text(), 'keep')
        self.assertTrue(self.token.is_file())

    def test_busy_install_lock_refused(self):
        lock = self.bin / '.tgai-install.lock'
        with lock.open('a') as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            code, output = self.run_pty(['uninstall'], ['да'])
        self.assertNotEqual(code, 0)
        self.assertIn('Идёт установка tgai', output)
        self.assertFalse((self.home / 'tmux-called').exists())
        self.assert_unchanged()

    def test_busy_update_lock_refused(self):
        lock = self.config / 'update.lock'
        with lock.open('a') as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            code, output = self.run_pty(['uninstall'], ['да'])
        self.assertNotEqual(code, 0)
        self.assertIn('Идёт обновление tgai', output)
        self.assertFalse((self.home / 'tmux-called').exists())
        self.assert_unchanged()

    def test_tmux_error_aborts_before_deleting(self):
        self.tmux.write_text("#!/bin/sh\necho denied >&2\nexit 2\n")
        code, output = self.run_pty(['uninstall'], ['да'])
        self.assertNotEqual(code, 0)
        self.assertIn('tmux', output)
        self.assert_unchanged()

    def test_verified_stop_is_called_before_delete(self):
        (self.source / 'lifecycle.py').write_text(
            'import os\nfrom pathlib import Path\n'
            'def stop(server, lock):\n'
            '    home = Path(os.environ["HOME"])\n'
            '    assert (home / ".config/tg-aitool/token").is_file()\n'
            '    assert (home / "tgai-020/tg-aitool/tgai").is_file()\n'
            '    assert (home / "tgai-020/tg-aitool/.venv/marker").is_file()\n'
            '    Path(os.environ["HOME"], "stop-called").write_text(str(server) + "\\n" + str(lock))\n'
        )
        code, output = self.run_pty(['uninstall'], ['да'])
        self.assertEqual(code, 0, output)
        calls = (self.home / 'stop-called').read_text().splitlines()
        self.assertEqual(calls, [str(self.server / '.venv/bin/telegram-mcp'),
                                 str(self.config / 'lock')])
        self.assertFalse(os.path.lexists(self.launcher))
        self.assertFalse(os.path.lexists(self.config))

    def test_uninstall_active_slot_stops_slot_server(self):
        slot = self.store / 'v0.2.0-test' / 'tg-aitool'
        for name in MODULES:
            shutil.copyfile(ROOT / name, slot / name)
        (slot / 'lifecycle.py').write_text(
            'import os\nfrom pathlib import Path\n'
            'def stop(server, lock):\n'
            '    Path(os.environ["HOME"], "stop-called").write_text(str(server) + "\\n" + str(lock))\n'
        )
        (self.store / 'slots.json').write_text('["v0.2.0-test", null]')
        code, output = self.run_pty(['uninstall'], ['да'])
        self.assertEqual(code, 0, output)
        calls = (self.home / 'stop-called').read_text().splitlines()
        self.assertEqual(calls, [str(self.store / 'v0.2.0-test/telegram-mcp/.venv/bin/telegram-mcp'),
                                 str(self.config / 'lock')])
        self.assertFalse(os.path.lexists(self.store))
        self.assertFalse(os.path.lexists(self.launcher))
        self.assertFalse(os.path.lexists(self.config))
        self.assertFalse(os.path.lexists(self.source_env))
        self.assertTrue((self.source / 'tgai').is_file())

    def test_failed_stop_keeps_everything(self):
        (self.source / 'lifecycle.py').write_text(
            'import sys\n'
            'def stop(server, lock):\n'
            '    sys.exit("Не удалось остановить MCP.")\n'
        )
        code, output = self.run_pty(['uninstall'], ['да'])
        self.assertNotEqual(code, 0)
        self.assertIn('Не удалось остановить MCP', output)
        self.assert_unchanged()
