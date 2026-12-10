"""Per-machine settings: `~/.devstack.json` (or $DEVSTACK_CONFIG) over portable defaults."""
import json
import os
from pathlib import Path

HOME = Path.home()
DEFAULTS = {
    "memory_dir": str(HOME / ".claude-shared-memory"),        # shared memory: INDEX.md, lints, facts
    "skills_dir": str(HOME / ".claude-shared-skills"),        # the skill stack (core/, modules/)
    "harness_skill_dirs": [str(HOME / ".claude" / "skills")],  # where each harness looks for skills
    "account_dirs": [str(HOME / ".claude")],                  # Claude config dirs whose projects/*/memory/MEMORY.md copy INDEX.md
    "commit_schedule": str(HOME / ".commit_schedule"),        # commit-queue module (queue.py, timer.py, plan.json)
    "push_schedule": str(HOME / ".push_schedule"),            # push scheduler (branches.json)
    "lint_logs": [],                                          # files memlint prune counts lint citations in
    "events_log": str(HOME / ".devstack" / "events.jsonl"),
    "learn_log": str(HOME / ".devstack" / "learning.jsonl"),    # incidents, lint decisions, hits, job timing (never rotated)
    "slots_dir": str(HOME / ".devstack" / "locks"),
    "tasks": "",                                              # default tasks.json for `loop.py status`
    "disks": [HOME.anchor or "/"],
    "disk_low_gb": 5.0,
    "tools_dir": str(Path(__file__).resolve().parent),           # path the hooks call (a stable link is fine)
    "agent_env_markers": ["CLAUDECODE", "CLAUDE_CODE_", "T3CODE_", "CODEX_", "GEMINI_CLI", "ANTIGRAVITY",
                          "CURSOR_AGENT", "DEVSTACK_AGENT"],   # env names (prefixes) that mark an agent shell
    "stop_nudges": 8,                                         # times per session the Stop hook sends it back to work (0: off)
    "resume_idle_min": 30,                                    # resume.py: a session idle this long with work left is due
    "resume_cmd": [],                                         # resume.py run: argv with {session} {prompt} {cwd} {account}; empty: check only
    "resume_env": {},                                         # resume.py run: extra env vars, same fields (e.g. the account's config dir)
    "resume_max_per_day": 6,                                  # resume.py run: launches in any 24 h, across all sessions
    "block_hand_pushes": False,                              # deny every hand `git push`/new remote, any repo
    "guard_skip": [],                                         # queued repos that get no git hooks
    "instruction_files": [str(HOME / ".claude" / "CLAUDE.md")],  # global instruction files that get the ALWAYS.md block
    "modules": [],                                            # optional skill modules installed (modules/<name>)
    "services": {},                                           # name -> {start: argv, cwd, lock [+ marker] | every_min}
    "agents": {},                                             # name -> {roles: [best first], channel}
    "away_powers": [],
    "budgets": {},                                            # usage.py: resource -> {limit, per: 5h|7d, warn: 0.8}; warns only                                        # owner decisions an agent may take while the owner is away
}


def config_path():
    return Path(os.environ.get("DEVSTACK_CONFIG", HOME / ".devstack.json"))


def load(path=None):
    path = Path(path) if path else config_path()
    cfg = dict(DEFAULTS)
    if path.exists():
        mine = json.loads(path.read_text(encoding="utf-8"))
        unknown = sorted(set(mine) - set(DEFAULTS))
        if unknown:
            raise ValueError(f"{path}: unknown keys {unknown}; known: {sorted(DEFAULTS)}")
        cfg.update(mine)
    return cfg


CFG = load()
