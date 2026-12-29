import unittest
from types import SimpleNamespace

from content import normalize


class RichMessage:
    def __init__(self, *blocks):
        self.blocks = list(blocks)

    def to_dict(self):
        return {'_': 'RichMessage', 'blocks': self.blocks}


def plain(text):
    return {'_': 'TextPlain', 'text': text}


def paragraph(text):
    return {'_': 'PageBlockParagraph', 'text': text}


def rich(*blocks):
    return SimpleNamespace(message='', rich_message=RichMessage(*blocks))


def row(*values, header=False):
    return {'_': 'PageTableRow', 'cells': [
        {'_': 'PageTableCell', 'header': header, 'text': plain(value)}
        for value in values
    ]}


class NormalizeTests(unittest.TestCase):
    def check_result(self, message, kind, truncated=False):
        result = normalize(message)
        self.assertIsInstance(result, dict)
        self.assertEqual(result['type'], kind)
        self.assertIs(result['truncated'], truncated)
        self.assertIsInstance(result['text'], str)
        self.assertLessEqual(len(result['text']), 4000)
        return result['text']

    def test_plain_without_rich_attribute(self):
        text = 'Привет 👋\n  a_b * c'
        self.assertEqual(self.check_result(SimpleNamespace(message=text), 'text'), text)

    def test_no_content(self):
        self.check_result(SimpleNamespace(message='', rich_message=None), 'unsupported')

    def test_mixed_post(self):
        intro = paragraph({'_': 'TextConcat', 'texts': [
            plain('Итог: '), {'_': 'TextBold', 'text': plain('готово')}, plain('.')
        ]})
        table = {'_': 'PageBlockTable', 'title': plain('Отчёт'), 'rows': [
            row('Город', 'Баллы', header=True), row('Омск', '42'), row('Тула', '19')
        ]}
        code = {'_': 'PageBlockPreformatted', 'language': 'python',
                'text': plain('if ok:\n    print(42)')}
        text = self.check_result(rich(intro, table, code), 'rich_text')
        self.assertRegex(text, r'Итог: (?:\*\*готово\*\*|__готово__)\.')
        self.assertRegex(text, r'(?m)^\s*\|? *:?-+:? *\| *:?-+:? *\|? *$')
        self.assertRegex(text, r'```[^\n]*\nif ok:\n    print\(42\)\n```')
        offset = 0
        for part in ('Итог:', 'Отчёт', 'Город', 'Баллы', 'Омск', '42', 'Тула', '19', '```'):
            self.assertIn(part, text[offset:])
            offset = text.index(part, offset) + len(part)

    def test_unknown_block_preserves_neighbors(self):
        message = rich(paragraph(plain('Начало')), {'_': 'PageBlockFuture'},
                       paragraph(plain('Конец')))
        text = self.check_result(message, 'rich_text')
        self.assertRegex(text, r'(?s)Начало.*PageBlockFuture.*Конец')

    def test_character_limit(self):
        for size in (4000, 4001):
            body = 'я' * size
            for kind, message in [('text', SimpleNamespace(message=body, rich_message=None)),
                                  ('rich_text', rich(paragraph(plain(body))))]:
                with self.subTest(size=size, kind=kind):
                    text = self.check_result(message, kind, size > 4000)
                    if size == 4000:
                        self.assertEqual(text, body)
                    else:
                        self.assertTrue(text.startswith(body[:3950]))


if __name__ == '__main__':
    unittest.main()
