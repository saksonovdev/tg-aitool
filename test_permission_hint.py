"""#25: отзыв последнего R сохраняется, а запуск требует хотя бы одного R."""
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
from account import binding, bound_token
from picker import Picker


class PermissionHint(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=home))
        base = Path(home) / '.config/tg-aitool'
        base.mkdir(parents=True)
        self.path = base / 'config.json'
        self.enterContext(patch.multiple(dialogs, BASE=base, CONFIG=self.path))
        self.key = 'fixture_' * 5
        self.initial = json.dumps(dict(owner_id=101, token_binding=binding(101, self.key),
                                       allowed_chat_ids=[11], write_chat_ids=[11])).encode()

    def menu(self, selection, *, first=False):
        if not first:
            (self.path.parent / 'token').write_text(self.key)
            self.path.write_bytes(self.initial)
        settings = load_config(self.path)
        if not first:
            self.assertIsNotNone(bound_token(self.path.parent / 'token', settings[1], 101))
        out = io.StringIO()
        with (patch.object(Picker, 'run', return_value=selection) as run,
              redirect_stdout(out), redirect_stderr(out)):
            dialogs.permissions({11: 'A', 22: 'B'}, [], {11: 1, 22: 2}, 101, settings)
        run.assert_called_once()
        return ' '.join(out.getvalue().lower().split())

    def test_save(self):
        for read in (set(), {11}):
            for write in (set(), {11}, {22}):
                if read == write == {11}:
                    continue  # The picker only saves changes.
                with self.subTest(read=read, write=write):
                    text = self.menu((read, write))
                    cfg = json.loads(self.path.read_bytes())
                    self.assertEqual(cfg['allowed_chat_ids'], sorted(read))
                    self.assertEqual(cfg['write_chat_ids'], sorted(write))
                    self.assertTrue(bound_token(self.path.parent / 'token', cfg, 101) == self.key)
                    self.assertIn(f'r={len(read)}, w={len(write)}', text)
                    if read:
                        self.assertIn('tgai start', text)
                    else:
                        self.assertNotIn('tgai start', text)
                        self.assertIn('tgai permissions', text)
                        self.assertIn('выбери хотя бы один чат с r', text)
                    if write:
                        self.assertIn('w не разрешает отправку', text)

    def test_first_selection_with_only_write(self):
        text = self.menu((set(), {22}), first=True)
        cfg = json.loads(self.path.read_bytes())
        self.assertEqual((cfg['allowed_chat_ids'], cfg['write_chat_ids']), ([], [22]))
        self.assertIsNotNone(bound_token(self.path.parent / 'token', cfg, 101))
        self.assertIn('tgai mcptoken', text)
        self.assertIn('tgai permissions', text)
        self.assertNotIn('tgai start', text)

    def test_cancel(self):
        text = self.menu(None)
        self.assertEqual(self.path.read_bytes(), self.initial)
        self.assertNotIn('tgai start', text)
        self.assertNotIn('tgai permissions', text)
        self.assertNotIn('сохранено', text)
