"""Agent registry: who can take which role, how to reach them, and who is out of service until when (README.md).

CLI: python agents.py list | for <role> | down <name> [--for 5h] [reason] | up <name>
"""
import argparse
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

import eventlog
import flags
import taskgraph
import stackconfig
from stackconfig import CFG

FIELDS = {"roles": list, "channel": str}
DOWN_H = 5      # a quota window is usually hours; an error that names its reset time wins via --for


def registry(cfg=CFG):
    """{name: entry} from the config, each entry checked; a bad one raises ValueError naming it."""
    if not isinstance(cfg["agents"], dict):
        raise ValueError('agents: must be {"<name>": {"roles": [...], "channel": "..."}}')
    out = {}
    for name, e in cfg["agents"].items():
        if not re.fullmatch(r"\w[\w.-]*", name):
            raise ValueError(f"agents: {name!r} is not a name (letters, digits, _ . -)")
        bad = [k for k, v in e.items() if k not in FIELDS or not isinstance(v, FIELDS[k])] if isinstance(e, dict) else [e]
        if bad or not e.get("roles") or not all(isinstance(r, str) and r and r == r.strip() for r in e["roles"]):
            raise ValueError(f"agents.{name}: needs roles (names without spaces at either end); known fields {sorted(FIELDS)}; bad: {bad}")
        out[name] = {"channel": "", **e}
    return out


def _state_path():
    return Path(eventlog.LOG).with_name("agents-state.json")


def downs(now=None):
    """{name: {until, reason}} for agents out of service now; one whose `until` has passed is back in service."""
    try:
        doc = json.loads(_state_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    now = (now or datetime.now()).isoformat(timespec="seconds")
    return {n: d for n, d in doc.items() if d["until"] > now}


def _write(change):
    _state_path().parent.mkdir(parents=True, exist_ok=True)
    with taskgraph.locked(_state_path()):
        doc = downs()
        change(doc)
        taskgraph.write_atomic(_state_path(), json.dumps(doc, indent=1))


def down(name, reason, hours=DOWN_H, now=None):
    """Take `name` out of service for `hours` (a quota error, a provider failing every turn)."""
    if name not in registry():
        raise SystemExit(f"no agent {name} in the registry (devloop.py agents list)")
    until = ((now or datetime.now()) + timedelta(hours=hours)).isoformat(timespec="seconds")
    _write(lambda doc: doc.update({name: {"until": until, "reason": reason}}))
    eventlog.emit("agents", "down", name=name, until=until, reason=reason[:200])


def up(name):
    """Put `name` back in service before its time runs out."""
    if name not in downs():
        raise SystemExit(f"{name} is not down (devloop.py agents list)")
    _write(lambda doc: doc.pop(name, None))
    eventlog.emit("agents", "up", name=name)


def for_role(role, cfg=CFG, now=None):
    """Agents in service that can take `role`, those listing it earlier in their roles first, then config order."""
    if role == "triage" and not stackconfig.loop_steps(cfg)["triage"]:
        return []
    reg, out = registry(cfg), downs(now)
    return sorted((n for n, e in reg.items() if role in e["roles"] and n not in out and not flags.get("pause", ("all",), now, n)),
                  key=lambda n: reg[n]["roles"].index(role))


def main(argv):
    try:
        run(argv)
    except ValueError as e:
        raise SystemExit(str(e))


def run(argv):
    """The CLI commands."""
    cmd, rest = (argv[0], argv[1:]) if argv else ("list", [])
    if cmd == "for" and rest == ["triage"] and not stackconfig.loop_steps()["triage"]:
        print("triage is off in the owner's loop (\"loop\" in the config): no first-pass triage")
    elif cmd == "for" and len(rest) == 1:
        out = downs()
        print("\n".join(for_role(rest[0])) or f"no agent in service takes {rest[0]}")
        for n in (n for n, e in registry().items() if rest[0] in e["roles"]):
            if n in out:
                print(f"({n} down until {out[n]['until']}: {out[n]['reason']})")
            elif p := flags.get("pause", ("all",), agent=n):
                print(f"({n} paused: {flags.describe(p)})")
    elif cmd == "list" and not rest:
        out = downs()
        for n, e in registry().items():
            gone = f" | DOWN until {out[n]['until']}: {out[n]['reason']}" if n in out else ""
            print(f"{n}: {', '.join(e['roles'])} | {e['channel'] or 'no channel'}{gone}")
        if not CFG["agents"]:
            print('no agents: add "agents" to ~/.devstack.json (tools/README.md, agents.py)')
    elif cmd == "down":
        p = argparse.ArgumentParser(prog="agents.py down")
        p.add_argument("name")
        p.add_argument("--for", dest="hours", type=flags.hours, default=DOWN_H, help="30m, 5h, 1d")
        p.add_argument("reason", nargs="*")
        a = p.parse_intermixed_args(rest)
        down(a.name, " ".join(a.reason) or "out of service", a.hours)
    elif cmd == "up" and len(rest) == 1:
        up(rest[0])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
