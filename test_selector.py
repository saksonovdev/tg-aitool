import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

import install_launcher as il
import updater


class SelectorTests(TestCase):
    def test_launcher_ownership_via_directory_alias(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cli = root/'cli'
            cli.mkdir()
            (cli/'tgai').touch()
            alias = root/'alias'
            alias.symlink_to(cli, target_is_directory=True)
            dest = root/'tgai'
            dest.symlink_to(alias/'tgai')
            self.assertTrue(il.owned(alias, dest))
            self.assertFalse(il.owned(root/'other', dest))

    def test_backup_and_idempotence(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);cli=root/'cli';cli.mkdir()
            shutil.copyfile('launcher.py',cli/'launcher.py')
            (cli/'tgai').touch();dest=root/'tgai';dest.symlink_to(cli/'tgai')
            il.publish(cli,dest);ino=dest.stat().st_ino
            il.publish(cli,dest)
            self.assertEqual(ino,dest.stat().st_ino)
            self.assertTrue((root/'tgai.before-stable').is_symlink())
            self.assertFalse(dest.is_symlink())
            self.assertTrue(il.owned(cli,dest))

    def test_foreign_launcher(self):
        with TemporaryDirectory() as tmp:
            dest=Path(tmp)/'tgai';dest.write_text('other')
            with self.assertRaises(ValueError):il.publish(Path.cwd(),dest)
            self.assertEqual(dest.read_text(),'other')

    def test_first_publication_cannot_replace_a_new_command(self):
        with TemporaryDirectory() as tmp:
            dest = Path(tmp)/'tgai'
            with mock.patch('os.fsync', side_effect=lambda fd: dest.write_text('other')), \
                    self.assertRaises((ValueError, FileExistsError)):
                il.publish(Path.cwd(), dest)
            self.assertEqual(dest.read_text(), 'other')
            self.assertEqual(list(dest.parent.iterdir()), [dest])

    def test_recheck_link_after_creating_the_backup(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cli = root/'cli'
            cli.mkdir()
            (cli/'tgai').touch()
            dest = root/'tgai'
            dest.symlink_to(cli/'tgai')
            backup = root/'tgai.before-stable'
            symlink = os.symlink

            def replace_after_backup(source, path, *args, **kwargs):
                symlink(source, path, *args, **kwargs)
                if Path(path) == backup:
                    dest.unlink()
                    dest.write_text('other')

            with mock.patch('os.symlink', side_effect=replace_after_backup), \
                    self.assertRaises(ValueError):
                il.publish(cli, dest)
            self.assertEqual(dest.read_text(), 'other')

    def test_restart_uses_selected_cli(self):
        with (mock.patch.object(updater,'slots',return_value=['v0.1.1-new',None]),
              mock.patch.object(updater.diagnostics, 'check_port') as port,
              mock.patch.object(updater.sp,'run',side_effect=RuntimeError) as run):
            with self.assertRaises(RuntimeError):updater.start_checked()
            port.assert_called_once_with()
            self.assertEqual(run.call_args.args[0][1],str(updater.STORE/'v0.1.1-new/tg-aitool/tgai'))

    def test_running_slot_does_not_use_source_record(self):
        with TemporaryDirectory() as tmp:
            store=Path(tmp);cli=store/'v0.1.1-test/tg-aitool'
            with mock.patch.multiple(updater,ROOT=cli,STORE=store):
                self.assertEqual(updater.record(cli),store/'v0.1.1-test.json')
                self.assertEqual(updater.record(store.parent/'dev'),store/'source.json')

    def test_refuse_null_selector_and_server_link(self):
        import launcher
        with TemporaryDirectory() as tmp:
            root=Path(tmp);store=root/'store';slot=store/'v0.1.1-test'
            cli=slot/'tg-aitool';cli.mkdir(parents=True);(cli/'tgai').touch()
            state=store/'slots.json';state.write_text('[null,null]')
            with mock.patch.object(launcher,'SOURCE',str(root)), self.assertRaises(ValueError):
                launcher.selected(store)
            state.write_text('["v0.1.1-test",null]')
            (slot/'telegram-mcp').symlink_to(root)
            with self.assertRaises(ValueError):launcher.selected(store)
            with mock.patch.object(updater,'STORE',store), self.assertRaisesRegex(ValueError,'Ссылка'):
                updater.verify(cli)
