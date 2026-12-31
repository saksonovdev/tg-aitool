from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
import shutil
import install_launcher as il
import updater


class SelectorTests(TestCase):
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

    def test_restart_uses_selected_cli(self):
        with mock.patch.object(updater,'slots',return_value=['v0.1.1-new',None]), mock.patch.object(updater.sp,'run',side_effect=RuntimeError) as run:
            with self.assertRaises(RuntimeError):updater.start_checked()
            self.assertEqual(run.call_args.args[0][1],str(updater.STORE/'v0.1.1-new/tg-aitool/tgai'))
