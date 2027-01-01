import io
import json
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest import TestCase, mock

import updater as u

LOCAL = '''[[package]]
name = "telegram-mcp"
version = "3.5.73"
source = { editable = "." }
dependencies = [{ name = "mcp" }]
'''
PROJECT = '''[project]
name = "telegram-mcp"
version = "3.5.73"
requires-python = ">=3.12"
dependencies = ["mcp>=1.20"]
'''
LOCK = '''version = 1
revision = 3

[[package]]
name = "mcp"
version = "1.21.0"
source = { registry = "https://example.invalid/simple" }
wheels = [{ url = "https://example.invalid/mcp.whl", hash = "sha256:abc" }]

''' + LOCAL
UI = 'tg-aitool/requirements-ui.txt'
TOML = 'telegram-mcp/pyproject.toml'
UV = 'telegram-mcp/uv.lock'


def files(version):
    return {UI: 'textual==6.0.0\n', TOML: PROJECT.replace('3.5.73', version),
            UV: LOCK.replace('3.5.73', version)}


def write_pair(base, version, sha, contents):
    cli = base/'tg-aitool'
    cli.mkdir(parents=True)
    (base/'telegram-mcp').mkdir()
    (cli/'VERSION').write_text(version)
    (cli/'release.json').write_text(json.dumps(
        {'schema': 1, 'version': version, 'telegram_mcp': sha}))
    for name, text in contents.items():
        (base/name).write_bytes(text.encode())


