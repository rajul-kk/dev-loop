"""Whether the working tree is faster than a commit: one benchmark run on both, turn about, for time, memory and output.

CLI: python bench.py list | [--against REF | --base DIR] [--repeats 7] [--json] <name>   (named in bench.json at the repo's root)
"""
import argparse
import hashlib
import json
import math
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import codegraph
import eventlog
import launch

FIELDS = ("cmd", "setup", "outputs")
TANGLES = ("eager_cycles", "cycles", "hidden")
MIN_CHANGE = 0.01    # a smaller share of the baseline never counts, however steady the runs


def benchmarks(repo):
    path = repo / "bench.json"
    if not path.is_file():
        raise SystemExit(f'no {path}: add {{"<name>": {{"cmd": ["program", "argument"]}}}}')
    found = json.loads(path.read_text(encoding="utf-8"))
    for name, e in found.items():
        if not isinstance(e, dict) or not e.get("cmd") or set(e) - set(FIELDS) or not all(
                isinstance(v, list) and all(isinstance(x, str) for x in v) for v in e.values()):
            raise SystemExit(f"{path}: {name} needs `cmd`, may have `setup` and `outputs`, each a list of strings")
    return found


def argv(tree, cmd):
    """`cmd` with its program taken from `tree` when it is there, so each side runs its own copy."""
    # an extension first: beside `tool.cmd`, npm leaves a `tool` that Windows can't run
    endings = [*os.environ.get("PATHEXT", "").split(os.pathsep), ""]
    own = next((str(p) for e in endings if (p := tree / (cmd[0] + e)).is_file()), None)
    if not own and Path(cmd[0]).name != cmd[0]:    # a PATH search would find the working tree's copy for both sides
        raise SystemExit(f"{tree / cmd[0]} is missing; `setup` can build it")
    return [own or launch.exe(cmd[0]), *cmd[1:]]


def checkout(repo, ref, folder):
    """A clean copy of `ref` that shares the repo's objects and leaves its worktree list alone."""
    sha = codegraph.git(repo, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}").strip()
    codegraph.git(repo, "clone", "-q", "--shared", "--no-checkout", str(repo), str(folder))
    codegraph.git(folder, "checkout", "-q", "--detach", sha)
    return folder


def sample(tree, bench):
    """One run in `tree`: seconds, peak GB and the hash of its output files, or of what it printed when it names none."""
    files = [tree / f for f in bench.get("outputs", [])]
    for f in files:
        if f.is_file():
            os.utime(f, (0, 0))    # so even a run shorter than the clock's tick shows as a write
    with tempfile.TemporaryFile() as out:
        start = time.perf_counter()
        rc, peak = launch.run_measured(argv(tree, bench["cmd"]), tree, out)
        seconds = time.perf_counter() - start
        out.seek(0)
        printed = out.read()
    if rc:
        raise SystemExit(f"exit {rc} in {tree}:\n{printed[-2000:].decode(errors='replace')}")
    if old := [str(f) for f in files if not f.is_file() or f.stat().st_mtime == 0]:
        raise SystemExit(f"the run did not write {', '.join(old)}")
    digest = hashlib.sha256()
    for data in ((f.read_bytes() for f in files) if files else [printed]):
        digest.update(hashlib.sha256(data).digest())
    return {"seconds": seconds, "peak_gb": peak, "output": digest.hexdigest()}


def measure(base, tree, bench, repeats):
    """Samples of each side, taken turn about so a busy spell slows both; each side's first run only warms up."""
    for side in (base, tree):
        if bench.get("setup"):
            subprocess.run(argv(side, bench["setup"]), cwd=side, check=True, stdout=sys.stderr)
        sample(side, bench)
    out = ([], [])
    for i in range(repeats):
        for side in ((0, 1) if i % 2 else (1, 0)):
            out[side].append(sample((base, tree)[side], bench))
    return out


