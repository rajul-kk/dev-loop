"""Step receipts: proof that a loop step ran on the exact content being committed (behaviour: README.md).

CLI (repo root): python receipts.py <review|untangle|last-review> <path> [...]
                 python receipts.py skip <step> "<owner's words>" <path> [...]
                 python receipts.py short "<why the change is small>" <path> [...]
"""
import subprocess
import sys
import tarfile
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import codegraph  # noqa: E402
import eventlog  # noqa: E402
import stackconfig  # noqa: E402

LOG = eventlog.LOG.with_name("receipts.jsonl")
STEPS = ("review", "untangle", "last-review")
WINDOW_DAYS = 3


def blob(repo, path):
    return subprocess.run(["git", "-C", str(repo), "hash-object", "--", path], capture_output=True, text=True,
                          check=True).stdout.strip()


def graph(repo):
    """Code-graph counts at HEAD and in the working tree, the untangle pass's evidence; why not, if they can't be had."""
    try:
        return {"before": codegraph.counts(repo, "HEAD"), "after": codegraph.counts(repo)}
    except (OSError, subprocess.CalledProcessError, tarfile.TarError) as exc:
        why = getattr(exc, "stderr", None) or exc
        why = why.decode(errors="replace") if isinstance(why, bytes) else why
        return {"error": f"{type(exc).__name__}: {why}".strip()[:300]}


def record(step, repo, paths, skip=None, log=None, why=None):
    if step not in STEPS and not (step == "short" and why):
        raise SystemExit(f"step must be one of {STEPS}")
    repo = str(Path(repo).resolve())
    blobs = {p.replace("\\", "/"): blob(repo, p) for p in paths}
    extra = {"skip": skip} if skip else {"why": why} if why else {}
    if step == "untangle" and not skip:
        extra["graph"] = graph(repo)
    return eventlog.emit("receipt", step, log=log or LOG, repo=repo, blobs=blobs, **extra)


def missing(repo, blobs, log=None, now=None):
    """{path: [steps without a receipt]} for a commit's {path: hash}; a removal (None) or an off step needs none."""
    loop = stackconfig.loop_steps()
    needed = [s for s, on in (("review", loop["review"] != "off"), ("untangle", loop["untangle"])) if on]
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
        if h is None or h in have.get((p, "short"), ()):    # the short loop covers this exact content only
            continue
        gaps = [s for s in needed if not have.get((p, s))]
        last = have.get((p, "last-review"), set())
        if loop["last_review"] and h not in last and "*" not in last:
            gaps.append("last-review")
        if gaps:
            out[p] = gaps
    return out


def main(argv):
    if len(argv) >= 4 and argv[0] == "skip":
        print(record(argv[1], ".", argv[3:], skip=argv[2]))
    elif len(argv) >= 3 and argv[0] == "short":
        print(record("short", ".", argv[2:], why=argv[1]))
    elif len(argv) >= 2:
        print(record(argv[0], ".", argv[1:]))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
