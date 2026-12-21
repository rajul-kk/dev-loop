"""Owner attention across discovered projects; only the singleton tick sends notifications.

CLI: python inbox.py [--grouped] [--json]
"""

import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))  # the core tools

import eventlog
import flags
import handoffs
import loop
import resume
import stackconfig
import taskgraph
import usage
from stackconfig import CFG

owner_tasks = loop.owner_tasks
questions = loop.handoff_questions


def _opted_paths(now, graphs=None):
    """Opted-in projects' tasks.json among `graphs` (default: every project resume.py finds)."""
    try:
        found = resume.graphs(now) if graphs is None else graphs
        return sorted({Path(p).resolve() for p in found if stackconfig.ext_project(Path(p).parent)}), None
    except Exception as exc:  # noqa: BLE001
        return [], f"Project discovery: {type(exc).__name__}"


def _budget_alerts(now):
    rows = []
    if CFG["budgets"] != {}:
        for name, used, limit, per, level in usage.report(now):
            if level != "ok":
                rows.append((f"budget:{name}:{level}", f"{level.upper()}: {name} {used:g} of {limit:g} in {per}", level))
    return rows


def items(now):
    """Return visible alerts and prefixes whose source was unavailable, not resolved."""
    paths, disc_err = _opted_paths(now)
    out, unknown = {}, []
    if disc_err:
        unknown.extend(("task:", "question:"))
        out["error:projects"] = disc_err
    core_out, _, core_unknown = loop.core_inbox_items(paths, now, pending_fn=handoffs.pending)
    out.update(core_out)
    unknown.extend(core_unknown)
    try:
        for key, text, _ in _budget_alerts(now):
            out[key] = text
    except Exception as exc:  # noqa: BLE001
        unknown.append("budget:")
        out["error:budgets"] = f"Budgets: {type(exc).__name__}"
    return out, tuple(unknown)


def structured(now=None, graphs=None):
    """Unified owner inbox grouped by approvals, decisions, blockers, budgets, flags and errors."""
    now = now or datetime.now()
    paths, disc_err = _opted_paths(now, graphs)
    _, buckets, _ = loop.core_inbox_items(paths, now, pending_fn=handoffs.pending)
    extra = loop.core_blockers(paths, now)
    groups = {
        "scope": f"orchestration-ext ({len(paths)} projects)",
        "approvals": buckets["approvals"],
        "decisions": buckets["decisions"],
        "blockers": buckets["blockers"] + extra["blockers"],
        "budgets": [],
        "flags": extra["flags"],
        "errors": ([{"id": "error:projects", "kind": "error", "text": disc_err, "source": "projects"}] if disc_err else [])
                  + buckets["errors"] + extra["errors"],
    }
    try:
        for key, text, level in _budget_alerts(now):
            groups["budgets"].append({"id": key, "kind": f"budget_{level}", "text": text, "source": "usage"})
    except Exception as exc:  # noqa: BLE001
        groups["errors"].append({"id": "error:budgets", "kind": "error", "text": f"Budgets: {type(exc).__name__}", "source": "usage"})
    return groups


def quiet(now):
    hours = CFG["quiet_hours"]
    if hours == []:
        return False
    if (
        not isinstance(hours, list)
        or len(hours) != 2
        or not all(isinstance(h, str) and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", h) for h in hours)
        or hours[0] == hours[1]
    ):
        raise ValueError('quiet_hours: expected two different local times ["22:00", "08:00"]')
    start, end = hours
    t = now.strftime("%H:%M")
    return start <= t < end if start < end else t >= start or t < end


def notify(now):
    """Under tick.lock, retry undelivered alerts and forget resolved ones."""
    argv = CFG["notify"]
    if not isinstance(argv, list) or not argv or not all(isinstance(a, str) and a.strip() for a in argv):
        raise ValueError("notify: expected a command argv")
    path = Path(eventlog.LOG).with_name("notified.json")
    try:
        previous = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(previous, list) or not all(isinstance(key, str) for key in previous):
            raise ValueError
    except (FileNotFoundError, ValueError):
        previous = []
    current, unknown = items(now)
    sent = {key for key in previous if key in current or key.startswith(unknown)}
    if sorted(sent) != previous:
        taskgraph.write_atomic(path, json.dumps(sorted(sent)))
    fresh = [text for key, text in current.items() if key not in sent]
    if fresh and flags.get("quiet", now=now):    # alerts off: mark them sent, so turning alerts on sends no backlog
        taskgraph.write_atomic(path, json.dumps(sorted(sent.union(current))))
    elif not quiet(now) and fresh:
        subprocess.run(
            argv,
            input="\n".join(fresh) + "\n",
            encoding="utf-8",
            timeout=15,
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        taskgraph.write_atomic(path, json.dumps(sorted(sent.union(current))))


def _format_grouped(groups):
    lines = [f"Scope: {groups['scope']}"]
    for key in ("approvals", "decisions", "blockers", "budgets", "flags", "errors"):
        items_list = groups[key]
        if not items_list:
            continue
        lines.append(f"{key} ({len(items_list)}):")
        for entry in items_list:
            lines.append(f"  - [{entry['kind']}] {entry['text']}")
    return "\n".join(lines) if len(lines) > 1 else f"Inbox empty ({groups['scope']})"


def main(argv):
    if argv in ([], ["--json"]):
        rows, _ = items(datetime.now())
        print(json.dumps(rows, indent=1) if argv else "\n".join(rows.values()) or "Inbox empty")
    elif argv in (["--grouped"], ["--grouped", "--json"], ["--json", "--grouped"]):
        groups = structured(datetime.now())
        print(json.dumps(groups, indent=1, allow_nan=False) if "--json" in argv else _format_grouped(groups))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
