import json
import tempfile
from pathlib import Path
from unittest import TestCase, mock

import updater as u


class SlotTests(TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.store=Path(temp.name)/'slots'
        self.enterContext(mock.patch.multiple(u,STORE=self.store,STATE=self.store/'slots.json'))

    def test_check_does_not_change_installation(self):
        with mock.patch.object(u,'latest',return_value=None):
            u.command(['update','--check'])
        self.assertFalse(self.store.exists())

    def test_failure_and_update(self):
        self.enterContext(mock.patch.object(u.sys.stdin,'isatty',return_value=True))
        self.enterContext(mock.patch('builtins.input',return_value='да'))
        self.enterContext(mock.patch.object(u,'latest',return_value='v0.2.0'))
        self.enterContext(mock.patch.object(u,'identity',return_value=['0.1.0','c','s']))
        self.enterContext(mock.patch.object(u,'verify'))
        self.enterContext(mock.patch.object(u.lifecycle,'running',return_value=False))
        self.enterContext(mock.patch.object(u,'LOCK',self.store.parent/'lock'))
        with mock.patch.object(u,'checkout',side_effect=OSError('offline')), self.assertRaises(OSError):
            u.command(['update'])
        self.assertEqual(u.slots(),[None,None])
        with mock.patch.object(u,'stage',return_value='v0.2.0-test'):
            u.command(['update'])
        self.assertEqual(u.slots(),['v0.2.0-test',None])
        with self.assertRaises(ValueError):u.command(['rollback'])
        self.assertEqual(u.slots(),['v0.2.0-test',None])

    def test_invalid_paths(self):
        self.store.mkdir();u.STATE.write_text(json.dumps(['../../bad',None]))
        with self.assertRaises(ValueError):u.slots()

    def test_refuse_changed_cli_on_verify(self):
        u.activate('v0.2.0-test',None)
        (self.store/'source.json').write_text(json.dumps(['0.1.0','old','server']))
        with mock.patch.object(u, 'check_components'), \
                mock.patch.object(u, 'identity', return_value=['0.1.0', 'new', 'server']), \
                self.assertRaisesRegex(ValueError, 'Ревизия CLI'):
            u.verify(u.ROOT)
        self.assertEqual(u.slots(),['v0.2.0-test',None])

    def test_build_environment(self):
        redirects = ('PIP_TARGET', 'PIP_PREFIX', 'PYTHONPATH', 'GIT_DIR',
                     'GIT_COMMON_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE')
        with mock.patch.dict(u.os.environ, dict.fromkeys(redirects, 'bad')), \
                mock.patch.object(u.sp,'run') as proc:
            u.run(self.store,'pip')
            env=proc.call_args.kwargs['env']
            self.assertEqual(env['PIP_CONFIG_FILE'],u.os.devnull)
            self.assertEqual(env['GIT_OPTIONAL_LOCKS'], '0')
            for key in redirects:
                self.assertNotIn(key,env)

    def test_service_recovery(self):
        self.enterContext(mock.patch.object(u,'LOCK',self.store.parent/'lock'))
        self.enterContext(mock.patch.object(u,'verify'))
        self.enterContext(mock.patch.object(u.lifecycle,'running',side_effect=[True,False,False]))
        stop=self.enterContext(mock.patch.object(u.lifecycle,'stop'))
        start=self.enterContext(mock.patch.object(u,'start_checked',side_effect=[ValueError(),None]))
        with self.assertRaises(ValueError):u.switch('v0.2.0-test',None,None)
        stop.assert_called_once()
        self.assertEqual(start.call_count,2)
        self.assertEqual(u.slots(),[None,None])

    def test_restore_selector_even_when_candidate_stop_fails(self):
        self.enterContext(mock.patch.object(u,'LOCK',self.store.parent/'lock'))
        self.enterContext(mock.patch.object(u,'verify'))
        self.enterContext(mock.patch.object(u.lifecycle,'running',return_value=True))
        self.enterContext(mock.patch.object(u.lifecycle,'stop',side_effect=[None,SystemExit('unverified pane')]))
        start=self.enterContext(mock.patch.object(u,'start_checked',side_effect=ValueError('not healthy')))
        with self.assertRaisesRegex(ValueError,'tmux'):
            u.switch('v0.2.0-test',None,'v0.1.0-old')
        start.assert_called_once()
        self.assertEqual(u.slots(),[None,'v0.1.0-old'])

    def test_mobile_version_columns(self):
        import io
        from contextlib import redirect_stdout
        for key,value in [(None,'dev (цель 0.1.0)'),('v0.1.0-test','0.1.0')]:
            output=io.StringIO()
            with mock.patch.object(u,'slots',return_value=[key,None]), mock.patch.object(u,'pair',return_value=('0.1.0','1234567890abcdef')), redirect_stdout(output):
                u.command(['version'])
            rows=output.getvalue().splitlines()
            self.assertEqual(rows,['tgai-tool '+value,'telegram-mcp git-1234567890ab'])
            self.assertLessEqual(max(map(len,rows)),32)
