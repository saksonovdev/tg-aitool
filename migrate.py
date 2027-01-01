"""One-time transition from the original TG_AITool releases to v0.1.2."""
import argparse
import fcntl
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import install_launcher
import launcher
import updater

# The old clients cannot install a fix to their own version check. Only accept
# the published CLI commits; their tracked release.json pins the matching MCP.
COMMITS = {
    '0.1.0': '2069f28983f35f3935576703fdec25bf292634bc',
    '0.1.1': '1b0d20d84611d07998105b61473982cfbf1745c3',
    '0.1.2': '5bd50d43bdf11a82928f28ff951e0cbb8d32dfa9',
}
TARGET = '0.1.2'

# SHA-256 of `git show <tag>:tgai`. A stable slot verifies the active pair,
# but says nothing about the program behind a leftover v0.1.0 symlink.
ENTRY_HASHES = {
    '5bc7bdea08eebfdc00080bef97d58fbf45e2262c7d0a51b90fa35f52c2815aa9',  # v0.1.0
    '028da1ce39c34a171e8ddc7cb853363f175eb9834d0db4f20721a90a6749fa2f',  # v0.1.1, v0.1.2
}


def check_entry(source, entry):
    if not install_launcher.owned(source, entry):
        raise ValueError('Проверь исходный каталог и владельца команды tgai')
    if entry.is_symlink():
        target = source / 'tgai'
        if entry.readlink() != target:
            raise ValueError('Ожидается прямая ссылка установщика tgai')
        try:
            source.stat()
        except FileNotFoundError:
            # Only a verified active slot can work without the original checkout.
            if not updater.slots()[0]:
                raise ValueError('Исходный каталог tgai отсутствует') from None
        else:
            if (target.is_symlink() or not target.is_file() or target.stat().st_size > 65536
                    or hashlib.sha256(target.read_bytes()).hexdigest() not in ENTRY_HASHES):
                raise ValueError('Ссылка tgai ведёт на неизвестную команду')
    elif not os.access(entry, os.X_OK):
        raise ValueError('Команда tgai не исполняется')
    legacy = entry.is_symlink() or entry.read_bytes() != install_launcher.payload(source)
    if legacy:
        install_launcher.backup_for(entry)
    return legacy


class MigrationLauncher(install_launcher.LauncherUpdate):
    def publish(self):
        # Starting and probing the new service can take several seconds.
        check_entry(self.cli, self.dest)
        super().publish()


def installation(source, entry):
    legacy = check_entry(source, entry)
    key, previous = updater.slots()
    cli = launcher.selected(updater.STORE).parent if key else source
    if key and cli != updater.active(key):
        raise ValueError('Выбор версии изменился')
    # v0.1.0 rollback to the original pair wrote [null, previous] and
    # source.json. Never apply this exception to a standalone launcher.
    rolled_back = key is None and os.path.lexists(updater.STATE)
    if rolled_back and (not legacy or previous is None):
        raise ValueError('Нет активного слота')
    if (cli / 'tgai').is_symlink() or not os.access(cli / 'tgai', os.X_OK):
        raise ValueError('Недоступна выбранная команда tgai')
    for folder in (cli, cli.parent / 'telegram-mcp'):
        if folder.is_symlink() or (folder / '.venv').is_symlink():
            raise ValueError('Ссылка вместо компонента установки')
        if not os.access(folder / '.venv/bin/python', os.X_OK):
            raise ValueError('Окружение Python недоступно')
    if not os.access(cli.parent / 'telegram-mcp/.venv/bin/telegram-mcp', os.X_OK):
        raise ValueError('Отсутствует исполняемый файл MCP')
    identity = updater.identity(cli)
    version, commit, _ = identity
    if COMMITS.get(version) != commit or (rolled_back and version != '0.1.0'):
        raise ValueError('Ожидается исходная установка v0.1.0 или v0.1.1')
    if key or rolled_back:
        receipt = updater.record(cli)
        if receipt.is_symlink() or not receipt.is_file() or json.loads(receipt.read_text()) != identity:
            raise ValueError('Ревизия установленной пары изменилась')
    return cli, key, previous, identity, legacy


def migrate(source, entry, *, check=False):
    plan = installation(source, entry)
    cli, key, previous, identity, legacy = plan
    if identity[0] == TARGET and not legacy:
        print('Уже установлена v0.1.2.')
        return
    print(f'Установлена v{identity[0]}. Цель: v{TARGET}.')
    if check:
        print('Локальная проверка пройдена. Сборка и проверка зависимостей выполняются при миграции.')
        return
    if not sys.stdin.isatty() or input('Переключить пару? [да/N] ').strip().lower() not in ('да', 'y'):
        print('Без изменений')
        return

    updater.LOCK.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with (entry.parent / '.tgai-install.lock').open('a') as install, \
            updater.LOCK.with_name('update.lock').open('a') as update:
        for guard in (install, update):
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if installation(source, entry) != plan:
            raise ValueError('Установка изменилась. Повтори проверку.')
        updater.verify(cli, expected=identity)
        command = MigrationLauncher(source, entry)
        if identity[0] == TARGET:
            # Resume if the selector was committed before a legacy launcher
            # could be replaced.
            command.publish()
        else:
            target = updater.stage('v' + TARGET, cli, expected_commit=COMMITS[TARGET])
            if installation(source, entry) != plan:
                raise ValueError('Установка изменилась. Переключение отменено.')
            updater.switch(target, key, previous, current=cli, current_identity=identity,
                           launcher=command)
    print('Готово. Проверь tgai version --verbose и tgai status.')


def main():
    parser = argparse.ArgumentParser(description='Переход с v0.1.0 или v0.1.1 на v0.1.2 в Termux.')
    parser.add_argument('source', type=Path, help='исходный каталог установленного tg-aitool')
    parser.add_argument('--check', action='store_true', help='проверить установку без сети и переключения')
    args = parser.parse_args()
    directory = os.environ.get('TGAI_BIN_DIR')
    if not directory and not os.environ.get('PREFIX'):
        parser.error('Запусти в Termux')
    directory = Path(directory) if directory else Path(os.environ['PREFIX']) / 'bin'
    migrate(args.source.expanduser().resolve(), directory.resolve() / 'tgai', check=args.check)


if __name__ == '__main__':
    os.umask(0o077)
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        sys.exit(f'Ошибка миграции: {error}')
    except (EOFError, KeyboardInterrupt):
        sys.exit('Миграция прервана. Проверь tgai version и tgai status.')
