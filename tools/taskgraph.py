"""Task graph for the agent loop: order, claims, waves and ambitions (tasks.json format: README.md).

CLI: python taskgraph.py <tasks.json> next | blocked | check | claims | plan [aid]
                         | claim <id> <agent> [hours=4] | renew <id> <agent> [hours=4] [attempt]
                         | release <id> <agent> [attempt] | done <id> [agent] [attempt] | drop <id> [agent] [attempt]
                         | start <id>
                         | ambitions | ambition <aid> <high|medium|low> [what] | retire <aid> <why> | serve <id> <aid>
                         | goals <goals.md>
"""
import json
import os
import re
import sys
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import eventlog
from stalelock import try_lock

LEASE_H = 4.0


def load_doc(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load(path):
    return load_doc(path)["tasks"]


def save(path, tasks, ambitions=None):
    """Atomic rewrite (a reader never sees half a file) that keeps every other top-level key, ambitions included."""
    doc = load_doc(path) if Path(path).exists() else {}
    doc["tasks"] = tasks
    if ambitions is not None:
        doc["ambitions"] = ambitions
    write_atomic(path, json.dumps(doc, indent=1))


def write_atomic(path, text):
    """Write beside the file, then replace it, so a reader never sees half a file."""
    tmp = Path(f"{path}.tmp")
    tmp.write_text(text, encoding="utf-8")
    end = time.monotonic() + 5
    while True:
        try:
            return os.replace(tmp, path)
        except PermissionError:    # Windows refuses while a reader has the file open
            if os.name != "nt" or time.monotonic() > end:
                raise
            time.sleep(0.02)


# ---- ambitions: long-term aims, hashed out over time into the goals (tasks) that serve them ----
CONFIDENCE = ("high", "medium", "low")


def ambition_view(doc):
    """{ambition id: {what, confidence, state, goals, done, total}}; states are listed in README.md."""
    tasks, out = doc["tasks"], {}
    for aid, a in doc.get("ambitions", {}).items():
        goals = [t for t, v in tasks.items() if aid in v.get("serves", []) and v.get("status") != "dropped"]
        done = sum(tasks[t].get("status") == "done" for t in goals)
        state = ("retired" if a.get("status") == "retired" else "needs-hash-out" if not goals
                 else "goals-done" if done == len(goals) else "in-progress")
        out[aid] = {"what": a.get("what", ""), "confidence": a.get("confidence"), "state": state, "goals": goals,
                    "done": done, "total": len(goals)}
    return out


def ambition_problems(doc):
    ambs = doc.get("ambitions", {})
    bad = [f"{t}: serves unknown ambition {a}" for t, v in doc["tasks"].items() for a in v.get("serves", [])
           if a not in ambs]
    bad += [f"ambition {a}: confidence {v.get('confidence')!r} is not one of {CONFIDENCE}" for a, v in ambs.items()
            if v.get("status") != "retired" and v.get("confidence") not in CONFIDENCE]
    return bad


def edit_doc(path, fn):
    """Load, change and save the whole document under the lock; fn(doc) changes it in place."""
    with locked(path):
        doc = load_doc(path)
        doc.setdefault("ambitions", {})
        fn(doc)
        save(path, doc["tasks"], doc["ambitions"])


def set_ambition(path, aid, confidence, what=None):
    if confidence not in CONFIDENCE:
        raise SystemExit(f"confidence must be one of {CONFIDENCE}")

    def change(doc):
        a = doc["ambitions"].setdefault(aid, {})
        a["confidence"] = confidence
        a["checked"] = datetime.now().astimezone().isoformat(timespec="seconds")
        if what:
            a["what"] = what
        a.pop("status", None)
    edit_doc(path, change)


def retire_ambition(path, aid, why):
    def change(doc):
        if aid not in doc["ambitions"]:
            raise SystemExit(f"no ambition {aid}")
        doc["ambitions"][aid].update(status="retired", why_retired=why)
    edit_doc(path, change)


def serve(path, tid, aid):
    """Link a goal (task) to the ambition it serves."""
    def change(doc):
        if tid not in doc["tasks"]:
            raise SystemExit(f"no task {tid}")
        if aid not in doc["ambitions"]:
            raise SystemExit(f"no ambition {aid}: add it with `ambition {aid} <confidence> <what>`")
        s = doc["tasks"][tid].setdefault("serves", [])
        if aid not in s:
            s.append(aid)
    edit_doc(path, change)


class locked:
    """Exclusive OS lock on a file beside `path`, held across load-change-save; the OS drops it when the holder exits,
    so a slow live holder keeps it and a dead one never blocks."""

    def __init__(self, path, wait_s=10.0):
        self.lock, self.wait_s = Path(f"{path}.lock"), wait_s

    def __enter__(self):
        end = time.monotonic() + self.wait_s
        while True:
            try:
                self.fh = try_lock(self.lock)
            except PermissionError:
                # Windows denies opening a file that age-based code is deleting or a scanner holds: wait it out
                if os.name != "nt" or time.monotonic() > end:
                    raise
                self.fh = None
            if self.fh:
                return self
            if time.monotonic() > end:
                raise SystemExit(f"{self.lock} is held; try again")
            time.sleep(0.1)

    def __exit__(self, *_):
        self.fh.close()


def now():
    return datetime.now().astimezone()


def claim_state(task, at=None):
    """None (unclaimed), ("live", agent, until) or ("expired", agent, until)."""
    c = task.get("claim")
    if not c:
        return None
    until = datetime.fromisoformat(c["until"])
    return ("live" if until > (at or now()) else "expired", c["agent"], c["until"])


def claim(path, tid, agent, hours=LEASE_H, renew=False, at=None, attempt=None):
    """Claim (or renew) a task for `agent`; returns the claim. Refused while another agent's claim is live."""
    with locked(path):
        at = at or now()
        tasks = load(path)
        if tid not in tasks:
            raise SystemExit(f"no task {tid}")
        t, st = tasks[tid], claim_state(tasks[tid], at)
        if st and st[0] == "live" and st[1] != agent:
            raise SystemExit(f"{tid} is claimed by {st[1]} until {st[2]}; review it read-only or wait")
        if renew and not (st and st[1] == agent):
            raise SystemExit(f"{tid} is not claimed by {agent}")
        if "acceptance" in t and st and st[0] == "live" and not renew:
            raise SystemExit(f"{tid} is already claimed; renew the current attempt")
        if "acceptance" in t and renew:
            if st[0] != "live":
                raise SystemExit(f"{tid}: lease expired; claim again for a new attempt")
            check_attempt(t, attempt)
        # a new attempt token only when the work changes hands or restarts after expiry
        token = t["claim"].get("attempt") if st and (renew or st[0] == "live") else None
        if t.get("status") in ("done", "dropped"):
            raise SystemExit(f"{tid} is {t['status']}")
        t["status"] = "running"
        since = (t["claim"].get("at") if token else None) or at.isoformat(timespec="seconds")
        t["claim"] = {"agent": agent, "attempt": token or uuid.uuid4().hex, "at": since,
                      "until": (at + timedelta(hours=float(hours))).isoformat(timespec="seconds")}
        if st and st[0] == "expired" and st[1] != agent:
            t["claim"]["took_over_from"] = st[1]
        save(path, tasks)
    # resume.py finds every project's graph from these, whatever directory the session runs in
    eventlog.emit("taskgraph", "renewed" if renew else "claimed", task=tid, agent=agent, tasks=Path(path).resolve().as_posix())
    return t["claim"]


def check_attempt(task, attempt):
    if (task.get("claim") or {}).get("attempt") != attempt or not attempt:
        raise SystemExit("missing or stale attempt; claim again after expiry")


def verified(path, tid, agent, at, attempt):
    """Check a protected task's evidence outside the lock; return the task as checked, to compare under the lock."""
    task = load(path).get(tid, {})
    if "acceptance" not in task:
        return None
    from evidence import validate
    check_attempt(task, attempt)
    if claim_state(task, at)[:2] != ("live", agent):
        raise SystemExit("wrong owner or expired lease")
    state = validate(path, tid, task)
    if state != "valid":
        raise SystemExit(f"completion refused: evidence {state}")
    return task


def finish(path, tid, status, agent=None, at=None, attempt=None):
    """Set done / dropped / todo (release) and end the claim; an agent may not finish another's live claim.

    A task with `acceptance` also needs the current attempt, and `done` needs its evidence to verify (README.md)."""
    checked = verified(path, tid, agent, at, attempt) if status == "done" else None
    with locked(path):
        tasks = load(path)
        if tid not in tasks:
            raise SystemExit(f"no task {tid}")
        task = tasks[tid]
        before = json.dumps(tasks) if "acceptance" in task else None
        st = claim_state(task, at)
        if st and st[0] == "live" and agent != st[1]:
            raise SystemExit(f"{tid} is claimed by {st[1]} until {st[2]}; only they (or the owner, by editing) end it")
        if status == "done" and (checked is not None or "acceptance" in task) and task != checked:
            raise SystemExit(f"{tid} changed during verification; retry")
        if "acceptance" in task:
            check_attempt(task, attempt)
            if st[0] == "expired" and status != "todo":
                raise SystemExit(f"{tid}: lease expired; claim again before completion")
            if status == "done":
                task["accepted"] = {"attempt": attempt, "digest": task["acceptance"]["pin"]}
        task["status"] = status
        task.pop("claim", None)
        if agent:
            tasks[tid]["ended_by"] = agent      # the stop hook knows which session worked this graph
        late = before and at is None and status != "todo"
        if late and now() >= datetime.fromisoformat(st[2]):
            raise SystemExit(f"{tid}: lease expired; claim again before completion")
        save(path, tasks)
        # read the clock again after the write: a process suspended before it may land past the lease
        if late and now() >= datetime.fromisoformat(st[2]):
            save(path, json.loads(before))
            raise SystemExit(f"{tid}: lease expired before the completion was written; claim again")
    # `eventlog.py wait task:<id>` and resume.py's wake-up follow these
    eventlog.emit("taskgraph", {"todo": "released"}.get(status, status), task=tid, agent=agent,
                  tasks=Path(path).resolve().as_posix())


def check(tasks):
    """Problems as strings: unknown deps, bad statuses, cycles. Empty means the graph is sound."""
    bad = [f"{t}: unknown dep {d}" for t, v in tasks.items() for d in v.get("deps", []) if d not in tasks]
    bad += [f"{t}: bad status {v.get('status')}" for t, v in tasks.items()
            if v.get("status", "todo") not in ("todo", "running", "done", "dropped")]
    bad += [f"{t}: claim by {s[1]} expired {s[2]} (take it over or release it)" for t, v in tasks.items()
            if (s := claim_state(v)) and s[0] == "expired"]
    state = {}

    def visit(t, path):
        if state.get(t) == 1:
            bad.append("cycle: " + " -> ".join(path + [t]))
            return
        if state.get(t) == 2 or t not in tasks:
            return
        state[t] = 1
        for d in tasks[t].get("deps", []):
            visit(d, path + [t])
        state[t] = 2

    for t in tasks:
        visit(t, [])
    return bad


def for_owner(task):
    """True for a task the owner does: any owner but "agent" ("owner", "student"); no owner means an agent's."""
    return task.get("owner", "agent") != "agent"


def ready(tasks):
    """Todo tasks whose deps are all done, in file order (the order the goals file gives)."""
    return [t for t, v in tasks.items() if v.get("status", "todo") == "todo"
            and all(tasks.get(d, {}).get("status") == "done" for d in v.get("deps", []))]


def waves(tasks):
    """Live (todo or running) tasks in waves: each wave can start once the waves before it are done; tasks that wait
    on a dropped or unknown dep, or on a cycle, are returned as stuck."""
    left = [t for t, v in tasks.items() if v.get("status", "todo") in ("todo", "running")]
    done = {t for t, v in tasks.items() if v.get("status") == "done"}
    out = []
    while wave := [t for t in left if all(d in done for d in tasks[t].get("deps", []))]:
        out.append(wave)
        done |= set(wave)
        left = [t for t in left if t not in wave]
    return out, left


def clashes(tasks, wave):
    """{resource: [tasks]} for resources (a task's "uses" list) that two or more tasks of one wave share."""
    users = {}
    for t in wave:
        for r in tasks[t].get("uses", []):
            users.setdefault(r, []).append(t)
    return {r: ts for r, ts in users.items() if len(ts) > 1}


def blocked(tasks):
    """{task: [unfinished deps]} for todo tasks that cannot start, plus how many tasks each unfinished task holds up
    (directly or through others), so the bottleneck is visible."""
    waits = {t: [d for d in v.get("deps", []) if tasks.get(d, {}).get("status") != "done"]
             for t, v in tasks.items() if v.get("status", "todo") == "todo"}
    waits = {t: w for t, w in waits.items() if w}
    holds = {}
    for t in waits:
        seen, stack = set(), list(waits[t])
        while stack:
            d = stack.pop()
            if d not in seen:
                seen.add(d)
                stack += [x for x in tasks.get(d, {}).get("deps", []) if tasks.get(x, {}).get("status") != "done"]
        for d in seen:
            holds[d] = holds.get(d, 0) + 1
    return waits, dict(sorted(holds.items(), key=lambda kv: -kv[1]))


def set_status(path, tid, status):
    with locked(path):
        tasks = load(path)
        if tid not in tasks:
            raise SystemExit(f"no task {tid}")
        if "acceptance" in tasks[tid]:
            raise SystemExit(f"{tid} has acceptance evidence: claim it and complete with done")
        tasks[tid]["status"] = status
        save(path, tasks)


def goals_check(tasks, text):
    """Mismatches between goals.md headings tagged `[task: id]` and tasks.json."""
    tagged = re.findall(r"^#+ .*\[task:\s*([\w.-]+)\]", text, re.MULTILINE)
    status = {t: v.get("status", "todo") for t, v in tasks.items()}
    out = [f"goals.md: heading for {t} ({status.get(t, 'not in tasks.json')}): pop it"
           for t in tagged if status.get(t) not in ("todo", "running")]
    out += [f"goals.md: no heading for live task {t}" for t, s in status.items()
            if s in ("todo", "running") and t not in tagged]
    untagged = len(re.findall(r"^## (?!.*\[task:)", text, re.MULTILINE))
    return out + ([f"goals.md: {untagged} headings carry no [task: id] tag"] if untagged else [])


def main(argv):
    if len(argv) < 2 or {"-h", "--help"} & set(argv):
        raise SystemExit(__doc__)
    path, cmd = argv[0], argv[1]
    tasks = load(path)
    if cmd == "check":
        print("\n".join(check(tasks) + ambition_problems(load_doc(path))) or "ok")
    elif cmd == "ambitions":
        for aid, a in ambition_view(load_doc(path)).items():
            print(f"{aid} [{a['state']}, confidence {a['confidence']}] {a['done']}/{a['total']} goals: {a['what']}")
            for t in a["goals"]:
                print(f"    {t} {tasks[t].get('status', 'todo')}: {tasks[t].get('what', '')}")
    elif cmd == "ambition":
        set_ambition(path, argv[2], argv[3], " ".join(argv[4:]) or None)
    elif cmd == "retire":
        retire_ambition(path, argv[2], " ".join(argv[3:]) or "no reason given")
    elif cmd == "serve":
        serve(path, argv[2], argv[3])
    elif cmd == "goals":
        print("\n".join(goals_check(load(path), Path(argv[2]).read_text(encoding="utf-8"))) or "goals ok")
    elif cmd == "next":
        for t in ready(tasks):
            print(f"{t} [{tasks[t].get('owner', 'agent')}]: {tasks[t].get('what', '')}")
    elif cmd == "plan":
        only = {t for t, v in tasks.items() if argv[2] in v.get("serves", [])} if len(argv) > 2 else set(tasks)
        ws, stuck = waves(tasks)
        for i, w in enumerate(ws, 1):
            w = [t for t in w if t in only]
            if w:
                free = [t for t in w if tasks[t].get("status", "todo") == "todo" and not claim_state(tasks[t])]
                print(f"wave {i}: {', '.join(w)}" + (f" | free now: {', '.join(free)}" if i == 1 and free else ""))
                for r, ts in clashes(tasks, w).items():
                    print(f"    not in parallel ({r}): {', '.join(ts)}")
        if stuck := [t for t in stuck if t in only]:
            print("stuck (dropped/unknown dep or cycle, re-plan):", ", ".join(stuck))
    elif cmd == "blocked":
        waits, holds = blocked(tasks)
        for t, w in waits.items():
            print(f"{t} waits on {', '.join(w)}")
        print("bottlenecks:", ", ".join(f"{d} ({n})" for d, n in holds.items()))
    elif cmd == "claims":
        for t, v in tasks.items():
            if s := claim_state(v):
                print(f"{t}: {s[1]} until {s[2]}{' (EXPIRED)' if s[0] == 'expired' else ''}")
    elif cmd in ("claim", "renew"):
        c = claim(path, argv[2], argv[3], *(argv[4:5] or [LEASE_H]), renew=cmd == "renew", attempt=(argv[5:6] or [None])[0])
        print(f"{argv[2]} claimed by {c['agent']} until {c['until']} attempt={c['attempt']}")
    elif cmd == "release":
        finish(path, argv[2], "todo", argv[3], attempt=(argv[4:5] or [None])[0])
    elif cmd in ("done", "drop"):
        finish(path, argv[2], {"done": "done", "drop": "dropped"}[cmd], (argv[3:4] or [None])[0],
               attempt=(argv[4:5] or [None])[0])
    elif cmd == "start":
        set_status(path, argv[2], "running")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
