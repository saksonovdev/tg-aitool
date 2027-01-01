"""Interactive account management. Never pass credentials on the command line."""
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

from access import ConfigError, save_config, snapshot


CHOOSE = 'Права и токен не подтверждены. Проверь tgai me и заново выбери чаты: tgai permissions.'


def valid_owner(value):
    return type(value) is int and value > 0


def binding(owner, key):
    """Detect a stale token or an owner edited independently of the token."""
    return hashlib.sha256(f'{owner}:{key}'.encode('ascii')).hexdigest()


def bound_token(path, cfg, owner):
    if not valid_owner(owner) or not valid_owner(cfg.get('owner_id')) or owner != cfg['owner_id']:
        return None
    try:
        saved = snapshot(path)
        key = saved.data.decode('ascii').strip() if saved else ''
    except (OSError, UnicodeError):
        return None
    if not re.fullmatch(r'[A-Za-z0-9_-]{32,}', key) or cfg.get('token_binding') != binding(owner, key):
        return None
    return key


def verify_owner(cli, guard, owner):
    """Run Telethon in the CLI venv. Keep the session locked if the parent exits."""
    if not valid_owner(owner):
        raise ConfigError(CHOOSE)
    session = Path.home()/'.config/tg-aitool/aitool.session'
    try:
        before = session.stat()
        check = subprocess.run(
            [cli/'.venv/bin/python', '-E', '-s', cli/'verify_owner.py'],
            input=str(owner).encode('ascii'), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            pass_fds=(guard.fileno(),), timeout=12)
        if not os.path.samestat(before, session.stat()):
            raise ConfigError(CHOOSE)
    except (OSError, subprocess.SubprocessError):
        raise ConfigError('Не удалось проверить сессию. Проверь сеть и tgai me.') from None
    if check.returncode or check.stdout != b'OK':
        raise ConfigError(CHOOSE)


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


def save_access(config, original, cfg, owner, *, rotate):
    """Publish the new binding first. A partial write cannot enable an old token."""
    if not valid_owner(owner):
        raise ConfigError(CHOOSE)
    path = config.with_name('token')
    if rotate:
        key = secrets.token_urlsafe(32)
        cfg = dict(cfg, owner_id=owner, token_binding=binding(owner, key))
    else:
        key = bound_token(path, cfg, owner)
        if not key:
            raise ConfigError(CHOOSE)
    if not save_config(config, original, cfg):
        raise ConfigError('Настройки изменены извне. Открой меню заново.')
    if rotate:
        try:
            private_write(path, key)
        except OSError:
            raise ConfigError('Токен не записан. Проверь доступ к файлу и повтори tgai permissions.') from None
    return key


def token(config, original, cfg, renew=False):
    if not sys.stdout.isatty() or (renew and not sys.stdin.isatty()):
        sys.exit('Только в терминале')
    owner = cfg.get('owner_id')
    key = bound_token(config.with_name('token'), cfg, owner)
    if not key:
        raise ConfigError(CHOOSE)
    if renew and not confirm('Заменить MCP-токен? Потребуется обновить заголовок в клиентах.'):
        return print('Без изменений')
    if renew:
        key = save_access(config, original, cfg, owner, rotate=True)
    print('Authorization: Bearer ' + key)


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
        print('Сессия tgai завершена. Для другого аккаунта заново выбери чаты в tgai permissions.')
        return
    for entry in client(request()).authorizations:
        label = ' · '.join(str(field) for field in (entry.app_name,entry.device_model,entry.platform) if field)
        label = ''.join(c if c.isprintable() and not unicodedata.category(c).startswith('C') else ' ' for c in label)
        stamp = entry.date_active.astimezone().strftime('%Y-%m-%d %H:%M %Z')
        print('● tgai' if entry.current else '○',label,stamp)
