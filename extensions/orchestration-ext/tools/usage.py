"""Usage ledger and budgets: runs or units used per resource, against the owner's budgets, warned early (README.md).

CLI: python usage.py list | add <resource> [amount [note]]
"""
import json
import math
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))  # the core tools

import eventlog
import flags
import taskgraph
from stackconfig import CFG

WARN = 0.8
EPS = 1e-9   # relative: ten 0.1 h must meet a limit of 1
LOOSE_H = 24   # the window `list` shows for a resource with no budget


def path():
    return Path(eventlog.LOG).with_name("usage.jsonl")


def add(resource, amount=1, note="", now=None, *, attempt=None):
    """Append one use; the ledger is never rotated, so a budget's window always has its whole history."""
    if not re.fullmatch(r"\w[\w.-]*", resource) or not (amount > 0 and math.isfinite(amount)):
        raise SystemExit(f"usage add: a resource name (letters, digits, _ . -) and an amount above 0, not {resource!r} {amount!r}")
    rec = {"t": (now or datetime.now()).isoformat(timespec="seconds"), "resource": resource, "amount": amount, "note": note}
    if attempt is not None:
        rec["attempt"] = attempt
    path().parent.mkdir(parents=True, exist_ok=True)
    with taskgraph.locked(path()), open(path(), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec) + "\n")


def records():
    try:
        lines = path().read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    rows = [json.loads(ln) for ln in lines if ln.strip()]
    if not any("attempt" in r for r in rows):
        return rows
    # A journal append is committed only by the matching atomic handoff write.
    import handoffs
    doc = handoffs.load()
    return [r for r in rows if "attempt" not in r or doc.get(r["note"], {}).get("attempt") == r["attempt"]]


def used(resource, hours, now=None, recs=None):
    """Amount used in the `hours` before `now`."""
    since = ((now or datetime.now()) - timedelta(hours=hours)).isoformat(timespec="seconds")
    return sum(r["amount"] for r in (records() if recs is None else recs) if r["resource"] == resource and r["t"] > since)


def budgets():
    """{resource: (limit, per text, hours, warn)} from `budgets` in the config; a bad entry raises ValueError naming it."""
    b = CFG["budgets"]
    if not isinstance(b, dict):
        raise ValueError('budgets: must be {"<resource>": {"limit": 30, "per": "7d", "warn": 0.8}}')
    out = {}
    for name, e in b.items():
        try:
            assert re.fullmatch(r"\w[\w.-]*", name) and isinstance(e, dict) and set(e) <= {"limit", "per", "warn"}
            limit, warn = e["limit"], e.get("warn", WARN)
            assert all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (limit, warn))
            assert math.isfinite(limit) and limit > 0 and 0 < warn <= 1
            out[name] = (limit, e["per"], flags.hours(e["per"]), warn)
        except (AssertionError, KeyError, TypeError, ValueError, flags.argparse.ArgumentTypeError):
            raise ValueError(f"budgets.{name}: needs limit > 0, per like 5h or 7d, optional warn in (0, 1]; got {e!r}") from None
    return out


def report(now=None):
    """[(resource, used, limit, per, ok|warn|over)] for each budget, by name."""
    recs, out = records(), []
    for name, (limit, per, hours, warn) in sorted(budgets().items()):
        u = used(name, hours, now, recs)
        out.append((name, u, limit, per, "over" if u >= limit * (1 - EPS) else "warn" if u >= warn * limit * (1 - EPS) else "ok"))
    return out


def warnings(now=None):
    """Status lines for budgets at or past their warning."""
    return [f"{n} {u:g} of {lim:g} in {per} ({round(100 * u / lim)}%)" + (" OVER" if lvl == "over" else "")
            for n, u, lim, per, lvl in report(now) if lvl != "ok"]


def main(argv):
    cmd, rest = (argv[0], argv[1:]) if argv else ("list", [])
    try:
        if cmd == "list" and not rest:
            rows = report()
            for n, u, lim, per, lvl in rows:
                print(f"{n}: {u:g} of {lim:g} in {per}" + {"ok": "", "warn": " WARN", "over": " OVER"}[lvl])
            loose = sorted({r["resource"] for r in records()} - {r[0] for r in rows})
            for n in loose:
                print(f"{n}: {used(n, LOOSE_H):g} in the last {LOOSE_H // 24}d (no budget)")
            if not rows and not loose:
                print("no usage recorded and no budgets set")
        elif cmd == "add" and rest:
            add(rest[0], float(rest[1]) if len(rest) > 1 else 1, " ".join(rest[2:]))
        else:
            raise SystemExit(__doc__)
    except ValueError as e:
        raise SystemExit(str(e)) from None


if __name__ == "__main__":
    main(sys.argv[1:])
