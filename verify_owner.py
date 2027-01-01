"""Short-lived Telegram check under the session lock, before handing it to MCP."""
import json
import logging
from pathlib import Path
import sys

from account import valid_owner


def verify(base, expected):
    from telethon.sync import TelegramClient

    data = json.loads((base/'auth.json').read_text())
    session = base/'aitool.session'
    if not session.is_file():
        return False
    client = TelegramClient(str(session), data['api_id'], data['api_hash'],
                            device_model='aitool · Termux', receive_updates=False,
                            connection_retries=1, flood_sleep_threshold=0)
    client.session.save_entities = False
    try:
        client.connect()
        owner = getattr(client.get_me(), 'id', None)
        return valid_owner(owner) and owner == expected
    finally:
        client.disconnect()


if __name__ == '__main__':
    logging.disable(logging.CRITICAL)
    try:
        if verify(Path.home()/'.config/tg-aitool', int(sys.stdin.read())):
            sys.stdout.write('OK')
        else:
            sys.exit(1)
    except Exception:
        sys.exit(1)
