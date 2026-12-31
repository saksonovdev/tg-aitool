"""Termux bootstrap. No Telegram login, service operations or secrets."""
import fcntl
import hashlib
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tarfile
import tempfile
import tomllib
from urllib.request import urlopen
import venv

from updater import pair
from install_launcher import owned, publish


def preflight(cli, server, launcher, sha):
    if os.path.lexists(launcher) and not owned(cli,launcher):
        raise ValueError(f'Чужая команда: {launcher}. Установка отменена.')
    if server.is_symlink():
        raise ValueError('Ссылка вместо каталога MCP')
    if server.exists():
        if not (server/'.git').exists():raise ValueError('Не Git-копия MCP')
        head=sp.check_output(['git','rev-parse','HEAD'],cwd=server,text=True).strip()
        if head!=sha: raise ValueError('Уже есть другая ревизия MCP. Используй отдельный каталог.')


def locked_versions(path):
    packages=tomllib.loads(path.read_text())['package']
    versions={}
    for key in ('pydantic','pydantic-core','mcp','telethon'):
        value,=[p['version'] for p in packages if p['name']==key]
        if not isinstance(value,str):raise ValueError(key)
        versions[key]=value
    return versions


def run(*args, cwd=None):
    sp.run(args,cwd=cwd,check=True)


def pip(py,*args):
    run(py,'-I','-m','pip','install','--disable-pip-version-check','--no-build-isolation',*args)


def core(lock, py, version, directory):
    if not shutil.which('cargo') or not shutil.which('maturin'):
        run('pkg','install','rust','maturin')
    source=next(p['sdist'] for p in tomllib.loads(lock.read_text())['package'] if p['name']=='pydantic-core')
    if not source['url'].startswith('https://files.pythonhosted.org/'):raise ValueError('Неверный URL sdist')
    with urlopen(source['url'],timeout=60) as r: data=r.read(8*1024*1024)
    if 'sha256:'+hashlib.sha256(data).hexdigest()!=source['hash']:raise ValueError('SHA256 sdist не совпадает')
    archive=directory/'core.tar.gz';archive.write_bytes(data)
    with tarfile.open(archive) as tf:tf.extractall(directory, filter='data')
    os.environ.update(CARGO_BUILD_JOBS='2',CARGO_PROFILE_RELEASE_OPT_LEVEL='1',CARGO_PROFILE_RELEASE_LTO='false')
    run('maturin','build','--release','--compatibility','off','-i',py,'-o',directory,cwd=directory/f'pydantic_core-{version}')
    wheel,=directory.glob('pydantic_core-*.whl')
    return wheel


def executable(path):
    if path.is_symlink() or not path.is_file() or not os.access(path, os.X_OK):
        raise ValueError(f'Нет исполняемого файла {path}')


def check_entry(path):
    entry=path/'.venv/bin/telegram-mcp'
    executable(entry)
    py=entry.parent/'python'
    if not py.is_file() or not os.access(py, os.X_OK):
        raise ValueError('Интерпретатор MCP недоступен')
    with entry.open('rb') as f:
        if f.readline(512).rstrip(b'\n') != b'#!'+os.fsencode(py):
            raise ValueError('Неверный путь Python в точке входа MCP. Проверь .venv и длину пути.')


def check(path, server):
    py=path/'.venv/bin/python'
    check_entry(path)
    run(py,'-I','-m','pip','check')
    run(py,'-I','-c',r"""
from pathlib import Path
import sys,json,importlib.metadata as md
from urllib.parse import unquote,urlsplit
src=Path(sys.argv[1]).resolve()
dist=md.distribution('telegram-mcp')
url=urlsplit(json.loads(dist.read_text('direct_url.json') or '{}').get('url',''))
if url.scheme!='file' or Path(unquote(url.path)).resolve()!=src:
    raise SystemExit('MCP установлен из другого источника')
expected={p.relative_to(src) for p in (src/'telegram_mcp').rglob('*.py')}
installed=Path(dist.locate_file('')).resolve()
if not installed.is_relative_to(Path(sys.prefix).resolve()):
    raise SystemExit('MCP установлен вне venv')
if expected != {p.relative_to(installed) for p in (installed/'telegram_mcp').rglob('*.py')}:
    raise SystemExit('Набор модулей MCP отличается от закреплённого')
for name in expected | {Path('main.py'),Path('sanitize.py')}:
    if (src/name).read_bytes() != (installed/name).read_bytes():
        raise SystemExit(f'Версия модуля MCP не совпадает: {name}')
from telegram_mcp.rich_format import render_rich
import telethon,mcp,PIL,pydantic_core
""",server)


