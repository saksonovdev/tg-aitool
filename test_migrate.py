"""Exercise the old entry points and real selector in an isolated HOME."""
import fcntl
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest import TestCase, mock

import install_launcher
import launcher
import migrate
import updater as u


class MigrationTests(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(mock.patch.dict(os.environ, HOME=str(self.home)))
        self.source = self.home/'dev/tg-aitool'
        self.entry = self.home/'bin/tgai'
        self.entry.parent.mkdir()
        self.backup = self.entry.with_name('tgai.before-stable')
        store = self.home/'.local/share/tgai'
        config = self.home/'.config/tg-aitool'
        config.mkdir(parents=True)
        self.settings = config/'config.json'
        self.settings.write_text('{"allowed_chat_ids":[-42],"write_chat_ids":[-43]}')
        self.enterContext(mock.patch.multiple(
            u, STORE=store, STATE=store/'slots.json', LOCK=config/'lock'))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.tty = self.enterContext(mock.patch.object(sys.stdin, 'isatty', return_value=True))
        self.answer = self.enterContext(mock.patch('builtins.input', return_value='да'))
        self.identities = {}
        self.enterContext(mock.patch.object(u, 'identity', side_effect=self.identities.__getitem__))
        self.enterContext(mock.patch.object(u, 'run', return_value=''))
        self.running = self.enterContext(mock.patch.object(u.lifecycle, 'running', return_value=False))
        self.stop = self.enterContext(mock.patch.object(u.lifecycle, 'stop'))
        self.start = self.enterContext(mock.patch.object(u, 'start_checked'))
        self.stage = self.enterContext(mock.patch.object(u, 'stage', side_effect=self.prepare))
        self.target = 'v0.1.2-new'

    def pair(self, cli, version):
        for folder in (cli, cli.parent/'telegram-mcp'):
            directory = folder/'.venv/bin'
            directory.mkdir(parents=True)
            (directory/'python').touch(mode=0o700)
        server = cli.parent/'telegram-mcp/.venv/bin/telegram-mcp'
        server.write_text(f'#!{server.parent}/python\n')
        server.chmod(0o700)
        (cli/'tgai').write_text(f'print({version!r})')
        (cli/'tgai').chmod(0o700)
        self.identities[cli] = [version, migrate.COMMITS[version], 'a'*40]
        if cli != self.source:
            u.record(cli).write_text(json.dumps(self.identities[cli]))

    def legacy(self):
        self.pair(self.source, '0.1.0')
        self.entry.symlink_to(self.source/'tgai')
        digest = hashlib.sha256(self.entry.read_bytes()).hexdigest()
        self.enterContext(mock.patch.object(migrate, 'ENTRY_HASHES', {digest}))

    def stable_slot(self):
        key = 'v0.1.1-old'
        cli = u.active(key)
        self.pair(cli, '0.1.1')
        u.activate(key, 'v0.1.0-older')
        return cli

    def stable(self):
        cli = self.stable_slot()
        install_launcher.publish(self.source, self.entry)
        return cli

    def prepare(self, tag, cli, *, expected_commit):
        self.assertEqual((tag, expected_commit), ('v0.1.2', migrate.COMMITS['0.1.2']))
        self.pair(u.active(self.target), '0.1.2')
        return self.target

    def test_from_v010_preserves_original_entry_and_settings(self):
        self.legacy()
        before = self.settings.read_bytes()
        migrate.migrate(self.source, self.entry)
        self.assertEqual(u.slots(), [self.target, None])
        self.assertEqual(self.backup.resolve(), self.source/'tgai')
        self.assertEqual(self.settings.read_bytes(), before)
        self.assertEqual(launcher.selected(u.STORE), u.active(self.target)/'tgai')
        actual = subprocess.check_output([sys.executable, '-I', self.entry, 'version'], text=True)
        self.assertEqual(actual.strip(), '0.1.2')
        migrate.migrate(self.source, self.entry)
        self.stage.assert_called_once()
        self.answer.assert_called_once()
        self.stop.assert_not_called()
        self.start.assert_not_called()

    def test_stable_without_dev_uses_active_pair_and_keeps_launcher(self):
        cli = self.stable()
        original = self.entry.stat().st_ino
        self.assertFalse(self.source.exists())
        migrate.migrate(self.source, self.entry)
        self.assertEqual(self.stage.call_args.args[1], cli)
        self.assertEqual(u.slots(), [self.target, cli.parent.name])
        self.assertEqual(self.entry.stat().st_ino, original)
        self.assertFalse(self.backup.exists())

    def test_stable_with_dangling_legacy_link_uses_the_slot(self):
        cli = self.stable()
        self.entry.unlink()
        self.entry.symlink_to(self.source/'tgai')
        self.assertFalse(self.entry.exists())
        migrate.migrate(self.source, self.entry, check=True)
        migrate.migrate(self.source, self.entry)
        self.assertEqual(self.stage.call_args.args[1], cli)
        self.assertEqual(u.slots(), [self.target, cli.parent.name])
        self.assertEqual(self.backup.readlink(), self.source/'tgai')
        self.assertFalse(self.entry.is_symlink())

    def test_stable_slot_does_not_authorize_a_foreign_link_target(self):
        self.stable()
        self.entry.unlink()
        self.entry.symlink_to(self.source/'tgai')
        self.source.mkdir(parents=True)
        foreign = self.source/'tgai'
        foreign.write_text('#!/bin/sh\nexit 42\n')
        foreign.chmod(0o700)
        before = u.STATE.read_bytes()
        for check in (True, False):
            with self.subTest(check=check), self.assertRaises(ValueError):
                migrate.migrate(self.source, self.entry, check=check)
        self.assertEqual(self.entry.readlink(), foreign)
        self.assertEqual(foreign.read_text(), '#!/bin/sh\nexit 42\n')
        self.assertFalse(os.path.lexists(self.backup))
        self.assertEqual(u.STATE.read_bytes(), before)
        self.answer.assert_not_called()
        self.stage.assert_not_called()
        self.running.assert_not_called()

    def test_missing_source_does_not_authorize_an_indirect_dangling_link(self):
        self.stable()
        self.entry.unlink()
        alias = self.home/'foreign'
        alias.symlink_to(self.source/'tgai')
        self.entry.symlink_to(alias)
        with self.assertRaises(ValueError):
            migrate.migrate(self.source, self.entry, check=True)
        self.assertEqual(self.entry.readlink(), alias)
        self.assertFalse(os.path.lexists(self.backup))
        self.stage.assert_not_called()

    def test_link_target_replaced_during_start_restores_previous_slot(self):
        self.legacy()
        cli = self.stable_slot()
        before = u.STATE.read_bytes()
        self.running.side_effect = [True, True, False]

        def change_on_start(*args):
            if not args:
                (self.source/'tgai').write_text('foreign')

        self.start.side_effect = change_on_start
        with self.assertRaisesRegex(ValueError, 'Переключение'):
            migrate.migrate(self.source, self.entry)
        self.assertEqual(u.STATE.read_bytes(), before)
        self.assertEqual(self.entry.readlink(), self.source/'tgai')
        self.assertEqual(self.entry.read_text(), 'foreign')
        self.assertFalse(os.path.lexists(self.backup))
        self.assertEqual(self.start.call_args_list, [mock.call(), mock.call(cli)])

    def test_recovery_does_not_execute_a_changed_original_pair(self):
        self.legacy()
        self.running.side_effect = [True, True, False]

        def change_on_start(*args):
            if not args:
                (self.source/'tgai').write_text('foreign')
                self.identities[self.source] = ['0.1.0', 'b'*40, 'a'*40]

        self.start.side_effect = change_on_start
        with self.assertRaises(ValueError):
            migrate.migrate(self.source, self.entry)
        self.start.assert_called_once_with()
        self.assertFalse(u.STATE.exists())
        self.assertEqual(self.entry.read_text(), 'foreign')
        self.assertTrue(self.entry.is_symlink())
        self.assertFalse(os.path.lexists(self.backup))

    def test_foreign_command_appearing_during_launcher_write_is_preserved(self):
        self.legacy()
        self.stable_slot()
        self.backup.symlink_to(self.entry.readlink())
        original = u.STATE.read_bytes()
        fsync = os.fsync

        def change_during_write(fd):
            fsync(fd)
            if u.slots()[0] == self.target and self.entry.is_symlink():
                self.entry.unlink()
                self.entry.write_text('#!/bin/sh\nexit 42\n')
                self.entry.chmod(0o700)

        with mock.patch('os.fsync', side_effect=change_during_write), \
                self.assertRaisesRegex(ValueError, 'Переключение'):
            migrate.migrate(self.source, self.entry)
        self.assertEqual(self.entry.read_text(), '#!/bin/sh\nexit 42\n')
        self.assertEqual(self.backup.readlink(), self.source/'tgai')
        self.assertEqual(u.STATE.read_bytes(), original)
        self.start.assert_not_called()

    def test_recovery_rejects_redirected_venv_before_invoking_python(self):
        self.legacy()
        self.running.side_effect = [True, True, False]
        venv = self.source.parent/'telegram-mcp/.venv'
        other = self.home/'foreign'

        def break_start(*args):
            if not args:
                venv.rename(other)
                venv.symlink_to(other, target_is_directory=True)
                u.run.reset_mock()
                raise ValueError('startup failed')

        self.start.side_effect = break_start
        with self.assertRaisesRegex(ValueError, 'Ссылка'):
            migrate.migrate(self.source, self.entry)
        u.run.assert_not_called()
        self.start.assert_called_once_with()
        self.assertFalse(u.STATE.exists())
        self.assertEqual(venv.readlink(), other)
        self.assertEqual(self.entry.readlink(), self.source/'tgai')

    def test_check_refuses_an_entry_point_copied_from_another_installation(self):
        self.legacy()
        other = u.active('v0.1.0-copy')
        self.pair(other, '0.1.0')
        entry = Path('telegram-mcp/.venv/bin/telegram-mcp')
        (self.source.parent/entry).write_bytes((other.parent/entry).read_bytes())
        with self.assertRaisesRegex(ValueError, 'путь Python'):
            migrate.migrate(self.source, self.entry, check=True)
        self.answer.assert_not_called()
        self.stage.assert_not_called()
        self.running.assert_not_called()
        u.run.assert_not_called()

    def test_candidate_using_the_old_interpreter_cannot_stop_the_service(self):
        self.legacy()
        self.running.return_value = True

        def copy_command(*args, **kwargs):
            key = self.prepare(*args, **kwargs)
            entry = Path('telegram-mcp/.venv/bin/telegram-mcp')
            (u.active(key).parent/entry).write_bytes((self.source.parent/entry).read_bytes())
            return key

        self.stage.side_effect = copy_command
        with self.assertRaisesRegex(ValueError, 'путь Python'):
            migrate.migrate(self.source, self.entry)
        self.stop.assert_not_called()
        self.start.assert_not_called()
        self.assertFalse(u.STATE.exists())

    def test_recovery_never_starts_an_entry_point_using_another_python(self):
        self.legacy()
        self.running.side_effect = [True, False, False]

        def break_start(*args):
            if not args:
                entry = Path('telegram-mcp/.venv/bin/telegram-mcp')
                new_command = u.active(self.target).parent/entry
                (self.source.parent/entry).write_bytes(new_command.read_bytes())
                u.run.reset_mock()
                raise ValueError('startup failed')

        self.start.side_effect = break_start
        with self.assertRaisesRegex(ValueError, 'путь Python'):
            migrate.migrate(self.source, self.entry)
        u.run.assert_not_called()
        self.start.assert_called_once_with()
        self.assertFalse(u.STATE.exists())
        self.assertEqual(self.entry.readlink(), self.source/'tgai')

    def test_legacy_rollback_requires_source_receipt_and_restores_selector_on_failure(self):
        self.legacy()
        u.activate(None, 'v0.1.1-older')
        original = u.STATE.read_bytes()
        u.record(self.source).write_text('[]')
        with self.assertRaises(ValueError):
            migrate.migrate(self.source, self.entry, check=True)
        u.record(self.source).write_text(json.dumps(self.identities[self.source]))
        self.running.side_effect = [True, False, False]
        self.start.side_effect = [ValueError('not healthy'), None]
        with self.assertRaisesRegex(ValueError, 'Переключение'):
            migrate.migrate(self.source, self.entry)
        self.assertEqual(u.STATE.read_bytes(), original)
        self.assertTrue(self.entry.is_symlink())
        self.assertEqual(self.start.call_args, mock.call(self.source))
        self.target = 'v0.1.2-retry'
        self.running.side_effect = [False]
        migrate.migrate(self.source, self.entry)
        self.assertEqual(u.slots(), [self.target, None])

    def test_null_selector_exception_cannot_select_an_unverified_source(self):
        self.legacy()
        for key in (None, 'v..-old', '../old'):
            u.activate(None, key)
            with self.assertRaises(ValueError):
                migrate.migrate(self.source, self.entry)
        u.activate(None, 'v0.1.1-older')
        self.identities[self.source] = ['0.1.1', migrate.COMMITS['0.1.1'], 'a'*40]
        u.record(self.source).write_text(json.dumps(self.identities[self.source]))
        with self.assertRaises(ValueError):
            migrate.migrate(self.source, self.entry)
        self.stage.assert_not_called()

    def test_known_wrapper_preserved_from_default_location(self):
        self.source = self.home/'devel/projects/gh/saksonovdev/tg-aitool'
        self.pair(self.source, '0.1.0')
        wrapper = ('#!/data/data/com.termux/files/usr/bin/python\nimport os,sys\n'
                   'p=os.path.expanduser("~/devel/projects/gh/saksonovdev/tg-aitool/tgai")\n'
                   'os.execv(sys.executable,[sys.executable,p,*sys.argv[1:]])\n')
        self.entry.write_text(wrapper)
        self.entry.chmod(0o700)
        migrate.migrate(self.source, self.entry)
        self.assertEqual(self.backup.read_text(), wrapper)
        self.assertEqual(self.entry.read_bytes(), install_launcher.payload(self.source))

    def test_interrupted_after_activation_only_finishes_launcher(self):
        self.legacy()
        self.pair(u.active(self.target), '0.1.2')
        u.activate(self.target, None)
        migrate.migrate(self.source, self.entry)
        self.stage.assert_not_called()
        self.stop.assert_not_called()
        self.assertEqual(self.backup.resolve(), self.source/'tgai')
        self.assertEqual(u.slots(), [self.target, None])

    def test_failed_launcher_replace_is_retryable(self):
        self.legacy()
        replace = os.replace

        def fail_entry(src, dest):
            if dest == self.entry:
                raise OSError('write failed')
            replace(src, dest)

        with mock.patch('os.replace', side_effect=fail_entry), \
                self.assertRaisesRegex(ValueError, 'Переключение'):
            migrate.migrate(self.source, self.entry)
        self.assertFalse(u.STATE.exists())
        self.assertEqual(list(self.entry.parent.glob('tgai*')), [self.entry])
        self.assertEqual(self.entry.resolve(), self.source/'tgai')
        self.target = 'v0.1.2-retry'
        migrate.migrate(self.source, self.entry)
        self.assertEqual(u.slots(), [self.target, None])

    def test_interrupt_between_backup_and_replace_is_retryable(self):
        self.legacy()
        replace = os.replace

        def interrupt(src, dest):
            if dest == self.entry:
                self.assertEqual(self.backup.readlink(), self.entry.readlink())
                raise KeyboardInterrupt
            replace(src, dest)

        with mock.patch('os.replace', side_effect=interrupt), \
                self.assertRaisesRegex(ValueError, 'Переключение'):
            migrate.migrate(self.source, self.entry)
        self.assertFalse(u.STATE.exists())
        self.assertTrue(self.entry.is_symlink())
        self.target = 'v0.1.2-retry'
        migrate.migrate(self.source, self.entry)
        self.assertEqual(self.backup.readlink(), self.source/'tgai')
        self.assertEqual(u.slots(), [self.target, None])

    def test_interrupt_after_launcher_replace_keeps_the_committed_pair(self):
        self.legacy()
        u.activate(None, 'v0.1.1-older')
        u.record(self.source).write_text(json.dumps(self.identities[self.source]))
        replace = os.replace

        def interrupt(src, dest):
            replace(src, dest)
            if dest == self.entry:
                raise KeyboardInterrupt

        with mock.patch('os.replace', side_effect=interrupt):
            migrate.migrate(self.source, self.entry)
        self.assertEqual(u.slots(), [self.target, None])
        self.assertEqual(launcher.selected(u.STORE), u.active(self.target)/'tgai')
        self.assertEqual(self.entry.read_bytes(), install_launcher.payload(self.source))
        self.assertEqual(self.backup.readlink(), self.source/'tgai')
        migrate.migrate(self.source, self.entry, check=True)

    def test_interrupt_during_launcher_cleanup_keeps_new_service_and_selector(self):
        self.legacy()
        u.activate(None, 'v0.1.1-older')
        u.record(self.source).write_text(json.dumps(self.identities[self.source]))
        self.running.return_value = True
        unlink = Path.unlink
        interrupted = []

        def interrupt(path, **kwargs):
            if path.parent == self.entry.parent and not self.entry.is_symlink():
                interrupted.append(path)
                raise KeyboardInterrupt
            unlink(path, **kwargs)

        with mock.patch.object(Path, 'unlink', interrupt):
            migrate.migrate(self.source, self.entry)
        self.assertEqual(len(interrupted), 1)
        self.assertEqual(u.slots(), [self.target, None])
        self.assertEqual(self.backup.readlink(), self.source/'tgai')
        self.assertEqual(launcher.selected(u.STORE), u.active(self.target)/'tgai')
        self.stop.assert_called_once_with(self.source.parent/'telegram-mcp/.venv/bin/telegram-mcp', u.LOCK)
        self.start.assert_called_once_with()
        migrate.migrate(self.source, self.entry, check=True)

    def test_interrupt_after_stopping_old_service_restarts_it_if_safe(self):
        cli = self.stable()
        original = u.slots()
        self.running.side_effect = [True, False]
        self.stop.side_effect = KeyboardInterrupt
        with self.assertRaisesRegex(ValueError, 'Переключение'):
            migrate.migrate(self.source, self.entry)
        self.assertEqual(u.slots(), original)
        self.start.assert_called_once_with(cli)

    def test_unverified_old_pane_cancels_migration_without_restart(self):
        self.stable()
        original = u.slots()
        self.running.side_effect = [True, False]
        self.stop.side_effect = SystemExit('Неоднозначная сессия tgai')
        with self.assertRaisesRegex(SystemExit, 'Неоднозначная сессия'):
            migrate.migrate(self.source, self.entry)
        self.assertEqual(u.slots(), original)
        self.start.assert_not_called()

    def test_interrupt_after_selector_replace_restores_previous_service_and_pair(self):
        cli = self.stable()
        original = u.slots()
        self.running.side_effect = [True, False, False]
        replace = os.replace

        def interrupt(src, dest):
            replace(src, dest)
            if dest == u.STATE and u.slots()[0] == self.target:
                raise KeyboardInterrupt

        with mock.patch('os.replace', side_effect=interrupt), \
                self.assertRaisesRegex(ValueError, 'Переключение'):
            migrate.migrate(self.source, self.entry)
        self.assertEqual(u.slots(), original)
        self.assertEqual(launcher.selected(u.STORE), cli/'tgai')
        self.start.assert_called_once_with(cli)

    def test_foreign_backup_link_is_never_replaced(self):
        self.legacy()
        self.backup.symlink_to(self.home/'other')
        with self.assertRaises(ValueError):
            migrate.migrate(self.source, self.entry)
        self.assertEqual(self.backup.readlink(), self.home/'other')
        self.stage.assert_not_called()

    def test_check_decline_and_non_interactive_input_do_not_prepare_or_write(self):
        self.legacy()
        before = set(self.home.rglob('*'))
        migrate.migrate(self.source, self.entry, check=True)
        self.answer.return_value = 'нет'
        migrate.migrate(self.source, self.entry)
        self.tty.return_value = False
        migrate.migrate(self.source, self.entry)
        self.answer.assert_called_once()
        self.stage.assert_not_called()
        self.running.assert_not_called()
        self.assertEqual(set(self.home.rglob('*')), before)

    def test_foreign_command_backup_and_unknown_commit_are_preserved(self):
        self.legacy()
        self.backup.write_text('keep')
        with self.assertRaises(ValueError):
            migrate.migrate(self.source, self.entry)
        self.assertEqual(self.backup.read_text(), 'keep')
        self.backup.unlink()
        self.identities[self.source][1] = 'f'*40
        with self.assertRaises(ValueError):
            migrate.migrate(self.source, self.entry)
        self.entry.unlink()
        self.entry.write_text('foreign')
        self.entry.chmod(0o700)
        with self.assertRaises(ValueError):
            migrate.migrate(self.source, self.entry)
        self.assertEqual(self.entry.read_text(), 'foreign')
        self.answer.assert_not_called()

    def test_bad_receipt_or_selector_never_falls_back_to_dev(self):
        cli = self.stable()
        u.record(cli).write_text('[]')
        with self.assertRaises(ValueError):
            migrate.migrate(self.source, self.entry)
        u.STATE.write_text('[null, null]')
        with self.assertRaises(ValueError):
            migrate.migrate(self.source, self.entry)
        u.STATE.unlink()
        u.STATE.symlink_to(self.home/'missing')
        with self.assertRaises(ValueError):
            migrate.migrate(self.source, self.entry)
        self.stage.assert_not_called()

    def test_check_refuses_missing_or_linked_environment(self):
        self.legacy()
        venv = self.source/'.venv'
        venv.rename(self.source/'elsewhere')
        with self.assertRaisesRegex(ValueError, 'Python'):
            migrate.migrate(self.source, self.entry, check=True)
        venv.symlink_to(self.source/'elsewhere')
        with self.assertRaisesRegex(ValueError, 'Ссылка'):
            migrate.migrate(self.source, self.entry, check=True)
        self.stage.assert_not_called()

    def test_changed_installation_during_preparation_cancels_switch(self):
        self.legacy()

        def change(*args, **kwargs):
            target = self.prepare(*args, **kwargs)
            self.entry.unlink()
            self.entry.write_text('other')
            return target

        self.stage.side_effect = change
        with self.assertRaises(ValueError):
            migrate.migrate(self.source, self.entry)
        self.assertEqual(self.entry.read_text(), 'other')
        self.stop.assert_not_called()
        self.assertFalse(u.STATE.exists())

    def test_concurrent_update_does_not_prepare(self):
        self.legacy()
        with u.LOCK.with_name('update.lock').open('a') as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                migrate.migrate(self.source, self.entry)
        self.stage.assert_not_called()
        self.assertFalse(u.STATE.exists())

    def test_failure_to_restart_uses_the_original_source(self):
        self.legacy()
        self.running.side_effect = [True, False, False]
        self.start.side_effect = [ValueError('not healthy'), None]
        with self.assertRaisesRegex(ValueError, 'Переключение'):
            migrate.migrate(self.source, self.entry)
        self.stop.assert_called_once_with(self.source.parent/'telegram-mcp/.venv/bin/telegram-mcp', u.LOCK)
        self.assertEqual(self.start.call_args_list, [mock.call(), mock.call(self.source)])
        self.assertFalse(u.STATE.exists())
        self.assertTrue(self.entry.is_symlink())
        self.assertFalse(self.backup.exists())

    def test_publication_failure_restores_both_slots_and_previous_service(self):
        cli = self.stable()
        before = u.slots()
        self.running.side_effect = [True, True, False]
        with mock.patch.object(install_launcher.LauncherUpdate, 'publish', side_effect=OSError('read only')), \
                self.assertRaisesRegex(ValueError, 'Переключение'):
            migrate.migrate(self.source, self.entry)
        self.assertEqual(u.slots(), before)
        self.assertEqual(self.stop.call_count, 2)
        self.assertEqual(self.start.call_args_list, [mock.call(), mock.call(cli)])
        self.assertEqual(launcher.selected(u.STORE), cli/'tgai')
