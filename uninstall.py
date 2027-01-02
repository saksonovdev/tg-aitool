"""Remove an installed tgai command, local data and optionally its source pair."""
from dataclasses import dataclass
import fcntl
import os
from pathlib import Path
import shlex
import shutil
import stat
import sys
import tomllib

import install_launcher
import lifecycle


class UninstallError(ValueError):
    """A safe, local reason why uninstall did not start or could not continue."""


@dataclass
class Plan:
    launcher: Path
    source: Path
    server: Path
    config: Path
    store: Path
    backup: Path
    cli_root: Path
    launcher_data: bytes
    backup_kind: str | None


def _fail(message):
    raise UninstallError(message)


def _real_dir(path, label):
    if not os.path.lexists(path):
        return False
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        _fail(f'{label} должен быть обычным каталогом: {path}')
    if path.resolve() != path:
        _fail(f'{label} содержит символическую ссылку: {path}')
    return True


def _optional_dir(path, label):
    if not os.path.lexists(path):
        return
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        _fail(f'{label} должен быть обычным каталогом: {path}')
    if path.resolve() != path:
        _fail(f'{label} содержит символическую ссылку: {path}')


def _file(path, label):
    if path.is_symlink() or not path.is_file():
        _fail(f'{label} должен быть обычным файлом: {path}')


def _find_launcher(cli_root):
    current = cli_root / 'tgai'
    candidates = []
    which = shutil.which('tgai')
    if which:
        candidates.append(Path(which))
    for name, suffix in (('TGAI_BIN_DIR', ''), ('PREFIX', 'bin')):
        value = os.environ.get(name)
        if value:
            candidates.append(Path(value) / suffix / 'tgai')
    seen = set()
    for candidate in candidates:
        candidate = Path(os.path.abspath(candidate))
        if candidate in seen:
            continue
        seen.add(candidate)
        if not os.path.lexists(candidate):
            continue
        try:
            if os.path.samefile(candidate, current):
                continue
        except OSError:
            pass
        if candidate.is_symlink() or not candidate.is_file():
            _fail(f'Команда tgai не принадлежит установке: {candidate}')
        try:
            if candidate.stat().st_size > 65536:
                raise ValueError('launcher too large')
            source = install_launcher.parse_payload(candidate.read_bytes())
        except (OSError, ValueError):
            _fail(f'Команда tgai не принадлежит установке: {candidate}')
        return candidate, source
    _fail('Не найден установленный загрузчик tgai. Запусти установленную команду tgai.')


def _check_server(server):
    _real_dir(server, 'Исходная копия telegram-mcp')
    pyproject = server / 'pyproject.toml'
    _file(pyproject, 'Исходная копия telegram-mcp')
    try:
        project = tomllib.loads(pyproject.read_text(encoding='utf-8')).get('project', {})
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as error:
        raise UninstallError(f'Не удалось проверить исходную копию telegram-mcp: {server}') from error
    if project.get('name') != 'telegram-mcp' or not (server / '.git').exists():
        _fail(f'Каталог не является исходной копией telegram-mcp: {server}')
    _optional_dir(server / '.venv', 'Окружение исходной копии MCP')


def _backup_kind(backup, source):
    if not os.path.lexists(backup):
        return None
    info = backup.lstat()
    if stat.S_ISLNK(info.st_mode):
        target = Path(os.readlink(backup))
        if not target.is_absolute():
            target = backup.parent / target
        target = Path(os.path.normpath(str(target)))
        expected = Path(os.path.normpath(str(source / 'tgai')))
        if target != expected and not (target.name == 'tgai' and target.parent.name == 'tg-aitool'):
            _fail(f'Резервная копия tgai.before-stable указывает на посторонний файл: {backup}')
        return 'symlink'
    if not stat.S_ISREG(info.st_mode) or info.st_size > 65536:
        _fail(f'Резервная копия tgai.before-stable не распознана: {backup}')
    try:
        data = backup.read_bytes()
    except OSError as error:
        raise UninstallError(f'Не удалось прочитать резервную копию tgai.before-stable: {backup}') from error
    if not install_launcher.legacy_owned(data):
        _fail(f'Резервная копия tgai.before-stable не распознана: {backup}')
    return 'file'


