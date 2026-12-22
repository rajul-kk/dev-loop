"""Learning log: incidents, their lint decisions, lint hits and job timing (behaviour: README.md).

CLI: python learn.py finding <repo> <blocker|should> "<what>" [Lnn|new] | scan | open | report
                   | decide <incident> <lint|widened|missed> <Lnn> "<why>" | decide <incident> none "<why>"
                   | false <Lnn> "<why>"    (an automatic check flagged correct work)
"""
import json
import re
import sys
import uuid
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median

from stackconfig import CFG

LOG = Path(CFG["learn_log"])
OUTCOMES = ("lint", "widened", "missed", "none")
NOT_FAILED = ("0", "changed", "no-slot", "cancelled")    # the last two never ran


def now():
    return datetime.now().astimezone()


def records(log=None):
    import eventlog
    return eventlog.tail(0, log or LOG, tail_bytes=1 << 62)    # never rotated: read it all


def append(rec, log=None):
    p = Path(log or LOG)
    p.parent.mkdir(parents=True, exist_ok=True)
    rec = {"t": now().isoformat(timespec="seconds"), **rec}
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")
    return rec


def incident(source, what, log=None, **details):
    return append({"kind": "incident", "id": "i" + uuid.uuid4().hex[:6], "source": source, "what": what, **details},
                  log)["id"]


def lint_ids():
    import memlint
    return {e[0] for e in memlint.lint_entries()}


def decide(ref, outcome, lint, why, log=None, known=None):
    """Records what an incident taught: a new lint, a widened one, a lint that should have caught it, or nothing."""
    if ref not in {r["id"] for r in records(log) if r.get("kind") == "incident"}:
        raise SystemExit(f"no incident {ref} (learn.py open)")
    if outcome not in OUTCOMES:
        raise SystemExit(f"outcome must be one of {OUTCOMES}")
    if outcome != "none" and lint not in (lint_ids() if known is None else known):
        raise SystemExit(f"{lint} is not a lint id; write the lint first (memlint.py next L|A)")
    return append({"kind": "decision", "ref": ref, "outcome": outcome, "lint": lint if outcome != "none" else None,
                   "why": why}, log)


def finding(repo, severity, what, lint=None, log=None, known=None):
    """A fixed blocker or should from a review; naming an existing lint records it as missed at once."""
    ref = incident("review", what, log, repo=repo, severity=severity)
    if lint and lint != "new":
        decide(ref, "missed", lint, "named at triage", log, known)
    return ref


def hit(lint, where, log=None):
    append({"kind": "hit", "lint": lint, "where": str(where)}, log)


def false_alarm(lint, why, log=None):
    if not re.fullmatch(r"[LA]\d+", lint):
        raise SystemExit(f"{lint} is not a lint id")
    append({"kind": "false", "lint": lint, "why": why}, log)


def timing(job, cls, expected_min, actual_min, log=None):
    append({"kind": "timing", "job": job, "cls": cls, "expected_min": float(expected_min),
            "actual_min": round(float(actual_min), 1)}, log)


def peak(job, gb, rc, log=None):
    """A run's measured peak RAM, failed runs too: an out-of-memory run is the one that matters most."""
    append({"kind": "peak", "job": job, "peak_gb": round(float(gb), 2), "rc": str(rc)}, log)


def peak_gb(job, log=None, last=5):
    """The highest peak over the job's last `last` measured runs (one name may run on bigger inputs), or None."""
    seen = [r["peak_gb"] for r in records(log) if r.get("kind") == "peak" and r.get("job") == job]
    return max(seen[-last:], default=None)


def scan(events=None, log=None):
    """New incidents from the last 7 days of the event log: FAIL verdicts and failed job ends (each once)."""
    import eventlog
    import taskgraph
    since = (now() - timedelta(days=7)).replace(tzinfo=None)
    ev = Path(events or eventlog.LOG)
    new = []
    lock = Path(log or LOG)
    lock.parent.mkdir(parents=True, exist_ok=True)
    with taskgraph.locked(lock):    # sessions start together; each would add the same incidents
        seen = {r.get("key") for r in records(log)}
        for p in (ev.with_name(ev.stem + ".1.jsonl"), ev):
            for e in records(p):
                try:
                    at = datetime.fromisoformat(e["t"]).replace(tzinfo=None)
                except (KeyError, ValueError):
                    continue
                fail = "FAIL" if e.get("verdict") == "FAIL" else "rc" if e.get("event") == "end" else None
                failed = fail == "FAIL" or (fail == "rc" and str(e.get("rc", "0")) not in NOT_FAILED)
                key = f"{e.get('job')}|{fail}"
                if at >= since and failed and key not in seen:
                    seen.add(key)
                    details = {k: v for k, v in e.items() if k not in ("t", "job", "event")}
                    new.append(incident("eventlog", f"{e.get('job')} {e.get('event')} {details}", log, key=key))
    return new


