"""Durable stop/wake ordering and launch reservations, independent of event-log retention."""
import json
from datetime import datetime, timedelta
from pathlib import Path

import eventlog
import taskgraph


def path():
    return Path(eventlog.LOG).with_name("resume-state.json")


def _apply(doc, e):
    job, kind, sid = e.get("job"), e.get("event"), e.get("session")
    if job == "stop-guard" and sid:
        if kind == "stopped":
            doc["parked"][sid] = []
        else:
            doc["parked"].pop(sid, None)
    elif kind in eventlog.FINISHED:
        doc["parked"].clear()
    elif kind == "done" and e.get("tasks"):
        for graphs in doc["parked"].values():
            if e["tasks"] not in graphs:
                graphs.append(e["tasks"])
    elif job == "resume" and kind == "launched" and not e.get("reserved"):
        doc["launches"].append([e["t"], sid])


def read():
    try:
        return json.loads(path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        doc = {"parked": {}, "launches": []}
        for log in (eventlog.LOG.with_name(eventlog.LOG.stem + ".1.jsonl"), eventlog.LOG):
            for e in eventlog.tail(0, log, 2 * eventlog.ROTATE_BYTES + (1 << 20)):
                _apply(doc, e)
        return doc


def observe(e):
    if not (e["job"] == "stop-guard" or e["event"] in eventlog.FINISHED or
            e["event"] == "done" and e.get("tasks") or e["job"] == "resume" and e["event"] == "launched" and not e.get("reserved")):
        return
    with taskgraph.locked(path()):
        doc = read()
        _apply(doc, e)
        taskgraph.write_atomic(path(), json.dumps(doc))


def parked(doc, sid, graph):
    return sid in doc["parked"] and graph not in doc["parked"][sid]


def recent(doc, now, minutes=1440):
    cut = (now - timedelta(minutes=minutes)).isoformat()
    return [row for row in doc["launches"] if row[0] > cut]


def reserve(sid, graph, now, cap, idle):
    """Reserve before spawning so concurrent schedulers cannot both spend the final launch; the stamp, or None."""
    path().parent.mkdir(parents=True, exist_ok=True)
    with taskgraph.locked(path()):
        clock, now = now is None, now or datetime.now()
        doc = read()
        if parked(doc, sid, graph) or len(recent(doc, now)) >= cap or any(s == sid for _, s in recent(doc, now, idle)):
            return None
        kept = recent(doc, now, max(1440, idle))
        doc["launches"] = kept + [[now.isoformat(), sid]]
        taskgraph.write_atomic(path(), json.dumps(doc))
        # a process suspended before the write lands late: stamp no earlier than the write (still under the lock)
        if clock and (later := datetime.now()) > now:
            now, doc["launches"][-1][0] = later, later.isoformat()
            try:
                taskgraph.write_atomic(path(), json.dumps(doc))
            except OSError:
                taskgraph.write_atomic(path(), json.dumps(dict(doc, launches=kept)))
                raise
        return now.isoformat()


def cancel(sid, stamp):
    """Drop the reservation reserve() returned (its spawn failed); gone already if pruned."""
    with taskgraph.locked(path()):
        doc = read()
        if [stamp, sid] in doc["launches"]:
            doc["launches"].remove([stamp, sid])
        taskgraph.write_atomic(path(), json.dumps(doc))
