import os,sys,json,re,getpass,warnings,logging
from pathlib import Path
from telethon.sync import TelegramClient
from telethon.errors import SessionPasswordNeededError
os.umask(0o077)
warnings.simplefilter('error',getpass.GetPassWarning)
logging.disable(logging.CRITICAL)
base=Path.home()/'.config/tg-aitool'
path=base/'auth.json'
ask=getpass.getpass

def main():
    if not sys.stdin.isatty():raise RuntimeError('TTY required')
    if path.exists():
        data=json.loads(path.read_text())
    else:
        print('aitool · ввод скрыт. Данные API сохранятся в ~/.config/tg-aitool/auth.json')
        aid=ask('App api_id: ').strip();secret=ask('App api_hash: ').strip()
        if not re.fullmatch('[1-9][0-9]{0,9}',aid) or not re.fullmatch('[a-fA-F0-9]{32}',secret):
            print('Проверь формат ID и hash. Ничего не сохранено.');return
        data={'api_id':int(aid),'api_hash':secret}
        with path.open('x') as out:json.dump(data,out)
        print('API ID и hash сохранены. Сессия Telegram будет храниться отдельно в aitool.session.')
    if input('Войти в Telegram сейчас? [y/N] ').strip().lower() not in ('y','да'):return
    c=TelegramClient(str(base/'aitool.session'),data['api_id'],data['api_hash'],device_model='aitool · Termux',receive_updates=False)
    c.session.save_entities=False
    try:
        c.connect()
        if not c.is_user_authorized():
            phone=ask('Телефон с +: ').strip()
            sent=c.send_code_request(phone)
            try:c.sign_in(phone=phone,code=ask('Код Telegram: ').strip(),phone_code_hash=sent.phone_code_hash)
            except SessionPasswordNeededError:c.sign_in(password=ask('Пароль 2FA: '))
        print('Вход выполнен. MCP пока не запущен.' if c.get_me() else 'Вход не подтверждён.')
    finally:c.disconnect()
if __name__=='__main__':
    try:main()
    except (KeyboardInterrupt,EOFError):print('Прервано.')
    except Exception as e:print('Ошибка:',type(e).__name__)
