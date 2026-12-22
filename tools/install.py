"""Install the skill stack: link the skills into each harness and add the hooks, with a record for rollback.

    python install.py                 preview (nothing is written)
    python install.py --apply         make the changes and record them
    python install.py --rollback REC  undo one recorded install
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import gitguard
import hooks as hooks_mod
import skillcheck
import stackconfig

HERE = Path(__file__).resolve().parent
PY = Path(sys.executable).as_posix()     # hooks run with the Python that ran the installer, not whatever `python` is
STATE = Path.home() / ".devstack"
PLUGIN = "devloop@dev-loop"
HOOKS = [   # (event, matcher or None, hooks.py name, timeout s)
    ("SessionStart", None, "session", 20),
    ("PreToolUse", "Bash|PowerShell", "bash-guard", 10),
    ("PostToolUse", "Edit|Write", "memory-check", 15),
    ("PostToolUse", "Edit|Write|MultiEdit", "comment-check", 10),
    ("Stop", None, "stop", 15),
    ("PreCompact", None, "pre-compact", 15),
    ("PostToolUseFailure", None, "stuck", 10),
]


def make_link(link, target):
    if os.name == "nt":
        r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, text=True, check=False)
        if r.returncode:
            raise OSError(f"mklink /J {link} failed: {r.stdout}{r.stderr}")
    else:
        os.symlink(target, link, target_is_directory=True)


def remove_link(link):
    """Removes the link only, never the folder it points to."""
    if os.name == "nt" and not Path(link).is_symlink():
        os.rmdir(link)          # a junction: rmdir drops the junction, not its target
    else:
        os.unlink(link)


def skill_plan(cfg, modules):
    root = Path(cfg["skills_dir"])
    want = skillcheck.installed(root, modules)
    steps = []
    for h in map(Path, cfg["harness_skill_dirs"]):
        if not h.parent.exists():
            continue
        if not h.exists():
            steps.append({"do": "mkdir", "path": str(h)})
        for n, src in want.items():
            p = h / n
            if os.path.lexists(p) and p.exists() and skillcheck.same_dir(p, src):
                continue
            if os.path.lexists(p) and (not p.exists() or skillcheck.is_link(p)):
                steps.append({"do": "relink", "path": str(p), "target": str(src), "old": os.path.realpath(p)})
            elif p.exists():
                steps.append({"do": "replace-copy", "path": str(p), "target": str(src)})
            else:
                steps.append({"do": "link", "path": str(p), "target": str(src)})
        if h.exists():
            for p in sorted(h.iterdir()):
                if p.name not in want and os.path.lexists(p) and not p.exists() and \
                        str(root).lower() in os.path.realpath(p).lower():
                    steps.append({"do": "drop-dangling", "path": str(p), "old": os.path.realpath(p)})
            for n, src in skillcheck.available(root).items():
                p = h / n
                if n not in want and skillcheck.is_link(p) and skillcheck.same_dir(p, src):
                    steps.append({"do": "unlink", "path": str(p), "old": os.path.realpath(p)})
    return steps


def hooks_wanted(settings, tools=HERE):
    """settings.json content with the stack's hooks present, or absent when the devloop plugin is enabled there (it
    brings its own); returns (new dict, changed?)."""
    new = json.loads(json.dumps(settings))
    hooks = new.setdefault("hooks", {})
    plugin = new.get("enabledPlugins", {}).get(PLUGIN)
    for event, matcher, name, timeout in HOOKS:
        cmd = " ".join(f'"{a}"' if " " in a else a for a in (PY, (Path(tools) / "hooks.py").as_posix(), name))
        entries = hooks.setdefault(event, [])
        mine = [e for e in entries if any(f"hooks.py {name}" in h.get("command", "").replace('"', '') for h in e.get("hooks", []))]
        entry = {"hooks": [{"type": "command", "command": cmd, "timeout": timeout}]}
        if matcher:
            entry = {"matcher": matcher, **entry}
        if plugin:
            for e in mine:
                e["hooks"] = [h for h in e["hooks"] if f"hooks.py {name}" not in h.get("command", "").replace('"', '')]
            entries[:] = [e for e in entries if e.get("hooks")]
        elif mine:
            entries[entries.index(mine[0])] = entry
        else:
            entries.append(entry)
        if not entries:
            del hooks[event]
    if not hooks and "hooks" not in settings:
        del new["hooks"]
    return new, new != settings


def write_step(path, text, what):
    """A step that writes `text` to `path` (backed up first), or None when the file already holds it."""
    p = Path(path)
    if p.exists() and p.read_text(encoding="utf-8") == text:
        return None
    return {"do": "write", "what": what, "path": str(p), "text": text}


def hook_plan(cfg):
    steps = []
    for acct in map(Path, cfg["account_dirs"]):
        f = acct / "settings.json"
        if not acct.exists():
            continue
        cur = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        new, changed = hooks_wanted(cur, cfg.get("tools_dir", HERE))
        if changed:
            steps.append({"do": "write", "what": "settings", "path": str(f), "text": json.dumps(new, indent=2) + "\n"})
    return steps


def git_hook_text(tools, hook):
    return (f"#!/bin/sh\n# {gitguard.MARK} (written by install.py; edit the tool, not this file)\n"
            f"PY=\"{PY}\"; [ -x \"$PY\" ] || PY=$(command -v python3 || command -v python) || "
            f"{{ echo 'gitguard: no python found, hook not run' >&2; exit 0; }}\n"
            f"exec \"$PY\" \"{(Path(tools) / 'gitguard.py').as_posix()}\" {hook} \"$@\"\n")


def guard_plan(cfg):
    """pre-commit and pre-push in every queued repo except `guard_skip`; a hook that isn't ours is left alone."""
    steps, skip = [], {gitguard.norm(r) for r in cfg.get("guard_skip", [])}
    for repo in hooks_mod.scheduled_repos(Path(cfg["commit_schedule"])):
        if repo in skip or not Path(repo).exists():
            continue
        r = subprocess.run(["git", "-C", repo, "rev-parse", "--git-path", "hooks"], capture_output=True, text=True,
                           check=False)
        if r.returncode:
            continue
        hooks_dir = Path(repo) / r.stdout.strip() if not Path(r.stdout.strip()).is_absolute() else Path(r.stdout.strip())
        for hook in ("pre-commit", "pre-push"):
            f = hooks_dir / hook
            if f.exists() and gitguard.MARK not in f.read_text(encoding="utf-8", errors="replace"):
                print(f"skip {f}: an existing hook that isn't ours (chain gitguard into it by hand)")
                continue
            s = write_step(f, git_hook_text(cfg.get("tools_dir", HERE), hook), "githook")
            if s:
                steps.append(s)
    return steps


