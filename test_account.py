import io
import json
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
import account


class AccountTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        out = io.StringIO()
        out.isatty = lambda: True
        self.out = out
        self.enterContext(mock.patch('sys.stdout',out))

    def test_auth(self):
        ask = mock.Mock(side_effect=['123','a'*32])
        account.credentials(self.d,ask)
        path = self.d/'auth.json'
        self.assertEqual(path.stat().st_mode & 0o777,0o600)
        (self.d/'aitool.session').touch()
        with self.assertRaises(SystemExit):account.credentials(self.d,ask,True)
        self.assertEqual(json.loads(path.read_text())['api_id'],123)
        self.assertNotIn('a'*32,self.out.getvalue())

    @mock.patch('sys.stdin.isatty',return_value=True)
    def test_rotation(self,_):
        p=self.d/'token'
        account.token(p); old=p.read_text()
        with mock.patch('builtins.input',return_value='n'):account.token(p,True)
        self.assertEqual(p.read_text(),old)
        with mock.patch('builtins.input',return_value='да'):account.token(p,True)
        self.assertNotEqual(p.read_text(),old)
        self.assertEqual(p.stat().st_mode & 0o777,0o600)

    def test_logout(self):
        c=mock.Mock()
        with mock.patch('builtins.input',return_value='n'):account.session_actions(c,'logout',None)
        c.log_out.assert_not_called()
        with mock.patch('builtins.input',return_value='да'):account.session_actions(c,'logout',None)
        c.log_out.assert_called_once()

    def test_sessions(self):
        c=mock.Mock(); c.return_value.authorizations=[mock.Mock(app_name='App',device_model='Phone',platform='Android',current=True,date_active=datetime.now(timezone.utc),ip='private')]
        account.session_actions(c,'sessions',mock.Mock())
        self.assertIn('Phone',self.out.getvalue());self.assertNotIn('private',self.out.getvalue())
