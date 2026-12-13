"""Shared local filesystem semantics for Windows and Unix runtimes."""
from contextlib import contextmanager
import errno
import os
from pathlib import Path
import re
import shutil
import time

if os.name == "nt":
    import msvcrt
else:
    import fcntl


@contextmanager
def exclusive_lock(path: Path, timeout=30.0):
    """Lock byte zero on Windows, the entire file on Unix. Never unlink a live lock."""
    if path.is_symlink():
        raise ValueError("symlink in lock path")
    with path.open("a+b") as stream:
        deadline = time.monotonic() + timeout
        while True:
            try:
                stream.seek(0)
                if os.name == "nt":
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"another operation holds {path}") from exc
                time.sleep(0.05)
        try:
            yield
        finally:
            if os.name == "nt":
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream, fcntl.LOCK_UN)


def portable_name(name):
    if not isinstance(name, str) or not name or name[-1] in '. ':
        return False
    if any(ord(c) < 32 or c in '/\\:*?"<>|' for c in name):
        return False
    return not re.fullmatch(r'CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]',
                            name.partition('.')[0].rstrip().upper())


def replace_file(source, dest):
    """Retry short-lived Windows sharing violations without deleting the destination."""
    for delay in (0.02, 0.05, 0.1, 0.2, None):
        try:
            return os.replace(source, dest)
        except PermissionError:
            if os.name != 'nt' or delay is None:
                raise
            time.sleep(delay)


def publish_new(source, dest):
    """Publish a verified ZIP without overwriting even a concurrent export."""
    if os.name == 'nt':
        # Both paths are under the destination folder. Windows rename refuses collisions.
        return os.rename(source, dest)
    try:
        os.link(source, dest)
    except FileExistsError:
        raise
    except OSError:
        with source.open('rb') as src, dest.open('xb') as out:
            try:
                shutil.copyfileobj(src, out)
                out.flush()
            except BaseException:
                dest.unlink(missing_ok=True)
                raise
