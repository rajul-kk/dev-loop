"""Find task-graph sessions gone idle with work left, and resume one with the config's resume_cmd (behaviour: README.md).

CLI: python resume.py check | run [tasks.json]   (default: every project a session worked in over the last 3 days)
"""
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import eventlog
import hooks
import taskgraph
from stackconfig import CFG

LAUNCHED = Path(CFG["events_log"]).parent / "resume.json"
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
    events = eventlog.tail(0)
    out, running = [], None
    for sid8 in sorted({a.rsplit(":", 1)[-1] for a in agents if ":" in a}):
        left = hooks.work_left(tasks, sid8)
        tr = transcript(sid8)
        if not left or not (left[0] or left[1]) or tr is None:
            continue
        idle = (now.timestamp() - tr.stat().st_mtime) / 60
        stops = [e for e in events if e.get("job") == "stop-guard" and e.get("session") == sid8]
        parked = stops[-1]["t"] if stops and stops[-1]["event"] == "stopped" else None
        woke = parked and any(e["t"] >= parked and e.get("event") in eventlog.FINISHED for e in events)
        if idle < idle_min or (parked and not woke):
            continue
        running = running_cmdlines() if running is None else running
        if tr.stem in running:
            continue
        why = f"holds {', '.join(left[0])}" if left[0] else f"free: {', '.join(left[1][:3])}"
        out.append((sid8, tr, round(idle), why + (" (a job finished since its reasoned stop)" if woke else "")))
    return sorted(out, key=lambda d: (not d[3].startswith("holds"), d[2]))


def run(paths, now=None):
    """Launches resume_cmd for the first due session across `paths` (task holders first) not launched within
    resume_idle_min; returns its sid8 or None."""
    now = now or datetime.now()
    pending = sorted(((d, p) for p in paths for d in due(p, now)), key=lambda x: (not x[0][3].startswith("holds"), x[0][2]))
    for (sid8, tr, idle, why), path in pending:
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
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
        subprocess.Popen(cmd, cwd=cwd, stdout=log, stderr=log, stdin=subprocess.DEVNULL, env=env, creationflags=flags,
                         start_new_session=sys.platform != "win32")
        eventlog.emit("resume", "launched", session=sid8, idle_min=idle, why=why)
        return sid8
    return None


def main(argv):
    cmd = argv[0] if argv else "check"
    paths = [Path(argv[1])] if len(argv) > 1 else graphs()
    if cmd not in ("check", "run"):
        raise SystemExit(__doc__)
    if cmd == "check":
        for path in paths:
            for sid8, tr, idle, why in due(path):
                print(json.dumps({"session": sid8, "idle_min": idle, "why": why, "tasks": str(path), "transcript": str(tr)}))
    elif not CFG["resume_cmd"]:
        raise SystemExit("resume_cmd is empty in ~/.devstack.json: `check` only (launching agents uses quota)")
    else:
        print(run(paths) or "nothing due")


if __name__ == "__main__":
    main(sys.argv[1:])