def build_plan(cli_root):
    home = Path.home().resolve()
    config = home / '.config/tg-aitool'
    store = home / '.local/share/tgai'
    cli_root = Path(cli_root).resolve()
    launcher, raw_source = _find_launcher(cli_root)
    source = Path(raw_source)
    if raw_source is None or not source.is_absolute():
        _fail('Загрузчик не содержит путь исходной пары')
    if (source.name in ('', '.', '..') or source == Path('/') or source == home
            or os.path.normpath(str(source)) != str(source)):
        _fail(f'Неожиданный путь исходной пары: {source}')
    _real_dir(config, 'Каталог настроек')
    _real_dir(store, 'Каталог слотов')
    server = source.parent / 'telegram-mcp'
    if not (cli_root == source or cli_root.is_relative_to(store)):
        _fail('Запусти установленную команду tgai, а не копию из другого каталога')
    if os.path.lexists(source):
        _real_dir(source, 'Исходная копия tg-aitool')
        for name in ('tgai', 'VERSION', 'bootstrap.py'):
            _file(source / name, 'Исходная копия tg-aitool')
        if not (source / '.git').exists():
            _fail(f'Исходная копия не является Git-копией tg-aitool: {source}')
        _optional_dir(source / '.venv', 'Окружение исходной копии CLI')
    if os.path.lexists(server):
        _check_server(server)
    backup = launcher.with_name('tgai.before-stable')
    kind = _backup_kind(backup, source)
    try:
        data = launcher.read_bytes()
    except OSError as error:
        raise UninstallError(f'Не удалось прочитать загрузчик tgai: {launcher}') from error
    return Plan(launcher, source, server, config, store, backup, cli_root, data, kind)


def _verify(plan):
    try:
        data = plan.launcher.read_bytes()
    except OSError as error:
        raise UninstallError(f'Загрузчик tgai изменился: {plan.launcher}') from error
    if data != plan.launcher_data:
        _fail(f'Загрузчик tgai изменился: {plan.launcher}')
    try:
        source = install_launcher.parse_payload(data)
    except ValueError as error:
        raise UninstallError(f'Загрузчик tgai изменился: {plan.launcher}') from error
    if Path(source) != plan.source:
        _fail(f'Загрузчик tgai изменился: {plan.launcher}')
    _real_dir(plan.config, 'Каталог настроек')
    _real_dir(plan.store, 'Каталог слотов')
    if os.path.lexists(plan.source):
        _real_dir(plan.source, 'Исходная копия tg-aitool')
        for name in ('tgai', 'VERSION', 'bootstrap.py'):
            _file(plan.source / name, 'Исходная копия tg-aitool')
        if not (plan.source / '.git').exists():
            _fail(f'Исходная копия не является Git-копией tg-aitool: {plan.source}')
        _optional_dir(plan.source / '.venv', 'Окружение исходной копии CLI')
    if os.path.lexists(plan.server):
        _check_server(plan.server)
    if _backup_kind(plan.backup, plan.source) != plan.backup_kind:
        _fail(f'Резервная копия tgai.before-stable изменилась: {plan.backup}')


def _confirm(prompt):
    return input(prompt + ' [да/N] ').strip().lower() in ('да', 'y', 'yes')


def _lock(path, message):
    if os.path.lexists(path):
        if path.is_symlink() or not path.is_file():
            _fail(f'Неожиданный файл блокировки: {path}')
    try:
        handle = path.open('a')
    except OSError as error:
        raise UninstallError(f'Не удалось открыть блокировку: {path}') from error
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        _fail(message)
    return handle


def _remove_tree(path, label):
    if not os.path.lexists(path):
        return
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        _fail(f'{label} изменился перед удалением: {path}')
    try:
        shutil.rmtree(path)
    except OSError as error:
        raise UninstallError(f'Не удалось удалить {label}: {path}. Проверь права и повтори.') from error


def _remove_file(path, label):
    try:
        if path.is_symlink():
            path.unlink()
        elif path.exists():
            path.unlink()
    except OSError as error:
        raise UninstallError(f'Не удалось удалить {label}: {path}') from error


def _parents_empty_dir(path, home, config, store):
    return (path != Path('/') and path != home and not home.is_relative_to(path)
            and not config.is_relative_to(path) and not store.is_relative_to(path))


