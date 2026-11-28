"""Claude Code hooks for the dev loop (settings.json runs `python hooks.py <name>` with the event JSON on stdin).

- session         SessionStart: puts `loop.py status` (tasks, jobs, RAM, timer, memory lint) into the context.
- bash-guard      PreToolUse Bash|PowerShell: with config `block_hand_pushes`, denies any hand-run `git push`,
                  `git remote add|set-url` or `gh repo create` in any repo; always denies (1) a heredoc fed to python/sed/perl/node whose body holds a backslash
                  (code-lints L15: the shells re-read the escapes) and (2) `git commit` / `git push` touching a repo
                  the commit queue owns (the repos come from the queue's plan.json files; commits go through
                  queue.py, which the timer paces and pushes).
- memory-check    PostToolUse Edit|Write: after a write under a memory folder, runs memlint and puts any drift into
                  the context.
A hook that fails prints to stderr and exits 0, so a broken hook never blocks work.
"""
import json
import re
import sys
from pathlib import Path

from stackconfig import CFG

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
SCHED = Path(CFG["commit_schedule"])
MEMORY_DIRS = (Path(CFG["memory_dir"]).name, r"\memory" + "\\", "/memory/")

# the tool must be the command word: `cat > patch.py <<EOF` copies text verbatim and is fine
HEREDOC = re.compile(r"(?:^|[\s;&|(])(python3?|py|sed|perl|node)(?:\.exe)?\s[^\n]*<<-?\s*(['\"]?)(\w+)\2", re.MULTILINE)
GIT_WRITE = re.compile(r"\bgit\b(?:\s+-C\s+(\"[^\"]+\"|'[^']+'|\S+))?(?:\s+-c\s+\S+)*\s+(commit|push)\b")
# config block_hand_pushes: pushes are the schedulers' job only, never by hand, in any repo
HAND_PUSH = re.compile(r"\bgit\b(?:\s+-C\s+\S+)?(?:\s+-c\s+\S+)*\s+(push|remote\s+(add|set-url))\b|\bgh\s+repo\s+create\b")
# skipping or redirecting git hooks would bypass gitguard.py, the git-side copy of these rules
SKIP_HOOKS = re.compile(r"\bgit\b[^\n;&|]*(\s--no-verify\b|core\.hooksPath(=|\s+[^\s-]))", re.IGNORECASE)
CD = re.compile(r"\b(?:cd|Set-Location|sl|pushd|Push-Location)\s+(?:-Path\s+|-LiteralPath\s+)?(\"[^\"]+\"|'[^']+'|[^\s;&|]+)",
                re.IGNORECASE)


def norm(p):
    return str(p).replace("\\", "/").rstrip("/").lower()


def scheduled_repos(sched=SCHED):
    out = []
    for plan in [sched / "plan.json", *sched.glob("*/plan.json")]:
        try:
            out.append(norm(json.loads(plan.read_text(encoding="utf-8-sig"))["repo"]))
        except (OSError, ValueError, KeyError):
            continue
    return out


def heredoc_with_backslash(cmd):
    for m in HEREDOC.finditer(cmd):
        lines = cmd[m.end():].split("\n")[1:]
        body = []
        for ln in lines:
            if ln.strip() == m.group(3):
                break
            body.append(ln)
        if any("\\" in ln for ln in body):
            return m.group(1)
    return None


def queued_repo_commit(cmd, cwd, repos):
    """The scheduled repo a `git commit`/`git push` in `cmd` would touch, else None."""
    for m in GIT_WRITE.finditer(cmd):
        target = norm(m.group(1).strip("\"'")) if m.group(1) else None
        cds = CD.findall(cmd[:m.start()])
        where = [target] if target else [norm(c.strip("\"'")) for c in cds[-1:]] or [norm(cwd or "")]
        for w in where:
            for r in repos:
                if w == r or w.startswith(r + "/"):
                    return r
    return None


def deny(reason):
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def bash_guard(event, repos=None):
    cmd = event.get("tool_input", {}).get("command", "")
    tool = heredoc_with_backslash(cmd)
    if tool:
        return deny(f"Blocked by the L15 hook: a heredoc fed to {tool} contains a backslash, which the shells re-read "
                    "(Windows paths and \\n arrive changed). Write the script or text with the Write/Edit tool and "
                    "run the file instead.")
    if CFG["block_hand_pushes"] and HAND_PUSH.search(cmd):
        return deny("Blocked by the push hook: pushes and remotes are the schedulers' job, never by hand (the "
                    "commit-queue skill). Queue the commit with queue.py instead.")
    if SKIP_HOOKS.search(cmd):
        return deny("Blocked by the hooks guard: --no-verify and core.hooksPath skip the git hooks (gitguard.py). "
                    "Queue the commit with queue.py instead.")
    repo = queued_repo_commit(cmd, event.get("cwd"), scheduled_repos() if repos is None else repos)
    if repo:
        return deny(f"Blocked by the commit-queue hook: {repo} is committed and pushed only through "
                    f"{SCHED / 'queue.py'}, which the timer paces. Queue the commit instead.")
    return None


def memory_check(event):
    path = str(event.get("tool_input", {}).get("file_path", ""))
    if not any(d in path for d in MEMORY_DIRS):
        return None
    import memlint
    found = memlint.lint()
    if not found:
        return None
    text = ("memlint after this memory edit:\n" + "\n".join(found[:20]) +
            f"\n(INDEX.md is the source: `python {(HERE / 'memlint.py').as_posix()} --fix` rewrites the copies.)")
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}}


def session(_event):
    import io
    from contextlib import redirect_stdout

    import loop
    buf = io.StringIO()
    with redirect_stdout(buf):
        loop.main(["status"])
    import memlint
    arch = [f"{i} {t}" for i, t, *_ in memlint.lint_entries() if i.startswith("A")]
    text = ("loop.py status at session start:\n" + buf.getvalue() +
            "\nArchitecture lints (read the full text in architecture-lints.md before designing a gate, task or dry "
            "run, and list the ones that apply in the design):\n" + "\n".join(arch))
    return {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}


HOOKS = {"session": session, "bash-guard": bash_guard, "memory-check": memory_check}


def main(name):
    try:
        raw = sys.stdin.read()
        out = HOOKS[name](json.loads(raw) if raw.strip() else {})
    except Exception as exc:  # noqa: BLE001  a broken hook must never block work
        print(f"hooks.py {name}: {type(exc).__name__}: {exc}", file=sys.stderr)
        return
    if out:
        print(json.dumps(out))


if __name__ == "__main__":
    main(sys.argv[1])
