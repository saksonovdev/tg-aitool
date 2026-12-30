import json
from pathlib import Path
import tempfile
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

    def test_failure_and_rollback(self):
        self.enterContext(mock.patch.object(u.sys.stdin,'isatty',return_value=True))
        self.enterContext(mock.patch('builtins.input',return_value='да'))
        self.enterContext(mock.patch.object(u,'latest',return_value='v0.2.0'))
        with mock.patch.object(u,'checkout',side_effect=OSError('offline')):
            with self.assertRaises(OSError):u.command(['update'])
        self.assertEqual(u.slots(),[None,None])
        with mock.patch.object(u,'stage',return_value='v0.2.0-test'):
            u.command(['update'])
        self.assertEqual(u.slots(),['v0.2.0-test',None])
        with mock.patch.object(u,'run',side_effect=AssertionError), mock.patch.object(Path,'is_file',return_value=True):
            u.command(['rollback'])
        self.assertEqual(u.slots(),[None,'v0.2.0-test'])

    def test_invalid_paths(self):
        self.store.mkdir();u.STATE.write_text(json.dumps(['../../bad',None]))
        with self.assertRaises(ValueError):u.slots()
