"""Install the small selector. Never modify a foreign launcher or a release slot."""
import ast
import functools
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path


TEMPLATE = Path(__file__).with_name('launcher.py')
SOURCE_MARKER = 'SOURCE = None  # bootstrap fills only this literal'
LEGACY_STUB = (
    "    if sys.argv[1:2] in (['bridge'], ['rollback'], ['attach']):\n"
    "        print('Команда удалена. См. tgai help', file=sys.stderr)\n"
    "        sys.exit(2)\n"
)
OLD_WRAPPER = ('#!/data/data/com.termux/files/usr/bin/python\nimport os,sys\n'
               'p=os.path.expanduser("~/devel/projects/gh/saksonovdev/tg-aitool/tgai")\n'
               'os.execv(sys.executable,[sys.executable,p,*sys.argv[1:]])\n').encode()
OLD_WRAPPER_SOURCE = Path('devel/projects/gh/saksonovdev/tg-aitool')


@functools.lru_cache(maxsize=1)
def _templates():
    template = TEMPLATE.read_text(encoding='utf-8')
    legacy = template.replace("if __name__ == '__main__':\n    try:",
                              "if __name__ == '__main__':\n" + LEGACY_STUB + "    try:")
    return template, legacy


def _render(template, cli):
    return template.replace(SOURCE_MARKER, 'SOURCE = '+repr(str(cli))).encode()


def payload(cli):
    # A v0.1.0 source has no template; use the one shipped with this installer.
    return _render(_templates()[0], cli)


def parse_payload(data):
    """Return the absolute source path from a recognized launcher payload."""
    if isinstance(data, bytes):
        try:
            data = data.decode('utf-8')
        except UnicodeDecodeError as error:
            raise ValueError('Launcher is not UTF-8') from error
    if not isinstance(data, str):
        raise ValueError('Launcher is not text')
    for template in _templates():
        if template.count(SOURCE_MARKER) != 1:
            continue
        prefix, suffix = template.split(SOURCE_MARKER)
        if not (data.startswith(prefix) and data.endswith(suffix)):
            continue
        middle = data[len(prefix):len(data)-len(suffix)]
        if not middle.startswith('SOURCE = ') or '\n' in middle or '\r' in middle:
            continue
        try:
            source = ast.literal_eval(middle[len('SOURCE = '):])
        except (SyntaxError, ValueError):
            continue
        if source is None:
            continue
        if (isinstance(source, str) and source and '\x00' not in source
                and Path(source).is_absolute()):
            return source
    raise ValueError('Unknown tgai launcher')


def legacy_owned(data):
    """Recognize the v0.1.0 wrapper or a launcher written by v0.1.1-v0.1.3."""
    if data == OLD_WRAPPER:
        return True
    try:
        parse_payload(data)
        return True
    except ValueError:
        return False


def owned(cli,dest):
    if dest.is_symlink():
        return dest.resolve() == cli.resolve() / 'tgai'
    if not dest.is_file() or dest.stat().st_size>65536:
        return False
    data = dest.read_bytes()
    if cli.resolve() == (Path.home()/OLD_WRAPPER_SOURCE).resolve() and data == OLD_WRAPPER:
        return True
    return any(data == _render(template, cli) for template in _templates())


def backup_for(dest):
    """Reuse only an exact backup of the verified entry after an interrupted replace."""
    backup = dest.with_name('tgai.before-stable')
    if not os.path.lexists(backup):
        return backup
    if dest.is_symlink() and backup.is_symlink() and dest.readlink() == backup.readlink():
        return None
    if not dest.is_symlink() and not backup.is_symlink() and dest.samefile(backup):
        return None
    raise ValueError('Резервная копия tgai.before-stable уже существует')


@dataclass
class LauncherUpdate:
    """Track the file prepared by this attempt across the whole slot switch."""
    cli: Path
    dest: Path
    _prepared: os.stat_result | None = field(init=False, default=None)

    def committed(self):
        if self._prepared is None:
            return False
        try:
            return os.path.samestat(self._prepared, self.dest.lstat())
        except FileNotFoundError:
            return False

    def validate_entry(self):
        if os.path.lexists(self.dest) and not owned(self.cli, self.dest):
            raise ValueError('Чужая команда tgai')

    def _require_unchanged(self, original):
        self.validate_entry()
        if not os.path.samestat(original, self.dest.lstat()):
            raise ValueError('Команда tgai изменилась во время установки')

    def publish(self):
        data = payload(self.cli)
        dest = self.dest
        original = dest.lstat() if os.path.lexists(dest) else None
        self.validate_entry()
        if original is not None and not dest.is_symlink() and dest.read_bytes() == data:
            if not os.access(dest, os.X_OK):
                raise ValueError('tgai не исполняемый')
            return
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as out:
                temporary = Path(out.name)
                out.write(data)
                out.flush()
                os.fchmod(out.fileno(), 0o700)
                os.fsync(out.fileno())
                self._prepared = os.fstat(out.fileno())
            if original is None:
                # First installation must never replace a newly created command.
                os.link(temporary, dest)
                return
            # The installer lock serializes our writers. Recheck external changes
            # after slow I/O and after making (or reusing) the backup.
            self._require_unchanged(original)
            backup = backup_for(dest)
            if backup is not None:
                if dest.is_symlink():
                    backup.symlink_to(os.readlink(dest))
                else:
                    os.link(dest, backup)
            if backup_for(dest) is not None:
                raise ValueError('Резервная копия tgai исчезла во время установки')
            self._require_unchanged(original)
            try:
                os.replace(temporary, dest)
            except (OSError, KeyboardInterrupt):
                if backup is not None and not self.committed() and backup_for(dest) is None:
                    backup.unlink()
                raise
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)


def publish(cli, dest):
    LauncherUpdate(cli, dest).publish()


if __name__=='__main__':
    import fcntl

    import launcher
    import updater

    os.umask(0o077)
    cli=Path(__file__).resolve().parent
    dest=Path(os.environ['PREFIX'])/'bin/tgai'
    with (dest.parent/'.tgai-install.lock').open('a') as guard, (Path.home()/'.config/tg-aitool/update.lock').open('a') as update:
        for f in (guard,update):fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        slot=launcher.selected(updater.STORE).parent
        if not (slot/'launcher.py').is_file():raise SystemExit('Сначала обнови установленный релиз до версии с launcher.py')
        updater.verify(slot)
        publish(cli,dest)