def command(args, cli_root):
    if args not in ([], ['--purge']):
        _fail('Использование: tgai uninstall [--purge]')
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        _fail('Только в терминале')
    plan = build_plan(cli_root)
    purge = args == ['--purge']
    if purge:
        try:
            cwd = Path.cwd().resolve()
        except OSError as error:
            raise UninstallError('Не удалось определить текущий каталог') from error
        if plan.source.parent == cwd or plan.source.parent in cwd.parents:
            _fail('Нельзя запускать --purge из каталога удаляемой установки')
    print('Будут остановлены MCP и удалены:')
    print('  команда', plan.launcher)
    if plan.backup_kind is not None:
        print('  резервная копия', plan.backup)
    if os.path.lexists(plan.config):
        print('  настройки, токен и сессии', plan.config)
    if os.path.lexists(plan.store):
        print('  слоты и окружения', plan.store)
    for env in (plan.source / '.venv', plan.server / '.venv'):
        if os.path.lexists(env):
            print('  окружение', env)
    if purge:
        for path in (plan.source, plan.server):
            if os.path.lexists(path):
                print('  исходная копия при подтверждении --purge', path)
    if not _confirm('Удалить установку tgai?'):
        print('Без изменений')
        return
    if purge:
        if os.path.lexists(plan.source) or os.path.lexists(plan.server):
            targets = ' и '.join(str(path) for path in (plan.source, plan.server)
                                 if os.path.lexists(path))
            if not _confirm(f'Удалить также исходные копии {targets}?'):
                print('Исходные копии останутся.')
                purge = False
        else:
            purge = False
    install_lock = plan.launcher.with_name('.tgai-install.lock')
    update_lock = plan.config / 'update.lock'
    session_lock = plan.config / 'lock'
    guards = []
    created = []
    success = False
    try:
        created_install = not os.path.lexists(install_lock)
        install_guard = _lock(install_lock, 'Идёт установка tgai. Повтори после её завершения.')
        guards.append(install_guard)
        if created_install:
            created.append(install_lock)
        if not os.path.lexists(plan.config):
            try:
                plan.config.mkdir(mode=0o700, parents=True)
            except OSError as error:
                raise UninstallError(f'Не удалось подготовить каталог настроек: {plan.config}') from error
        created_update = not os.path.lexists(update_lock)
        update_guard = _lock(update_lock, 'Идёт обновление tgai. Повтори после его завершения.')
        guards.append(update_guard)
        if created_update:
            created.append(update_lock)
        _verify(plan)
        lifecycle.stop(plan.cli_root.parent / 'telegram-mcp/.venv/bin/telegram-mcp',
                       plan.config / 'lock')
        session_guard = _lock(session_lock, 'Сессия tgai занята. Закрой меню и повтори.')
        guards.append(session_guard)
        _verify(plan)
        _remove_tree(plan.source / '.venv', 'Окружение исходной копии CLI')
        _remove_tree(plan.server / '.venv', 'Окружение исходной копии MCP')
        if purge:
            parent = plan.source.parent
            for path, label in ((plan.source, 'Исходная копия tg-aitool'),
                                (plan.server, 'Исходная копия telegram-mcp')):
                _remove_tree(path, label)
            home = Path.home().resolve()
            if _parents_empty_dir(parent, home, plan.config, plan.store):
                try:
                    parent.rmdir()
                except OSError:
                    pass
        _remove_tree(plan.store, 'Каталог слотов')
        _remove_tree(plan.config, 'Каталог настроек')
        _verify_launcher_for_removal(plan)
        _remove_file(plan.backup, 'Резервную копию tgai.before-stable')
        _remove_file(plan.launcher, 'Загрузчик tgai')
        try:
            if os.path.lexists(install_lock) and not install_lock.is_symlink() and install_lock.is_file():
                install_lock.unlink()
        except OSError:
            pass
        success = True
    finally:
        for guard in reversed(guards):
            guard.close()
        if not success:
            for path in reversed(created):
                try:
                    if os.path.lexists(path) and not path.is_symlink() and path.is_file():
                        path.unlink()
                except OSError:
                    pass
    print('Установка tgai удалена.')
    if purge:
        print('Исходные копии и окружения удалены.')
    elif os.path.lexists(plan.source):
        print('Исходные копии сохранены. Для повторной установки: cd',
              shlex.quote(str(plan.source)), '&& bash install.sh')


def _verify_launcher_for_removal(plan):
    """The config/store were just removed; recheck the command and backup before unlinking."""
    try:
        data = plan.launcher.read_bytes()
    except OSError as error:
        raise UninstallError(f'Загрузчик tgai изменился: {plan.launcher}') from error
    if data != plan.launcher_data:
        _fail(f'Загрузчик tgai изменился: {plan.launcher}')
    if _backup_kind(plan.backup, plan.source) != plan.backup_kind:
        _fail(f'Резервная копия tgai.before-stable изменилась: {plan.backup}')
