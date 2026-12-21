"""One command for the loop tools.

CLI: python devloop.py status [--tasks <tasks.json>] [--json]
                     | pause [--here | --scope all|project:<absolute-folder>|agent:<x>] [--for 8h] [reason] | unpause [--scope ...]
                     | away [--here | --scope project:<absolute-folder>] [--for 3d] [reason] | back [--scope ...]   (orchestration-ext)
                     | flags list | set <name> ... | clear <name> ...   (flags.py)
                     | tick                      (start dead daemons, run due periodic services: services.py)
                     | inbox [--grouped] [--json] | ps [--json] | usage ... | releases ...   (orchestration-ext extension: its SKILL.md)
                     | bench <name> [--against REF]  (is the working tree faster than a commit, with nothing worse: bench.py)
                     | quality REPO REF PROFILE OUTPUT  (advisory comparison of trusted pytest snapshots: quality.py)
                     | <taskgraph verb> [args]   (plan, next, claim, done, ...; on the tasks.json above the cwd)
                     | <tool> [args]             (tools: agents, handoffs, services, install, skills, sessions, events, learn, slots, queue,
                                                  launch, receipts, brief, onboard, detect, dashboard, mcp)
"""
import importlib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import flags  # noqa: E402
import hooks  # noqa: E402
import stackconfig

TOOLS = {name: name for name in ("quality", "bench", "flags", "agents", "handoffs", "services", "install", "learn", "slots", "launch",
                                 "receipts", "brief", "onboard", "dashboard")}
EXT_TOOLS = ("inbox", "ps", "usage", "releases")  # the orchestration-ext extension; releases is machine-wide
TOOLS.update(skills="skillcheck", sessions="resume", events="eventlog", queue="dispatch", mcp="mcp_server")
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
    elif cmd in EXT_TOOLS:
        if not stackconfig.ext_tools():
            raise SystemExit(f"{cmd} is in the orchestration-ext extension, not installed here (install.py --modules)")
        if cmd != "releases" and not stackconfig.CFG["orchestration"]:
            raise SystemExit(f'{cmd}: no project is listed in "orchestration" in ~/.devstack.json')
        return importlib.import_module(cmd).main(args)
    elif cmd == "detect":
        return importlib.import_module("onboard").main(["detect", *args])
    elif cmd in TOOLS:
        mod = importlib.import_module(TOOLS[cmd])
        return mod.main() if cmd == "skills" else mod.main(args)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