BEGIN, END = "<!-- devstack:always-on BEGIN (written by install.py from ALWAYS.md) -->", "<!-- devstack:always-on END -->"


def instructions_plan(cfg, root, modules=()):
    """The always-on rules (ALWAYS.md, plus <m>/ALWAYS.md for each installed module or extension) as a marked block in
    each harness's global instruction file, so harnesses without our hooks or skills still carry the hard rules;
    text outside the block is kept."""
    src = root / "ALWAYS.md"
    if not src.exists():
        return []
    on_disk = skillcheck.available(root)
    parts = [src] + [p for m in modules if m in on_disk and (p := on_disk[m] / "ALWAYS.md").exists()]
    body = stackconfig.fill("\n".join(p.read_text(encoding="utf-8").strip() for p in parts),
                            {"tools_dir": root, "skills_dir": root} | cfg)
    block = f"{BEGIN}\n{body}\n{END}\n"
    steps = []
    for f in map(Path, cfg.get("instruction_files", [])):
        if not f.parent.exists():
            continue
        cur = f.read_text(encoding="utf-8") if f.exists() else ""
        if (BEGIN in cur) != (END in cur):
            raise SystemExit(f"{f}: has only one of the devstack markers; restore or delete the block by hand")
        if BEGIN in cur:
            new = cur[:cur.index(BEGIN)] + block + cur[cur.index(END) + len(END):].lstrip("\n")
        else:
            new = cur.rstrip("\n") + ("\n\n" if cur.strip() else "") + block
        s = write_step(f, new, "instructions")
        if s:
            steps.append(s)
    return steps


def lints_plan(cfg, root):
    """The starter lints (`lints/`) copied into a memory folder that has no `INDEX.md` yet."""
    memory = Path(cfg["memory_dir"])
    if (memory / "INDEX.md").exists():
        return []
    return [{"do": "write", "what": "lints", "path": str(memory / f.name), "text": f.read_text(encoding="utf-8")}
            for f in sorted((root / "lints").glob("*.md"))]


def setup_steps(steps, cfg, cfg_file, root):
    """The config and LOCAL.md steps as ordinary recorded writes, so rollback undoes them too."""
    out = []
    for s in steps:
        if s["do"] == "config":
            mine = json.loads(cfg_file.read_text(encoding="utf-8")) if cfg_file.exists() else dict(cfg)
            mine["modules"] = s["modules"]
            s = {"do": "write", "what": "config", "path": s["path"], "text": json.dumps(mine, indent=1) + "\n"}
        elif s["do"] == "local":
            s = {"do": "write", "what": "local", "path": s["path"],
                 "text": (root / "LOCAL.example.md").read_text(encoding="utf-8")}
        out.append(s)
    return out


