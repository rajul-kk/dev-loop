"""Owner attention across discovered projects; only the singleton tick sends notifications.

CLI: python inbox.py [--json]
"""

import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))  # the core tools

import eventlog
import handoffs
import resume
import stackconfig
import taskgraph
import usage
from stackconfig import CFG


def owner_tasks(path):
    tasks = taskgraph.load(path)
    return {
        f"task:{path}:{tid}": f"{path.parent}: {tid}: {tasks[tid].get('what', '')}"
        for tid in taskgraph.ready(tasks)
        if tasks[tid].get("owner") == "student"
    }


def questions(path):
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return {}
    return {
        f"question:{path}:{q}": f"{path.parent}: {q}"
        for line in lines
        if line.startswith("Owner: ") and (q := line[7:].strip())
    }


def items(now):
    """Return visible alerts and prefixes whose source was unavailable, not resolved."""
    out, unknown = {}, []
    try:
        paths = {Path(p).resolve() for p in resume.graphs(now) if stackconfig.ext_project(Path(p).parent)}
    except Exception as exc:  # noqa: BLE001
        paths = set()
        unknown.extend(("task:", "question:"))
        out["error:projects"] = f"Project discovery: {type(exc).__name__}"
    for graph in sorted(paths):
        for path, kind, read in ((graph, "task", owner_tasks), (graph.with_name("handoff.md"), "question", questions)):
            try:
                out.update(read(path))
            except Exception as exc:  # noqa: BLE001
                unknown.append(f"{kind}:{path}:")
                out[f"error:{path}"] = f"{path}: {type(exc).__name__}"
    try:
        for hid, state in handoffs.pending(now).items():
            if state == "expired":
                out[f"expired:{hid}"] = f"Expired handoff: {hid}"
    except Exception as exc:  # noqa: BLE001
        unknown.append("expired:")
        out["error:handoffs"] = f"Handoffs: {type(exc).__name__}"
    try:
        if CFG["budgets"] != {}:
            for name, used, limit, per, level in usage.report(now):
                if level != "ok":
                    out[f"budget:{name}:{level}"] = f"{level.upper()}: {name} {used:g} of {limit:g} in {per}"
    except Exception as exc:  # noqa: BLE001
        unknown.append("budget:")
        out["error:budgets"] = f"Budgets: {type(exc).__name__}"
    return out, tuple(unknown)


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
    if not quiet(now) and fresh:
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


def main(argv):
    if argv not in ([], ["--json"]):
        raise SystemExit(__doc__)
    rows, _ = items(datetime.now())
    print(json.dumps(rows, indent=1) if argv else "\n".join(rows.values()) or "Inbox empty")


if __name__ == "__main__":
    main(sys.argv[1:])
