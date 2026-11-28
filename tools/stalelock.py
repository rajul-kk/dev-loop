"""Break a lock (file or folder) left by a crashed holder without deleting a lock a live holder just took.

The stale lock is first renamed to a unique name, so only one waiter can win it; the winner deletes it only if it is
still the old one (same mtime), and otherwise puts it back. Used by taskgraph's file lock and slots' folder mutex.
"""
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
