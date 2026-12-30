"""Offline contract: preflight must leave even rejected paths unchanged.

Missing destinations and our launcher are safe; foreign paths and a wrong
HEAD raise ValueError. Each required lock entry must occur exactly once.
"""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import bootstrap


class PreflightTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cli = self.root / 'cli'
        self.cli.mkdir()
        self.entry = self.cli / 'tgai'
        self.entry.write_text('#!/bin/sh\nexit 1\n')
        self.entry.chmod(0o755)
        self.server = self.root / 'server'
        self.launcher = self.root / 'bin' / 'tgai'
        self.launcher.parent.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
        env.update(HOME=str(self.root), GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_CONFIG_NOSYSTEM='1', GIT_ALLOW_PROTOCOL='')
        isolated = patch.dict(os.environ, env, clear=True)
        isolated.start()
        self.addCleanup(isolated.stop)

    def repository(self, path):
        path.mkdir()

        def git(*args):
            return subprocess.check_output(
                ['git', '-c', 'user.name=Fixture', '-c', 'user.email=test@example.invalid',
                 *args], cwd=path, text=True, timeout=10,
            ).strip()

        git('init', '-q', '--template=')
        git('commit', '-q', '--allow-empty', '-m', 'fixture')
        return git('rev-parse', 'HEAD')

    def snapshot(self):
        result = {}
        for path in [self.root, *self.root.rglob('*')]:
            info = path.lstat()
            result[path.relative_to(self.root)] = (
                info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns,
                os.readlink(path) if path.is_symlink() else None,
            )
        return result

    def check_preflight(self, sha='a' * 40, *, reject=False):
        before = self.snapshot()
        args = self.cli, self.server, self.launcher, sha
        with patch('socket.socket.connect', side_effect=AssertionError('network')), \
             patch('socket.getaddrinfo', side_effect=AssertionError('DNS')):
            if reject:
                with self.assertRaises(ValueError):
                    bootstrap.preflight(*args)
            else:
                bootstrap.preflight(*args)
        self.assertEqual(self.snapshot(), before)

    def test_missing_destinations(self):
        self.check_preflight()

    def test_own_launcher(self):
        self.launcher.symlink_to(self.entry)
        self.check_preflight()

    def test_foreign_file(self):
        self.launcher.write_text('keep me')
        self.check_preflight(reject=True)

    def test_foreign_link(self):
        other = self.root / 'tgai'
        other.write_text('different command')
        self.launcher.symlink_to(other)
        self.check_preflight(reject=True)

    def test_server_link_even_with_matching_head(self):
        target = self.root / 'other'
        sha = self.repository(target)
        self.server.symlink_to(target, target_is_directory=True)
        self.check_preflight(sha, reject=True)

    def test_dangling_server_link(self):
        self.server.symlink_to(self.root / 'missing', target_is_directory=True)
        self.check_preflight(reject=True)

    def test_matching_head(self):
        self.check_preflight(self.repository(self.server))

    def test_wrong_head(self):
        head = self.repository(self.server)
        wrong = head[:-1] + ('1' if head[-1] == '0' else '0')
        self.check_preflight(wrong, reject=True)


class LockedVersionsTests(unittest.TestCase):
    versions = {
        'pydantic': '2.10.3', 'pydantic-core': '2.27.1',
        'mcp': '1.2.0', 'telethon': '1.37.0',
    }

    def lockfile(self, entries):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / 'uv.lock'
        packages = [('unrelated', '0.1.0'), *entries]
        path.write_text('version = 1\n' + ''.join(
            f'\n[[package]]\nname = "{name}"\nversion = "{version}"\n'
            for name, version in packages
        ))
        return path

    def test_exact_string_versions(self):
        result = bootstrap.locked_versions(self.lockfile(self.versions.items()))
        self.assertIsInstance(result, dict)
        self.assertEqual(result, self.versions)

    def test_missing_package(self):
        for name in self.versions:
            with self.subTest(missing=name):
                entries = self.versions.copy()
                del entries[name]
                path = self.lockfile(entries.items())
                with self.assertRaises(ValueError):
                    bootstrap.locked_versions(path)

    def test_duplicate_package(self):
        for name, version in self.versions.items():
            for extra in (version, '9.9.9'):
                with self.subTest(duplicate=name, version=extra):
                    path = self.lockfile([*self.versions.items(), (name, extra)])
                    with self.assertRaises(ValueError):
                        bootstrap.locked_versions(path)


if __name__ == '__main__':
    unittest.main()

class EntryPointTests(unittest.TestCase):
    def test_refuse_directory_or_non_executable(self):
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/'tgai'
            file.touch(mode=0o600)
            for bad in (Path(tmp),file):
                with self.assertRaises(ValueError):bootstrap.executable(bad)

class InterpreterTests(unittest.TestCase):
    def test_interpreter_must_be_local(self):
        import sys
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); folder=root/'.venv/bin';folder.mkdir(parents=True)
            entry=folder/'telegram-mcp'; py=folder/'python'
            entry.write_text('#!/gone/.venv/bin/python\n');entry.chmod(0o700)
            py.symlink_to(sys.executable)
            with self.assertRaises(ValueError):bootstrap.check_entry(root)
            entry.write_text(f'#!{py}\n')
            bootstrap.check_entry(root)
            py.unlink()
            with self.assertRaises(ValueError):bootstrap.check_entry(root)
