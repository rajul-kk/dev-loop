"""Keep task-graph claims in step with their sessions, and resume one gone idle with work left (behaviour: README.md).

CLI: python resume.py check | run [tasks.json]   (default: every project a session worked in over the last 3 days)
"""
import ctypes
import importlib.util
from functools import lru_cache
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import eventlog
import flags
import hooks
import launch
import resumestate
import taskgraph
from stackconfig import CFG

RENEW_H = 1  # a live session's claim is renewed once it has less than this left
PROMPT = ("Resumed by resume.py after this session went idle with work left. Use devloop: read handoff.md and "
          "{snap}, run `taskgraph.py {tasks} plan`, then carry on with the tasks you hold or the next free one.")


@lru_cache(maxsize=1)
def load_adapter(filename):
    """Optional owner-supplied session discovery, identity and liveness functions."""
    if not filename:
        return None
    if not Path(filename).is_absolute():
        raise ValueError("session_adapter must be an absolute Python file path")
    spec = importlib.util.spec_from_file_location("devloop_session_adapter", filename)
    if not spec or not spec.loader:
        raise ValueError("session_adapter must be a Python file")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for name in ("transcripts", "identity", "running"):
        if not callable(getattr(module, name, None)):
            raise ValueError(f"session_adapter needs {name}()")
    return module


def adapter():
    return load_adapter(CFG["session_adapter"])


def transcripts(prefix=""):
    if source := adapter():
        return [Path(p) for p in source.transcripts(prefix)]
    return [p for acct in CFG["account_dirs"] for p in Path(acct).glob(f"projects/*/{prefix}*.jsonl")]


def identity(tr):
    """Full session id, last working directory and account for an activity file."""
    if source := adapter():
        return source.identity(tr)
    cwd = next((e["cwd"] for e in reversed(eventlog.tail(50, tr, 1 << 18)) if e.get("cwd")), None)
    return tr.stem, cwd, str(tr.parents[2])


def is_running(tr, running):
    return (identity(tr)[0] if adapter() else tr.stem) in running


def transcript(sid8):
    found = transcripts(sid8)
    return max(found, key=lambda p: p.stat().st_mtime, default=None)


def graphs(now=None, days=3):
    """Every project's tasks.json: the config's, each one claimed in the event log, and the nearest one above the
    last cwd of each transcript written in the last `days`."""
    cutoff = (now or datetime.now()).timestamp() - days * 86400
    found = {Path(p) for p in [CFG["tasks"], *(e.get("tasks") for e in eventlog.tail(0) if e.get("job") == "taskgraph")]
             if p and Path(p).is_file()}
    for tr in transcripts():
        if tr.stat().st_mtime < cutoff:
            continue
        _, cwd, _ = identity(tr)
        if cwd and (path := hooks.project_tasks(cwd)):
            found.add(path)
    return sorted(found)


def running_cmdlines():
    """Live session IDs from the adapter, or process command lines for the default harness."""
    if source := adapter():
        ids = source.running()
        if isinstance(ids, str):
            raise ValueError("session_adapter.running() must return a collection of full ids")
        return set(ids)
    if sys.platform == "win32":
        return windows_cmdlines()
    # -ww: macOS otherwise cuts each line at the terminal width, session id and all
    return subprocess.run(["ps", "-eww", "-o", "args"], capture_output=True, text=True, check=True).stdout