def apply(steps, backup, done=None):
    """Do the steps, adding each finished one to `done`, so a caller can record a run that fails midway."""
    done = [] if done is None else done
    for s in steps:
        p = Path(s["path"])
        if s["do"] == "mkdir":
            p.mkdir()
        elif s["do"] in ("link", "relink", "replace-copy"):
            if s["do"] == "relink":
                remove_link(p)
            elif s["do"] == "replace-copy":
                s["backup"] = str(backup / f"{p.parent.parent.name}-{p.name}")
                backup.mkdir(parents=True, exist_ok=True)
                shutil.move(str(p), s["backup"])
            done.append(s)    # before the link, so a failed one still gets the old folder back
            make_link(p, s["target"])
            continue
        elif s["do"] in ("unlink", "drop-dangling"):
            remove_link(p)
        elif s["do"] == "write":
            backup.mkdir(parents=True, exist_ok=True)
            if p.exists():
                s["backup"] = str(backup / f"{len(done):03d}-{p.parent.name}-{p.name}")
                shutil.copy2(p, s["backup"])
            p.parent.mkdir(parents=True, exist_ok=True)
            text = s.pop("text")
            p.write_text(text, encoding="utf-8", newline="\n")
            s["sha"] = hashlib.sha256(text.encode()).hexdigest()
            if s["what"] == "githook":
                p.chmod(0o755)
        done.append(s)
    return done


def rollback(record):
    for s in reversed(json.loads(Path(record).read_text(encoding="utf-8"))["steps"]):
        p = Path(s["path"])
        if s["do"] in ("link", "relink", "replace-copy") and os.path.lexists(p):
            remove_link(p)
        if s["do"] in ("relink", "unlink", "drop-dangling"):
            make_link(p, s["old"])
        elif s["do"] == "replace-copy":
            shutil.move(s["backup"], str(p))
        elif s["do"] == "write":
            if p.exists() and hashlib.sha256(p.read_bytes()).hexdigest() != s.get("sha"):
                print("kept, changed since install or no digest in an older record:", p, s.get("backup", ""))
                continue
            if "backup" in s:
                shutil.copy2(s["backup"], p)
            else:
                p.unlink()
        elif s["do"] == "mkdir" and p.exists() and not any(p.iterdir()):
            p.rmdir()
        print("undone:", s["do"], p)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--rollback", metavar="RECORD")
    ap.add_argument("--modules", help="comma-separated optional modules (default: the config's); 'all' or 'none'")
    a = ap.parse_args(argv)
    if a.rollback:
        rollback(a.rollback)
        return 0
    cfg_file = stackconfig.config_path()
    cfg = stackconfig.load()
    root = Path(cfg["skills_dir"])
    modules = cfg["modules"]
    if a.modules:
        on_disk = [n for n, p in skillcheck.available(root).items() if p.parent.name != "core"]
        modules = on_disk if a.modules == "all" else [] if a.modules == "none" else a.modules.split(",")
        unknown = sorted(set(modules) - set(on_disk))
        if unknown:
            ap.error(f"unknown modules {unknown}; available: {on_disk}")
    steps = (skill_plan(cfg, modules) + hook_plan(cfg) + guard_plan(cfg) + instructions_plan(cfg, root, modules)
             + lints_plan(cfg, root))
    if not cfg_file.exists() or modules != cfg["modules"]:
        steps.insert(0, {"do": "config", "path": str(cfg_file), "modules": modules})
    if not (root / "LOCAL.md").exists() and (root / "LOCAL.example.md").exists():
        steps.append({"do": "local", "path": str(root / "LOCAL.md")})
    for s in steps:
        print(("apply " if a.apply else "would ") + s["do"], s["path"], s.get("target", ""))
    if not steps:
        print("nothing to change")
    if not a.apply or not steps:
        return 0
    stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
    backup = STATE / f"backup-{stamp}"
    done = []
    try:
        apply(setup_steps(steps, cfg, cfg_file, root), backup, done)
    finally:
        STATE.mkdir(parents=True, exist_ok=True)
        record = STATE / f"install-{stamp}.json"
        record.write_text(json.dumps({"time": stamp, "steps": done}, indent=1) + "\n", encoding="utf-8")
        print("record:", record)
    left = skillcheck.check(modules=modules)
    print("\n".join(left) or "skills ok")
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main())
