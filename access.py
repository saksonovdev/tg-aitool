"""Local access configuration. Writers hold the tgai session lock."""
import json
import math
import os
from pathlib import Path
import stat
import tempfile
from typing import NamedTuple


class ConfigError(ValueError):
    """An error safe to display without revealing configuration values."""


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError
    return fields


def _invalid_constant(value):
    raise ValueError


def _finite(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError
    return number


def parse_config(data: bytes) -> dict:
    try:
        cfg = json.loads(data.decode('utf-8'), object_pairs_hook=_unique_fields,
                         parse_constant=_invalid_constant, parse_float=_finite)
        if not isinstance(cfg, dict):
            raise ValueError
        # Escaped, unpaired surrogates cannot be saved as UTF-8.
        json.dumps(cfg, ensure_ascii=False).encode('utf-8')
    except (ValueError, RecursionError):
        raise ConfigError('Проверь JSON в tgai config: нужен объект без повторяющихся ключей.') from None
    for field in ('allowed_chat_ids', 'write_chat_ids'):
        values = cfg.get(field, [])
        if not isinstance(values, list) or not all(type(i) is int and i not in (0, 777000) for i in values):
            raise ConfigError(f'Проверь {field} в tgai config: нужен список целых ID, кроме 0 и 777000.')
    return cfg


class Snapshot(NamedTuple):
    data: bytes
    device: int
    inode: int
    modified: int


def snapshot(path: Path) -> Snapshot | None:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except FileNotFoundError:
        try:
            path.lstat()
        except FileNotFoundError:
            return None
        raise  # Dangling symlink or a concurrent change.
    with os.fdopen(fd, 'rb') as src:
        info = os.fstat(src.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise OSError
        return Snapshot(src.read(), info.st_dev, info.st_ino, info.st_mtime_ns)


def load_config(path: Path) -> tuple[Snapshot | None, dict]:
    try:
        original = snapshot(path)
    except OSError:
        raise ConfigError('Не удалось прочитать настройки. Проверь файл и доступ к нему: tgai config.') from None
    return original, parse_config(original.data) if original is not None else {}


def save_config(path: Path, original: Snapshot | None, config: dict) -> bool:
    """Return False on an external edit, including removal during selection."""
    tmp = None
    try:
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as out:
            tmp = Path(out.name)
            json.dump(config, out, ensure_ascii=False, indent=2, allow_nan=False)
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