class StageTests(TestCase):
    key = 'v0.1.1-old'

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        store = root/'slots'
        self.enterContext(mock.patch.multiple(
            u, ROOT=root/'source/tg-aitool', STORE=store, STATE=store/'slots.json',
            LOCK=root/'lock'))
        self.old = store/self.key
        self.set_candidate('3.5.96')
        write_pair(self.old, '0.1.1', 'a'*40, files('3.5.73'))
        write_pair(u.ROOT.parent, '0.1.0', 'b'*40, files('3.5.73'))
        u.activate(self.key, 'v0.1.0-older')
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(mock.patch.object(u.sys.stdin, 'isatty', return_value=True))
        self.enterContext(mock.patch('builtins.input', return_value='да'))
        self.enterContext(mock.patch.object(u, 'latest', return_value='v0.1.2'))
        self.enterContext(mock.patch.object(u, 'checkout', side_effect=self.checkout))
        self.enterContext(mock.patch.object(u, 'run', side_effect=self.run_command))
        self.prepare = self.enterContext(mock.patch.object(u, 'prepare_env', side_effect=self.copy_env))
        self.verify = self.enterContext(mock.patch.object(u, 'verify'))
        self.enterContext(mock.patch.object(u.lifecycle, 'running', return_value=True))
        self.stop = self.enterContext(mock.patch.object(u.lifecycle, 'stop'))
        self.start = self.enterContext(mock.patch.object(u, 'start_checked'))
        self.fail = None

    def set_candidate(self, version):
        self.version = version
        self.candidate = files(version)

    def checkout(self, slot, repo):
        if repo == 'tg-aitool':
            write_pair(slot, '0.1.2', 'c'*40, self.candidate)
        return slot/repo

    def copy_env(self, source, dest):
        dest.mkdir()
        (dest/'origin').write_text(str(source))

    def run_command(self, cwd, *args):
        if args[:2] == ('git', 'rev-parse'):
            return ('c' if cwd.name == 'telegram-mcp' else 'd')*40
        if 'pip' in args and 'install' in args:
            self.assertIn('--no-index', args)
            self.assertIn('--no-deps', args)
        if self.fail and self.fail in args:
            raise OSError(self.fail)
        return self.version if '-c' in args else ''

    def assert_updated(self):
        u.command(['update'])
        key, previous = u.slots()
        self.assertEqual(previous, self.key)
        self.assertEqual(u.pair(u.active(key)), ('0.1.2', 'c'*40))
        for repo in ('tg-aitool', 'telegram-mcp'):
            origin = (u.STORE/key/repo/'.venv/origin').read_text()
            self.assertEqual(Path(origin), self.old/repo/'.venv')
        self.stop.assert_called_once()
        self.start.assert_called_once()

    def assert_rejected(self, error=ValueError, *, before_build=True):
        before = u.STATE.read_bytes()
        files_before = set(u.STORE.iterdir())
        with self.assertRaises(error):
            u.command(['update'])
        self.assertEqual(u.STATE.read_bytes(), before)
        self.assertEqual(set(u.STORE.iterdir()), files_before)
        self.stop.assert_not_called()
        self.start.assert_not_called()
        if before_build:
            self.prepare.assert_not_called()

    def test_server_upgrade_from_selected_slot(self):
        (u.ROOT/'requirements-ui.txt').write_text('textual==5.0.0\n')
        self.assert_updated()

    def test_identical_files(self):
        self.set_candidate('3.5.73')
        self.assert_updated()

    def test_numeric_upgrade(self):
        self.set_candidate('3.5.100')
        self.assert_updated()

    def test_source_match_cannot_override_selected_requirements(self):
        (self.old/UI).write_text('textual==5.0.0\n')
        self.set_candidate('3.5.73')
        self.assert_rejected()

    def test_other_bytes_must_match(self):
        for name, old, new in [
            (UI, '6.0.0', '6.0.1'), (UI, '\n', '\r\n'),
            (TOML, '>=3.12', '>=3.13'), (TOML, 'mcp>=1.20', 'mcp>=1.21'),
            (TOML, '\n', '\r\n'), (UV, '1.21.0', '1.22.0'),
            (UV, 'sha256:abc', 'sha256:def'), (UV, 'editable', 'directory'),
            (UV, '3.5.96', '3.5.73'), (TOML, '3.5.96', '3.5.97'),
        ]:
            with self.subTest(name=name, old=old):
                self.candidate = files(self.version)
                self.candidate[name] = self.candidate[name].replace(old, new)
                self.assert_rejected()

    def test_ambiguous_local_package_on_either_side(self):
        for duplicate in ('candidate', 'active', 'both'):
            with self.subTest(duplicate=duplicate):
                self.candidate = files(self.version)
                if duplicate != 'active':
                    self.candidate[UV] += LOCAL.replace('3.5.73', self.version)
                (self.old/UV).write_text(LOCK + (LOCAL if duplicate != 'candidate' else ''))
                self.assert_rejected()

    def test_version_exception_only_for_local_telegram_mcp(self):
        for old, new in [('editable = "."', 'editable = "../other"'),
                         ('"telegram-mcp"', '"other"')]:
            with self.subTest(new=new):
                for name in (TOML, UV):
                    (self.old/name).write_text(files('3.5.73')[name].replace(old, new))
                    self.candidate[name] = files(self.version)[name].replace(old, new)
                self.assert_rejected()

    def test_invalid_or_lower_version(self):
        for version in ('3.5.72', '3.5.9', '3.5.97rc1'):
            with self.subTest(version=version):
                self.set_candidate(version)
                self.assert_rejected()

    def test_invalid_toml_and_missing_or_wrong_package(self):
        for value in ('[[package]]', 'package = 1', '[]', LOCK.replace(LOCAL, ''),
                      LOCK.replace('name = "telegram-mcp"', 'name = "registry-only"')):
            with self.subTest(value=value):
                self.candidate[UV] = value
                self.assert_rejected()

    def test_same_version_number_on_another_package_cannot_change(self):
        (self.old/UV).write_text(LOCK.replace('1.21.0', '3.5.73'))
        self.candidate[UV] = self.candidate[UV].replace('1.21.0', self.version)
        self.assert_rejected()

    def test_changed_migration_tag_rejected_before_build(self):
        with self.assertRaisesRegex(ValueError, 'тега CLI'):
            u.stage('v0.1.2', u.active(self.key), expected_commit='e'*40)
        self.prepare.assert_not_called()
        self.assertEqual(u.slots()[0], self.key)

    def test_installed_server_version_must_match(self):
        self.version = '3.5.73'  # The build left the old package installed.
        self.assert_rejected(before_build=False)
        self.assertEqual(self.prepare.call_count, 2)

    def test_failed_build_or_dependency_check(self):
        self.set_candidate('3.5.73')
        for self.fail in ('install', 'check'):
            with self.subTest(step=self.fail):
                self.assert_rejected(OSError, before_build=False)

    def test_failed_candidate_verification(self):
        self.set_candidate('3.5.73')
        def verify(cli):
            if cli.parent != self.old:
                raise OSError('imports')
        self.verify.side_effect = verify
        self.assert_rejected(OSError, before_build=False)
