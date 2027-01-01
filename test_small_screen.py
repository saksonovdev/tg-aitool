"""#23: visible selection and review; shrinking must never edit or commit blindly."""
import asyncio
import unittest
from functools import wraps

from rich.cells import cell_len
from textual.widgets import Button, OptionList

from picker import Picker


ROWS = {i: f'Канал · Chat{i:02}' for i in range(1, 21)}
SIZES = (40, 16), (32, 18), (48, 29)


def scenario(test):
    @wraps(test)
    def run(self):
        asyncio.run(test(self))
    return run


class SmallScreen(unittest.TestCase):
    def line(self, app, widget, text):
        area = widget.scrollable_content_region.intersection(app.screen.region)
        self.assertTrue(area, f'Empty viewport: {area}')
        for y in range(area.height):
            line = widget.render_line(area.y - widget.scrollable_content_region.y + y).text
            if text in line:
                x = widget.scrollable_content_region.x
                start = x + cell_len(line[:line.index(text)])
                for col in range(start, start + cell_len(text)):
                    self.assertIs(app.screen.get_widget_at(col, area.y + y)[0], widget)
                return line, x, area.y + y
        self.fail(f'{text!r} missing in {area}')

    def actions(self, app, *labels):
        for label in labels:
            button = next(b for b in app.query(Button) if str(b.label) == label)
            self.line(app, button, label)

    def row(self, app, name, flags):
        chats = app.query_one(OptionList)
        self.assertEqual(chats.highlighted_option.id, str(int(name[-2:])))
        line, x, y = self.line(app, chats, name)
        self.assertIn(flags, line)
        return x + cell_len(line[:line.index(flags)]), y

    @scenario
    async def test_edit_review_save(self):
        for size in SIZES:
            with self.subTest(size=size):
                app = Picker(ROWS, set())
                async with app.run_test(size=size) as p:
                    self.actions(app, 'Отмена', 'Далее', 'Все папки', 'Недавние', 'Сброс')
                    self.row(app, 'Chat01', '[ ] [ ]')
                    await p.press('end', 'r')
                    self.row(app, 'Chat20', '[R] [ ]')
                    await p.press('w')
                    x, y = self.row(app, 'Chat20', '[R] [W]')
                    await p.click(offset=(x + 1, y))
                    x, y = self.row(app, 'Chat20', '[ ] [W]')
                    await p.click(offset=(x + '[ ] [W]'.index('W'), y))
                    self.row(app, 'Chat20', '[ ] [ ]')
                    await p.press('/', '0', '7', 'enter')
                    self.assertEqual(app.visible_ids, [7])
                    self.row(app, 'Chat07', '[ ] [ ]')
                    await p.press('space', 'enter')
                    self.actions(app, 'Назад', 'Сохранить')
                    line, *_ = self.line(app, app.query_one(OptionList), 'Chat07')
                    self.assertIn('+R', line)
                    await p.press('escape')
                    self.row(app, 'Chat07', '[R] [ ]')
                    await p.press('w', 'enter', 'enter')
                self.assertEqual(app.return_value, ({7}, {7}))

    @scenario
    async def test_cancel(self):
        for size in SIZES:
            with self.subTest(size=size):
                app = Picker(ROWS, set())
                async with app.run_test(size=size) as p:
                    await p.press('w', 'escape')
                    self.assertFalse(app.is_running)
                self.assertIsNone(app.return_value)

    @scenario
    async def test_scroll_does_not_change_an_offscreen_highlight(self):
        for size in SIZES:
            with self.subTest(size=size):
                app = Picker(ROWS, set())
                async with app.run_test(size=size) as p:
                    app.chats.scroll_end(animate=False)
                    await p.pause()
                    self.assertGreater(app.chats.scroll_offset.y, 0)
                    self.assertEqual(app.chats.highlighted, 0)
                    await p.press('space')
                    self.assertFalse(app.chosen)
                    self.row(app, 'Chat01', '[ ] [ ]')
                    await p.press('space', 'escape')
                    self.assertEqual(app.chosen, {1})
                self.assertIsNone(app.return_value)

    @scenario
    async def test_long_name_shares_one_line_with_both_flags(self):
        rows = {k: name + ' abcdefghi' * 10 + ' tail' for k, name in ROWS.items()}
        for size in SIZES:
            with self.subTest(size=size):
                app = Picker(rows, set())
                async with app.run_test(size=size) as p:
                    await p.pause()
                    app.chats.scroll_to(y=2, animate=False)
                    await p.pause()
                    self.assertEqual(app.chats.scroll_offset.y, 2)
                    self.assertNotIn('Chat01', app.chats.render_line(0).text)
                    await p.press('r')
                    self.assertFalse(app.chosen)
                    x, y = self.row(app, 'Chat01', '[ ] [ ]')
                    # The next row must be the second chat, including a real W box.
                    self.assertIn('Chat02', app.chats.render_line(1).text)
                    await p.click(offset=(x + 5, y + 1))
                    self.row(app, 'Chat02', '[ ] [W]')
                    self.assertEqual(app.writes, {2})
                    await p.press('enter')
                    self.line(app, app.chats, '+W')
                    self.line(app, app.chats, 'tail (2)')
                    await p.press('escape', 'escape')
                self.assertIsNone(app.return_value)

    @scenario
    async def test_resize_keeps_end_of_list_in_view(self):
        for size in ((40, 16), (32, 18)):
            with self.subTest(size=size):
                app = Picker(ROWS, set())
                async with app.run_test(size=(48, 29)) as p:
                    await p.press('end', 'r')
                    self.row(app, 'Chat20', '[R] [ ]')
                    await p.resize_terminal(*size)
                    await p.pause()
                    self.row(app, 'Chat20', '[R] [ ]')
                    await p.press('w')
                    self.row(app, 'Chat20', '[R] [W]')
                    await p.resize_terminal(48, 29)
                    await p.pause()
                    self.row(app, 'Chat20', '[R] [W]')
                    await p.press('enter', 'enter')
                self.assertEqual(app.return_value, ({20}, {20}))

    @scenario
    async def test_keep_typing_after_resize(self):
        app = Picker({1: 'Канал · Draw01'}, set())
        async with app.run_test(size=(40, 16)) as p:
            await p.press('/', 'd')
            for size in ((40, 13), (24, 8), (40, 16)):
                await p.resize_terminal(*size)
                await p.pause()
            await p.press('r', 'a', 'w')
            self.assertEqual(app.search.value, 'draw')
            self.row(app, 'Draw01', '[ ] [ ]')
            await p.press('enter', 'w', 'escape')
            self.assertEqual((app.chosen, app.writes), (set(), {1}))
        self.assertIsNone(app.return_value)

    @scenario
    async def test_minimum_size_and_warning(self):
        app = Picker(ROWS, set())
        async with app.run_test(size=(27, 29)) as p:
            for size in ((27, 29), (40, 13)):
                await p.resize_terminal(*size)
                await p.pause()
                self.assertTrue(app.query('#size-warning'))
                warning = app.query_one('#size-warning')
                self.line(app, warning, '28×14')
                self.assertTrue(await p.click(warning))
                await p.press('r', 'w', 'enter')
                self.assertEqual((app.chosen, app.writes, app.review), (set(), set(), False))
            await p.resize_terminal(28, 14)
            await p.pause()
            self.actions(app, 'Все папки', 'Недавние', 'Сброс', 'Отмена', 'Далее')
            self.row(app, 'Chat01', '[ ] [ ]')
            await p.press('w', 'enter')
            self.actions(app, 'Назад', 'Сохранить')
            self.line(app, app.chats, '+W')
            await p.resize_terminal(24, 8)
            await p.pause()
            await p.press('escape', 'escape')
            self.assertFalse(app.is_running)
        self.assertIsNone(app.return_value)

    @scenario
    async def test_initially_too_small_and_hidden_reset(self):
        app = Picker(ROWS, {1}, {2})
        async with app.run_test(size=(24, 8)) as p:
            await p.press('space', 'r', 'w', 'enter')
            self.assertEqual((app.chosen, app.writes, app.review), ({1}, {2}, False))
            await p.resize_terminal(40, 16)
            await p.pause()
            self.row(app, 'Chat01', '[R] [ ]')
            await p.click('#reset')
            await p.press('down')
            await p.resize_terminal(24, 8)
            await p.pause()
            await p.press('enter')
            self.assertEqual((app.chosen, app.writes), ({1}, {2}))
            await p.resize_terminal(40, 16)
            await p.pause()
            await p.press('escape', 'escape')
            self.assertFalse(app.is_running)
        self.assertIsNone(app.return_value)

    @scenario
    async def test_shrink_restore(self):
        for size in ((24, 8), (16, 5)):
            for review in (False, True):
                with self.subTest(size=size, review=review):
                    app = Picker(ROWS, set())
                    async with app.run_test(size=(48, 29)) as p:
                        await p.press('r')
                        if review:
                            await p.press('enter')
                        await p.resize_terminal(*size)
                        await p.pause()
                        states = {}
                        for key in ('r', 'w', 'space', 'enter'):
                            await p.press(key)
                            states[key] = (app.chosen.copy(), app.writes.copy(), app.review)
                            self.assertIsNone(app.return_value, key)
                            self.assertTrue(app.is_running, key)
                        self.assertEqual(states, dict.fromkeys(states, ({1}, set(), review)))
                        await p.resize_terminal(32, 18)
                        await p.pause()
                        if review:
                            await p.press('escape')
                        self.row(app, 'Chat01', '[R] [ ]')
                        await p.press('w', 'enter', 'enter')
                    self.assertEqual(app.return_value, ({1}, {1}))


if __name__ == '__main__':
    unittest.main()
