"""Task dependency graph for the agent loop: which goal steps can run now, and what each blocked one waits on.

tasks.json: {"tasks": {id: {"deps": [ids], "status": "todo" | "running" | "done" | "dropped", "what": "..."}}}.
A task is ready when it is todo and every dep is done (a dropped dep blocks it: re-plan). Pure stdlib, one small JSON.

Claims: an agent that works on a task claims it first, so other agents leave it alone (reviewers only read and
never claim). `claim` sets status running and "claim": {agent, at, until}; it is refused while another agent holds an
unexpired claim. An expired claim (the agent died or forgot) can be taken over, and `check` lists it. `renew` extends
your own; `done`, `drop` and `release` end it. Writes are atomic under a lock file, so two agents claiming at once
cannot both win.

Order and parallelism: "deps" chain tasks; an optional "uses": [resource] list (e.g. "heavy", "reviewer",
"file:bench/build.py") marks what a task holds while it runs. `plan [aid]` prints the live tasks in waves (wave 1 is
startable now, wave 2 once wave 1 is done, ...), the free (unclaimed, ready) ones, and which tasks in a wave share a
resource and so run one after another.

CLI: python taskgraph.py <tasks.json> next | blocked | check | claims | plan [aid]
                         | claim <id> <agent> [hours=4] | renew <id> <agent> [hours=4] | release <id> <agent>
                         | done <id> [agent] | drop <id> [agent] | start <id>
                         | ambitions | ambition <aid> <high|medium|low> [what] | retire <aid> <why> | serve <id> <aid>
                         | goals <goals.md>

goals.md holds the prose of each goal under a heading tagged `[task: <id>]`; tasks.json owns status, order and
claims. `goals` lists headings whose task is done, dropped or unknown (pop them) and live tasks with no heading.

Ambitions: {"ambitions": {aid: {what, confidence, checked, status?: "retired"}}} beside "tasks"; a goal serves an
ambition through its "serves": [aid] list. An ambition is hashed out over time into the goals that serve it; its
state (needs-hash-out, in-progress, goals-done, retired) is derived from those goals, never stored.
"""
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from stalelock import break_stale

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
    tmp = Path(f"{path}.tmp")
    tmp.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    os.replace(tmp, path)


# ---- ambitions: long-term aims, hashed out over time into the goals (tasks) that serve them ----
CONFIDENCE = ("high", "medium", "low")


def ambition_view(doc):
    """{ambition id: {what, confidence, state, goals: [task ids], done, total}}. A task serves an ambition through
    its "serves" list. state: retired (the owner retired it), needs-hash-out (no live goal serves it yet), goals-done
    (every goal done: add the next goals or ask the owner whether it is achieved), in-progress."""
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
    """Exclusive lock beside the file (O_EXCL lock file), held across load-change-save; a lock older than 60 s is
    stale (its holder died) and is broken."""

    def __init__(self, path, wait_s=10.0):
        self.lock, self.wait_s = Path(f"{path}.lock"), wait_s

    def __enter__(self):
        end = time.monotonic() + self.wait_s
        while True:
            try:
                os.close(os.open(self.lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                return self
            except FileExistsError:
                if break_stale(self.lock, 60):
                    continue
                if time.monotonic() > end:
                    raise SystemExit(f"{self.lock} is held; try again") from None
                time.sleep(0.1)

    def __exit__(self, *_):
        self.lock.unlink(missing_ok=True)


def now():
    return datetime.now().astimezone()


def claim_state(task, at=None):
    """None (unclaimed), ("live", agent, until) or ("expired", agent, until)."""
    c = task.get("claim")
    if not c:
        return None
    until = datetime.fromisoformat(c["until"])
    return ("live" if until > (at or now()) else "expired", c["agent"], c["until"])


def claim(path, tid, agent, hours=LEASE_H, renew=False, at=None):
    """Claim (or renew) a task for `agent`; returns the claim. Refused while another agent's claim is live."""
    at = at or now()
    with locked(path):
        tasks = load(path)
        if tid not in tasks:
            raise SystemExit(f"no task {tid}")
        t, st = tasks[tid], claim_state(tasks[tid], at)
        if st and st[0] == "live" and st[1] != agent:
            raise SystemExit(f"{tid} is claimed by {st[1]} until {st[2]}; review it read-only or wait")
        if renew and not (st and st[1] == agent):
            raise SystemExit(f"{tid} is not claimed by {agent}")
        if t.get("status") in ("done", "dropped"):
            raise SystemExit(f"{tid} is {t['status']}")
        t["status"] = "running"
        t["claim"] = {"agent": agent, "at": (t.get("claim", {}).get("at") if renew else None) or at.isoformat(
            timespec="seconds"), "until": (at + timedelta(hours=float(hours))).isoformat(timespec="seconds")}
        if st and st[0] == "expired" and st[1] != agent:
            t["claim"]["took_over_from"] = st[1]
        save(path, tasks)
        return t["claim"]


def finish(path, tid, status, agent=None, at=None):
    """Set done / dropped / todo (release) and end the claim; an agent may not finish another's live claim."""
    with locked(path):
        tasks = load(path)
        if tid not in tasks:
            raise SystemExit(f"no task {tid}")
        st = claim_state(tasks[tid], at)
        if st and st[0] == "live" and agent != st[1]:
            raise SystemExit(f"{tid} is claimed by {st[1]} until {st[2]}; only they (or the owner, by editing) end it")
        tasks[tid]["status"] = status
        tasks[tid].pop("claim", None)
        save(path, tasks)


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
        tasks[tid]["status"] = status
        save(path, tasks)


def goals_check(tasks, text):
    """Mismatches between goals.md headings tagged `[task: id]` and tasks.json."""
    tagged = re.findall(r"^#+ .*\[task:\s*([\w.-]+)\]", text, re.MULTILINE)
    out = [f"goals.md: heading for {t} ({tasks[t]['status'] if t in tasks else 'not in tasks.json'}): pop it"
           for t in tagged if tasks.get(t, {}).get("status", "missing") in ("done", "dropped", "missing")]
    out += [f"goals.md: no heading for live task {t}" for t, v in tasks.items()
            if v["status"] in ("todo", "running") and t not in tagged]
    untagged = len(re.findall(r"^## (?!.*\[task:)", text, re.MULTILINE))
    return out + ([f"goals.md: {untagged} headings carry no [task: id] tag"] if untagged else [])


def main(argv):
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
        c = claim(path, argv[2], argv[3], *(argv[4:5] or [LEASE_H]), renew=cmd == "renew")
        print(f"{argv[2]} claimed by {c['agent']} until {c['until']}")
    elif cmd == "release":
        finish(path, argv[2], "todo", argv[3])
    elif cmd in ("done", "drop"):
        finish(path, argv[2], {"done": "done", "drop": "dropped"}[cmd], argv[3] if len(argv) > 3 else None)
    elif cmd == "start":
        set_status(path, argv[2], "running")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
