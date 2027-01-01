"""#20: сохранять выбор можно только при неизменном исходном файле."""
import io
import json
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import dialogs
from access import load_config
from account import binding
from picker import Picker


OLD = b'{"allowed_chat_ids":[22],"write_chat_ids":[11],"extra":"old-marker"}'
OTHER = b'{ "extra": "external-marker" }\n'


class PermissionSave(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=home))
        base = Path(home) / '.config/tg-aitool'
        base.mkdir(parents=True)
        self.path = base / 'config.json'
        self.enterContext(patch.multiple(dialogs, BASE=base, CONFIG=self.path))
        self.enterContext(patch.object(dialogs, 'TelegramClient', side_effect=AssertionError))

    def put(self, data):
        if data is None:
            self.path.unlink(missing_ok=True)
        else:
            self.path.write_bytes(data)

    def menu(self, change, *, cancel=False):
        def run():
            change()
            return None if cancel else ({11}, {22})

        output = io.StringIO()
        status = None
        with (patch.object(Picker, 'run', side_effect=run) as picker,
              redirect_stdout(output), redirect_stderr(output)):
            try:
                dialogs.permissions({11: 'A', 22: 'B'}, [], {11: 1, 22: 2}, 101, load_config(self.path))
            except SystemExit as exc:
                output.write(str(exc))
                status = exc.code
        self.assertFalse(any(s in output.getvalue() for s in ('old-marker', 'external-marker')))
        picker.assert_called_once()
        return status

    def test_conflict(self):
        cases = {'deleted': (OLD, None), 'deleted empty': (b'{}', None),
                 'created empty': (None, b'{}'), 'created': (None, OTHER),
                 'changed': (OLD, OTHER), 'cleared': (OLD, b'{}'),
                 'invalid': (OLD, b'{'), 'same fields': (OLD, OLD + b'\n'),
                 'type changed': (b'{"allowed_chat_ids":[1]}', b'{"allowed_chat_ids":[true]}')}
        for name, (before, after) in cases.items():
            with self.subTest(name):
                self.put(before)
                status = self.menu(lambda: self.put(after))
                self.assertEqual(self.path.exists(), after is not None)
                if after is not None:
                    self.assertTrue(self.path.read_bytes() == after, 'External file overwritten')
                self.assertNotIn(status, (None, 0))
                self.assertEqual(list(self.path.parent.iterdir()), [] if after is None else [self.path])

    def test_replaced_with_identical_copy(self):
        self.put(OLD)
        replacement = self.path.with_name("replacement")
        replacement.write_bytes(OLD)
        status = self.menu(lambda: replacement.replace(self.path))
        self.assertNotIn(status, (None, 0))
        self.assertEqual(self.path.read_bytes(), OLD)

    def test_write_failure_keeps_original_and_cleans_up(self):
        self.put(OLD)
        with patch.object(os, "replace", side_effect=OSError), self.assertRaises(OSError):
            self.menu(lambda: None)
        self.assertEqual(self.path.read_bytes(), OLD)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_cancel(self):
        self.assertIsNone(self.menu(lambda: None, cancel=True))
        self.assertFalse(self.path.exists())
        self.path.write_bytes(OLD)
        self.assertIsNone(self.menu(lambda: self.put(OTHER), cancel=True))
        self.assertEqual(self.path.read_bytes(), OTHER)

    def test_first_and_existing_save(self):
        for before in (None, OLD):
            with self.subTest(first=before is None):
                self.put(before)
                self.assertIsNone(self.menu(lambda: None))
                expected = json.loads(before or b'{}')
                key = (self.path.parent / 'token').read_text()
                expected.update(allowed_chat_ids=[11], write_chat_ids=[22],
                                owner_id=101, token_binding=binding(101, key))
                self.assertEqual(json.loads(self.path.read_bytes()), expected)
