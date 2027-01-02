"""Exercise the pinned FastMCP registry with the environment from tgai _run."""
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from telethon import functions, types, utils

CHANNEL = -1000000000042  # Channel 42 and user 42 are different Telegram peers.
WRITE_ONLY = -1000000000043
DATE = datetime(2026, 1, 1, tzinfo=UTC)
TOOLS = ('get_messages', 'list_chats', 'search_messages', 'list_messages', 'get_history', 'get_chat',
         'get_message_by_url')
PUBLIC = 'https://t.me/Example_News/7'
INTERNAL = 'https://t.me/c/42/7'
INVALID_URLS = ('https://t.me.invalid/example_news/7', INTERNAL + '?comment=1',
                'https://t.me/c/42/3/7', 'https://t.me/c/42/0')
DENIED = 'Access to this message is restricted by privacy policy.'


class PageBlockFuture:
    text = types.TextPlain('Fallback')


class FakeTelegram:
    def __init__(self):
        self.entities = []
        self.reads = []

    def is_connected(self):
        return True

    async def __call__(self, request):
        if not isinstance(request, functions.help.GetNearestDcRequest):
            raise TypeError(type(request).__name__)

    async def get_entity(self, value):
        self.entities.append(value)
        for marked, username in ((CHANNEL, 'example_news'), (WRITE_ONLY, 'other_news')):
            if value in (marked, '@' + username):
                return types.Channel(utils.resolve_id(marked)[0], 'Sample', types.ChatPhotoEmpty(),
                                     DATE, broadcast=True, username=username, access_hash=1)
        return types.User(id=value, first_name='Sample')

    async def get_messages(self, entity, ids):
        self.reads.append((utils.get_peer_id(entity), ids))

        def message(post_id, block):
            return types.Message(id=post_id, peer_id=utils.get_peer(entity), date=DATE, message='',
                                 rich_message=types.RichMessage([block], [], []))

        posts = {
            7: message(7, types.PageBlockHeading1(types.TextPlain('Synthetic headline'))),
            9: message(9, PageBlockFuture()),
        }
        return [posts.get(i) for i in ids]


def offline(event, args):
    if event in ('socket.connect', 'socket.bind', 'socket.getaddrinfo', 'socket.sendto'):
        raise AssertionError(f'Unexpected network operation: {event}')


async def call(mcp, name, **args):
    content, structured = await mcp.call_tool(name, args)
    if len(content) != 1 or content[0].text != structured['result']:
        raise AssertionError('Inconsistent MCP response')
    return content[0].text


async def check_links(runtime):
    from mcp.server.fastmcp.exceptions import ToolError

    async def probe(url):
        fake = FakeTelegram()
        runtime.clients['default'] = fake
        text = await call(runtime.mcp, 'get_message_by_url', url=url)
        return text, fake.entities, fake.reads

    results = {url: await probe(url) for url in (
        PUBLIC, INTERNAL, 'https://t.me/c/42/8', 'https://t.me/c/42/9',
        'https://t.me/other_news/7', 'https://t.me/c/43/7', 'https://t.me/c/44/7',
        *INVALID_URLS,
    )}
    # The CLI grants entire chats. Exercise the pinned server's narrower policy separately.
    with patch.dict(os.environ, TELEGRAM_ALLOWED_CHAT_IDS=f'{CHANNEL}:3'):
        results['topic-public'] = await probe(PUBLIC)
        results['topic-internal'] = await probe(INTERNAL)

    try:
        await runtime.mcp.call_tool('send_message', {'chat_id': WRITE_ONLY, 'message': 'fixture'})
    except ToolError as exc:
        if str(exc) != 'Unknown tool: send_message':
            raise
    else:
        raise AssertionError('send_message must not be callable')
    return results


