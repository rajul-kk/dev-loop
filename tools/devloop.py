"""One command for the loop tools.

CLI: python devloop.py status [--tasks <tasks.json>] [--json]
                     | pause [reason] | unpause
                     | <taskgraph verb> [args]   (plan, next, claim, done, ...; on the tasks.json above the cwd)
                     | <tool> [args]             (tools: install, skills, sessions, events, learn, slots, queue,
                                                  launch, receipts)
"""
import importlib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eventlog  # noqa: E402
import hooks  # noqa: E402

TOOLS = {"install": "install", "skills": "skillcheck", "sessions": "resume", "events": "eventlog", "learn": "learn",
         "slots": "slots", "queue": "dispatch", "launch": "launch", "receipts": "receipts"}
TASK_VERBS = {"next", "blocked", "check", "claims", "plan", "claim", "renew", "release", "done", "drop", "start",
              "ambitions", "ambition", "retire", "serve", "goals"}


def main(argv):
    cmd, args = (argv[0], argv[1:]) if argv else ("status", [])
    if cmd == "status":
        importlib.import_module("loop").main(["status", *args])
    elif cmd in ("pause", "unpause") and ({"-h", "--help"} & set(args) or cmd == "unpause" and args):
        raise SystemExit(__doc__)
    elif cmd == "pause":
        eventlog.set_paused(" ".join(args) or "no reason given")
        print("paused: sessions may stop, resume.py launches nothing; running jobs carry on. Undo: devloop.py unpause")
    elif cmd == "unpause":
        eventlog.set_paused(None)
        print("unpaused")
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