def shift(base, new):
    """Medians, the median change within a round, and the change that would count: three standard errors plus MIN_CHANGE."""
    a, diffs = statistics.median(base), [y - x for x, y in zip(base, new)]
    error = 1.2533 * statistics.stdev(diffs) / math.sqrt(len(diffs))    # 1.2533: a median's standard error over a mean's
    return {"before": a, "after": statistics.median(new), "change": statistics.median(diffs),
            "noise": 3 * error + MIN_CHANGE * a}


def judge(base, new, code):
    """The verdict with its numbers; only `faster` is a win to keep."""
    out = {"seconds": shift(*([s["seconds"] for s in side] for side in (base, new))), "peak_gb": None, "code": code}
    if all(s["peak_gb"] is not None for s in base + new):
        out["peak_gb"] = shift(*([s["peak_gb"] for s in side] for side in (base, new)))
    was, now = ({s["output"] for s in side} for side in (base, new))
    sec, mem = out["seconds"], out["peak_gb"]
    if len(was) > 1:
        verdict = "unstable output"
    elif was != now:
        verdict = "output changed"
    elif sec["change"] > sec["noise"]:
        verdict = "slower"
    elif mem and mem["change"] > mem["noise"]:
        verdict = "more memory"
    elif any(code["after"][k] > code["before"][k] for k in TANGLES):
        verdict = "more tangled"
    else:
        verdict = "faster" if -sec["change"] > sec["noise"] else "no change"
    return {"verdict": verdict, **out}


def report(name, r):
    sec, mem, code = r["seconds"], r["peak_gb"], r["code"]
    print(f"{name}: {r['verdict']}")
    print(f"  time    {sec['before']:.3f} s to {sec['after']:.3f} s (a change under {sec['noise']:.3f} s is noise)")
    print(f"  memory  {mem['before']:.3f} GB to {mem['after']:.3f} GB (noise {mem['noise']:.3f} GB)" if mem
          else "  memory  not measured")
    print("  code    " + ", ".join(f"{k.replace('_', ' ')} {code['before'][k]} to {code['after'][k]}" for k in TANGLES))
    if r["verdict"] == "unstable output":
        print("  the old code's own runs differ: write the result to a file without times or paths and name it in `outputs`")


def main(args):
    ap = argparse.ArgumentParser(prog="bench.py", description=__doc__.splitlines()[0])
    ap.add_argument("name", help="a benchmark in bench.json, or `list`")
    side = ap.add_mutually_exclusive_group()
    side.add_argument("--against", default="HEAD", help="the commit to compare with (default HEAD)")
    side.add_argument("--base", help="a checkout to compare with, already set up, instead of a fresh copy of a commit")
    ap.add_argument("--repeats", type=int, default=7)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(args)
    if a.repeats < 5:
        ap.error("--repeats must be at least 5: the spread of the runs is the noise")
    try:
        repo = Path(codegraph.git(".", "rev-parse", "--show-toplevel").strip())
        found = benchmarks(repo)
        if a.name == "list":
            print("\n".join(f"{n}: {' '.join(e['cmd'])}" for n, e in found.items()))
            return 0
        if a.name not in found:
            ap.error(f"no benchmark {a.name!r} in bench.json; it has {', '.join(found)}")
        with tempfile.TemporaryDirectory(prefix="bench-", ignore_cleanup_errors=True) as tmp:
            base = Path(a.base).resolve() if a.base else checkout(repo, a.against, Path(tmp) / repo.name)
            code = {"before": codegraph.counts(base), "after": codegraph.counts(repo)}
            r = judge(*measure(base, repo, found[a.name], a.repeats), code)
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f"{' '.join(exc.cmd)}: {exc.stderr or f'exit {exc.returncode}'}") from None
    eventlog.emit("bench", r["verdict"], name=a.name, repo=str(repo.resolve()), against=a.base or a.against,
                  **{k: r[k] and {x: round(v, 4) for x, v in r[k].items()} for k in ("seconds", "peak_gb")})
    if a.json:
        print(json.dumps({"name": a.name, **r}, indent=2))
    else:
        report(a.name, r)
    return 0 if r["verdict"] in ("faster", "no change") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
