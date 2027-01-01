"""Manage private release slots without changing either working checkout."""
import fcntl
import http.client
import json
import os
import re
import shutil
import subprocess as sp
import sys
import tempfile
import time
import tomllib
import venv
from pathlib import Path
from typing import NamedTuple

import lifecycle

ROOT = Path(__file__).resolve().parent
STORE = Path.home()/'.local/share/tgai'
STATE = STORE/'slots.json'
ORG = 'saksonovdev'


def number(value):
    if not isinstance(value,str) or not re.fullmatch(r'(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}',value):
        raise ValueError('Ожидается X.Y.Z')
    return tuple(map(int,value.split('.')))


def newer(tag,current):
    if not isinstance(tag,str) or not tag.startswith('v'):
        raise ValueError('Неверный тег')
    return number(tag[1:])>number(current)


def validate(manifest,tag):
    newer(tag,'0.0.0')
    if not isinstance(manifest,dict) or type(manifest.get('schema')) is not int or manifest['schema']!=1:
        raise ValueError('Неверная схема')
    sha=manifest.get('telegram_mcp')
    if not isinstance(sha,str) or not re.fullmatch('[a-f0-9]{40}',sha) or manifest.get('version')!=tag[1:]:
        raise ValueError('Не совпадает версия или SHA сервера')
    return sha


def pair(path):
    version=(path/'VERSION').read_text().strip()
    return version,validate(json.loads((path/'release.json').read_text()),'v'+version)


class BuildInputs(NamedTuple):
    ui: bytes
    project: bytes
    lock: bytes

    @classmethod
    def read(cls, cli):
        server = cli.parent / 'telegram-mcp'
        return cls((cli / 'requirements-ui.txt').read_bytes(),
                   (server / 'pyproject.toml').read_bytes(), (server / 'uv.lock').read_bytes())

    def server_version(self):
        project = tomllib.loads(self.project.decode())['project']
        packages = tomllib.loads(self.lock.decode())['package']
        local, = (p for p in packages if p['name'] == 'telegram-mcp')
        if (project['name'] != 'telegram-mcp' or local['source'] != {'editable': '.'}
                or local['version'] != project['version']):
            raise ValueError('Неверная запись telegram-mcp')
        return project['version']


def compatible_version(current, candidate):
    """Only the local server is rebuilt. All other build inputs must be identical."""
    try:
        old, new = current.server_version(), candidate.server_version()
        if number(new) < number(old) or current.ui != candidate.ui:
            raise ValueError
        # TOML identifies the package; a byte comparison also protects hashes,
        # build settings and unrelated packages with the very same version.
        allowed = [] if new == old else [(f'version = "{old}"'.encode(), f'version = "{new}"'.encode())]
        for before, after in ((current.project, candidate.project), (current.lock, candidate.lock)):
            lines = zip(before.split(b'\n'), after.split(b'\n'), strict=True)
            if [(a, b) for a, b in lines if a != b] != allowed:
                raise ValueError
        return new
    except (ValueError, KeyError, TypeError) as error:
        raise ValueError('Зависимости изменились или не подтверждены. Нужна ручная миграция.') from error


def run(cwd, *args):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(('PIP_', 'PYTHON', 'TELEGRAM_', 'VIRTUAL_ENV'))
           and k not in ('GIT_DIR', 'GIT_COMMON_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE')}
    env.update(PIP_CONFIG_FILE=os.devnull, PIP_DISABLE_PIP_VERSION_CHECK='1',
               GIT_TERMINAL_PROMPT='0', GIT_OPTIONAL_LOCKS='0')
    return sp.run(args, cwd=cwd, env=env, check=True, timeout=300, text=True, stdout=sp.PIPE).stdout.strip()


def slots():
    if not os.path.lexists(STATE):
        return [None, None]
    if STATE.is_symlink() or not STATE.is_file():
        raise ValueError('Неверный файл slots.json')
    items = json.loads(STATE.read_text())
    if not isinstance(items, list) or len(items) != 2:
        raise ValueError('Неверный файл slots.json')
    for key in items:
        if key is not None and not (isinstance(key, str) and re.fullmatch(
                r'v[0-9]+\.[0-9]+\.[0-9]+-[a-zA-Z0-9_]+', key)):
            raise ValueError('Неверное имя слота')
    return items


def activate(current,previous):
    STORE.mkdir(parents=True,exist_ok=True,mode=0o700)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile('w', dir=STORE, delete=False) as out:
            temporary = Path(out.name)
            json.dump([current, previous], out)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, STATE)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def active(key):
    return STORE/key/'tg-aitool' if key else ROOT


