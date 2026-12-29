import unittest
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock
from datetime import datetime,timezone
import bridge
from test_content import RichMessage, paragraph, plain


class FakeTelegram:
    def __init__(self):
        self.calls = []

    async def get_messages(self, peer, limit):
        self.calls.append((peer,limit))
        def post(cid):
            return SimpleNamespace(id=1,chat_id=cid,date=datetime.now(timezone.utc),message='',
                rich_message=RichMessage(paragraph(plain('пример'))))
        return [post(-11),post(-12)]


class ReadContract(unittest.IsolatedAsyncioTestCase):
    def test_details(self):
        from telethon.tl import types as tl
        block = tl.PageBlockDetails(title=tl.TextPlain('Important'), blocks=[tl.PageBlockParagraph(tl.TextPlain('body'))])
        post = SimpleNamespace(message='', rich_message=RichMessage(block.to_dict()))
        self.assertEqual(bridge.normalize(post)['text'], 'Important\n\nbody')

    async def test_read(self):
        fake=FakeTelegram()
        with patch.object(bridge,'client',fake), patch.object(bridge,'access',AsyncMock(return_value=({'-11':'ok'},{'-12':'write'}))):
            with self.assertRaises(PermissionError):
                await bridge.run('tg_read',{'chat_id':'-12'})
            self.assertEqual(fake.calls,[])
            result=await bridge.run('tg_read',{'chat_id':'-11'})
            self.assertEqual(fake.calls,[('ok',10)])
            self.assertEqual(len(result),1)
            self.assertEqual(result[0]['text'],'пример')
            self.assertEqual(result[0]['type'],'rich_text')
