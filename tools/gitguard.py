"""Git-side guard for queued repos: agents commit only through the commit queue and push only what its plan allows.

Installed by install.py as `.git/hooks/pre-commit` and `pre-push` in each guarded repo, so it holds for every agent
in every harness (Claude Code, Codex, Gemini, anything that runs git), not only where harness hooks exist.
- It acts only inside an agent's shell, recognised by an environment marker (stackconfig `agent_env_markers`,
  prefixes such as CLAUDECODE, T3CODE_, CODEX_). A person committing in their own terminal is never blocked.
- pre-commit: allowed when the commit queue makes it (git runs with GIT_INDEX_FILE = snapshot.index in the queue
  folder or one of its subfolders, the queue's or a folder pacer's private index); otherwise refused with how to
  queue it.
- pre-push: allowed only for the branch pairs the repo's queue plan.json lists under "push" (empty
  while pushing is paused) or the push scheduler's branches.json lists; otherwise refused.
A guard that fails to run lets the git command through (it must never stop the queue's own commits); `check` shows
what it would decide.

    python gitguard.py pre-commit | pre-push <remote> <url>   (git calls these; pre-push reads refs on stdin)
    python gitguard.py check                                   (prints the decision for this shell and repo)
"""
import json
import os
import subprocess
import sys
from pathlib import Path

from stackconfig import CFG

MARK = "devstack gitguard"


def agent_marker(env, markers=None):
    """The first environment name that marks an agent's shell, else None."""
    markers = CFG["agent_env_markers"] if markers is None else markers
    return next((k for k in sorted(env) if any(k.upper().startswith(m.upper()) for m in markers)), None)


def norm(p):
    return str(p).replace("\\", "/").rstrip("/").lower()


def plan_for(repo, sched):
    """The queue plan.json whose "repo" is this repo, else None."""
    for plan in [Path(sched) / "plan.json", *Path(sched).glob("*/plan.json")]:
        try:
            doc = json.loads(plan.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if norm(doc.get("repo", "")) == norm(repo):
            return doc
    return None


def scheduled_branches(repo, branches):
    """{(local, remote)} the push scheduler's branches.json lists for this repo (it pushes those itself)."""
    try:
        rows = json.loads(Path(branches).read_text(encoding="utf-8-sig")) if branches else []
    except (OSError, ValueError):
        return set()
    return {(r["local"], r["remote"]) for r in rows if norm(r.get("repo", "")) == norm(repo)}


def is_ancestor(repo, sha, branch):
    return subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", sha, f"refs/heads/{branch}"],
                          capture_output=True, check=False).returncode == 0


def decide(hook, env, repo, sched, refs=(), markers=None, branches=None, ancestor=is_ancestor):
    """(allowed, reason). refs: pre-push stdin lines '<local ref> <sha> <remote ref> <sha>'."""
    who = agent_marker(env, markers)
    if not who:
        return True, "not an agent shell"
    if hook == "pre-commit":
        idx = env.get("GIT_INDEX_FILE")
        root = norm(Path(sched).resolve())
        if idx and Path(idx).name == "snapshot.index" and norm(Path(idx).resolve().parent) in (
                root, *(norm(p.resolve()) for p in Path(sched).iterdir() if p.is_dir())):
            return True, "the commit queue's commit"   # the queue's or a folder pacer's own index
        return False, (f"agent shell ({who}): commits here go through the commit queue: "
                       f"python {Path(sched) / 'queue.py'} <folder> \"<msg>\" <paths...> (at most 3 files)")
    if hook == "pre-push":
        sched_pairs = scheduled_branches(repo, branches)
        pairs = {tuple(p) for p in (plan_for(repo, sched) or {}).get("push", [])} | sched_pairs
        for line in refs:
            parts = line.split()
            if len(parts) < 4:
                continue
            local, remote = (r.removeprefix("refs/heads/") for r in (parts[0], parts[2]))
            # push_schedule pushes a chunk as `<sha>:refs/heads/<remote>`: allowed when the sha is on the local branch
            by_sha = any(r == remote and ancestor(repo, parts[1], lb) for lb, r in sched_pairs)
            if (local, remote) not in pairs and not by_sha:
                return False, (f"agent shell ({who}): push of {local} -> {remote} is not in this repo's queue plan "
                               f"or branches.json (pairs: {sorted(pairs) or 'none: pushing is paused'}); "
                               f"pushes are the schedulers'")
        return True, "listed in the queue plan or branches.json"
    return True, f"unknown hook {hook}"


def repo_root():
    return subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                          check=True).stdout.strip()


def main(argv):
    hook = argv[0] if argv else "check"
    try:
        refs = sys.stdin.read().splitlines() if hook == "pre-push" else []
        ok, why = decide("pre-commit" if hook == "check" else hook, dict(os.environ), repo_root(),
                         CFG["commit_schedule"], refs, branches=Path(CFG["push_schedule"]) / "branches.json")
    except Exception as exc:  # noqa: BLE001  a broken guard must never block the queue's commits
        print(f"gitguard: {type(exc).__name__}: {exc} (allowing)", file=sys.stderr)
        return 0
    if hook == "check":
        print(("allowed: " if ok else "blocked: ") + why)
        return 0
    if not ok:
        print(f"Blocked by {MARK}: {why}", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
