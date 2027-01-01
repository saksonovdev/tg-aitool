"""Local Telegram account and read allowlist UI. Never exposed as MCP tools."""
import json, logging, sys, unicodedata
from pathlib import Path
from telethon.sync import TelegramClient
from telethon import functions, types, utils
from access import ConfigError, load_config
from account import bound_token, save_access, valid_owner

BASE = Path.home() / '.config/tg-aitool'
CONFIG = BASE / 'config.json'


def clean(value):
    return ''.join(c if c.isprintable() and not unicodedata.category(c).startswith('C') else ' ' for c in str(value or ''))


def display_name(dialog):
    if getattr(dialog.entity, 'deleted', False):
        return f'{dialog.id} · Удалённый аккаунт'
    name = clean(dialog.name).strip()
    username = clean(getattr(dialog.entity, 'username', None)).strip().lstrip('@')
    return name or ('@' + username if username else f'ID {dialog.id}')


def kind(dialog, self_id):
    if dialog.id == self_id:
        return 'Избранное'
    if dialog.is_group:
        return 'Группа'
    if dialog.is_channel:
        return 'Канал'
    return 'Бот' if getattr(dialog.entity, 'bot', False) else 'Личный'


def in_folder(f,d,me):
    def marked(field):
        return {me if isinstance(p,types.InputPeerSelf) else utils.get_peer_id(p)
                for p in getattr(f,field,[]) or []}
    if d.id in marked('exclude_peers'): return False
    if d.id in marked('include_peers') | marked('pinned_peers'): return True
    if getattr(f,'exclude_archived',False) and d.archived: return False
    if getattr(f,'exclude_read',False) and not (d.unread_count or d.dialog.unread_mark or d.unread_mentions_count): return False
    if getattr(f,'exclude_muted',False):
        import time
        until=getattr(d.dialog.notify_settings,'mute_until',None)
        if until and (until.timestamp() if hasattr(until,'timestamp') else until)>time.time(): return False
    key={'Группа':'groups','Канал':'broadcasts','Бот':'bots'}.get(kind(d,me))
    if not key: key='contacts' if getattr(d.entity,'contact',False) else 'non_contacts'
    return bool(getattr(f,key,False))


def permissions(rows, folders, dates, owner, settings):
    original, cfg = settings
    rotate = bound_token(BASE/'token', cfg, owner) is None
    old = set() if rotate else set(cfg.get('allowed_chat_ids', []))
    w = [] if rotate else cfg.get('write_chat_ids', [])
    rows = dict(rows)
    for i in old | set(w):
        rows.setdefault(i, 'Нет в списке диалогов')
    if not rows:
        sys.exit('Нет доступных чатов')
    if rotate:
        print('Выбери чаты заново. При сохранении будут заменены права и токен MCP.', flush=True)
    from picker import Picker
    selection = Picker(rows,old,w,folders,dates).run()
    if selection is None:
        return print('Без изменений')
    new,write=selection
    if not (new | write) <= rows.keys() or not write-set(w) <= dates.keys():
        sys.exit('Ошибка выбора')
    cfg['allowed_chat_ids'] = sorted(new)
    cfg['write_chat_ids'] = sorted(write)
    try:
        save_access(CONFIG, original, cfg, owner, rotate=rotate)
    except ConfigError as exc:
        sys.exit(str(exc))
    if rotate:
        print('Новый токен: tgai mcptoken. Обнови заголовок Authorization в клиентах.')
    print(f'Сохранено: R={len(new)}, W={len(write)}.')
    if write:
        print('Отметка W не разрешает отправку.')
    if new:
        print('Запуск: tgai start · только чтение')
    else:
        print('Запуск запрещён. Открой tgai permissions и выбери хотя бы один чат с R.')


def main(cmd):
    if cmd != 'me' and not (sys.stdin.isatty() and sys.stdout.isatty()):
        sys.exit('Открой команду в интерактивном Termux')
    settings = load_config(CONFIG) if cmd == 'permissions' else None
    data = json.loads((BASE/'auth.json').read_text())
    c = TelegramClient(str(BASE/'aitool.session'),data['api_id'],data['api_hash'],device_model='aitool · Termux',receive_updates=False,connection_retries=1,flood_sleep_threshold=0)
    c.session.save_entities = False
    rows = {}
    try:
        c.connect()
        me = c.get_me()
        if not valid_owner(getattr(me, 'id', None)):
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
        dates={};filters=[];folders=[]
        if cmd=='permissions':
            filters=[f for f in c(functions.messages.GetDialogFiltersRequest()).filters if isinstance(f,(types.DialogFilter,types.DialogFilterChatlist))]
            folders=[(clean(getattr(f.title,'text',f.title)),set()) for f in filters]
        for d in c.iter_dialogs(ignore_migrated=True):
            if d.id in (0,777000): continue
            dates[d.id]=d.date.timestamp() if d.date else 0
            for f,(_,members) in zip(filters,folders):
                if in_folder(f,d,me.id):members.add(d.id)
            label = kind(d,me.id)
            if cmd=='channels' and label!='Канал': continue
            if cmd=='groups' and label!='Группа': continue
            rows[d.id] = label+' · '+display_name(d)
    finally:
        c.disconnect()
    if cmd=='permissions': permissions(rows,folders,dates,me.id,settings)
    else:
        for i,name in rows.items(): print(i,name)


if __name__=='__main__':
    logging.disable(logging.CRITICAL)
    try: main(sys.argv[1])
    except (KeyboardInterrupt,EOFError): print('Отменено')
    except ConfigError as exc: sys.exit(str(exc))
    except Exception as e: sys.exit('Ошибка: '+type(e).__name__)
