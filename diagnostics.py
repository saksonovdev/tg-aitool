"""Local diagnostics: do not read credentials or call Telegram."""
import fcntl
import os
import http.client
import shutil
import socket
import subprocess as sp
import sys
import threading
import time

import lifecycle


ADDRESS = ('127.0.0.1', 8765)


class StartupError(ValueError):
    """Local, safe-to-display diagnostic for an unconfirmed service."""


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


def check_port():
    """Do not accept an unrelated server's 401 as evidence of a fresh start."""
    try:
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(ADDRESS)
    except OSError:
        raise StartupError('Порт MCP занят или недоступен. Проверь tgai status и tgai doctor.') from None


def http_status(timeout=2):
    deadline = time.monotonic() + timeout
    c = http.client.HTTPConnection(*ADDRESS, timeout=timeout)
    try:
        c.request('POST','/mcp','{}',{'Content-Type':'application/json'})
        # A socket timeout alone allows a slow stream of partial headers to
        # extend the probe indefinitely. Interrupt the read at the deadline.
        sock = c.sock
        def expire():
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        timer = threading.Timer(max(0, deadline - time.monotonic()), expire)
        timer.start()
        try:
            status = c.getresponse().status
            if time.monotonic() >= deadline:
                raise TimeoutError
            return status
        finally:
            timer.cancel()
            timer.join()
    finally:
        c.close()


def wait_ready(server, lock, timeout=20):
    """Share one deadline for the detached owner check, exec and anonymous HTTP."""
    end = time.monotonic() + timeout
    try:
        pane = lifecycle.wait_for_server(server, lock, end)
        while (remaining := end - time.monotonic()) > 0:
            try:
                status = http_status(timeout=min(2, remaining))
            except (OSError, http.client.HTTPException):
                status = None
            if time.monotonic() >= end:
                break
            if lifecycle.server_pane(server, lock, deadline=end) != pane:
                raise StartupError('Панель MCP сменилась. Проверь tgai doctor.')
            if time.monotonic() >= end:
                break
            if status == 401:
                return
            if status is not None:
                raise StartupError('MCP не вернул HTTP 401 без токена. Проверь tgai doctor.')
            time.sleep(min(.2, max(0, end - time.monotonic())))
    except (SystemExit, OSError, sp.SubprocessError):
        raise StartupError('Процесс MCP не подтверждён. Проверь tgai status и tgai doctor.') from None
    raise StartupError('Истекло время ожидания MCP. Проверь tgai status и tgai doctor.')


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
