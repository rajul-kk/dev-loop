"""Step receipts: proof that a loop step ran on the exact content being committed.

A receipt is one JSON line in receipts.jsonl: {t, step, repo, blobs: {path: git blob hash}} (or {skip: reason} when
the owner skipped the step). Receipts are keyed by content, so editing a file after its review leaves the new content
unreceipted; `missing()` is what queue.py asks before queueing.

Rule checked (dev-loop-workflow.md): the content queued has a `last-review` receipt; each path has `review` and
`untangle` receipts (any content) within the last WINDOW_DAYS. A skip receipt for the step counts.

CLI (repo root): python receipts.py <review|untangle|last-review> <path> [...]
                 python receipts.py skip <step> "<owner's words>" <path> [...]
"""
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import eventlog  # noqa: E402

LOG = eventlog.LOG.with_name("receipts.jsonl")
STEPS = ("review", "untangle", "last-review")
WINDOW_DAYS = 3


def blob(repo, path):
    return subprocess.run(["git", "-C", str(repo), "hash-object", "--", path], capture_output=True, text=True,
                          check=True).stdout.strip()


def record(step, repo, paths, skip=None, log=None):
    if step not in STEPS:
        raise SystemExit(f"step must be one of {STEPS}")
    repo = str(Path(repo).resolve())
    blobs = {p.replace("\\", "/"): blob(repo, p) for p in paths}
    extra = {"skip": skip} if skip else {}
    return eventlog.emit("receipt", step, log=log or LOG, repo=repo, blobs=blobs, **extra)


def missing(repo, blobs, log=None, now=None):
    """{path: [steps without a receipt]} for a commit's {path: hash} (None = removal, needs nothing)."""
    repo = str(Path(repo).resolve())
    since = ((now or datetime.now()) - timedelta(days=WINDOW_DAYS)).isoformat(timespec="seconds")
    have = {}                                                  # (path, step) -> set of hashes ("*" for a skip)
    for r in eventlog.tail(0, log or LOG, tail_bytes=1 << 22):
        if r.get("job") != "receipt" or r.get("repo") != repo or r["t"] < since:
            continue
        for p, h in r["blobs"].items():
            have.setdefault((p, r["event"]), set()).add("*" if r.get("skip") else h)
    out = {}
    for p, h in blobs.items():
        if h is None:
            continue
        gaps = [s for s in ("review", "untangle") if not have.get((p, s))]
        last = have.get((p, "last-review"), set())
        if h not in last and "*" not in last:
            gaps.append("last-review")
        if gaps:
            out[p] = gaps
    return out


def main(argv):
    if len(argv) >= 4 and argv[0] == "skip":
        print(record(argv[1], ".", argv[3:], skip=argv[2]))
    elif len(argv) >= 2:
        print(record(argv[0], ".", argv[1:]))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
