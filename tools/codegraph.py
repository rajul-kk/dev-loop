"""Import graph and git co-change for a Python repo: the evidence the /untangle-codebase step asks for.

- imports: module -> modules of the same repo it imports (ast, no code is run);
- change counts and co-change: from `git log --name-only` over the last N commits;
- hidden links: file pairs that changed together in >= `min_together` commits and share >= `min_share` of their
  changes, with no import either way (something ties them that the code does not show);
- needless links: an import between files that both change often but rarely together (shared commits <=
  `max_needless_share` of the less-changed file's commits);
- volatile imports: a non-test module importing one that changes at least twice as often (dependency direction);
- import cycles.
Results are cached per HEAD commit and working-tree state in <repo>/.git/codegraph.json, so a repeat call is one git
call plus a JSON read.

CLI: python codegraph.py <repo> [--commits 400] [--paths src tests]
"""
import ast
import hashlib
import json
import subprocess
import sys
from collections import Counter
from itertools import combinations
from pathlib import Path


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def module_name(rel):
    p = Path(rel).with_suffix("")
    parts = list(p.parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def imports(repo, paths):
    """{file: set(files)} for imports between repo .py files under `paths` (absolute and relative imports)."""
    files = sorted(str(f.relative_to(repo)).replace("\\", "/") for p in paths for f in (Path(repo) / p).rglob("*.py"))
    by_mod = {module_name(f): f for f in files}
    out = {}
    for f in files:
        try:
            tree = ast.parse((Path(repo) / f).read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            out[f] = set()
            continue
        pkg = module_name(f).split(".")
        if not f.endswith("__init__.py"):
            pkg = pkg[:-1]
        deps = set()
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = pkg[:len(pkg) - node.level + 1] if node.level else []
                mod = ".".join(base + ([node.module] if node.module else []))
                names = [mod] + [f"{mod}.{a.name}" for a in node.names]
            for n in names:
                if n in by_mod and by_mod[n] != f:
                    deps.add(by_mod[n])
        out[f] = deps
    return out


def history(repo, n):
    """List of sets of .py files changed per commit, newest first (merges skipped)."""
    log = git(repo, "log", f"-n{n}", "--no-merges", "--name-only", "--format=format:@@")
    commits, cur = [], set()
    for line in log.splitlines():
        if line == "@@":
            if cur:
                commits.append(cur)
            cur = set()
        elif line.endswith(".py"):
            cur.add(line.strip())
    if cur:
        commits.append(cur)
    return commits


def is_test(path):
    name = Path(path).name
    return name.startswith("test_") or name.endswith("_test.py") or "tests/" in path.replace("\\", "/")


def cycles(graph):
    out, state = [], {}

    def visit(f, path):
        if state.get(f) == 1:
            out.append(path[path.index(f):] + [f])
            return
        if state.get(f):
            return
        state[f] = 1
        for d in sorted(graph.get(f, ())):
            visit(d, path + [f])
        state[f] = 2

    for f in sorted(graph):
        visit(f, [])
    return out


def analyse(repo, paths=(".",), commits=400, min_together=3, min_share=0.5, max_needless_share=0.25):
    repo = Path(repo).resolve()
    head = git(repo, "rev-parse", "HEAD").strip()
    dirty = git(repo, "status", "--porcelain", "--", *paths)
    key = hashlib.sha256(json.dumps([head, dirty, list(paths), commits, min_together, min_share, max_needless_share]).encode()
                         + Path(__file__).read_bytes()).hexdigest()      # a change to this tool invalidates the cache
    cache = repo / ".git" / "codegraph.json"
    try:
        c = json.loads(cache.read_text(encoding="utf-8"))
        if c.get("key") == key:
            return c["result"]
    except (OSError, ValueError):
        pass
    graph = imports(repo, paths)
    hist = [h & set(graph) for h in history(repo, commits)]
    changes = Counter(f for h in hist for f in h)
    together = Counter(pair for h in hist for pair in combinations(sorted(h), 2))
    linked = {tuple(sorted((a, b))) for a, ds in graph.items() for b in ds}
    hidden = [dict(a=a, b=b, together=n, share=round(n / min(changes[a], changes[b]), 2))
              for (a, b), n in together.items() if n >= min_together and (a, b) not in linked
              and n / min(changes[a], changes[b]) >= min_share]
    needless = [dict(a=a, b=b, changes_a=changes[a], changes_b=changes[b], together=together[(a, b)]) for a, b in sorted(linked)
                if changes[a] >= min_together and changes[b] >= min_together
                and together[(a, b)] <= max_needless_share * min(changes[a], changes[b])]
    volatile = [dict(importer=a, imported=b, changes_importer=changes[a], changes_imported=changes[b])
                for a, ds in graph.items() for b in ds if changes[b] >= max(2 * changes[a], min_together)
                and not is_test(a)]                         # a test follows what it tests by design
    result = dict(files=len(graph), commits=len(hist), hidden=sorted(hidden, key=lambda x: -x["together"]),
                  needless=needless, volatile=sorted(volatile, key=lambda x: -x["changes_imported"]),
                  cycles=cycles(graph), most_changed=changes.most_common(15),
                  imports={a: sorted(ds) for a, ds in graph.items() if ds})
    result = json.loads(json.dumps(result))                     # same types whether fresh or from the cache
    try:
        cache.write_text(json.dumps({"key": key, "result": result}), encoding="utf-8")
    except OSError:
        pass
    return result


def main(argv):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("--commits", type=int, default=400)
    ap.add_argument("--paths", nargs="*", default=["."])
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    r = analyse(a.repo, a.paths, a.commits)
    if a.json:
        print(json.dumps(r, indent=1))
        return
    print(f"{r['files']} files, {r['commits']} commits")
    for k in ("hidden", "needless", "volatile", "cycles"):
        print(f"\n{k}: {len(r[k])}")
        for x in r[k][:15]:
            print("  ", x)


if __name__ == "__main__":
    main(sys.argv[1:])
