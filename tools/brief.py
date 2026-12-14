"""A bounded, read-only restart brief for one task, from the records as they are now.

CLI: python brief.py <tasks.json> <task>   (prints one JSON line of at most LIMIT bytes, newline included)
"""
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import eventlog
import evidence
import flags
import handoffs
import taskgraph

LIMIT = 1024
DROP = ("log", "decisions", "goal", "handoffs", "what")  # the largest is dropped first until the brief fits
AUTHORITY = "read only: recheck the claim, pauses and evidence before any write"
LINE = 160  # serialized bytes kept of one log line or pause reason, so one long line does not push out the rest


def named(tid):
    """The task id as a whole word, so `p1` does not match `p10`, `self-check-suite` or `p1.v2`."""
    return re.compile(rf"(?<![\w-])(?<!\w\.){re.escape(tid)}(?![\w-]|\.\w)")


def cut(line):
    if len(json.dumps(line)) <= LINE:
        return line
    while len(json.dumps(line + "...")) > LINE:
        line = line[:-1]
    return line + "..."


def goal(text, tid):
    """The goals.md section headed `[task: tid]`, subheadings included, without its heading."""
    m = re.search(rf"^(#+) .*\[task:\s*{re.escape(tid)}\][^\n]*\n", text, re.MULTILINE)
    if not m:
        return None
    rest = text[m.end():]
    end = re.search(rf"^#{{1,{len(m.group(1))}}} ", rest, re.MULTILINE)
    return rest[:end.start() if end else None].strip()


def decisions(text, tid):
    rows = re.finditer(r"^\| *(D\d+) *\|.*$", text, re.MULTILINE)
    return [m.group(1) for m in rows if named(tid).search(m.group(0))][::-1]   # newest first


def log(text, tid):
    """The newest three context.md lines naming the task, newest first, each cut to LINE characters."""
    return [cut(line.strip()) for line in text.splitlines() if named(tid).search(line)][-3:][::-1]


def handoff_rows(graph, tid, since):
    """{id: state, attempt (current or earlier, by send time), ended (the recipient's end event seen)}."""
    rows = {hid: h for hid, h in handoffs.load().items()
            if h.get("task") == tid and h.get("graph") == graph.as_posix()}
    logs = (eventlog.LOG.with_name(eventlog.LOG.stem + ".1.jsonl"), eventlog.LOG)
    ended = {e.get("job") for log in logs for e in eventlog.tail(0, log, 2 * eventlog.ROTATE_BYTES)
             if e.get("event") == "end"}
    start = since and datetime.fromisoformat(since)
    return {hid: {"state": handoffs.state(h),
                  "attempt": "current" if start and datetime.fromisoformat(h["sent"]).astimezone() >= start else "earlier",
                  "ended": f"handoff-{hid}" in ended} for hid, h in rows.items()}


def brief(graph, tid, at=None):
    """The brief as a dict; tasks.json must be readable, any other source that is not is named in `omitted`."""
    graph = Path(graph).resolve()
    task = taskgraph.load(graph).get(tid)
    if task is None:
        raise SystemExit(f"no task {tid}")
    claim = task.get("claim") or {}
    lease = taskgraph.claim_state(task, at)
    out = {"task": tid, "attempt": claim.get("attempt"), "owner": claim.get("agent"),
           "lease": lease[0] if lease else "none", "until": claim.get("until"),
           "authority": AUTHORITY, "omitted": ["transcripts", "raw evidence", "jobs (not linked to tasks)"]}
    pause = flags.get("pause", flags.pause_scopes(graph), agent=claim.get("agent"))
    out["paused"] = pause and cut(flags.describe(pause))
    out["evidence"] = evidence.validate(graph, tid, task) if "acceptance" in task else "none"
    out["what"] = task.get("what")
    for key, name, read in (("goal", "goals.md", goal), ("decisions", "decisions.md", decisions),
                            ("log", "context.md", log)):
        try:
            out[key] = read((graph.parent / name).read_text(encoding="utf-8"), tid)
        except (OSError, UnicodeDecodeError):
            out["omitted"].append(f"{key} ({name} unreadable)")
    try:
        out["handoffs"] = handoff_rows(graph, tid, claim.get("at"))
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        out["omitted"].append("handoffs (handoffs.json unreadable)")
    while len(text(out).encode()) >= LIMIT and (left := [k for k in DROP if k in out]):
        key = max(left, key=lambda k: len(text(out[k]).encode()))
        if isinstance(out[key], list) and len(out[key]) > 1:
            out[key].pop()                      # the oldest entry first
            if f"older {key}" not in out["omitted"]:
                out["omitted"].append(f"older {key}")
            continue
        del out[key]
        out["omitted"].append(key)
    return out


def text(b):
    return json.dumps(b, separators=(",", ":"))


def main(argv):
    if len(argv) != 2:
        raise SystemExit(__doc__)
    b = brief(argv[0], argv[1])
    if len(text(b).encode()) >= LIMIT:
        raise SystemExit("brief: identity fields alone exceed the limit; read tasks.json directly")
    sys.stdout.buffer.write(text(b).encode() + b"\n")   # print would write CRLF on Windows, one byte past the bound


if __name__ == "__main__":
    main(sys.argv[1:])
