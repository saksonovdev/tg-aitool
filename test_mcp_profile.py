"""#26: exercise the pinned FastMCP registry with the environment from tgai _run."""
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
DATE = datetime(2026, 1, 1, tzinfo=UTC)
TOOLS = ('get_messages', 'list_chats', 'search_messages', 'list_messages', 'get_history', 'get_chat')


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
        if value == CHANNEL:
            return types.Channel(42, 'Sample', types.ChatPhotoEmpty(), DATE, broadcast=True)
        return types.User(id=value, first_name='Sample')

    async def get_messages(self, entity, ids):
        self.reads.append((utils.get_peer_id(entity), ids))
        post = types.RichMessage([types.PageBlockHeading1(types.TextPlain('Synthetic headline'))], [], [])
        return [types.Message(id=7, peer_id=utils.get_peer(entity), date=DATE,
                              message='', rich_message=post), None]


def offline(event, args):
    if event in ('socket.connect', 'socket.bind', 'socket.getaddrinfo', 'socket.sendto'):
        raise AssertionError(f'Unexpected network operation: {event}')


def run_registry(source):
    """Only runs in the child that received the CLI's execve arguments and environment."""
    sys.addaudithook(offline)
    home = Path.home()
    base = home / '.config/tg-aitool'
    if (os.getenv('PYTHON_DOTENV_DISABLED') != '1' or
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
            content, structured = await runtime.mcp.call_tool('get_messages', {
                'chat_id': chat, 'message_ids': [7, 8], 'rich_format': 'markdown',
            })
            if content[0].text != structured['result']:
                raise AssertionError('Inconsistent MCP response')
            replies[chat] = content[0].text
        report = {
            'transport': os.getenv('MCP_TRANSPORT'),
            'cli_ids': cli_ids,
            'server_ids': list(runtime.get_effective_allowed_chat_ids() or ()),
            'tools': [(t.name, t.annotations.readOnlyHint if t.annotations else None) for t in tools],
            'replies': replies,
            'entities': fake.entities,
            'reads': fake.reads,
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

    def test_profile(self):
        self.save([CHANNEL, 41], [41, 42])
        result = self.launch('_run')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.home / 'checked').is_file())
        report = json.loads((self.home / 'report.json').read_text())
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