def latest():
    data=json.loads(run(ROOT,'gh','api',f'repos/{ORG}/tg-aitool/releases?per_page=100'))
    tags=[r['tag_name'] for r in data if not r['draft'] and not r['prerelease'] and re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+',r['tag_name'])]
    return max(tags,key=lambda t:number(t[1:]),default=None)


def checkout(slot,repo):
    run(slot,'git','clone','-q','--single-branch','--branch','main',f'https://github.com/{ORG}/{repo}.git',repo)
    return slot/repo


def identity(cli):
    version,sha=pair(cli)
    server=cli.parent/'telegram-mcp'
    if run(server,'git','rev-parse','HEAD')!=sha:
        raise ValueError('Неверная ревизия сервера')
    for path in (cli,server):
        if run(path,'git','status','--porcelain','--untracked-files=no'):
            raise ValueError('Локальные изменения в паре')
    return [version,run(cli,'git','rev-parse','HEAD'),sha]


def record(cli):
    return STORE/(cli.parent.name+'.json' if cli.parent.parent==STORE else 'source.json')


def executable(path):
    if path.is_symlink() or not path.is_file() or not os.access(path, os.X_OK):
        raise ValueError(f'Нет исполняемого файла {path}')


def check_python(folder):
    python = folder / '.venv/bin/python'
    if not python.is_file() or not os.access(python, os.X_OK):
        raise ValueError('Окружение Python недоступно')
    return python


def check_mcp_entry(folder):
    """A copied console script can still point at the Python of another venv."""
    python = check_python(folder)
    entry = python.parent / 'telegram-mcp'
    executable(entry)
    # Compare paths literally: different environments can share one interpreter binary.
    with entry.open('rb') as script:
        if script.readline(512).rstrip(b'\n') != b'#!' + os.fsencode(python):
            raise ValueError('Неверный путь Python в точке входа MCP. Проверь .venv и длину пути.')


def check_components(cli):
    """Check both source and slot paths before invoking either environment."""
    server = cli.parent / 'telegram-mcp'
    for folder in (cli, server):
        if (folder.resolve() != folder or (folder / '.venv').is_symlink()
                or (folder / '.venv/bin').is_symlink()):
            raise ValueError('Ссылка вместо компонента установки')
    executable(cli / 'tgai')
    check_python(cli)
    check_mcp_entry(server)


def verify(cli, *, expected=None):
    check_components(cli)
    if expected is None:
        expected = json.loads(record(cli).read_text())
    if identity(cli) != expected:
        raise ValueError('Ревизия CLI или сервера изменилась')
    server=cli.parent/'telegram-mcp'
    run(server,server/'.venv/bin/python','-I','-B','-c','from telegram_mcp.rich_format import render_rich; import telethon,mcp')
    run(cli,cli/'.venv/bin/python','-I','-B','-c','import textual,telethon')


def prepare_env(source,dest):
    venv.EnvBuilder(system_site_packages=True,with_pip=False).create(dest)
    site=Path('lib')/f'python{sys.version_info.major}.{sys.version_info.minor}'/'site-packages'
    if not (source/site).is_dir():raise ValueError('Нужна миграция Python')
    for entry in (source/site).iterdir():
        if entry.name in ('__pycache__','main.py','sanitize.py','telegram_mcp') or entry.name.startswith('telegram_mcp-') or entry.suffix=='.pth':continue
        target=dest/site/entry.name
        if entry.is_dir():shutil.copytree(entry,target,symlinks=False)
        elif entry.is_file():shutil.copyfile(entry,target)
    if Path(run(dest,dest/'bin/python','-I','-c','import sys;print(sys.prefix)')).resolve()!=dest.resolve():
        raise ValueError('Не удалось изолировать окружение')


def stage(tag, source=None, *, expected_commit=None):
    source = source or active(slots()[0])
    STORE.mkdir(parents=True,exist_ok=True,mode=0o700)
    slot=Path(tempfile.mkdtemp(prefix=tag+'-',dir=STORE))
    receipt = None
    try:
        cli=checkout(slot,'tg-aitool')
        ref='refs/tags/'+tag
        run(cli,'git','merge-base','--is-ancestor',ref,'origin/main')
        run(cli,'git','checkout','-q','--detach',ref)
        if expected_commit is not None and run(cli, 'git', 'rev-parse', 'HEAD') != expected_commit:
            raise ValueError('Ревизия тега CLI изменилась')
        version,sha=pair(cli)
        if tag!='v'+version:raise ValueError('Тег не соответствует VERSION')
        server=checkout(slot,'telegram-mcp')
        run(server,'git','merge-base','--is-ancestor',sha,'origin/main')
        run(server,'git','checkout','-q','--detach',sha)
        package_version = compatible_version(BuildInputs.read(source), BuildInputs.read(cli))
        prepare_env(source / '.venv', cli / '.venv')
        prepare_env(source.parent / 'telegram-mcp/.venv', server / '.venv')
        python=server/'.venv/bin/python'
        run(server,python,'-I','-m','pip','install','--no-index','--no-deps','--no-build-isolation','--ignore-installed','--prefix',str(server/'.venv'),'.')
        run(server,python,'-I','-m','pip','check')
        installed = run(server, python, '-I', '-c', '''
import sys
from importlib.metadata import distribution
from pathlib import Path
package = distribution("telegram-mcp")
if Path(package.locate_file("")).resolve().is_relative_to(Path(sys.prefix).resolve()):
    print(package.version)
''')
        if installed != package_version:
            raise ValueError('Установлена другая версия telegram-mcp')
        run(cli,cli/'.venv/bin/python','-I','-m','compileall','-q','tgai',*cli.glob('*.py'))
        with record(cli).open('x') as out:
            receipt = record(cli)
            json.dump(identity(cli), out)
        verify(cli)
        return slot.name
    except BaseException:
        shutil.rmtree(slot,ignore_errors=True)
        if receipt is not None:
            receipt.unlink(missing_ok=True)
        raise


def command(args):
    if args not in (['version'],['update'],['update','--check']):raise ValueError('Недопустимая команда')
    key,previous=slots()
    cli=active(key)
    version,sha=pair(cli)
    label = version if key else f'dev (цель {version})'
    print(f'tgai-tool {label}')
    print(f'telegram-mcp git-{sha[:12]}')
    if args==['version']:return
    if args not in (['update'],['update','--check']):raise ValueError('tgai update [--check]')
    tag=latest()
    if not tag:return print('Стабильных релизов пока нет.')
    if not newer(tag,version if key else '0.0.0'):return print('Обновлений нет.')
    print('Доступно:',tag)
    if '--check' in args:return
    if not sys.stdin.isatty() or input('Переключить пару? [да/N] ').strip().lower() not in ('да','y'):
        return print('Без изменений')
    if args==['update'] and not key:
        STORE.mkdir(parents=True,exist_ok=True,mode=0o700)
        record(ROOT).write_text(json.dumps(identity(ROOT)))
    verify(cli)
    target=stage(tag, cli)
    switch(target,key,previous)
    print('Пара переключена. Проверь tgai version.')


def start_checked(cli=None):
    cli = cli or active(slots()[0])
    # Allow for the account check in both start and the detached _run.
    sp.run([sys.executable,str(cli/'tgai'),'start'],check=True,timeout=40)
    deadline=time.monotonic()+15
    while time.monotonic()<deadline and lifecycle.running():
        c=http.client.HTTPConnection('127.0.0.1',8765,timeout=1)
        try:
            c.request('POST','/mcp','{}',{'Content-Type':'application/json'})
            if c.getresponse().status==401:
                lifecycle.server_pane(cli.parent/'telegram-mcp/.venv/bin/telegram-mcp',LOCK)
                return
        except (OSError,http.client.HTTPException):pass
        finally:c.close()
        time.sleep(.3)
    raise ValueError('MCP не прошёл проверку запуска')


LOCK=Path.home()/'.config/tg-aitool/lock'


def switch(target, key, previous, *, current=None, current_identity=None, launcher=None):
    current = current or active(key)
    verify(active(target))
    was_running = lifecycle.running()
    try:
        if was_running:
            lifecycle.stop(current.parent/'telegram-mcp/.venv/bin/telegram-mcp', LOCK)
        with LOCK.open('a') as guard:
            fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
            activate(target,key)
            if not was_running and launcher is not None:
                launcher.publish()
        if was_running:
            start_checked()
            if launcher is not None:
                launcher.publish()
    except (Exception,SystemExit,KeyboardInterrupt) as error:
        # A signal can arrive after rename(2) and before activate returns.
        # Use the actual selector, never restart against an unknown choice.
        choice = slots()
        changed = choice == [target, key]
        # A newly published launcher may reject the previous selector.
        # Its rename commits the verified pair, even if cleanup is interrupted.
        if changed and launcher is not None and launcher.committed():
            return
        if not changed and choice != [key, previous]:
            raise ValueError('Выбор версии изменился. Проверь tgai status и tmux вручную.') from error
        if not changed and isinstance(error, SystemExit):
            # lifecycle.stop could not establish ownership or confirm shutdown.
            raise
        try:
            if changed and was_running and lifecycle.running():
                lifecycle.stop(active(target).parent/'telegram-mcp/.venv/bin/telegram-mcp',LOCK)
        except (SystemExit, Exception, KeyboardInterrupt) as failure:
            raise ValueError('Не удалось подтвердить остановку нового MCP. Проверь tmux вручную; повторный запуск заблокирован.') from failure
        finally:
            # Restore the selector even if the new process cannot be stopped.
            # Never launch a second server while the first might own the session.
            if changed:
                if key is None and previous is None:
                    STATE.unlink(missing_ok=True)  # restore the uninstalled state, not [null,null]
                else:
                    activate(key,previous)
        if slots() != [key, previous]:
            raise ValueError('Не удалось восстановить выбор версии. Проверь tgai status.') from error
        if was_running and not lifecycle.running() and lifecycle.unlocked(LOCK):
            # The original checkout could have changed during startup. A fresh
            # v0.1.0 installation may have no receipt until its first update.
            verify(current, expected=current_identity)
            start_checked(current)
        raise ValueError('Переключение не выполнено. Проверь tgai status.') from error
