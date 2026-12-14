"""Services: the daemons and periodic commands this machine keeps running, and the tick that keeps them so (README.md).

CLI: python services.py list | start [name] | tick
"""
import json
import math
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import eventlog
import launch
import stackconfig
import taskgraph
from stackconfig import CFG
from stalelock import lock_held, try_lock

FIELDS = {"start": list, "cwd": str, "lock": str, "marker": str, "every_min": (int, float)}


def registry(cfg=CFG):
    """{name: entry} from the config: a daemon has `lock` (and `marker`), a periodic one `every_min`."""
    if not isinstance(cfg["services"], dict):
        raise ValueError('services: must be {"<name>": {"start": [...], "lock": "..." | "every_min": n}}')
    for name, s in cfg["services"].items():
        bad = [k for k, v in s.items() if k not in FIELDS or not isinstance(v, FIELDS[k])] if isinstance(s, dict) else [s]
        if not re.fullmatch(r"\w[\w.-]*", name):
            bad.append("name")
        if not bad:
            bad += [k for k in ("cwd", "lock", "marker") if k in s and not s[k].strip()]
            bad += [a for a in s.get("start", []) if not isinstance(a, str) or not a.strip()]
            m = s.get("every_min", 1)
            bad += ["every_min"] if isinstance(m, bool) or not 0 < m < math.inf else []
        if bad or not s.get("start") or ("lock" in s) == ("every_min" in s) or ("marker" in s and "lock" not in s):
            raise ValueError(f"services.{name}: needs start (argv) and either lock [and marker] (a daemon) or "
                             f"every_min > 0 (periodic); known fields {sorted(FIELDS)}; bad: {bad}")
    return cfg["services"]


def _state_path():
    return Path(eventlog.LOG).with_name("services.json")


def last_runs():
    try:
        return json.loads(_state_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def _cwd(s):
    return Path(s["cwd"]).expanduser() if "cwd" in s else None


def _path(s, key):
    """`lock` or `marker`, relative to the service's cwd like the daemon sees it."""
    p = Path(s[key]).expanduser()
    return _cwd(s) / p if "cwd" in s else p


def state(name, s, now=None):
    """alive | down (lock free; marker present or none set) | stopped (its marker is gone) | due | ran <t>."""
    if "lock" in s:
        if lock_held(_path(s, "lock")):
            return "alive"
        return "stopped" if "marker" in s and not _path(s, "marker").exists() else "down"
    t = last_runs().get(name)
    # 0.9: a run stamped at its tick is due again at the tick `every_min` later, despite scheduler jitter
    due = not t or datetime.fromisoformat(t) + timedelta(minutes=0.9 * s["every_min"]) <= (now or datetime.now())
    return "due" if due else f"ran {t}"


def _start(name, s, now=None):
    argv = [os.path.expanduser(a) for a in s["start"]]
    with open(_state_path().with_name(f"service-{name}.log"), "a", encoding="utf-8") as out:
        if "lock" in s:
            launch.spawn(argv, cwd=_cwd(s), out=out)
            return eventlog.emit("services", "started", name=name)
        started = now or datetime.now()
        try:
            rc = subprocess.run(argv, cwd=_cwd(s), timeout=s["every_min"] * 60, stdout=out,
                                stderr=subprocess.STDOUT).returncode
        except subprocess.TimeoutExpired:
            rc = "timeout"
    with taskgraph.locked(_state_path()):
        runs = last_runs()
        runs[name] = started.isoformat(timespec="seconds")
        taskgraph.write_atomic(_state_path(), json.dumps(runs, indent=1))
    return eventlog.emit("services", "ran", name=name, rc=rc)


def _daemons_first(reg):
    """Names, daemons first, so a slow periodic command never delays a restart."""
    return sorted(reg, key=lambda n: "lock" not in reg[n])


def _tick_lock():
    """The handle holding the one tick-or-start lock, or None if another holds it."""
    _state_path().parent.mkdir(parents=True, exist_ok=True)
    return try_lock(_state_path().with_name("tick.lock"))


def tick(now=None):
    """Start each daemon that is down, then run each periodic service that is due; None if another tick is running."""
    lock = _tick_lock()
    if lock is None:
        return None
    done = []
    try:
        reg = registry()
        for name, s in ((n, reg[n]) for n in _daemons_first(reg)):
            try:
                if state(name, s, now) in ("down", "due"):
                    _start(name, s, now)
                    done.append(name)
            except Exception as e:  # noqa: BLE001  one service's failure must not stop the others
                eventlog.emit("services", "error", name=name, why=f"{type(e).__name__}: {e}"[:200])
        if CFG["notify"] != [] and CFG["orchestration"] and stackconfig.ext_tools():
            import inbox
            try:
                inbox.notify(now or datetime.now())
            except Exception as exc:  # noqa: BLE001
                eventlog.emit("inbox", "error", why=type(exc).__name__)
    finally:
        lock.close()
    return done


def view(now=None):
    """{name: state} for the status block."""
    return {name: state(name, s, now) for name, s in registry().items()}


def start(names):
    """Start the named services now (a stopped daemon too), or every one down or due; skips a live daemon."""
    reg = registry()
    for n in names:
        if n not in reg:
            raise SystemExit(f"no service {n}; known: {', '.join(reg) or 'none'}")
    lock = _tick_lock()
    if lock is None:
        raise SystemExit("a tick is running; try again in a minute")
    try:
        for n in names or [n for n in _daemons_first(reg) if state(n, reg[n]) in ("down", "due")]:
            if state(n, reg[n]) == "alive":
                print(f"{n}: already alive")
                continue
            _start(n, reg[n])
            print(f"{n}: started")
    finally:
        lock.close()


def main(argv):
    try:
        if argv in ([], ["list"]):
            for name, st in view().items():
                print(f"{name}: {st}")
            if not CFG["services"]:
                print('no services: add "services" to ~/.devstack.json (tools/README.md, services.py)')
        elif argv[:1] == ["start"] and len(argv) <= 2:
            start(argv[1:])
        elif argv == ["tick"]:
            done = tick()
            print("another tick is running" if done is None else f"started: {', '.join(done) or 'nothing'}")
        else:
            raise SystemExit(__doc__)
    except ValueError as e:
        raise SystemExit(str(e))


if __name__ == "__main__":
    main(sys.argv[1:])
