"""Job slots with a RAM budget (behaviour: README.md).

CLI: python slots.py status | acquire <job> <light|medium|heavy> <ram_gb> <expected_min> [pid] | release <id> [rc]
"""
import ctypes
import json
import math
import os
import sys
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from stackconfig import CFG
from stalelock import break_stale

ROOT = Path(os.environ.get("SLOTS_DIR", CFG["slots_dir"]))
LIMIT = {"light": 4, "medium": int(os.environ.get("SLOTS_MEDIUM_LIMIT", 2)), "heavy": 1}  # raise only with the owner's per-occasion yes; log it
OS_RESERVE_GB = 4.0
MARGIN_GB = float(os.environ.get("SLOTS_MARGIN_GB", 2.0))  # lower only with the owner's per-occasion yes; log it
# free RAM a medium job needs beside a heavy one; SLOTS_MEDIUM_MIN_FREE_GB lowers it for one call when the user allows
MEDIUM_MIN_FREE_GB = float(os.environ.get("SLOTS_MEDIUM_MIN_FREE_GB", 4.0))
RAMP_MIN = 5  # a job this new may not have allocated its RAM yet, so free RAM still counts it as free
RESOURCE_FLOATS = ("os_reserve_gb", "margin_gb", "medium_min_free_gb")
RESOURCE_CLASSES = ("light", "medium", "heavy")


def validate_resources(res):
    """Validate CFG['resources'] shape and values, raising ValueError with the exact key path."""
    if res is None or res == {}:
        return {}
    if not isinstance(res, dict):
        raise ValueError("resources: expected an object")
    unknown = sorted(set(res) - {*RESOURCE_FLOATS, "limits"})
    if unknown:
        raise ValueError(f"resources: unknown keys {unknown}")
    out = {}
    for k in RESOURCE_FLOATS:
        if k not in res:
            continue
        v = res[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
            raise ValueError(f"resources.{k}: expected a finite non-negative number")
        out[k] = float(v)
    if "limits" in res:
        lim = res["limits"]
        if not isinstance(lim, dict):
            raise ValueError("resources.limits: expected an object")
        bad = sorted(set(lim) - set(RESOURCE_CLASSES))
        if bad:
            raise ValueError(f"resources.limits: unknown classes {bad}")
        out["limits"] = {}
        for k, v in lim.items():
            if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                raise ValueError(f"resources.limits.{k}: expected a non-negative integer")
            out["limits"][k] = v
    return out


def effective_limits(cfg=None, env=None):
    """Resolve slot limits and RAM knobs with precedence SLOTS_* env > CFG['resources'] > defaults."""
    cfg = CFG if cfg is None else cfg
    env = os.environ if env is None else env
    limits = dict(LIMIT)
    floats = {"os_reserve_gb": float(OS_RESERVE_GB), "margin_gb": float(MARGIN_GB),
              "medium_min_free_gb": float(MEDIUM_MIN_FREE_GB)}
    sources = {k: "default" for k in RESOURCE_FLOATS}
    sources.update({f"limits.{k}": "default" for k in RESOURCE_CLASSES})
    res = validate_resources(cfg.get("resources", {}))
    for k in RESOURCE_FLOATS:
        if k in res:
            floats[k] = res[k]
            sources[k] = "config"
    for k, v in res.get("limits", {}).items():
        limits[k] = v
        sources[f"limits.{k}"] = "config"
    for k, name in (("os_reserve_gb", "SLOTS_OS_RESERVE_GB"), ("margin_gb", "SLOTS_MARGIN_GB"),
                    ("medium_min_free_gb", "SLOTS_MEDIUM_MIN_FREE_GB")):
        if name in env:
            floats[k] = float(env[name])
            sources[k] = "env"
    for k in RESOURCE_CLASSES:
        name = f"SLOTS_{k.upper()}_LIMIT"
        if name in env:
            limits[k] = int(env[name])
            sources[f"limits.{k}"] = "env"
    return {"limits": limits, **floats, "sources": sources}


class _MEM(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def memory_gb():
    """(total, free) physical RAM in GB."""
    if os.name != "nt":
        try:
            info = dict(ln.split(":", 1) for ln in Path("/proc/meminfo").read_text().splitlines() if ":" in ln)
            kb = lambda k: int(info[k].split()[0]) / 2 ** 20  # noqa: E731
            return kb("MemTotal"), kb("MemAvailable")
        except (OSError, KeyError, ValueError):  # not Linux (e.g. macOS): free = free pages only, an underestimate
            page = os.sysconf("SC_PAGE_SIZE")
            return (os.sysconf("SC_PHYS_PAGES") * page / 2 ** 30,
                    os.sysconf("SC_AVPHYS_PAGES") * page / 2 ** 30 if "SC_AVPHYS_PAGES" in os.sysconf_names else 0.0)
    m = _MEM()
    m.dwLength = ctypes.sizeof(_MEM)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.ullTotalPhys / 2 ** 30, m.ullAvailPhys / 2 ** 30


def pid_alive(pid):
    if not pid:
        return None
    if os.name != "nt":
        try:
            os.kill(int(pid), 0)
        except ProcessLookupError:
            return False
        except PermissionError:      # alive, owned by another user
            return True
        return True
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x1000, False, int(pid))          # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False if ctypes.GetLastError() == 87 else None  # invalid PID vs access denied
    code = ctypes.c_ulong()
    ok = k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code))
    k.CloseHandle(ctypes.c_void_p(h))
    return code.value == 259 if ok else None                             # STILL_ACTIVE