def run_registry(source):
    """Only runs in the child that received the CLI's execve arguments and environment."""
    sys.addaudithook(offline)
    home = Path.home()
    base = home / '.config/tg-aitool'
    if (os.getenv('PYTHON_DOTENV_DISABLED') != '1' or os.getenv('TELEGRAM_ALLOWED_FOLDERS') or
            os.getenv('TELEGRAM_SESSION_NAME') != str(base / 'aitool.session') or
            os.getenv('TELEGRAM_MCP_HTTP_TOKEN') != (base / 'token').read_text().strip()):
        raise AssertionError('Expected the isolated CLI session and its bound token')
    cli_ids = os.getenv('TELEGRAM_ALLOWED_CHAT_IDS', '').split(',')
    os.environ['TELEGRAM_SESSION_NAME'] = ':memory:'
    sys.path.insert(0, str(source))  # _run deliberately drops PYTHONPATH.
    from telegram_mcp import runner, runtime
    if Path(runtime.__file__).resolve() != source / 'telegram_mcp/runtime.py':
        raise AssertionError('Loaded a different server')

    async def inspect_registry():
        fake = FakeTelegram()
        runtime.clients['default'] = fake
        tools = await runtime.mcp.list_tools()
        replies = {}
        for chat in (42, 43, CHANNEL, 41):
            replies[chat] = await call(runtime.mcp, 'get_messages', chat_id=chat,
                                       message_ids=[7, 8], rich_format='markdown')
        report = {
            'transport': os.getenv('MCP_TRANSPORT'),
            'cli_ids': cli_ids,
            'server_ids': list(runtime.get_effective_allowed_chat_ids() or ()),
            'tools': [(t.name, t.annotations.readOnlyHint if t.annotations else None) for t in tools],
            'replies': replies,
            'entities': fake.entities,
            'reads': fake.reads,
            'links': await check_links(runtime),
        }
        (home / 'report.json').write_text(json.dumps(report))

    # Keep argument parsing, tool registration, filtering, policy and formatting.
    # Replace the part that would connect accounts and start serving HTTP.
    with patch.object(runner, '_main', inspect_registry):
        runner.main()


