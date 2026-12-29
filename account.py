"""Interactive account management. Never pass credentials on the command line."""
import json
import os
import re
import secrets
import sys
import tempfile
import unicodedata
from pathlib import Path


def private_write(path, value):
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        try:
            out.write(value)
            out.flush()
            os.fsync(out.fileno())
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def confirm(prompt):
    return input(prompt + ' [да/N] ').strip().lower() in ('да', 'y', 'yes')


def token(path, renew=False):
    if not sys.stdout.isatty() or (renew and not sys.stdin.isatty()):
        sys.exit('Только в терминале')
    if renew and path.exists() and not confirm('Заменить MCP-токен? Потребуется обновить заголовок в клиентах.'):
        return print('Без изменений')
    if renew or not path.exists():
        private_write(path, secrets.token_urlsafe(32))
    print('Authorization: Bearer ' + path.read_text().strip())


def credentials(base, ask, edit=False):
    path = base / 'auth.json'
    if path.exists() and not edit:
        return json.loads(path.read_text())
    if (base/'aitool.session').exists():
        sys.exit('Сначала выполни tgai logout. Если auth.json утрачен, восстанови его из резервной копии.')
    if path.exists() and not confirm('Заменить сохранённые API ID и hash?'):
        return None
    print('Ввод скрыт. Данные приложения с my.telegram.org/apps')
    aid = ask('App api_id: ').strip()
    secret = ask('App api_hash: ').strip()
    if not re.fullmatch('[1-9][0-9]{0,9}', aid) or int(aid)>2147483647 or not re.fullmatch('[a-fA-F0-9]{32}', secret):
        sys.exit('Проверь формат ID и hash. Изменений нет.')
    data = {'api_id':int(aid), 'api_hash':secret}
    private_write(path,json.dumps(data))
    print('Данные API сохранены.')
    return data


def session_actions(client, cmd, request):
    if cmd == 'logout':
        if not confirm('Завершить только сессию tgai? Ключи API и права доступа сохранятся.'):
            return print('Без изменений')
        if not client.log_out():
            sys.exit('Telegram не подтвердил выход. Проверь список устройств.')
        print('Сессия tgai завершена. Перед сменой аккаунта проверь разрешения в tgai config.')
        return
    for entry in client(request()).authorizations:
        label = ' · '.join(str(field) for field in (entry.app_name,entry.device_model,entry.platform) if field)
        label = ''.join(c if c.isprintable() and not unicodedata.category(c).startswith('C') else ' ' for c in label)
        stamp = entry.date_active.astimezone().strftime('%Y-%m-%d %H:%M %Z')
        print('● tgai' if entry.current else '○',label,stamp)
