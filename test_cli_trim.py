import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path


class PublicCommands(unittest.TestCase):
    def test_removed_before_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp)/'.local/share/tgai'
            legacy = store/'v0.1.0-test'/'tg-aitool'
            legacy.mkdir(parents=True)
            (legacy/'tgai').write_text('raise RuntimeError("legacy dispatch")')
            (store/'slots.json').write_text(json.dumps(['v0.1.0-test', None]))
            def call(*args):
                return subprocess.run([sys.executable,'tgai',*args],capture_output=True,
                                      env=dict(os.environ, HOME=tmp), text=True, timeout=5)
            for args in ([],['help'],['--help'],['-h']):
                result=call(*args)
                self.assertEqual(result.returncode,0)
                self.assertIn('update',result.stdout)
                self.assertIn('get_message_by_url',result.stdout)
                self.assertIn('W не разрешает отправку',result.stdout)
                self.assertNotRegex(result.stdout,r'\b(attach|bridge|rollback)\b')
            for name in ('attach','bridge','rollback'):
                self.assertEqual(call(name).returncode,2)
