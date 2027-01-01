"""Install the small selector. Never modify a foreign launcher or a release slot."""
import os
import tempfile
from pathlib import Path


def payload(cli):
    # A v0.1.0 source has no template; use the one shipped with this installer.
    template = Path(__file__).with_name('launcher.py').read_text()
    return template.replace('SOURCE = None  # bootstrap fills only this literal',
                            'SOURCE = '+repr(str(cli))).encode()


def owned(cli,dest):
    if dest.is_symlink():
        return dest.resolve() == cli.resolve() / 'tgai'
    if not dest.is_file() or dest.stat().st_size>65536:
        return False
    old = ('#!/data/data/com.termux/files/usr/bin/python\nimport os,sys\n'
           'p=os.path.expanduser("~/devel/projects/gh/saksonovdev/tg-aitool/tgai")\n'
           'os.execv(sys.executable,[sys.executable,p,*sys.argv[1:]])\n')
    if cli == Path.home()/'devel/projects/gh/saksonovdev/tg-aitool' and dest.read_bytes()==old.encode():
        return True
    return dest.read_bytes()==payload(cli)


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


def publish(cli,dest):
    data=payload(cli)
    backup = None
    if os.path.lexists(dest):
        if not owned(cli,dest):raise ValueError('Чужая команда tgai')
        if not dest.is_symlink() and dest.read_bytes()==data:
            if not os.access(dest,os.X_OK):raise ValueError('tgai не исполняемый')
            return
        backup = backup_for(dest)
    out = tempfile.NamedTemporaryFile(dir=dest.parent, delete=False)
    try:
        with out:
            out.write(data)
            out.flush()
            os.fchmod(out.fileno(), 0o700)
            os.fsync(out.fileno())
            prepared = os.fstat(out.fileno())
        if backup is not None:
            if dest.is_symlink():
                backup.symlink_to(os.readlink(dest))
            else:
                os.link(dest, backup)
        try:
            os.replace(out.name, dest)
        except (OSError, KeyboardInterrupt):
            # A signal after rename must not roll the selector back under
            # a launcher that has already committed the new installation.
            if os.path.lexists(dest) and os.path.samestat(prepared, dest.lstat()):
                return
            if backup is not None:
                backup.unlink()
            raise
    finally:
        Path(out.name).unlink(missing_ok=True)


if __name__=='__main__':
    import updater, launcher
    import fcntl
    os.umask(0o077)
    cli=Path(__file__).resolve().parent
    dest=Path(os.environ['PREFIX'])/'bin/tgai'
    with (dest.parent/'.tgai-install.lock').open('a') as guard, (Path.home()/'.config/tg-aitool/update.lock').open('a') as update:
        for f in (guard,update):fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        slot=launcher.selected(updater.STORE).parent
        if not (slot/'launcher.py').is_file():raise SystemExit('Сначала обнови установленный релиз до версии с launcher.py')
        updater.verify(slot)
        publish(cli,dest)
