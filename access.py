"""Local access configuration. Writers hold the tgai session lock."""
import json
import os
from pathlib import Path
import tempfile
from typing import NamedTuple


class Snapshot(NamedTuple):
    data: bytes
    device: int
    inode: int
    modified: int


def snapshot(path: Path) -> Snapshot | None:
    try:
        with path.open('rb') as src:
            data = src.read()
            stat = os.fstat(src.fileno())
            return Snapshot(data, stat.st_dev, stat.st_ino, stat.st_mtime_ns)
    except FileNotFoundError:
        return None


def save_config(path: Path, original: Snapshot | None, config: dict) -> bool:
    """Return False on an external edit, including removal during selection."""
    tmp = None
    try:
        with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as out:
            tmp = Path(out.name)
            json.dump(config, out, ensure_ascii=False, indent=2)
            out.write('\n')
            out.flush()
            os.fsync(out.fileno())
        if original is None:
            # First save must not overwrite a file created while the menu was open.
            try:
                os.link(tmp, path)
            except FileExistsError:
                return False
        else:
            if snapshot(path) != original:
                return False
            os.replace(tmp, path)
        return True
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
