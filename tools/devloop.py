"""One command for the loop tools.

CLI: python devloop.py status [--tasks <tasks.json>] [--json]
                     | pause [--scope all|project:<name>|agent:<x>] [--for 8h] [reason] | unpause [--scope ...]
                     | away [--scope ...] [--for 3d] [reason] | back [--scope ...]   (away_powers: flags.py can)
                     | flags list | set <name> ... | clear <name> ...   (flags.py)
                     | tick                      (start dead daemons, run due periodic services: services.py)
                     | ps [--json]               (one table: sessions, claims, agents, handoffs, jobs, services: ps.py)
                     | usage list | add <resource> [amount [note]]   (runs per agent or resource against budgets: usage.py)
                     | <taskgraph verb> [args]   (plan, next, claim, done, ...; on the tasks.json above the cwd)
                     | <tool> [args]             (tools: agents, handoffs, services, install, skills, sessions, events, learn, slots, queue,
                                                  launch, receipts)
"""
import importlib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import flags  # noqa: E402
import hooks  # noqa: E402

TOOLS = {"ps": "ps", "flags": "flags", "agents": "agents", "handoffs": "handoffs", "services": "services", "install": "install", "skills": "skillcheck", "sessions": "resume", "events": "eventlog", "learn": "learn",
         "slots": "slots", "queue": "dispatch", "launch": "launch", "receipts": "receipts", "usage": "usage"}
TASK_VERBS = {"next", "blocked", "check", "claims", "plan", "claim", "renew", "release", "done", "drop", "start",
              "ambitions", "ambition", "retire", "serve", "goals"}


def main(argv):
    cmd, args = (argv[0], argv[1:]) if argv else ("status", [])
    if cmd == "status":
        importlib.import_module("loop").main(["status", *args])
    elif cmd in ("pause", "unpause", "away", "back"):
        flags.main(["set" if cmd in ("pause", "away") else "clear", "away" if cmd in ("away", "back") else "pause", *args])
    elif cmd == "tick":
        importlib.import_module("services").main(["tick", *args])
    elif cmd in TASK_VERBS:
        path = hooks.project_tasks(os.getcwd())
        if path is None:
            raise SystemExit('no tasks.json above this folder and none set as "tasks" in ~/.devstack.json')
        importlib.import_module("taskgraph").main([str(path), cmd, *args])
    elif cmd in TOOLS:
        mod = importlib.import_module(TOOLS[cmd])
        return mod.main() if cmd == "skills" else mod.main(args)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
