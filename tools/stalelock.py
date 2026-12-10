"""Lock helpers: break a lock left by a crashed holder without deleting one a live holder just took; OS file locks."""
import os
import time
from pathlib import Path


def break_stale(lock, max_age_s):
    """True when `lock` was older than max_age_s and is now gone (the caller retries taking it)."""
    lock = Path(lock)
    try:
        old = lock.stat().st_mtime
    except FileNotFoundError:
        return True
    if time.time() - old <= max_age_s:
        return False
    grab = lock.with_name(f"{lock.name}.{os.getpid()}.{time.monotonic_ns()}.stale")
    try:
        os.rename(lock, grab)
    except OSError:
        return True                    # another waiter moved it first: retry the take
    if grab.stat().st_mtime != old:    # a live holder's fresh lock, taken after our stat: give it back
        try:
            os.rename(grab, lock)
        except OSError:
            pass  # shortcut: a third process took the lock meanwhile; two holders possible, only after a crash
        return False
    (grab.rmdir if grab.is_dir() else grab.unlink)()
    return True


def try_lock(path):
    """Open and exclusively lock `path`; the handle (kept by the caller) holds the lock. None if another holds it."""
    fh = open(path, "a+")  # noqa: SIM115
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return None
    return fh


def lock_held(path):
    """True if another process holds an exclusive lock on `path` (taken and dropped at once if free)."""
    if not Path(path).exists():
        return False
    fh = try_lock(path)
    if fh is None:
        return True
    fh.close()
    return False