def install(cli, launcher):
    server=cli.parent/'telegram-mcp'
    executable(cli/"tgai")
    import updater
    key=updater.slots()[0]
    if key:
        from launcher import selected
        slot=selected(updater.STORE).parent
        if not (slot/'launcher.py').is_file():raise ValueError('Сначала обнови старый релиз')
        updater.verify(slot)
    _,sha=pair(cli)
    preflight(cli,server,launcher,sha)
    if not server.exists():
        run('git','clone','--single-branch','--branch','main','https://github.com/saksonovdev/telegram-mcp.git',server)
        run('git','merge-base','--is-ancestor',sha,'origin/main',cwd=server)
        run('git','checkout','--detach',sha,cwd=server)
    preflight(cli,server,launcher,sha)
    run('git','merge-base','--is-ancestor',sha,'origin/main',cwd=server)
    for path in (cli,server):
        if sp.check_output(['git','status','--porcelain','--untracked-files=normal'],cwd=path):
            raise ValueError(f'Не чистая копия {path}')
        if (path/'.venv').is_symlink():raise ValueError('Ссылка вместо .venv')
    lock=server/'uv.lock';versions=locked_versions(lock)
    with tempfile.TemporaryDirectory() as tmp:
        wheel=None
        for path in (server,cli):
            env=path/'.venv';py=env/'bin/python'
            if not env.exists():
                env.mkdir(mode=0o700)
                try:
                    venv.EnvBuilder(system_site_packages=True,with_pip=True).create(env)
                    pip(py,'setuptools==84.2.1','wheel==0.48.0','typing-extensions>=4.14.1')
                    if wheel is None:wheel=core(lock,py,versions['pydantic-core'],Path(tmp))
                    pip(py,wheel)
                    pip(py,server,'pydantic=='+versions['pydantic'],'mcp=='+versions['mcp'],'telethon==1.46.0',*(['-r',cli/'requirements-ui.txt'] if path==cli else []))
                    check(path,server)
                except BaseException:
                    shutil.rmtree(env,ignore_errors=True)
                    raise
            else:check(path,server)
    run(cli/'.venv/bin/python','-I','-c','import textual')
    if not os.access(server/'.venv/bin/telegram-mcp',os.X_OK):raise ValueError('Нет точки входа MCP')
    with tempfile.TemporaryDirectory() as home:
        sp.run([cli/'tgai','version'],env=dict(os.environ,HOME=home),check=True)
    publish(cli,launcher)
    print('Готово: tgai version → tgai login → tgai permissions → tgai start')


if __name__=='__main__':
    os.umask(0o077)
    for key in list(os.environ):
        if key.startswith(('PIP_','TELEGRAM_','PYTHON','VIRTUAL_ENV')):del os.environ[key]
    os.environ['PIP_CONFIG_FILE']=os.devnull
    dest=Path(os.environ.get('TGAI_BIN_DIR',os.environ['PREFIX']+'/bin')).resolve()
    if not dest.is_dir():sys.exit('Создай каталог запуска')
    with (dest/'.tgai-install.lock').open('a') as guard:
        fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:install(Path(__file__).resolve().parent,dest/'tgai')
        except (ValueError,OSError,sp.CalledProcessError) as exc:sys.exit(f'Установка прервана: {exc}')
