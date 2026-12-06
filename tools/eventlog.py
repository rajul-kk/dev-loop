"""Append-only event log shared by every job, scheduler and session (behaviour: README.md).

CLI: python eventlog.py state | tail [n] | emit <job> <event> [key=value ...] | wait <job>... [--timeout-min N]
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


def wait(jobs, timeout_min=720, poll_s=30, log=None):
    """{job: last event} once every job's last event is a finishing one, or what finished by the timeout."""
    end = time.monotonic() + timeout_min * 60
    while True:
        s = state(log)
        done = {j: s[j] for j in jobs if j in s and s[j]["event"] in FINISHED}
        if len(done) == len(jobs) or time.monotonic() >= end:
            return done
        time.sleep(poll_s)


def main(argv):
    cmd = argv[0] if argv else "state"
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
    elif cmd == "wait" and len(argv) > 1:
        jobs, mins = argv[1:], 720
        if "--timeout-min" in jobs:
            i = jobs.index("--timeout-min")
            jobs, mins = jobs[:i] + jobs[i + 2:], float(jobs[i + 1])
        done = wait(jobs, mins)
        for job in jobs:
            print(json.dumps(done.get(job, {"job": job, "event": "still running at timeout"})))
        sys.exit(0 if len(done) == len(jobs) else 1)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
