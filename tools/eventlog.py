"""Append-only event log shared by every job, scheduler and session: one JSON line per event.

    from eventlog import emit
    emit("g92e", "start", kit="ihp", pid=1234)

Fields: t (local time, seconds), job, event, plus any details. `state()` gives the last event of every job, so after a
crash, a context compaction or a reboot one call shows what was running and how it ended. Reads only the file's last
`tail_bytes` (default 1 MB), so a call stays fast however long the log gets; the file rotates to events.1.jsonl at
5 MB. Appends of one short line are atomic enough on local disks for several writers.

CLI: python eventlog.py state | tail [n] | emit <job> <event> [key=value ...]
"""
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from stackconfig import CFG

LOG = Path(os.environ.get("EVENTLOG", CFG["events_log"]))
ROTATE_BYTES = 5 * 1024 * 1024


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
        print(emit(argv[1], argv[2], **dict(kv.split("=", 1) for kv in argv[3:])))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
