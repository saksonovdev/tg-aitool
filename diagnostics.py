"""Local diagnostics: do not read credentials or call Telegram."""
import fcntl
import os
import http.client
import shutil
import subprocess as sp
import sys

import lifecycle


def revision(path):
    if not (path / ".git").exists():return "недоступна"
    clean_env={k:v for k,v in os.environ.items() if not k.startswith("GIT_")}
    try:
        return sp.check_output(['git','rev-parse','--short=12','HEAD'],cwd=path,env=clean_env,
                               text=True,stderr=sp.DEVNULL,timeout=3).strip()
    except (OSError,sp.SubprocessError):
        return 'недоступна'


def verbose(cli):
    server=cli.parent/'telegram-mcp'
    print('PATH:',shutil.which('tgai') or 'не найден')
    print('Python:',sys.executable,sys.version.split()[0])
    for name,path in [('CLI',cli),('MCP',server)]:
        print(name,'Git:',revision(path),'·',path)
        print('  venv:',path/'.venv/bin/python')
    print('CLI entry:',cli/'tgai')


def http_status():
    c=http.client.HTTPConnection('127.0.0.1',8765,timeout=2)
    try:
        c.request('POST','/mcp','{}',{'Content-Type':'application/json'})
        return c.getresponse().status
    finally:
        c.close()


def locked(path):
    try:
        with path.open('rb') as f:
            fcntl.flock(f,fcntl.LOCK_SH|fcntl.LOCK_NB)
    except FileNotFoundError:
        return False
    except BlockingIOError:
        return True
    return False


def doctor(cli,config):
    lock=config/'lock'
    try:
        held=locked(lock)
        print('Блокировка:', 'занята' if held else 'свободна')
        if not lifecycle.running():
            print('tmux: tgai остановлен.', 'Проверь открытое меню permissions.' if held else 'Запуск: tgai start')
            return False
        if not held:
            print('Сессия tmux есть, но процесс не удерживает блокировку.')
            return False
        pane=lifecycle.server_pane(cli.parent/'telegram-mcp/.venv/bin/telegram-mcp',lock)
        result=lifecycle.tmux('display-message','-p','-t',pane,'#{pane_pid}')
        pid=result.stdout.strip()
        if result.returncode or not pid.isdecimal():
            print('Не удалось определить PID панели.')
            return False
        print('tmux: tgai · панель',pane,'· PID',pid)
        status=http_status()
        print('127.0.0.1:8765/mcp без токена: HTTP',status,'(ожидается 401)')
        return status==401
    except SystemExit:
        print('Не подтверждена сессия или панель MCP. Проверь tmux list-panes -a.')
    except (OSError,sp.SubprocessError,http.client.HTTPException) as exc:
        print('Проверка не пройдена:',type(exc).__name__)
    return False
