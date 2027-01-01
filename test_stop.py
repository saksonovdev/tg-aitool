"""Exercise the CLI against an isolated tmux socket, HOME and fake server."""
import os
import pty
import select
import shutil
import socket
import subprocess as sp
import sys
import tempfile
import unittest
from pathlib import Path

from account import save_access
from test_owner_flow import install_telegram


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
        for name in ('tgai','lifecycle.py','diagnostics.py','access.py','account.py','verify_owner.py'):
            shutil.copy(name,self.app)
        install_telegram(self.app)
        self.bin=self.root/'telegram-mcp/.venv/bin'
        self.bin.mkdir(parents=True)
        (self.bin/'python').symlink_to(sys.executable)
        (self.app/'.venv').symlink_to(self.bin.parent)
        (self.app/'dialogs.py').write_text('print("menu ready")')
        # Both the CLI probe and the stub run on an ephemeral loopback port.
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            self.address = sock.getsockname()
        with (self.app/'diagnostics.py').open('a') as out:
            out.write(f'\nADDRESS = {self.address!r}\n')
        server=self.bin/'telegram-mcp'
        server.write_text(f'''#!{self.bin}/python
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import time
class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        assert self.path == '/mcp' and 'Authorization' not in self.headers
        assert self.rfile.read(int(self.headers['Content-Length'])) == b'{{}}'
        (Path.home()/'probe').touch()
        self.send_response(200 if (Path.home()/'unsafe').exists() else 401)
        self.end_headers()
try:
    with HTTPServer({self.address!r}, Handler) as http:
        http.serve_forever()
except KeyboardInterrupt:
    time.sleep(.25)
''')
        server.chmod(0o700)
        cfg=self.root/'.config/tg-aitool';cfg.mkdir(parents=True)
        save_access(cfg/'config.json',None,{'allowed_chat_ids':[-9]},101,rotate=True)
        (cfg/'auth.json').write_text('{"api_id":1,"api_hash":"test"}')
        (cfg/'aitool.session').write_text('101')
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

    def read_header(self):
        master, tty = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, tty)
        result = sp.run([sys.executable, self.app/'tgai', 'mcptoken'], env=self.env, stdout=tty,
                        stderr=sp.PIPE, stdin=sp.DEVNULL, timeout=5)
        header = os.read(master, 500).strip() if select.select([master], [], [], 0)[0] else b''
        return result.returncode, header

    def test_stop_then_permissions(self):
        self.assertEqual(self.cli('start').returncode,0)
        self.assertTrue((self.root/'probe').is_file())
        self.call('tmux','has-session','-t','=tgai',check=True)
        status, header = self.read_header()
        self.assertEqual(status, 0)
        self.assertTrue(header == b'Authorization: Bearer ' + (self.root/'.config/tg-aitool/token').read_bytes())
        result=self.cli('stop')
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('menu ready',self.cli('permissions').stdout)
        self.assertEqual(self.cli('stop').returncode,0)
        self.call('tmux','has-session','-t','=other',check=True)

    def test_existing_listener(self):
        with socket.socket() as sock:
            sock.bind(self.address)
            sock.listen()
            result = self.cli('start')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('порт', result.stderr.lower())
        self.assertFalse((self.root/'probe').exists())
        self.assertNotEqual(self.call('tmux','has-session','-t','=tgai').returncode, 0)

    def test_unsafe_response_leaves_service_for_inspection(self):
        (self.root/'unsafe').touch()
        result = self.cli('start')
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue((self.root/'probe').is_file())
        self.assertIn('401', result.stderr)
        self.call('tmux','has-session','-t','=tgai',check=True)
        self.assertEqual(self.cli('stop').returncode,0)

    def test_delayed_second_owner_check_refused(self):
        (self.root/'delay_second').touch()
        result = self.cli('start')
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue((self.root/'refused').exists())
        self.assertNotIn('http://', result.stdout)
        self.assertNotRegex(result.stderr, 'PRIVATE|Traceback')
        self.call('tmux','has-session','-t','=other',check=True)

    def test_unrelated_and_ambiguous(self):
        self.call('tmux','new-session','-d','-s','tgai','sleep 60',check=True)
        for _ in range(2):
            status, header = self.read_header()
            self.assertNotEqual(status, 0)
            self.assertFalse(header)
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