class PinnedProfile(unittest.TestCase):
    def setUp(self):
        from test_config_errors import executable
        from test_owner_flow import install_telegram

        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.cli = self.home / 'tg-aitool'
        (self.cli / '.venv/bin').mkdir(parents=True)
        (self.cli / '.venv/bin/python').symlink_to(sys.executable)
        for name in ('tgai', 'lifecycle.py', 'diagnostics.py', 'access.py', 'account.py', 'verify_owner.py'):
            shutil.copy(Path(__file__).with_name(name), self.cli)
        install_telegram(self.cli)
        self.base = self.home / '.config/tg-aitool'
        self.base.mkdir(parents=True)
        (self.base / 'auth.json').write_text('{"api_id":1,"api_hash":"fixture"}')
        (self.base / 'aitool.session').write_text('101')

        source = Path(os.environ.get('PYTHONPATH', '')).resolve()
        self.assertTrue((source / 'telegram_mcp/runner.py').is_file(), 'Set PYTHONPATH to the pinned checkout')
        cmd = shlex.join([sys.executable, '-I', '-B', str(Path(__file__).resolve()), '--registry', str(source)])
        executable(self.home / 'telegram-mcp/.venv/bin/telegram-mcp',
                   f': > "$HOME/launched"\nexec {cmd} "$@"\n')
        executable(self.home / 'tmux', '[ "$1" = list-sessions ] && exit 0\n: > "$HOME/launched"\nexit 1\n')

    def launch(self, command):
        env = {
            'HOME': str(self.home),
            'PATH': str(self.home),
            'TELEGRAM_EXPOSED_TOOLS': 'all',
            'TELEGRAM_ALLOWED_CHAT_IDS': '42,43',
            'TELEGRAM_ALLOWED_FOLDERS': '5',
            'MCP_TRANSPORT': 'stdio',
        }
        result = subprocess.run([sys.executable, '-E', '-s', self.cli / 'tgai', command],
                                cwd=self.home, env=env, capture_output=True, text=True, timeout=60, check=False)
        key = (self.base / 'token').read_text().strip()
        self.assertFalse(key in result.stdout + result.stderr)
        return result

    def save(self, read, write):
        from account import save_access
        cfg = {'allowed_chat_ids': read, 'write_chat_ids': write}
        save_access(self.base / 'config.json', None, cfg, 101, rotate=True)

    def report(self):
        path = self.home / 'report.json'
        path.unlink(missing_ok=True)
        (self.home / 'checked').unlink(missing_ok=True)
        result = self.launch('_run')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.home / 'checked').is_file())
        return json.loads(path.read_text())

    def test_profile(self):
        self.save([CHANNEL, 41], [41, 42, WRITE_ONLY])
        report = self.report()
        self.assertEqual(report['transport'], 'http')
        self.assertCountEqual(report['cli_ids'], [str(CHANNEL), '41'])
        self.assertCountEqual(report['server_ids'], [CHANNEL, 41])
        self.assertCountEqual(report['tools'], [[name, True] for name in TOOLS])
        for chat in (CHANNEL, 41):
            reply = report['replies'][str(chat)]
            self.assertIn('ID: 7 ', reply)
            self.assertIn('Message: # Synthetic headline', reply)
            self.assertIn('Not found: [8]', reply)
        for chat in (42, 43):
            reply = report['replies'][str(chat)]
            self.assertIn('TELEGRAM_ALLOWED_CHAT_IDS', reply)
            self.assertNotIn('Synthetic headline', reply)
        self.assertEqual(report['entities'], [CHANNEL, 41])
        self.assertEqual(report['reads'], [[CHANNEL, [7, 8]], [41, [7, 8]]])
        # R without W suffices for both links. Use the independent ID read as reference.
        post, missing = report['replies'][str(CHANNEL)].split('\n')
        self.assertEqual(missing, 'Not found: [8]')
        for url, peer in ((PUBLIC, '@example_news'), (INTERNAL, CHANNEL)):
            self.assertEqual(report['links'][url], [post, [peer], [[CHANNEL, [7]]]], url)

    def test_links_and_revocation(self):
        from access import load_config
        from account import save_access

        self.save([CHANNEL, 41], [CHANNEL, WRITE_ONLY])
        links = self.report()['links']
        for url, peer in ((PUBLIC, '@example_news'), (INTERNAL, CHANNEL)):
            with self.subTest(url=url):
                text, entities, reads = links[url]
                self.assertEqual(entities, [peer])
                self.assertEqual(reads, [[CHANNEL, [7]]])
                self.assertTrue(text.startswith('ID: 7 |'), text)
                self.assertTrue(text.endswith('Message: # Synthetic headline'), text)
        self.assertEqual(links[PUBLIC][0], links[INTERNAL][0])
        self.assertEqual(links['https://t.me/c/42/8'], ['Not found: [8]', [CHANNEL], [[CHANNEL, [8]]]])
        partial, _, reads = links['https://t.me/c/42/9']
        self.assertEqual(reads, [[CHANNEL, [9]]])
        self.assertIn('partial | unsupported=PageBlockFuture', partial)
        self.assertIn('Fallback', partial)

        for url in ('https://t.me/c/43/7', 'https://t.me/c/44/7', 'topic-internal'):
            self.assertEqual(links[url], [DENIED, [], []], url)
        self.assertEqual(links['https://t.me/other_news/7'], [DENIED, ['@other_news'], []])
        self.assertEqual(links['topic-public'], [DENIED, ['@example_news'], []])
        for url in INVALID_URLS:
            text, entities, reads = links[url]
            self.assertTrue(text.startswith('Invalid Telegram message URL'), text)
            self.assertEqual((entities, reads), ([], []), url)

        # Revoke channel 42, keep W and give user 42 R with the same bound token.
        config = self.base / 'config.json'
        original, settings = load_config(config)
        settings['allowed_chat_ids'] = [42]
        save_access(config, original, settings, 101, rotate=False)
        after = self.report()
        self.assertEqual(after['server_ids'], [42])
        self.assertEqual(after['reads'], [[42, [7, 8]]])
        for url in (PUBLIC, INTERNAL, 'https://t.me/c/42/8'):
            self.assertEqual(after['links'][url], [DENIED, [], []], url)

    def check_denied(self):
        for command in ('start', '_run'):
            with self.subTest(command=command):
                result = self.launch(command)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('чат с R', result.stderr)
                self.assertFalse((self.home / 'checked').exists())
                self.assertFalse((self.home / 'launched').exists())

    def test_write_only_cannot_start(self):
        self.save([], [42])
        self.check_denied()

    def test_empty_cannot_start(self):
        self.save([], [])
        self.check_denied()


if __name__ == '__main__':
    if sys.argv[1:2] == ['--registry']:
        source = Path(sys.argv[2])
        sys.argv[:3] = ['telegram-mcp']
        run_registry(source)
    else:
        unittest.main()
