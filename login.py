import os,sys,getpass,warnings,logging
from pathlib import Path
from telethon.sync import TelegramClient, functions
from account import credentials, session_actions
from telethon.errors import SessionPasswordNeededError
os.umask(0o077)
warnings.simplefilter('error',getpass.GetPassWarning)
logging.disable(logging.CRITICAL)
base=Path.home()/'.config/tg-aitool'
path=base/'auth.json'
ask=getpass.getpass

def main():
    cmd=sys.argv[1] if len(sys.argv)>1 else 'login'
    if not sys.stdin.isatty() or not sys.stdout.isatty():sys.exit('Только в терминале')
    if cmd=='auth':
        if path.exists():
            print('API ID и hash настроены. Для замены: tgai auth set')
            if sys.argv[2:]!=['set']:return
        credentials(base,ask,edit=True)
        return
    if cmd!='login' and not (path.is_file() and (base/'aitool.session').is_file()):
        sys.exit('Сначала tgai login')
    data=credentials(base,ask)
    if cmd=='login' and input('Войти в Telegram сейчас? [y/N] ').strip().lower() not in ('y','да'):return
    c=TelegramClient(str(base/'aitool.session'),data['api_id'],data['api_hash'],device_model='aitool · Termux',receive_updates=False)
    c.session.save_entities=False
    try:
        c.connect()
        if cmd in ('logout','sessions'):
            return session_actions(c,cmd,functions.account.GetAuthorizationsRequest)
        if not c.is_user_authorized():
            phone=ask('Телефон с +: ').strip()
            sent=c.send_code_request(phone)
            try:c.sign_in(phone=phone,code=ask('Код Telegram: ').strip(),phone_code_hash=sent.phone_code_hash)
            except SessionPasswordNeededError:c.sign_in(password=ask('Пароль 2FA: '))
        print('Вход выполнен. MCP пока не запущен.' if c.get_me() else 'Вход не подтверждён.')
    finally:
        if c.is_connected(): c.disconnect()
if __name__=='__main__':
    try:main()
    except (KeyboardInterrupt,EOFError):print('Прервано.')
    except Exception as e:sys.exit('Ошибка: '+type(e).__name__)