def open_incidents(log=None):
    recs = records(log)
    done = {r["ref"] for r in recs if r.get("kind") == "decision"}
    return [r for r in recs if r.get("kind") == "incident" and r["id"] not in done]


def repeats(recs):
    """The first "missed" decision per incident and lint: `finding` and a later `decide` can both record one."""
    first = {}
    for r in recs:
        if r.get("kind") == "decision" and r.get("outcome") == "missed":
            first.setdefault((r["ref"], r["lint"]), r)
    return list(first.values())


def report(log=None, days=30, entries=None):
    import memlint
    recs, cut = records(log), (now() - timedelta(days=days)).isoformat()
    entries = memlint.lint_entries() if entries is None else entries
    manual = {e[0] for e in entries if e[2] == "manual"}
    again = repeats(recs)
    misses_all = Counter(r["lint"] for r in again)
    missed = Counter(r["lint"] for r in again if r["t"] >= cut)
    hits, wrong = (Counter(r["lint"] for r in recs if r.get("kind") == k and r["t"] >= cut) for k in ("hit", "false"))
    ratios = {}
    for r in recs:
        if r.get("kind") == "timing" and r["expected_min"] > 0:
            ratios.setdefault(r["cls"], []).append(r["actual_min"] / r["expected_min"])
    opened = open_incidents(log)
    oldest = min((r["t"] for r in opened), default=None)
    return {"open": [(r["id"], r["what"][:90]) for r in opened],
            "oldest_days": (now() - datetime.fromisoformat(oldest)).days if oldest else None,
            "repeats": missed, "hits": hits,
            "noisy": sorted(i for i, n in wrong.items() if n >= 2 and 3 * n >= hits[i]),
            "make_check": sorted(lint for lint, n in misses_all.items() if n >= 2 and lint in manual),
            "enforced": (len(entries) - len(manual), len(entries)),
            "timing": {c: (len(v), round(median(v), 2)) for c, v in ratios.items()}}


def summary(r):
    """One status line from report()."""
    return (f"{len(r['open'])} open" + (f" (oldest {r['oldest_days']} d)" if r["open"] else "") +
            f" | repeats 30 d: {sum(r['repeats'].values())} | hook hits 30 d: {sum(r['hits'].values())}"
            f" | enforced {r['enforced'][0]}/{r['enforced'][1]}" +
            (f" | make a check: {', '.join(r['make_check'])}" if r["make_check"] else "") +
            (f" | often wrong, narrow or drop: {', '.join(r['noisy'])}" if r["noisy"] else "") +
            "".join(f" | {c} jobs actual/expected x{m} (n={n})" for c, (n, m) in r["timing"].items()))


def main(argv):
    cmd = argv[0] if argv else "report"
    if cmd in ("-h", "--help"):
        raise SystemExit(__doc__)
    if cmd == "finding":
        print(finding(argv[1], argv[2], argv[3], argv[4] if len(argv) > 4 else None))
    elif cmd == "decide":
        lint = argv[3:4] if argv[2:3] != ["none"] else []
        if len(argv) != 4 + len(lint):
            raise SystemExit(__doc__)
        decide(argv[1], argv[2], lint[0] if lint else None, argv[-1])
    elif cmd == "false":
        if len(argv) != 3:
            raise SystemExit(__doc__)
        false_alarm(argv[1], argv[2])
    elif cmd == "scan":
        print("new incidents:", ", ".join(scan()) or "none")
    elif cmd == "open":
        for r in open_incidents():
            print(f"{r['id']} {r['t'][:10]} {r['source']}: {r['what'][:160]}")
    elif cmd == "report":
        r = report()
        print(summary(r))
        for i, w in r["open"]:
            print(f"  open {i}: {w}")
        for lint, n in sorted(r["repeats"].items(), key=lambda x: -x[1]):
            print(f"  repeat {lint}: {n} in 30 d")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