class _Mutex:
    """A short critical section across processes: mkdir is atomic. Broken after 30 s (a crashed holder)."""

    def __init__(self, root):
        self.d = root / "slots.mutex"

    def __enter__(self):
        for _ in range(300):
            try:
                self.d.mkdir(parents=True)
                return self
            except FileExistsError:
                if break_stale(self.d, 30):
                    continue
                time.sleep(0.05)
        raise TimeoutError("slots mutex busy for 15 s")

    def __exit__(self, *exc):
        try:
            self.d.rmdir()
        except OSError:
            pass


def holders(root=ROOT, now=None, prune=True):
    """Live holders; stale ones are deleted, or with prune=False kept and marked `stale`."""
    now = now or datetime.now()
    out = []
    for f in (root / "slots").glob("*.json"):
        try:
            h = json.loads(f.read_text(encoding="utf-8"))
            too_old = now - datetime.fromisoformat(h["start"]) > timedelta(minutes=2 * float(h["expected_min"]))
            h["cls"], h["id"], h["ram_gb"]  # the fields status and decide read: missing ones skip the file
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(f"slots: skipping unreadable holder {f.name}: {type(exc).__name__}: {exc}", file=sys.stderr)
            continue
        alive = pid_alive(h.get("pid"))
        if alive is False or (too_old and not h.get("pid")):
            if not prune:
                out.append({**h, "stale": "process gone" if alive is False else "overdue"})
                continue
            try:
                f.unlink()
            except FileNotFoundError:
                continue
            if h["cls"] == "heavy":
                _drop_heavy_dir(root, h["id"])
            if alive is None:
                _record_timing(h, now)    # overruns matter most to the estimates and never reach release
            continue
        out.append({**h, "overdue": True} if too_old else h)
    return out


def holder_label(h):
    return f" ({h['stale']})" if h.get("stale") else " (overdue, reserved)" if h.get("overdue") else ""


def _drop_heavy_dir(root, sid):
    d = root / "heavy"
    try:
        if f"slot: {sid}" in (d / "owner.txt").read_text(encoding="utf-8"):
            (d / "owner.txt").unlink()
            d.rmdir()
    except OSError:
        pass


def decide(cls, ram_gb, live, total_gb, free_gb, heavy_dir_held, eff=None):
    """Pure rule: (ok, reason). Kept separate so it can be tested without files or the OS."""
    eff = effective_limits() if eff is None else eff
    limits = eff["limits"]
    if cls not in limits:
        return False, f"unknown class {cls}"
    if sum(h["cls"] == cls for h in live) >= limits[cls]:
        return False, f"all {limits[cls]} {cls} slots taken"
    if cls == "heavy" and heavy_dir_held:
        return False, f"{ROOT / 'heavy'} is held (older convention)"
    reserved = sum(h["ram_gb"] for h in live)
    if reserved + ram_gb > total_gb - eff["os_reserve_gb"]:
        return False, f"RAM budget: {reserved:.1f} GB reserved + {ram_gb} > {total_gb - eff['os_reserve_gb']:.1f}"
    if free_gb < ram_gb + eff["margin_gb"]:
        return False, f"free RAM {free_gb:.1f} GB < {ram_gb} + {eff['margin_gb']}"
    if cls == "medium" and (heavy_dir_held or any(h["cls"] == "heavy" for h in live)) and free_gb < eff["medium_min_free_gb"]:
        return False, f"a heavy job runs and free RAM {free_gb:.1f} GB < {eff['medium_min_free_gb']}"
    return True, "ok"


