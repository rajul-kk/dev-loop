"""Per-machine settings: `~/.devstack.json` (or $DEVSTACK_CONFIG) over portable defaults."""
import json
import os
import sys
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
    "session_adapter": "",                                   # optional absolute path to session discovery functions
    "resume_cmd": [],                                         # resume.py run: argv with {session} {prompt} {cwd} {account}; empty: check only
    "resume_env": {},                                         # resume.py run: extra env vars, same fields (e.g. the account's config dir)
    "resume_max_per_day": 6,                                  # resume.py run: launches in any 24 h, across all sessions
    "block_hand_pushes": False,                              # deny every hand `git push`/new remote, any repo
    "guard_skip": [],                                         # queued repos that get no git hooks
    "instruction_files": [str(HOME / ".claude" / "CLAUDE.md")],  # global instruction files that get the ALWAYS.md block
    "modules": [],                                            # optional skill modules installed (modules/<name>)
    "services": {},                                           # name -> {start: argv, cwd, lock [+ marker] | every_min}
    "agents": {},                                             # name -> {roles: [best first], channel}
    "away_powers": [],                                        # owner decisions an agent may take while the owner is away
    "notify": [],
    "quiet_hours": [],
    "budgets": {},                                            # usage.py: resource -> {limit, per: 5h|7d, warn: 0.8}; warns only
    "orchestration": [],                                      # project folders opted in to the orchestration-ext extension
    "autonomy": "",                                           # optional preset label: "", supervised, balanced, autonomous
    "resources": {},                                          # optional slots/RAM limits: os_reserve_gb, margin_gb, medium_min_free_gb, limits
    "loop": {},                                               # owner's loop: {preset?, step: value}; empty: the full loop
}
EXT = "orchestration-ext"
LOOP_STEPS = {"lints": True, "speed": True, "review": "panel", "triage": True, "untangle": True, "learn": True, "docs": True,
              "last_review": True, "tests": True}
LOOP_PRESETS = {"full": {}, "no-triage": {"triage": False}}
REVIEW_MODES = ("panel", "self", "off")    # panel: mine plus a second model (or the solo pass); self: mine only


def config_path():
    return Path(os.environ.get("DEVSTACK_CONFIG", HOME / ".devstack.json"))


def load(path=None):
    path = Path(path) if path else config_path()
    cfg = dict(DEFAULTS)
    here = Path(__file__).resolve().parent
    if here.parent.name == "versions" and (here / "tested.json").is_file():
        cfg["tools_dir"] = str(here.parent.parent / "bin")
    elif (here.parent / "core").is_dir():    # a clone or plugin copy of the stack, wherever it sits
        cfg["skills_dir"] = str(here.parent)
    if path.exists():
        mine = json.loads(path.read_text(encoding="utf-8"))
        unknown = sorted(set(mine) - set(DEFAULTS))
        if unknown:
            raise ValueError(f"{path}: unknown keys {unknown}; known: {sorted(DEFAULTS)}")
        for key in sorted(set(mine) - {"loop"}):    # loop_steps() runs the full loop on a bad value
            want = type(DEFAULTS[key])
            if type(mine[key]) is not want and not (want is float and type(mine[key]) is int):
                raise ValueError(f"{path}: {key}: expected {want.__name__}, got {mine[key]!r}")
        cfg.update(mine)
    return cfg


CFG = load()


def fill(text, cfg):
    """`text` with its {tools_dir} and {skills_dir} placeholders set from `cfg`."""
    for key in ("tools_dir", "skills_dir"):
        text = text.replace("{" + key + "}", Path(cfg[key]).as_posix())
    return text


def loop_steps(cfg=None, strict=False):
    """Each step's switch from the config's `loop` over the full loop; a bad value gets the full loop unless `strict`."""
    try:
        return _loop_steps(CFG if cfg is None else cfg)
    except ValueError:
        if strict:
            raise
        return dict(LOOP_STEPS)


def _loop_steps(cfg):
    raw = cfg.get("loop", {})
    if not isinstance(raw, dict):
        raise ValueError(f'loop: expected an object such as {{"preset": "no-triage"}}; got {raw!r}')
    raw = dict(raw)
    preset = raw.pop("preset", "full")
    if not isinstance(preset, str) or preset not in LOOP_PRESETS:
        raise ValueError(f"loop.preset: expected one of {', '.join(LOOP_PRESETS)}; got {preset!r}")
    if unknown := sorted(set(raw) - set(LOOP_STEPS)):
        raise ValueError(f"loop: unknown steps {unknown}; known: preset, {', '.join(LOOP_STEPS)}")
    out = {**LOOP_STEPS, **LOOP_PRESETS[preset], **raw}
    for k, v in out.items():
        if (v not in REVIEW_MODES) if k == "review" else not isinstance(v, bool):
            want = "one of " + ", ".join(REVIEW_MODES) if k == "review" else "true or false"
            raise ValueError(f"loop.{k}: expected {want}; got {v!r}")
    return out


def loop_describe(cfg=None):
    """The loop's preset and what it changes, in one line: "full" for the full loop, which a bad value also runs."""
    try:
        steps, raw = loop_steps(cfg, strict=True), (CFG if cfg is None else cfg).get("loop", {})
    except ValueError as exc:
        return f"invalid, so the full loop runs ({exc})"
    if steps == LOOP_STEPS:
        return "full"
    off = [k for k, v in steps.items() if v is False]
    parts = ([f"off: {', '.join(off)}"] if off else []) + ([f"review: {steps['review']}"] if steps["review"] != "panel" else [])
    name = raw.get("preset", "full") + (" with changes" if set(raw) - {"preset"} else "")
    return f"{name} ({'; '.join(parts)})"


def ext_tools():
    """The orchestration extension's tools folder, on sys.path, or None when this machine has not installed it."""
    p = Path(CFG["skills_dir"]) / "extensions" / EXT / "tools"
    if EXT not in CFG["modules"] or not p.is_dir():
        return None
    if str(p) not in sys.path:
        sys.path.append(str(p))
    return p


def ext_project(folder):
    """True when `folder` is inside a project listed under "orchestration" in the config."""
    f = Path(folder).resolve()
    return any(f == (p := Path(o).resolve()) or p in f.parents for o in CFG["orchestration"])


def ext_on(cwd=None):
    """True when the extension is installed and `cwd` (default: the current folder) is in an opted-in project."""
    return ext_tools() is not None and ext_project(cwd or os.getcwd())
