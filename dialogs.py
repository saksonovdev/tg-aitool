"""Local Telegram account and read allowlist UI. Never exposed as MCP tools."""
import json, logging, os, subprocess, sys, tempfile, unicodedata
from pathlib import Path
from telethon.sync import TelegramClient
from telethon import functions, types

BASE = Path.home() / '.config/tg-aitool'
CONFIG = BASE / 'config.json'


def clean(value):
    return ''.join(c if c.isprintable() and not unicodedata.category(c).startswith('C') else ' ' for c in str(value or ''))


def kind(dialog, self_id):
    if dialog.id == self_id:
        return 'Избранное'
    if dialog.is_group:
        return 'Группа'
    if dialog.is_channel:
        return 'Канал'
    return 'Бот' if getattr(dialog.entity, 'bot', False) else 'Личный'


def permissions(rows):
    cfg = json.loads(CONFIG.read_text()) if CONFIG.exists() else {}
    ids = cfg.get('allowed_chat_ids', [])
    if not isinstance(ids, list) or not all(type(i) is int and i not in (0, 777000) for i in ids):
        sys.exit('Некорректный список: проверь tgai config')
    old = set(ids)
    rows = dict(rows)
    for i in old:
        rows.setdefault(i, 'Нет в списке диалогов')
    if not rows:
        sys.exit('Нет доступных чатов')
    lines = [f'{i}\t{"[+]" if i in old else "[ ]"} {rows[i]}' for i in sorted(rows, key=lambda k: k not in old)]
    env = {k:v for k,v in os.environ.items() if not k.startswith('FZF_')}
    result = subprocess.run(['fzf','--multi','--layout=reverse','--delimiter=\t','--with-nth=2,1',
        '--header=[+] уже разрешено · Tab: изменить доступ · Enter: обзор · Esc: отмена',
        '--prompt=Поиск > '], input='\n'.join(lines)+'\n', stdout=subprocess.PIPE, text=True, env=env)
    if result.returncode in (1,130):
        return print('Без изменений')
    result.check_returncode()
    changes = {int(line.split('\t')[0]) for line in result.stdout.splitlines()}
    if not changes or not changes <= rows.keys():
        sys.exit('Нет корректного выбора')
    new = old ^ changes
    print('Изменения доступа на чтение:')
    for i in sorted(changes):
        print('Разрешить:' if i in new else 'Убрать:', rows[i], i)
    print('Всего после сохранения:',len(new))
    if input('Сохранить? [да/N] ').strip().lower() not in ('да','y'):
        return print('Без изменений')
    cfg['allowed_chat_ids'] = sorted(new)
    with tempfile.NamedTemporaryFile('w',dir=CONFIG.parent,delete=False) as f:
        json.dump(cfg,f,ensure_ascii=False,indent=2); f.write('\n')
    os.replace(f.name,CONFIG)
    print('Сохранено. Для запуска: tgai start' if new else 'Доступ закрыт, запуск запрещён.')


def main(cmd):
    if cmd != 'me' and not (sys.stdin.isatty() and sys.stdout.isatty()):
        sys.exit('Открой команду в интерактивном Termux')
    data = json.loads((BASE/'auth.json').read_text())
    c = TelegramClient(str(BASE/'aitool.session'),data['api_id'],data['api_hash'],device_model='aitool · Termux',receive_updates=False,connection_retries=1,flood_sleep_threshold=0)
    c.session.save_entities = False
    rows = {}
    try:
        c.connect()
        me = c.get_me()
        if not me:
            sys.exit('Сессия недействительна. Выполни tgai login')
        if cmd == 'me':
            print('Telegram: авторизация подтверждена')
            if sys.stdout.isatty(): print(clean(me.first_name),me.id)
            return
        if cmd == 'folders':
            for folder in c(functions.messages.GetDialogFiltersRequest()).filters:
                if isinstance(folder, (types.DialogFilter, types.DialogFilterChatlist)):
                    print(folder.id,clean(getattr(folder.title,'text',folder.title)))
            return
        for d in c.iter_dialogs(ignore_migrated=True):
            if d.id in (0,777000): continue
            label = kind(d,me.id)
            if cmd=='channels' and label!='Канал': continue
            if cmd=='groups' and label!='Группа': continue
            rows[d.id] = label+' · '+clean(d.name)
    finally:
        c.disconnect()
    if cmd=='permissions': permissions(rows)
    else:
        for i,name in rows.items(): print(i,name)


if __name__=='__main__':
    logging.disable(logging.CRITICAL)
    try: main(sys.argv[1])
    except (KeyboardInterrupt,EOFError): print('Отменено')
    except Exception as e: sys.exit('Ошибка: '+type(e).__name__)
