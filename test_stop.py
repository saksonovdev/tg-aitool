"""Exercise the CLI against an isolated tmux socket, HOME and fake server."""
import os
import shutil
import subprocess as sp
import sys
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which('tmux'), 'tmux is required')
class StopTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.env=dict(os.environ, HOME=tmp.name, TMUX_TMPDIR=tmp.name, SHELL=shutil.which('bash'))
        for k in ('TMUX','TMUX_PANE','XDG_CONFIG_HOME','PYTHONPATH'):
            self.env.pop(k,None)
        self.app=self.root/'tg-aitool'
        self.app.mkdir()
        for name in ('tgai','lifecycle.py'):
            if Path(name).exists(): shutil.copy(name,self.app)
        self.bin=self.root/'telegram-mcp/.venv/bin'
        self.bin.mkdir(parents=True)
        (self.bin/'python').symlink_to(sys.executable)
        (self.app/'.venv').symlink_to(self.bin.parent)
        (self.app/'dialogs.py').write_text('print("menu ready")')
        server=self.bin/'telegram-mcp'
        server.write_text(f'#!{self.bin}/python\nimport time\ntry: time.sleep(60)\nexcept KeyboardInterrupt: time.sleep(.25)\n')
        server.chmod(0o700)
        cfg=self.root/'.config/tg-aitool';cfg.mkdir(parents=True)
        (cfg/'config.json').write_text('{"allowed_chat_ids":[-9]}')
        (cfg/'auth.json').write_text('{"api_id":1,"api_hash":"test"}')
        (cfg/'aitool.session').touch()
        # Never use the real default socket, even on tmux builds ignoring TMUX_TMPDIR.
        executable=shutil.which('tmux')
        wrapper=self.root/'tmux'
        wrapper.write_text(f'#!{self.env["SHELL"]}\nexec "{executable}" -S "{self.root}/isolated.sock" -f /dev/null "$@"\n')
        wrapper.chmod(0o700)
        self.env['PATH']=str(self.root)+os.pathsep+self.env['PATH']
        self.addCleanup(self.call,'tmux','kill-server')
        self.call('tmux','new-session','-d','-s','other','sleep 60',check=True)

    def call(self,*args,check=False):
        return sp.run(args,env=self.env,text=True,capture_output=True,timeout=15,check=check)

    def cli(self,cmd):
        return self.call(sys.executable,str(self.app/'tgai'),cmd)

    def test_stop_then_permissions(self):
        self.assertEqual(self.cli('start').returncode,0)
        self.call('tmux','has-session','-t','=tgai',check=True)
        result=self.cli('stop')
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('menu ready',self.cli('permissions').stdout)
        self.assertEqual(self.cli('stop').returncode,0)
        self.call('tmux','has-session','-t','=other',check=True)

    def test_unrelated_and_ambiguous(self):
        self.call('tmux','new-session','-d','-s','tgai','sleep 60',check=True)
        for _ in range(2):
            result=self.cli('stop'); self.assertNotEqual(result.returncode,0)
            self.assertNotIn('Traceback',result.stderr)
            self.call('tmux','new-window','-d','-t','tgai:','sleep 60',check=True)

class TimeoutTest(unittest.TestCase):
    def test_lock_timeout(self):
        from unittest.mock import patch
        import lifecycle
        with patch.object(lifecycle,'tmux',return_value=sp.CompletedProcess([],0,stdout="other\n")), patch.object(lifecycle,'unlocked',return_value=False):
            with self.assertRaisesRegex(SystemExit,'Таймаут'):
                lifecycle.stop(None,None,timeout=.05)

    def test_denied_is_not_stopped(self):
        from unittest.mock import patch
        import lifecycle
        with patch.object(lifecycle,'tmux',return_value=sp.CompletedProcess([],1,stderr='Permission denied')) as call:
            with self.assertRaisesRegex(SystemExit,'не подтверждена'):
                lifecycle.stop(None,None)
            self.assertEqual(call.call_count,1)

    def test_no_server(self):
        from unittest.mock import patch
        import lifecycle
        with patch.object(lifecycle,'tmux',return_value=sp.CompletedProcess([],1,stderr='no server running on /tmp/example')):
            self.assertFalse(lifecycle.running())