def acquire(job, cls, ram_gb, expected_min, pid=None, root=ROOT, mem=memory_gb, from_queue=False, sid=None):
    """Slot id (sid if given), or None and the reason; a caller with a pid takes its turn in dispatch.py's queue."""
    if not from_queue:
        import dispatch  # here, not at the top: dispatch imports this module
        if pid:
            return dispatch.join(job, cls, ram_gb, expected_min, pid, root, mem)
        dispatch.tick(root, mem)
        if n := len(dispatch.waiting(root)):
            return None, f"{n} job(s) queued first: pass a pid to take a turn"
    with _Mutex(root):
        live = holders(root)
        heavy = root / "heavy"
        total, free = mem()
        now = datetime.now()
        free -= sum(h["ram_gb"] for h in live
                    if now - datetime.fromisoformat(h["start"]) < timedelta(minutes=RAMP_MIN))
        ok, why = decide(cls, float(ram_gb), live, total, free, heavy.exists())
        if not ok:
            return None, why
        sid = sid or uuid.uuid4().hex[:8]
        h = dict(id=sid, job=job, cls=cls, ram_gb=float(ram_gb), expected_min=float(expected_min), pid=pid,
                 start=datetime.now().isoformat(timespec="seconds"))
        (root / "slots").mkdir(parents=True, exist_ok=True)
        tmp = root / "slots" / f"{sid}.tmp"     # not *.json, so holders() never reads half a record
        tmp.write_text(json.dumps(h), encoding="utf-8")
        os.replace(tmp, root / "slots" / f"{sid}.json")
        if cls == "heavy":
            heavy.mkdir()
            write_owner(root, h)
        return sid, "ok"


def write_owner(root, h):
    """The heavy lock's owner record, which release checks before removing the lock."""
    tmp = root / "heavy" / "owner.tmp"
    tmp.write_text(f"job: {h['job']}\nslot: {h['id']}\npid: {h['pid']}\nstart: {h['start']}\n"
                   f"expected_minutes: {h['expected_min']}\n", encoding="utf-8")
    os.replace(tmp, root / "heavy" / "owner.txt")


def release(sid, root=ROOT, rc=None):
    with _Mutex(root):
        f = root / "slots" / f"{sid}.json"
        try:
            h = json.loads(f.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return False
        f.unlink()
        if h["cls"] == "heavy":
            _drop_heavy_dir(root, sid)
    if rc in (None, "0"):    # a crashed or cancelled run would read as a fast one
        _record_timing(h, datetime.now())
    return True


def _record_timing(h, now):
    try:
        import learn
        learn.timing(h["job"], h["cls"], h["expected_min"], (now - datetime.fromisoformat(h["start"])).total_seconds() / 60)
    except (OSError, KeyError, ValueError) as exc:
        print(f"slots: timing not recorded: {exc}", file=sys.stderr)


def main(argv):
    cmd = argv[0] if argv else "status"
    if cmd == "status":
        total, free = memory_gb()
        eff = effective_limits()
        lim = eff["limits"]
        env_keys = [k for k, src in eff["sources"].items() if src == "env"]
        note = f"; env overrides config: {', '.join(env_keys)}" if env_keys else ""
        print(f"RAM {free:.1f} of {total:.1f} GB free; heavy dir {'held' if (ROOT / 'heavy').exists() else 'free'}; "
              f"limits light={lim['light']} medium={lim['medium']} heavy={lim['heavy']}, "
              f"reserve={eff['os_reserve_gb']:g} GB, margin={eff['margin_gb']:g} GB, "
              f"medium_min_free={eff['medium_min_free_gb']:g} GB{note}")
        for h in holders(prune=False):
            print(f"  {h['id']} {h['cls']:6s} {h['ram_gb']:4.1f} GB  {h['job']}  since {h['start']}{holder_label(h)}")
    elif cmd == "acquire":
        sid, why = acquire(argv[1], argv[2], float(argv[3]), float(argv[4]), int(argv[5]) if len(argv) > 5 else None)
        print(sid or f"refused: {why}")
        sys.exit(0 if sid else 1)
    elif cmd == "release":
        sys.exit(0 if release(argv[1], rc=argv[2] if len(argv) > 2 else None) else 1)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