def windows_cmdlines():
    """The command line of every process this user may query, one per line, without starting a process to ask."""
    from ctypes import wintypes
    k, nt = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("ntdll")
    k.OpenProcess.restype = wintypes.HANDLE
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    nt.NtQueryInformationProcess.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.ULONG, ctypes.c_void_p)
    pids, used, out = (wintypes.DWORD * 65536)(), wintypes.DWORD(), []
    if not k.K32EnumProcesses(pids, ctypes.sizeof(pids), ctypes.byref(used)):
        raise ctypes.WinError(ctypes.get_last_error())    # an empty answer would read as "no session is running"
    buf = ctypes.create_string_buffer(70000)              # over the 32,767-character limit of a command line
    for pid in pids[:used.value // ctypes.sizeof(wintypes.DWORD)]:
        if not (handle := k.OpenProcess(0x1000, False, pid)):    # PROCESS_QUERY_LIMITED_INFORMATION
            continue
        if nt.NtQueryInformationProcess(handle, 60, buf, len(buf), None) == 0:    # ProcessCommandLineInformation
            size = ctypes.c_ushort.from_buffer(buf).value    # a UNICODE_STRING (length, pointer), then its text
            text = ctypes.addressof(buf) + 2 * ctypes.sizeof(ctypes.c_void_p)
            out.append(ctypes.string_at(text, size).decode("utf-16-le", "replace"))
        k.CloseHandle(handle)
    if not any(out):
        raise OSError("could not read any process's command line")
    return "\n".join(out)


def due(path, now=None, idle_min=None):
    """[(sid8, transcript, idle minutes, why)] for sessions with work left, idle past resume_idle_min, not parked
    and not still running (a session quiet while it waits on a job would get a second copy)."""
    now, idle_min = now or datetime.now(), idle_min or CFG["resume_idle_min"]
    tasks = taskgraph.load(path)
    agents = {c[1] for v in tasks.values() if (c := taskgraph.claim_state(v))} | {
        v["ended_by"] for v in tasks.values() if v.get("ended_by")}
    state, graph = resumestate.read(), Path(path).resolve().as_posix()
    out, running = [], None
    for sid8 in sorted({a.rsplit(":", 1)[-1] for a in agents if ":" in a}):
        left = hooks.work_left(tasks, sid8)
        tr = transcript(sid8)
        if not left or not (left[0] or left[1]) or tr is None:
            continue
        idle = (now.timestamp() - tr.stat().st_mtime) / 60
        woke = sid8 in state["parked"]
        if idle < idle_min or resumestate.parked(state, sid8, graph):
            continue
        running = running_cmdlines() if running is None else running
        if is_running(tr, running):
            continue
        why = f"holds {', '.join(left[0])}" if left[0] else f"free: {', '.join(left[1][:3])}"
        out.append((sid8, tr, round(idle), why + (" (a job or task finished since its reasoned stop)" if woke else "")))
    return sorted(out, key=lambda d: (not d[3].startswith("holds"), d[2]))


def upkeep(path, running, now=None):
    """Renews a running session's claims, releases an ended idle one's expired claims; returns what it did."""
    at, did = (now or datetime.now()).astimezone(), []
    fresh = None if now is None else at     # without an injected clock, claim and finish read it inside the lock
    for tid, v in taskgraph.load(path).items():
        st = taskgraph.claim_state(v, at)
        tr = transcript(st[1].rsplit(":", 1)[-1]) if st and ":" in st[1] else None
        if tr is None:      # unclaimed, or a holder with no transcript here to judge it by
            continue
        idle_h, alive = (at.timestamp() - tr.stat().st_mtime) / 3600, is_running(tr, running)
        try:
            if alive and idle_h < taskgraph.LEASE_H and datetime.fromisoformat(st[2]) - at < timedelta(hours=RENEW_H):
                taskgraph.claim(path, tid, st[1], renew=True, at=fresh, attempt=v["claim"].get("attempt"))
                did.append(f"renewed {tid} for {st[1]}")
            elif st[0] == "expired" and not alive and idle_h * 60 >= CFG["resume_idle_min"]:
                taskgraph.finish(path, tid, "todo", st[1], at=fresh, attempt=v["claim"].get("attempt"))
                did.append(f"released {tid} from {st[1]}")
        except SystemExit as exc:   # the graph changed under us (another agent took the task)
            did.append(f"{tid}: {exc}")
    for d in did:
        eventlog.emit("resume", "upkeep", did=d, tasks=Path(path).resolve().as_posix())
    return did


def launched_today(now):
    return len(resumestate.recent(resumestate.read(), now))


def run(paths, now=None):
    """Launches resume_cmd for the first due session not just launched, within the daily cap; returns its sid8."""
    at = now or datetime.now()
    if launched_today(at) >= CFG["resume_max_per_day"]:
        print(f"resume budget spent: {CFG['resume_max_per_day']} launches in 24 h (resume_max_per_day)", file=sys.stderr)
        return None
    pending = sorted(((d, p) for p in paths for d in due(p, at)), key=lambda x: (not x[0][3].startswith("holds"), x[0][2]))
    for (sid8, tr, idle, why), path in pending:
        if pause := hooks.session_pause(path, sid8):
            print(f"{sid8} not launched: paused by the owner ({flags.describe(pause)})", file=sys.stderr)
            continue
        session, cwd, account = identity(tr)
        cwd = cwd or str(Path(path).parent)
        if not Path(cwd).is_dir():    # a harness finds a session by its folder, so no other one will do
            print(f"{sid8} not launched: its folder is gone ({cwd})", file=sys.stderr)
            continue
        prompt = PROMPT.format(snap=hooks.snapshot_path(Path(path), sid8), tasks=Path(path).as_posix())
        fill = dict(session=session, prompt=prompt, cwd=cwd, account=account)
        cmd = [a.format(**fill) for a in CFG["resume_cmd"]]
        env = dict(os.environ, **{k: v.format(**fill) for k, v in CFG["resume_env"].items()})
        stamp = resumestate.reserve(sid8, Path(path).resolve().as_posix(), now, CFG["resume_max_per_day"], CFG["resume_idle_min"])
        if not stamp:
            continue
        try:
            with open(eventlog.LOG.with_name(f"resume-{sid8}.log"), "a", encoding="utf-8") as log:
                launch.spawn(cmd, cwd=cwd, out=log, env=env)
        except OSError:
            resumestate.cancel(sid8, stamp)
            raise
        eventlog.emit("resume", "launched", session=sid8, idle_min=idle, why=why, reserved=True)
        return sid8
    return None


def main(argv):
    cmd = argv[0] if argv else "check"
    if cmd not in ("check", "run") or len(argv) > 2:
        raise SystemExit(__doc__)
    paths = [Path(argv[1])] if len(argv) > 1 else graphs()
    if cmd == "check":
        for path in paths:
            for sid8, tr, idle, why in due(path):
                print(json.dumps({"session": sid8, "idle_min": idle, "why": why, "tasks": str(path), "transcript": str(tr)}))
        return
    running = running_cmdlines()
    for path in paths:
        for d in upkeep(path, running):
            print(f"{path.parent.name}: {d}")
    if not CFG["resume_cmd"]:
        print("resume_cmd is empty in ~/.devstack.json: claims kept up, no session launched (launching uses quota)")
    else:
        print(run(paths) or "nothing due")


if __name__ == "__main__":
    main(sys.argv[1:])
