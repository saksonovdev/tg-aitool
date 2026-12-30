"""Stop only a verified tgai server, without killing a session or unrelated panes."""
import fcntl
import os
import errno
from pathlib import Path
import subprocess as sp
import time


def tmux(*args):
    return sp.run(['tmux', *args], text=True, capture_output=True, timeout=2, env=dict(os.environ, LC_MESSAGES="C"))


def running():
    result=tmux('list-sessions','-F','#{session_name}')
    if result.returncode==0:
        return 'tgai' in result.stdout.splitlines()
    error=(result.stderr or '').strip()
    if error.startswith('no server running on ') or error.endswith(': '+os.strerror(errno.ENOENT)):
        return False
    raise SystemExit('Не удалось проверить сессии tmux. Остановка не подтверждена.')


def unlocked(path):
    with path.open('a') as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True


def server_pane(server, lock):
    query = tmux('list-panes', '-a', '-F', '#{session_name}\t#{pane_id}\t#{pane_pid}\t#{pane_dead}\t#{pane_in_mode}')
    if query.returncode:
        raise SystemExit('Не удалось получить список панелей tmux.')
    panes = [line.split('\t') for line in query.stdout.splitlines() if line.startswith('tgai\t')]
    if len(panes) != 1:
        raise SystemExit('Неоднозначная сессия tgai. Проверь панели: tmux list-panes -a')
    _, pane, pid, dead, mode = panes[0]
    if dead != '0' or mode != '0' or not pid.isdigit():
        raise SystemExit('Панель неактивна или в режиме копирования. Проверь tmux list-panes -a.')
    proc = Path('/proc') / pid
    argv = (proc/'cmdline').read_bytes().rstrip(b'\0').split(b'\0')
    stat = (proc/'stat').read_text().rsplit(') ',1)[1].split()
    if (argv[1:] != [os.fsencode(server), b'--transport', b'http'] or
            stat[2] != stat[5] or unlocked(lock) or
            not any(os.readlink(f) == str(lock) for f in (proc/'fd').iterdir())):
        raise SystemExit('Не удалось подтвердить процесс telegram-mcp. Ctrl+C не отправлен.')
    return pane


def stop(server, lock, timeout=8):
    try:
        if running():
            pane = server_pane(server,lock)
            if tmux('send-keys','-t',pane,'C-c').returncode:
                raise SystemExit('Не удалось отправить Ctrl+C в панель сервера.')
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not running() and unlocked(lock):
                return
            time.sleep(0.1)
        raise SystemExit('Таймаут: сессия или блокировка tgai ещё занята. Проверь tgai status.')
    except (OSError, sp.TimeoutExpired) as exc:
        raise SystemExit(f'Не удалось проверить tmux или процесс: {type(exc).__name__}') from None
