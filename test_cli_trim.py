import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path


class PublicCommands(unittest.TestCase):
    def call(self, home, *args):
        return subprocess.run([sys.executable, 'tgai', *args], capture_output=True,
                              env=dict(os.environ, HOME=str(home)), text=True, timeout=5)

    def test_help_does_not_advertise_removed_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp)/'.local/share/tgai'
            legacy = store/'v0.1.0-test'/'tg-aitool'
            legacy.mkdir(parents=True)
            (legacy/'tgai').write_text('raise RuntimeError("legacy dispatch")')
            (store/'slots.json').write_text(json.dumps(['v0.1.0-test', None]))
            for args in ([], ['help'], ['--help'], ['-h']):
                with self.subTest(args=args):
                    result = self.call(tmp, *args)
                    self.assertEqual(result.returncode, 0)
                    self.assertIn('update', result.stdout)
                    self.assertIn('get_message_by_url', result.stdout)
                    self.assertIn('mcptoken', result.stdout)
                    self.assertIn('uninstall [--purge]', result.stdout)
                    self.assertIn('W не разрешает отправку', result.stdout)
                    self.assertNotRegex(result.stdout, r'\b(attach|bridge|rollback|token)\b')

    def test_retired_commands_and_token_alias_are_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            base = home/'.config/tg-aitool'
            base.mkdir(parents=True)
            files = [base/'token', base/'auth.json', base/'aitool.session']
            files[0].write_text('synthetic-not-a-token')
            files[1].write_text('{"api_id": 1, "api_hash": "dummy"}')
            files[2].write_text('101')
            before = [path.read_bytes() for path in files]
            for args in (('token',), ('token', 'renew'), ('attach',), ('bridge',), ('rollback',)):
                with self.subTest(args=args):
                    result = self.call(home, *args)
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, '')
                    self.assertEqual(result.stderr, 'Неизвестная команда. См. tgai help\n')
                    self.assertNotIn('Bearer', result.stdout + result.stderr)
                    self.assertEqual([path.read_bytes() for path in files], before)
