"""Manage private release slots without changing either working checkout."""
import json
import os
import re
import shutil
import subprocess as sp
import sys
import tempfile
from pathlib import Path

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


def run(cwd,*args):
    return sp.run(args,cwd=cwd,check=True,timeout=300,text=True,stdout=sp.PIPE,
                  env={**os.environ,'GIT_TERMINAL_PROMPT':'0','PIP_DISABLE_PIP_VERSION_CHECK':'1'}).stdout.strip()


def slots():
    if not STATE.exists():return [None,None]
    items=json.loads(STATE.read_text())
    if not isinstance(items,list) or len(items)!=2 or not all(i is None or isinstance(i,str) and re.fullmatch(r'v[0-9.]+-[a-zA-Z0-9_]+',i) for i in items):
        raise ValueError('Неверный файл slots.json')
    return items


def activate(current,previous):
    STORE.mkdir(parents=True,exist_ok=True,mode=0o700)
    with tempfile.NamedTemporaryFile('w',dir=STORE,delete=False) as out:
        json.dump([current,previous],out)
        out.flush();os.fsync(out.fileno())
    os.replace(out.name,STATE)


def active(key):
    return STORE/key/'tg-aitool' if key else ROOT


def latest():
    data=json.loads(run(ROOT,'gh','api',f'repos/{ORG}/tg-aitool/releases?per_page=100'))
    tags=[r['tag_name'] for r in data if not r['draft'] and not r['prerelease'] and re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+',r['tag_name'])]
    return max(tags,key=lambda t:number(t[1:]),default=None)


def checkout(slot,repo):
    run(slot,'git','clone','-q','--single-branch','--branch','main',f'https://github.com/{ORG}/{repo}.git',repo)
    return slot/repo


def verify(cli):
    version,sha=pair(cli)
    server=cli.parent/'telegram-mcp'
    if run(server,'git','rev-parse','HEAD')!=sha:
        raise ValueError('Неверная ревизия сервера')
    for path in (cli,server):
        if run(path,'git','status','--porcelain','--untracked-files=no'):
            raise ValueError('Локальные изменения в паре')
    run(server,server/'.venv/bin/python','-I','-c','from telegram_mcp.rich_format import render_rich; import telethon,mcp')
    run(cli,cli/'.venv/bin/python','-I','-c','import textual,telethon')
    return version


def stage(tag):
    STORE.mkdir(parents=True,exist_ok=True,mode=0o700)
    slot=Path(tempfile.mkdtemp(prefix=tag+'-',dir=STORE))
    try:
        cli=checkout(slot,'tg-aitool')
        ref='refs/tags/'+tag
        run(cli,'git','merge-base','--is-ancestor',ref,'origin/main')
        run(cli,'git','checkout','-q','--detach',ref)
        version,sha=pair(cli)
        if tag!='v'+version:raise ValueError('Тег не соответствует VERSION')
        server=checkout(slot,'telegram-mcp')
        run(server,'git','merge-base','--is-ancestor',sha,'origin/main')
        run(server,'git','checkout','-q','--detach',sha)
        for path,filename in [(cli,'requirements-ui.txt'),(server,'pyproject.toml'),(server,'uv.lock')]:
            if (path/filename).read_bytes()!=(ROOT.parent/path.name/filename).read_bytes():
                raise ValueError('Зависимости изменились. Нужна ручная миграция.')
        for path in (cli,server):
            shutil.copytree(ROOT.parent/path.name/'.venv',path/'.venv',symlinks=True)
        python=server/'.venv/bin/python'
        run(server,python,'-I','-m','pip','install','--no-index','--no-deps','--no-build-isolation','--force-reinstall','.')
        run(server,python,'-I','-m','pip','check')
        run(cli,cli/'.venv/bin/python','-I','-m','compileall','-q','tgai',*cli.glob('*.py'))
        verify(cli)
        return slot.name
    except BaseException:
        shutil.rmtree(slot,ignore_errors=True)
        raise


def command(args):
    key,previous=slots()
    cli=active(key)
    if args==['rollback']:
        if not key and not previous:raise ValueError('Нет предыдущей установки')
        dest=active(previous)
        if previous:verify(dest)
        elif not (dest.parent/'telegram-mcp/.venv/bin/telegram-mcp').is_file():raise ValueError('Нет исходной установки')
        print('Вернуться к',previous or 'исходной рабочей копии')
    else:
        version,sha=pair(cli)
        print('TG_AITool',version if key else 'dev (цель '+version+')','· MCP pin',sha[:12])
        if args==['version']:return
        if args not in (['update'],['update','--check']):raise ValueError('tgai update [--check]')
        tag=latest()
        if not tag:return print('Стабильных релизов пока нет.')
        if not newer(tag,version if key else '0.0.0'):return print('Обновлений нет.')
        print('Доступно:',tag)
        if '--check' in args:return
    if not sys.stdin.isatty() or input('Переключить пару? [да/N] ').strip().lower() not in ('да','y'):
        return print('Без изменений')
    target=previous if args==['rollback'] else stage(tag)
    activate(target,key)
    print('Пара переключена. Проверь tgai version и запусти tgai start.')
