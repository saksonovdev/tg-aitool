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


def preflight(cli, server, launcher, sha):
    if os.path.lexists(launcher) and not (launcher.is_symlink() and launcher.resolve()==(cli/'tgai').resolve()):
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


def check(path):
    py=path/'.venv/bin/python'
    run(py,'-I','-m','pip','check')
    run(py,'-I','-c','from telegram_mcp.rich_format import render_rich; import telethon, mcp, PIL, pydantic_core')


def install(cli, launcher):
    server=cli.parent/'telegram-mcp'
    _,sha=pair(cli)
    preflight(cli,server,launcher,sha)
    if not server.exists():
        run('git','clone','--single-branch','--branch','main','https://github.com/saksonovdev/telegram-mcp.git',server)
        run('git','merge-base','--is-ancestor',sha,'origin/main',cwd=server)
        run('git','checkout','--detach',sha,cwd=server)
    preflight(cli,server,launcher,sha)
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
                    check(path)
                except BaseException:
                    shutil.rmtree(env,ignore_errors=True)
                    raise
            else:check(path)
    run(cli/'.venv/bin/python','-I','-c','import textual')
    if not os.access(server/'.venv/bin/telegram-mcp',os.X_OK):raise ValueError('Нет точки входа MCP')
    if not launcher.is_symlink():launcher.symlink_to(cli/'tgai')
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
