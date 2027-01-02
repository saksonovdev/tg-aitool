"""Standalone launcher: only the current, local release may run."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


FIRST = 'v0.1.1-test'
NEXT = 'v0.2.0-next'


class LauncherTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = root / 'home'
        self.store = self.home / '.local/share/tgai'
        self.store.mkdir(parents=True)
        self.state = self.store / 'slots.json'
        self.calls = root / 'calls'
        self.launcher = root / 'launcher.py'
        shutil.copyfile(Path(__file__).with_name('launcher.py'), self.launcher)

    def install(self, directory):
        script = directory / 'tg-aitool/tgai'
        script.parent.mkdir(parents=True)
        script.write_text(
            'import json, sys\n'
            f'with open({str(self.calls)!r}, "a") as log:\n'
            f'    print(json.dumps([{directory.name!r}, sys.argv[1:]]), file=log)\n',
            encoding='utf-8',
        )
        script.chmod(0o600)

    def select(self, current, previous=None):
        self.state.write_text(json.dumps([current, previous]), encoding='utf-8')

    def launch(self, *args):
        return subprocess.run(
            [sys.executable, '-I', '-S', str(self.launcher), *args],
            cwd=self.home, env={'HOME': str(self.home)},
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10,
        )

    def assert_refused(self):
        result = self.launch('version')
        self.assertFalse(self.calls.exists(), 'unexpected tgai execution')
        self.assertGreater(result.returncode, 0, result)
        self.assertNotIn('Traceback', result.stdout + result.stderr)

    def test_next_invocation_uses_new_slot_without_dev(self):
        self.install(self.store / FIRST)
        self.install(self.store / NEXT)
        expected = []
        for current, previous in [(FIRST, None), (NEXT, FIRST)]:
            self.select(current, previous)
            args = ['version', '--verbose', 'два слова', '', '*']
            result = self.launch(*args)
            self.assertEqual(result.returncode, 0, result)
            expected.append([current, args])
            lines = self.calls.read_text(encoding='utf-8').splitlines()
            self.assertEqual([json.loads(line) for line in lines], expected)

    def test_forwards_retired_command_names_without_stubs(self):
        self.install(self.store / NEXT)
        self.select(NEXT)
        names = ('token', 'attach', 'bridge', 'rollback')
        for name in names:
            with self.subTest(command=name):
                result = self.launch(name)
                self.assertEqual(result.returncode, 0, result)
                self.assertNotIn('Команда удалена', result.stdout + result.stderr)
        rows = [json.loads(line) for line in self.calls.read_text(encoding='utf-8').splitlines()]
        self.assertEqual(rows, [[NEXT, [name]] for name in names])

    def test_invalid_json(self):
        self.install(self.store / FIRST)
        self.state.write_text('["v0.1.1-test",', encoding='utf-8')
        self.assert_refused()

    def test_missing_slot_does_not_run_previous(self):
        self.install(self.store / FIRST)
        self.select(NEXT, FIRST)
        self.assert_refused()

    def test_parent_traversal(self):
        self.install(self.store.parent / FIRST)
        self.select('../' + FIRST)
        self.assert_refused()

    def test_slot_directory_symlink(self):
        self.install(self.store / NEXT)
        (self.store / FIRST).symlink_to(self.store / NEXT, target_is_directory=True)
        self.select(FIRST)
        self.assert_refused()


if __name__ == '__main__':
    unittest.main()
