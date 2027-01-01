import io
import json
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
import account
from access import ConfigError, load_config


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
        config=self.d/'config.json'
        account.save_access(config, None, {'allowed_chat_ids':[42]}, 101, rotate=True)
        old=p.read_text()
        before=config.read_bytes()
        account.token(config, *load_config(config))
        self.assertTrue('Authorization: Bearer '+old in self.out.getvalue())
        with mock.patch('builtins.input',return_value='n'):account.token(config,*load_config(config),True)
        self.assertTrue(p.read_text()==old)
        self.assertEqual(config.read_bytes(),before)
        with mock.patch('builtins.input',return_value='да'):account.token(config,*load_config(config),True)
        self.assertTrue(p.read_text()!=old)
        _, cfg=load_config(config)
        self.assertEqual(cfg['allowed_chat_ids'],[42])
        self.assertTrue(account.bound_token(p,cfg,101)==p.read_text())
        self.assertEqual(p.stat().st_mode & 0o777,0o600)

    def test_partial_save_denies_both_accounts(self):
        config=self.d/'config.json'
        token=self.d/'token'
        old=account.save_access(config,None,{'allowed_chat_ids':[42]},101,rotate=True)
        original,_=load_config(config)
        with mock.patch.object(account,'private_write',side_effect=OSError), self.assertRaises(ConfigError):
            account.save_access(config,original,{'allowed_chat_ids':[43]},202,rotate=True)
        self.assertTrue(token.read_text()==old)
        original,cfg=load_config(config)
        for owner in (101,202):
            self.assertIsNone(account.bound_token(token,cfg,owner))
        with self.assertRaises(ConfigError):
            account.token(config,original,cfg)
        self.assertFalse(self.out.getvalue())

    def test_owner_and_token_must_match(self):
        cfg=self.d/'config.json'
        token=self.d/'token'
        key=account.save_access(cfg,None,{},1,rotate=True)
        _,data=load_config(cfg)
        for bad in (None,True,False,0,-1,'1',1.0,2):
            with self.subTest(owner=bad):
                self.assertIsNone(account.bound_token(token,data,bad))
                self.assertIsNone(account.bound_token(token,dict(data,owner_id=bad),bad))
        token.write_text('a'*43)
        self.assertIsNone(account.bound_token(token,data,1))
        token.unlink()
        self.assertIsNone(account.bound_token(token,data,1))
        self.assertFalse(key in cfg.read_text())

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
