"""Keep task-graph claims in step with their sessions, and resume one gone idle with work left (behaviour: README.md).

CLI: python resume.py check | run [tasks.json]   (default: every project a session worked in over the last 3 days)
"""
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import eventlog
import flags
import hooks
import taskgraph
from stackconfig import CFG

LAUNCHED = Path(CFG["events_log"]).parent / "resume.json"
RENEW_H = 1  # a live session's claim is renewed once it has less than this left
PROMPT = ("Resumed by resume.py after this session went idle with work left. Use devloop: read handoff.md and "
          "{snap}, run `taskgraph.py {tasks} plan`, then carry on with the tasks you hold or the next free one.")


def transcript(sid8):
    found = [p for acct in CFG["account_dirs"] for p in Path(acct).glob(f"projects/*/{sid8}*.jsonl")]
    return max(found, key=lambda p: p.stat().st_mtime, default=None)


def graphs(now=None, days=3):
    """Every project's tasks.json: the config's, each one claimed in the event log, and the nearest one above the
    last cwd of each transcript written in the last `days`."""
    cutoff = (now or datetime.now()).timestamp() - days * 86400
    found = {Path(p) for p in [CFG["tasks"], *(e.get("tasks") for e in eventlog.tail(0) if e.get("job") == "taskgraph")]
             if p and Path(p).is_file()}
    for acct in CFG["account_dirs"]:
        for tr in Path(acct).glob("projects/*/*.jsonl"):
            if tr.stat().st_mtime < cutoff:
                continue
            cwd = next((e["cwd"] for e in reversed(eventlog.tail(50, tr, 1 << 18)) if e.get("cwd")), None)
            if cwd and (path := hooks.project_tasks(cwd)):
                found.add(path)
    return sorted(found)


def running_cmdlines():
    """Every running process's command line, joined: a live agent names its session id there."""
    cmd = (["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process | ForEach-Object CommandLine"]
           if sys.platform == "win32" else ["ps", "-eo", "args"])
    return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout


def due(path, now=None, idle_min=None):
    """[(sid8, transcript, idle minutes, why)] for sessions with work left, idle past resume_idle_min, not parked
    and not still running (a session quiet while it waits on a job would get a second copy)."""
    now, idle_min = now or datetime.now(), idle_min or CFG["resume_idle_min"]
    tasks = taskgraph.load(path)
    agents = {c[1] for v in tasks.values() if (c := taskgraph.claim_state(v))} | {
        v["ended_by"] for v in tasks.values() if v.get("ended_by")}
    events, graph = eventlog.tail(0), Path(path).resolve().as_posix()
    out, running = [], None
    for sid8 in sorted({a.rsplit(":", 1)[-1] for a in agents if ":" in a}):
        left = hooks.work_left(tasks, sid8)
        tr = transcript(sid8)
        if not left or not (left[0] or left[1]) or tr is None:
            continue
        idle = (now.timestamp() - tr.stat().st_mtime) / 60
        stops = [e for e in events if e.get("job") == "stop-guard" and e.get("session") == sid8]
        parked = stops[-1]["t"] if stops and stops[-1]["event"] == "stopped" else None
        woke = parked and any(e["t"] >= parked and (e.get("event") in eventlog.FINISHED or (
            e.get("event") == "done" and e.get("tasks") == graph)) for e in events)
        if idle < idle_min or (parked and not woke):
            continue
        running = running_cmdlines() if running is None else running
        if tr.stem in running:
            continue
        why = f"holds {', '.join(left[0])}" if left[0] else f"free: {', '.join(left[1][:3])}"
        out.append((sid8, tr, round(idle), why + (" (a job or task finished since its reasoned stop)" if woke else "")))
    return sorted(out, key=lambda d: (not d[3].startswith("holds"), d[2]))


def upkeep(path, running, now=None):
    """Renews a running session's claims, releases an ended idle one's expired claims; returns what it did."""
    at, did = (now or datetime.now()).astimezone(), []
    for tid, v in taskgraph.load(path).items():
        st = taskgraph.claim_state(v, at)
        tr = transcript(st[1].rsplit(":", 1)[-1]) if st and ":" in st[1] else None
        if tr is None:      # unclaimed, or a holder with no transcript here to judge it by
            continue
        idle_h, alive = (at.timestamp() - tr.stat().st_mtime) / 3600, tr.stem in running
        try:
            if alive and idle_h < taskgraph.LEASE_H and datetime.fromisoformat(st[2]) - at < timedelta(hours=RENEW_H):
                taskgraph.claim(path, tid, st[1], renew=True, at=at)
                did.append(f"renewed {tid} for {st[1]}")
            elif st[0] == "expired" and not alive and idle_h * 60 >= CFG["resume_idle_min"]:
                taskgraph.finish(path, tid, "todo", st[1], at=at)
                did.append(f"released {tid} from {st[1]}")
        except SystemExit as exc:   # the graph changed under us (another agent took the task)
            did.append(f"{tid}: {exc}")
    for d in did:
        eventlog.emit("resume", "upkeep", did=d, tasks=Path(path).resolve().as_posix())
    return did


def launched_today(now):
    cut = (now - timedelta(days=1)).isoformat(timespec="seconds")
    return sum(e.get("job") == "resume" and e.get("event") == "launched" and e.get("t", "") >= cut
               for e in eventlog.tail(0))


def run(paths, now=None):
    """Launches resume_cmd for the first due session not just launched, within the daily cap; returns its sid8."""
    now = now or datetime.now()
    if launched_today(now) >= CFG["resume_max_per_day"]:
        print(f"resume budget spent: {CFG['resume_max_per_day']} launches in 24 h (resume_max_per_day)", file=sys.stderr)
        return None
    pending = sorted(((d, p) for p in paths for d in due(p, now)), key=lambda x: (not x[0][3].startswith("holds"), x[0][2]))
    for (sid8, tr, idle, why), path in pending:
        if pause := flags.get("pause", ("all", flags.project_scope(path))):
            print(f"{sid8} not launched: paused by the owner ({flags.describe(pause)})", file=sys.stderr)
            continue
        def step(last):
            recent = last.get("t") and (now - datetime.fromisoformat(last["t"])).total_seconds() < CFG["resume_idle_min"] * 60
            return None if recent else {"t": now.isoformat(timespec="seconds")}
        if hooks.session_entry(LAUNCHED, sid8, step) is None:
            continue
        cwd = next((e["cwd"] for e in reversed(eventlog.tail(50, tr)) if e.get("cwd")), str(Path(path).parent))
        prompt = PROMPT.format(snap=hooks.snapshot_path(Path(path), sid8), tasks=Path(path).as_posix())
        fill = dict(session=tr.stem, prompt=prompt, cwd=cwd, account=str(tr.parents[2]))
        cmd = [a.format(**fill) for a in CFG["resume_cmd"]]
        env = dict(os.environ, **{k: v.format(**fill) for k, v in CFG["resume_env"].items()})
        log = open(LAUNCHED.with_name(f"resume-{sid8}.log"), "a", encoding="utf-8")
        spawn = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
        subprocess.Popen(cmd, cwd=cwd, stdout=log, stderr=log, stdin=subprocess.DEVNULL, env=env, creationflags=spawn,
                         start_new_session=sys.platform != "win32")
        eventlog.emit("resume", "launched", session=sid8, idle_min=idle, why=why)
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
