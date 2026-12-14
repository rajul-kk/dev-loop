"""Owner flags: a named state with a scope, a reason and an optional expiry, read by hooks and tools (README.md).

CLI: python flags.py list | set <name> [--scope all|project:<absolute-folder>|agent:<id, name or session> | --here] [--for 30m|8h|2d] [reason]
                    | clear <name> [--scope ... | --here]     (--here: the project whose tasks.json is above the cwd)
                    | can <power> [--scope ...]               (exit 0 and the decisions.md tag if the owner is away, for all or the cwd's project, and granted it)
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

import eventlog
import stackconfig
import taskgraph
from stackconfig import CFG

UNITS = {"m": "minutes", "h": "hours", "d": "days"}


def path():
    return Path(eventlog.LOG).with_name("flags.json")


def project_scope(tasks_json):
    """The scope that names the project a tasks.json belongs to."""
    return "project:" + Path(os.path.normcase(Path(tasks_json).resolve().parent)).as_posix()


def pause_scopes(path):
    # Legacy short pauses remain restrictive; never extend an old away grant to a namesake.
    return ("all", project_scope(path), "project:" + Path(path).resolve().parent.name)


def _load():
    try:
        doc = json.loads(path().read_text(encoding="utf-8"))
        if not isinstance(doc, dict):
            raise ValueError
        for key, f in doc.items():
            if not isinstance(f, dict) or not all(isinstance(f.get(k), str) for k in ("name", "scope", "reason", "t")):
                raise ValueError
            if key != f"{f['name']}|{scope(f['scope'])}" or not f["name"]:
                raise ValueError
            for stamp in ([f["t"]] if f["until"] is None else [f["t"], f["until"]]):
                if datetime.fromisoformat(stamp).isoformat(timespec="seconds") != stamp or len(stamp) != 19:
                    raise ValueError
        return doc
    except FileNotFoundError:
        return {}
    except (ValueError, TypeError, KeyError, OSError, argparse.ArgumentTypeError):  # a damaged file still means the owner may have paused
        return {"pause|all": {"name": "pause", "scope": "all", "reason": f"{path().name} unreadable", "t": "?",
                              "until": None}}


def active(now=None):
    """Live flags, oldest first; an expired one is left out (and dropped at the next write)."""
    now = (now or datetime.now()).isoformat(timespec="seconds")
    return [f for f in _load().values() if not f.get("until") or f["until"] > now]


def get(name, scopes=("all",), now=None, agent=None):
    """The first live flag `name` for any of `scopes`, or an `agent:<x>` one naming `agent`'s id or either part."""
    ids = {agent, *agent.split(":")} if agent else set()
    return next((f for f in active(now) if f["name"] == name and (
        f["scope"] in scopes or f["scope"].startswith("agent:") and f["scope"][6:] in ids)), None)


def _write(change, recover=False):
    path().parent.mkdir(parents=True, exist_ok=True)
    with taskgraph.locked(path()):
        live = {f"{f['name']}|{f['scope']}": f for f in active()}
        if any(f["t"] == "?" for f in live.values()) and not recover:
            raise SystemExit("flags.json unreadable; repair it or explicitly clear pause all")
        change(live)
        taskgraph.write_atomic(path(), json.dumps(live, indent=1))


def set_flag(name, reason, scope="all", hours=None, now=None):
    now = now or datetime.now()
    f = {"name": name, "scope": scope, "reason": reason, "t": now.isoformat(timespec="seconds"),
         "until": (now + timedelta(hours=hours)).isoformat(timespec="seconds") if hours else None}
    _write(lambda live: live.update({f"{name}|{scope}": f}))
    eventlog.emit("owner", "set", flag=name, scope=scope, reason=reason, until=f["until"])
    return f


def clear(name, scope="all"):
    _write(lambda live: live.pop(f"{name}|{scope}", None), recover=(name, scope) == ("pause", "all"))
    eventlog.emit("owner", "cleared", flag=name, scope=scope)


