#!/data/data/com.termux/files/usr/bin/python -I
"""Standalone entry point: only the standard library, never import the checkout."""
import json
import os
from pathlib import Path
import re
import sys

SOURCE = None  # bootstrap fills only this literal


def selected(store):
    state = store / 'slots.json'
    if not os.path.lexists(state):
        if SOURCE is not None:
            return Path(SOURCE) / 'tgai'
        raise ValueError('нет установленной версии')
    if state.is_symlink() or not state.is_file():
        raise ValueError('неверный селектор')
    slots = json.loads(state.read_text())
    if not isinstance(slots, list) or len(slots) != 2:
        raise ValueError('неверный формат селектора')
    for key in slots:
        if key is not None and not (isinstance(key, str) and re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+-[a-zA-Z0-9_]+', key)):
            raise ValueError('неверное имя слота')
    if slots[0] is None:
        raise ValueError('нет активного слота')
    entry = store / slots[0] / 'tg-aitool' / 'tgai'
    if entry.resolve() != entry or not entry.is_file():
        raise ValueError('недоступный слот или ссылка')
    for folder in (entry.parent,entry.parent.parent/'telegram-mcp'):
        if folder.resolve()!=folder or (folder/'.venv').is_symlink():
            raise ValueError('ссылка вместо компонента')
    return entry


if __name__ == '__main__':
    if sys.argv[1:2] in (['bridge'], ['rollback'], ['attach']):
        print('Команда удалена. См. tgai help', file=sys.stderr)
        sys.exit(2)
    try:
        target = selected(Path.home().resolve()/'.local/share/tgai')
        os.execv(sys.executable, [sys.executable, '-E', '-s', str(target), *sys.argv[1:]])
    except (ValueError, OSError, RuntimeError) as error:
        sys.exit(f'tgai: запуск невозможен ({type(error).__name__}). Проверь slots.json и установку.')
