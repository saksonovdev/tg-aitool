"""Issue #3: identify unnamed dialogs without changing access during navigation."""
import unittest
from types import SimpleNamespace

import dialogs
from picker import Picker


def dialog(name, username=None, deleted=False):
    entity = SimpleNamespace(username=username, deleted=deleted)
    return SimpleNamespace(id=703, entity=entity, name=name)


class DisplayNameTests(unittest.TestCase):
    def test_cyrillic_name_precedes_username(self):
        self.assertEqual(dialogs.display_name(dialog('Ёлка и ёж', 'fixture')), 'Ёлка и ёж')

    def test_missing_or_blank_name(self):
        display = dialogs.display_name
        for name in (None, '', '  \t '):
            with self.subTest(name=name, fallback='username'):
                self.assertEqual(display(dialog(name, 'fixture')), '@fixture')
            for username in (None, '   '):
                with self.subTest(name=name, username=username):
                    self.assertIn('703', display(dialog(name, username)))

    def test_deleted_includes_id_even_with_stale_name(self):
        self.assertIn('703', dialogs.display_name(dialog('Бывший', 'fixture', deleted=True)))


class PickerTests(unittest.IsolatedAsyncioTestCase):
    async def test_empty_personal_label_and_review(self):
        app = Picker({703: 'Личный · '}, set())
        async with app.run_test(size=(32, 18)) as pilot:
            with self.subTest(stage='label'):
                self.assertIn('703', app.label(703).plain)
            await pilot.press('space', 'enter')
            self.assertTrue(app.review)
            self.assertEqual(app.visible_ids, [703])
            self.assertIn('703', app.label(703).plain)
            await pilot.press('escape', 'escape')
        self.assertIsNone(app.return_value)

    async def test_narrow_tabs_sort_and_cancel_preserve_access(self):
        rows = {1: 'Канал · Ясень', 2: 'Личный · Анна', 3: 'Группа · Бор'}
        app = Picker(rows, {1}, {2}, dates={1: 30, 2: 20, 3: 10})

        def check(tab, visible):
            self.assertEqual([b.id for b in app.query('.tabs Button.current')], [f'tab{tab}'])
            self.assertEqual(app.visible_ids, visible)
            self.assertEqual((app.chosen, app.writes), ({1}, {2}))

        async with app.run_test(size=(32, 18)) as pilot:
            check(0, [1, 2, 3])
            for tab, visible in ((1, [1]), (3, [2]), (5, [1, 2]), (0, [1, 2, 3])):
                for _ in range(2):
                    self.assertTrue(await pilot.click(f'#tab{tab}'))
                    check(tab, visible)
            self.assertTrue(await pilot.click('#sort'))
            check(0, [2, 3, 1])
            self.assertTrue(await pilot.click('#reset'))
            self.assertTrue(app.mode)
            await pilot.press('escape')
            self.assertFalse(app.mode)
            check(0, [2, 3, 1])
            await pilot.press('escape')
        self.assertIsNone(app.return_value)
        self.assertEqual((app.chosen, app.writes), ({1}, {2}))

class TabRenderingTests(unittest.IsolatedAsyncioTestCase):
    async def test_flat_background(self):
        app=Picker({1:'Личный · Анна'},set())
        async with app.run_test(size=(48,29)) as pilot:
            for _ in range(2):
                await pilot.click('#tab3')
                button=app.query_one('#tab3')
                self.assertFalse(button.has_class('-active'))
                colors={s.style.bgcolor for y in range(2) for s in button.render_line(y)}
                self.assertEqual(len(colors),1)
                button.focus()
                await pilot.pause()
                self.assertTrue(button.styles.text_style.underline)