def powers():
    """The owner decisions granted while away (`away_powers` in config); a malformed entry raises ValueError."""
    p = CFG["away_powers"]
    if not isinstance(p, list) or not all(isinstance(x, str) and x and x == x.strip() for x in p):
        raise ValueError('away_powers: must be a list of power names, e.g. ["resend-review"]')
    return p


def can(power, scopes=("all",), now=None):
    """The live `away` flag when the owner granted `power` for their absence in an opted-in project, else None."""
    if not stackconfig.ext_on():
        return None
    f = get("away", scopes, now)
    return f if f and power in powers() else None


def hours(text):
    """'30m', '8h' or '2d' as hours."""
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([mhd])", text or "")
    if not m or float(m.group(1)) <= 0:
        raise argparse.ArgumentTypeError(f"duration like 30m, 8h or 2d, not {text!r}")
    return timedelta(**{UNITS[m.group(2)]: float(m.group(1))}).total_seconds() / 3600


def scope(text):
    if text.startswith("project:") and Path(text[8:]).is_absolute():
        return project_scope(Path(text[8:]) / "tasks.json")
    if not re.fullmatch(r"all|(?:project|agent):\S+", text):
        raise argparse.ArgumentTypeError(f"scope is all, project:<absolute-folder> or agent:<name>, not {text!r}")
    return text


def describe(f):
    return f"{f['name']} ({f['scope']}) set {f['t']}{' until ' + f['until'] if f['until'] else ''}: {f['reason']}"


def main(argv):
    ap = argparse.ArgumentParser(prog="flags.py", description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["list", "set", "clear", "can"])
    ap.add_argument("name", nargs="?")
    ap.add_argument("reason", nargs="*")
    where = ap.add_mutually_exclusive_group()
    where.add_argument("--scope", type=scope)
    where.add_argument("--here", action="store_true")
    ap.add_argument("--for", dest="hours", type=hours)
    a = ap.parse_intermixed_args(argv)
    if a.here:
        import hooks
        if not (tasks := hooks.project_tasks(os.getcwd(), default=False)):
            ap.error("--here: no tasks.json above this folder")
        a.scope = project_scope(tasks)
    a.scope = a.scope or "all"
    if a.cmd == "set" and a.name == "away" and a.scope.startswith("agent:"):
        ap.error("away is for all or a project: an agent has no owner questions of its own")
    if a.cmd == "set" and a.name == "away" and not (stackconfig.ext_tools() and (
            a.scope == "all" or stackconfig.ext_project(a.scope[8:]))):
        ap.error('away needs the orchestration-ext extension and the project in "orchestration" in ~/.devstack.json')
    if a.cmd == "set" and a.scope.startswith("project:") and not Path(a.scope[8:]).is_absolute():
        ap.error("use --here or project:<absolute folder> to target one project")
    if a.cmd == "list":
        print("\n".join(map(describe, active())) or "no flags set")
    elif not a.name or a.cmd in ("clear", "can") and (a.reason or a.hours):
        ap.error(f"{a.cmd} takes one name" + (" and no reason or --for" if a.cmd != "set" else ""))
    elif a.cmd == "can":
        import hooks
        scopes = {"all"}
        if t := hooks.project_tasks(os.getcwd(), default=False):
            scopes.add(project_scope(t))
        if a.scope not in scopes:
            ap.error("can only checks the current project or all")
        try:
            f = can(a.name, tuple(scopes))
        except ValueError as e:
            raise SystemExit(str(e)) from None
        if not f:
            raise SystemExit(f"no: {a.name} is the owner's to decide (not away, or not in away_powers)")
        print(f"yes; tag the decisions.md row: away:{a.name} (owner away since {f['t']}, {f['scope']})")
    elif a.cmd == "set":
        print(describe(set_flag(a.name, " ".join(a.reason) or "no reason given", a.scope, a.hours)))
    else:
        clear(a.name, a.scope)
        print(f"cleared {a.name} ({a.scope})")


if __name__ == "__main__":
    main(sys.argv[1:])
