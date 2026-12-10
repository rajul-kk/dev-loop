"""Append-only event log shared by every job, scheduler and session (behaviour: README.md).

CLI: python eventlog.py state | tail [n] | emit <job> <event> [key=value ...]
                       | wait <job|run:id|task:id>... [--timeout-min N] [--since ISO-time]
"""
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

from stackconfig import CFG

LOG = Path(os.environ.get("EVENTLOG", CFG["events_log"]))
ROTATE_BYTES = 5 * 1024 * 1024
FINISHED = {"end", "run-end", "recorded", "downloaded", "failed"}
TASK_ENDS = {"done", "dropped"}


def emit(job, event, log=None, **details):
    log = Path(log or LOG)
    log.parent.mkdir(parents=True, exist_ok=True)
    try:
        if log.stat().st_size > ROTATE_BYTES:
            os.replace(log, log.with_name(log.stem + ".1.jsonl"))
    except FileNotFoundError:
        pass
    rec = {"t": datetime.now().isoformat(timespec="seconds"), "job": job, "event": event, **details}
    with open(log, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, default=str) + "\n")
    return rec


def paused(log=None):
    """The owner's pause ({t, reason}) while one is set, else None."""
    try:
        return json.loads(Path(log or LOG).with_name("paused.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except ValueError:      # a damaged flag still means the owner paused
        return {"t": "?", "reason": "paused.json unreadable"}


def set_paused(reason, log=None):
    """Sets the owner's pause with `reason`, or lifts it when `reason` is None; logs either."""
    f = Path(log or LOG).with_name("paused.json")
    if reason is None:
        f.unlink(missing_ok=True)
        return emit("owner", "unpaused", log)
    rec = emit("owner", "paused", log, reason=reason)
    f.write_text(json.dumps({"t": rec["t"], "reason": reason}), encoding="utf-8")
    return rec


def tail(n=20, log=None, tail_bytes=1 << 20):
    log = Path(log or LOG)
    try:
        with open(log, "rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - tail_bytes))
            data = fh.read().decode("utf-8", errors="replace")
    except FileNotFoundError:
        return []
    lines = data.splitlines()
    if size > tail_bytes:
        lines = lines[1:]                     # the first line may be cut
    out = []
    for line in lines[-n:] if n else lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def state(log=None):
    """{job: its last event} over the log's tail."""
    last = {}
    for r in tail(0, log):
        last[r["job"]] = r
    return last


def matches(target, e):
    """Whether event `e` belongs to `target`: a job name, `run:<id>` (one launch) or `task:<id>` (a task-graph task)."""
    if target.startswith("run:"):
        return e.get("run") == target[4:]
    if target.startswith("task:"):
        return e.get("job") == "taskgraph" and e.get("task") == target[5:]
    return e.get("job") == target


def ends(target, e):
    return e.get("event") in (TASK_ENDS if target.startswith("task:") else FINISHED)


def wait(targets, timeout_min=720, poll_s=30, log=None, since=None):
    """{target: last event since `since`} once every target has ended, or those ended by the timeout."""
    end = time.monotonic() + timeout_min * 60
    while True:
        last = {}
        for e in tail(0, log):
            if since and e.get("t", "") < since:
                continue
            for t in targets:
                if matches(t, e):
                    last[t] = e
        done = {t: e for t, e in last.items() if ends(t, e)}
        if len(done) == len(targets) or time.monotonic() >= end:
            return done
        time.sleep(poll_s)


def main(argv):
    cmd = argv[0] if argv else "state"
    if cmd in ("-h", "--help"):
        raise SystemExit(__doc__)
    if cmd == "state":
        s = state()
        if not s:
            print(f"no events in {LOG}")
        for job, r in sorted(s.items()):
            print(f"{r['t']}  {job:20s} {r['event']}  " + json.dumps({k: v for k, v in r.items() if k not in ('t', 'job', 'event')}))
    elif cmd == "tail":
        for r in tail(int(argv[1]) if len(argv) > 1 else 20):
            print(json.dumps(r))
    elif cmd == "emit":
        details = dict(kv.split("=", 1) for kv in argv[3:])
        if "log" in details:
            sys.exit("emit: log= would name the event log itself; call the detail something else (out=)")
        print(emit(argv[1], argv[2], **details))
    elif cmd == "wait":
        import argparse
        ap = argparse.ArgumentParser(prog="eventlog.py wait")
        ap.add_argument("targets", nargs="+", help="job names, run:<id> or task:<id>")
        ap.add_argument("--timeout-min", type=float, default=720)
        ap.add_argument("--since", help="ignore events before this local ISO time, e.g. 2026-12-10T05:00")
        a = ap.parse_args(argv[1:])
        done = wait(a.targets, a.timeout_min, since=a.since)
        for t in a.targets:
            print(json.dumps(done.get(t, {"target": t, "event": "still running at timeout"})))
        sys.exit(0 if len(done) == len(a.targets) else 1)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
