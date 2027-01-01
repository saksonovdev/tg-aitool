"""Confirm the tgai server process without signalling unrelated panes."""
import fcntl
import os
import re
from pathlib import Path
import subprocess as sp
import time


def tmux(*args, deadline=None):
    timeout = 2 if deadline is None else min(2, deadline - time.monotonic())
    if timeout <= 0:
        raise TimeoutError
    # tmux replaces tab separators in pane reports with '_' under plain LC_ALL=C.
    return sp.run(['tmux', *args], text=True, capture_output=True, timeout=timeout, env=dict(os.environ, LC_ALL="C.UTF-8"))


def session_state(result):
    """True for an exact match, False for a confirmed absence, None on ambiguity."""
    error = (result.stderr or '').strip()
    output = result.stdout or ''
    if result.returncode == 0 and not error:
        return 'tgai' in output.split('\n')
    # Only the missing server/socket diagnostics establish that tmux is stopped.
    if result.returncode == 1 and not output.strip() and re.fullmatch(
        r'no server running on .+|error connecting to .+(?: \(No such file or directory\)|: No such file or directory)',
        error,
    ):
        return False
    return None


def running(*, deadline=None):
    try:
        active = session_state(tmux('list-sessions', '-F', '#{session_name}', deadline=deadline))
    except (OSError, sp.SubprocessError, UnicodeError):
        active = None
    if active is None:
        raise SystemExit('Не удалось проверить сессии tmux. Остановка не подтверждена.')
    return active


def unlocked(path):
    with path.open('a') as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True


def server_pane(server, lock, *, deadline=None):
    query = tmux('list-panes', '-a', '-F', '#{session_name}\t#{pane_id}\t#{pane_pid}\t#{pane_dead}\t#{pane_in_mode}',
                 deadline=deadline)
    if query.returncode:
        raise SystemExit('Не удалось получить список панелей tmux.')
    panes = [line.split('\t') for line in query.stdout.splitlines() if line.startswith('tgai\t')]
    if len(panes) != 1 or len(panes[0]) != 5:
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


def wait_for_server(server, lock, deadline):
    """The tmux pane starts as tgai _run, which can still fail its account check."""
    while time.monotonic() < deadline and running(deadline=deadline):
        try:
            return server_pane(server, lock, deadline=deadline)
        except (SystemExit, FileNotFoundError, ProcessLookupError):
            time.sleep(min(.2, max(0, deadline - time.monotonic())))
    raise SystemExit('Запуск MCP не подтверждён. Проверь tgai doctor и аккаунт через tgai me.')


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
