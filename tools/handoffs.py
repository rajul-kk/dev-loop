"""Handoff ledger: every review, triage or piece of work sent to another agent, until it comes back or is flagged (README.md).

CLI: python handoffs.py send <id> <agent> [--kind review|triage|work] [--task <id>] [--due 45m] [note]
                      | mark <id> replied|triaged|quota|failed [--for 5h] [note] | list [--all] | wait <id> [...]
"""
import argparse
import json
import os
import re
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import agents
import eventlog
import flags
import stackconfig
import taskgraph
from stackconfig import CFG

OPEN = ("sent", "replied")      # replied: back, not yet triaged
NEXT = {"sent": ("replied", "quota", "failed"), "replied": ("triaged", "failed"), "failed": ("replied",)}


def path():
    return Path(eventlog.LOG).with_name("handoffs.json")


def load():
    try:
        return json.loads(path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def _write(change):
    path().parent.mkdir(parents=True, exist_ok=True)
    with taskgraph.locked(path()):
        doc = load()
        change(doc)
        taskgraph.write_atomic(path(), json.dumps(doc, indent=1))


def _now(now):
    return (now or datetime.now()).isoformat(timespec="seconds")


def state(h, now=None):
    """Its recorded state, or `expired` once a sent handoff reaches its due time with no reply."""
    return "expired" if h["state"] == "sent" and h["due"] <= _now(now) else h["state"]


def end_line(hid):
    """The line a brief ends with, so the recipient's finish wakes the sender."""
    script = (Path(CFG["tools_dir"]) / "eventlog.py").as_posix()
    if " " in script:
        script = f'"{script}"'
    return f"python {script} emit handoff-{hid} end findings=N"


def send(hid, agent, kind="review", task=None, due_min=45, note="", now=None, graph=None):
    if not re.fullmatch(r"\w[\w.-]*", hid):
        raise SystemExit(f"handoff id {hid!r}: letters, digits, _, . and - only")
    if agent not in agents.registry():
        raise SystemExit(f"no agent {agent} in the registry (devloop.py agents list)")
    if pause := flags.get("pause", ("all",), now, agent):
        raise SystemExit(f"{agent} is paused by the owner ({flags.describe(pause)})")
    now = now or datetime.now()
    h = {"agent": agent, "kind": kind, "task": task, "graph": graph and Path(graph).resolve().as_posix(), "note": note, "state": "sent", "sent": _now(now),
         "due": _now(now + timedelta(minutes=due_min))}

    def add(doc):
        if hid in doc and doc[hid]["state"] in OPEN:
            raise SystemExit(f"handoff {hid} is still {doc[hid]['state']}; use a new id")
        if hid in doc:
            raise SystemExit(f"handoff {hid} already used; use a new id")
        h["attempt"] = uuid.uuid4().hex
        if stackconfig.ext_on(Path(graph).parent if graph else None):
            import usage
            usage.add(agent, 1, hid, now, attempt=h["attempt"])
        doc[hid] = h
    _write(add)
    eventlog.emit(f"handoff-{hid}", "sent", agent=agent, kind=kind)
    return end_line(hid)


def mark(hid, st, note="", now=None, hours=None):
    """Record the next state; `quota`, or `failed` with `hours`, also takes the agent out of service (agents.py)."""
    if hours and st not in ("quota", "failed"):
        raise SystemExit(f"--for only applies to quota or failed, not {st}")

    goes_down = st == "quota" or hours

    def change(doc):
        if hid not in doc:
            raise SystemExit(f"no handoff {hid}")
        allowed = NEXT.get(doc[hid]["state"], ())
        if st not in allowed:
            raise SystemExit(f"handoff {hid} is {doc[hid]['state']}: it can become {', '.join(allowed) or 'nothing'}")
        if goes_down and doc[hid]["agent"] not in agents.registry():
            raise SystemExit(f"agent {doc[hid]['agent']} is no longer in the registry: restore it, or mark without quota/--for")
        if goes_down:   # before the save: a crash between the writes leaves the agent out and the handoff open to retry
            agents.down(doc[hid]["agent"], note or f"{st} on handoff {hid}", hours or agents.DOWN_H, now)
        doc[hid].update(state=st, updated=_now(now), note=note or doc[hid]["note"])
    _write(change)
    eventlog.emit("handoffs", st, id=hid)     # not on handoff-<id>: that job's last event must stay the recipient's end


def pending(now=None):
    """{id: state} for handoffs not ended: sent, replied (to triage) or expired."""
    return {hid: state(h, now) for hid, h in load().items() if h["state"] in OPEN}


def wait(ids, now=None):
    """Block until each sent handoff's recipient ends it or its due time passes; one line per handoff."""
    doc = load()
    missing = [i for i in ids if i not in doc]
    if missing:
        raise SystemExit(f"no handoff {', '.join(missing)}")
    sent = list(dict.fromkeys(i for i in ids if doc[i]["state"] == "sent"))
    done = {}
    if sent:
        now = now or datetime.now()
        left = max((datetime.fromisoformat(doc[i]["due"]) - now).total_seconds() / 60 for i in sent)
        done = eventlog.wait([f"handoff-{i}" for i in sent], timeout_min=max(left, 0),
                             since=min(doc[i]["sent"] for i in sent))
    doc = load()
    return "\n".join(f"{i}: {'end' if f'handoff-{i}' in done else state(doc[i])}" for i in ids)


def minutes(text):
    return flags.hours(text) * 60


def main(argv):
    cmd, rest = (argv[0], argv[1:]) if argv else ("", [])
    p = argparse.ArgumentParser(prog=f"handoffs.py {cmd}", description=__doc__.splitlines()[0])
    if cmd == "send":
        p.add_argument("id")
        p.add_argument("agent")
        p.add_argument("--kind", choices=("review", "triage", "work"), default="review")
        p.add_argument("--task")
        p.add_argument("--due", type=minutes, default=45, help="30m, 2h, 1d")
        p.add_argument("note", nargs="*")
    elif cmd == "mark":
        p.add_argument("id")
        p.add_argument("state")
        p.add_argument("--for", dest="hours", type=flags.hours,
                       help=f"quota or failed: how long the agent is out of service (30m, 5h, 1d; quota {agents.DOWN_H}h by default)")
        p.add_argument("note", nargs="*")
    elif cmd == "list":
        p.add_argument("--all", action="store_true")
    elif cmd == "wait":
        p.add_argument("ids", nargs="+")
    else:
        raise SystemExit(__doc__)
    a = p.parse_intermixed_args(rest)
    try:
        if cmd == "send":
            import hooks
            graph = a.task and hooks.project_tasks(os.getcwd())
            if a.task and not graph:
                raise SystemExit(f"--task {a.task}: no tasks.json above this folder and none set as tasks in ~/.devstack.json")
            print(send(a.id, a.agent, a.kind, a.task, a.due, " ".join(a.note), graph=graph))
        elif cmd == "mark":
            mark(a.id, a.state, " ".join(a.note), hours=a.hours)
        elif cmd == "list":
            for hid, h in load().items():
                if a.all or h["state"] in OPEN:
                    print(f"{hid}: {state(h)} | {h['agent']} {h['kind']}{' ' + h['task'] if h['task'] else ''} | "
                          f"sent {h['sent']}, due {h['due']}{' | ' + h['note'] if h['note'] else ''}")
        else:
            print(wait(a.ids))
    except ValueError as e:
        raise SystemExit(str(e))


if __name__ == "__main__":
    main(sys.argv[1:])
