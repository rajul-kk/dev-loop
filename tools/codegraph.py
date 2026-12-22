"""Import graph and git co-change for a Python repo (behaviour: README.md).

CLI: python codegraph.py <repo> [--commits 400] [--paths src tests] [--roots src]
"""
import ast
import io
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
from collections import Counter
from itertools import combinations
from pathlib import Path

from boundaries import graph_of


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, encoding="utf-8",
                          check=True).stdout


def module_name(rel):
    p = Path(rel).with_suffix("")
    parts = list(p.parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def statements(node, phase="eager"):
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.Import, ast.ImportFrom)):
            yield child, phase
        elif isinstance(child, ast.If) and ast.unparse(child.test) in ("TYPE_CHECKING", "typing.TYPE_CHECKING"):
            yield from statements(ast.Module(body=child.body), "type")
            yield from statements(ast.Module(body=child.orelse), phase)
        else:
            nested = isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and phase != "type"
            yield from statements(child, "deferred" if nested else phase)


def scan(repo, paths=(".",), roots=None):
    """Resolve static imports against source roots, retaining phase and uncertainty."""
    repo = Path(repo).resolve()
    errors, edges, unknown = [], [], []

    def directories(names):
        for name in names:
            folder = (repo / name).resolve()
            if folder.is_dir() and folder.is_relative_to(repo):
                yield folder
            else:
                errors.append(f"invalid directory: {folder}")

    def sources(folders):
        return {f.relative_to(repo).as_posix() for folder in folders for f in folder.rglob("*.py")}

    files = sources(directories(paths))
    if roots is None:
        search = [repo.parent if (repo / "__init__.py").is_file() else repo]
        pool = files
    else:
        search = list(directories(roots))
        pool = files | sources(search)
    index = {}
    for f in pool:
        source = repo / f
        for root in search:
            if source.is_relative_to(root):
                index.setdefault(module_name(source.relative_to(root)), set()).add(f)

    def local(folder, target):
        prefix = (folder / target.replace(".", "/")).as_posix()
        return pool.intersection((prefix + ".py", prefix + "/__init__.py"))

    for f in sorted(files):
        try:
            tree = ast.parse((repo / f).read_bytes(), filename=f)
        except (OSError, SyntaxError, ValueError) as exc:
            errors.append(f"{f}: {exc}")
            continue
        depth = 0
        for parent in Path(f).parents:
            if (parent / "__init__.py").as_posix() not in pool:
                break
            depth += 1
        for node, phase in statements(tree):
            level = getattr(node, "level", 0)
            if level > depth:
                errors.append(f"{f}:{node.lineno}: relative import beyond package")
                continue
            if isinstance(node, ast.Import):
                names = [(a.name, []) for a in node.names]
            elif node.module:
                names = [(node.module, [node.module + "." + a.name for a in node.names])]
            else:
                names = [(a.name, []) for a in node.names]
            for name, members in names:
                resolved = set()
                for target in [name, *members]:
                    if level:
                        folder = Path(f).parents[level - 1]
                        hits = local(folder, target)
                        if not hits and not node.module:
                            hits = pool.intersection({(folder / "__init__.py").as_posix()})
                    else:
                        hits = set(index.get(target, ()))
                        if not depth:
                            hits.update(local(Path(f).parent, target))
                    if len(hits) > 1:
                        errors.append(f"{f}:{node.lineno}: ambiguous {target}: {sorted(hits)}")
                    if hits:
                        resolved.add(target)
                    for dest in hits - {f}:
                        kind = "relative" if level else "package" if "." in target else "bare"
                        edges.append((f, dest, phase, kind))
                if name not in resolved and (level or name.split(".")[0] not in sys.stdlib_module_names):
                    for missing in sorted(set(members) - resolved) if resolved else [name]:
                        unknown.append(f"{f}:{node.lineno}: {'.' * level}{missing}")
    if not files:
        errors.append("no Python files")
    return dict(files=sorted(files), edges=sorted(set(edges)), errors=errors, unresolved=unknown)


def imports(repo, paths):
    return graph_of(scan(repo, paths))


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


def analyse(repo, paths=(".",), commits=400, min_together=3, min_share=0.5, max_needless_share=0.25, roots=None, tree=None):
    repo = Path(repo).resolve()
    report = scan(tree or repo, paths, roots)              # `tree`: a copy of the files; history stays the repo's
    graph = graph_of(report)
    population = set(graph)
    hist = [h & population for h in history(repo, commits)]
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
                  cycles=cycles(graph), eager_cycles=cycles(graph_of(report, ("eager",))),
                  edges=report["edges"], errors=report["errors"], unresolved=report["unresolved"], most_changed=changes.most_common(15),
                  imports={a: sorted(ds) for a, ds in graph.items() if ds})
    return json.loads(json.dumps(result))


COUNTED = ("hidden", "needless", "volatile", "cycles", "eager_cycles", "errors")


def py_files(top):
    """The working tree's Python files: tracked and new, not ignored or deleted."""
    listed = git(top, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "*.py").split("\0")
    return sorted(f for f in set(listed) if f and (Path(top) / f).is_file())


def counts(repo, ref=None):
    """How many files, imports and links of each kind the repo's Python files have at `ref`, or in the working tree."""
    top = Path(git(repo, "rev-parse", "--show-toplevel").strip())
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tree = Path(tmp) / top.name                            # same folder name: a root package keeps its import name
        tree.mkdir()
        if ref and any(f.endswith(".py") for f in git(top, "ls-tree", "-r", "-z", "--name-only", ref).split("\0")):
            data = subprocess.run(["git", "-C", str(top), "archive", ref, "--", "*.py"], capture_output=True,
                                  check=True).stdout
            with tarfile.open(fileobj=io.BytesIO(data)) as tar:
                tar.extractall(tree)
        elif not ref:
            for f in py_files(top):
                (tree / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(top / f, tree / f)
        r = analyse(top, tree=tree)
    return {"files": r["files"], "edges": len(r["edges"]), **{k: len(r[k]) for k in COUNTED}}


def main(argv):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("--commits", type=int, default=400)
    ap.add_argument("--paths", nargs="*", default=["."])
    ap.add_argument("--roots", nargs="+")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    r = analyse(a.repo, a.paths, a.commits, roots=a.roots)
    if a.json:
        print(json.dumps(r, indent=1))
        return
    print(f"{r['files']} files, {r['commits']} commits")
    for k in (*COUNTED, "unresolved"):
        print(f"\n{k}: {len(r[k])}")
        for x in r[k][:15]:
            print("  ", x)


if __name__ == "__main__":
    main(sys.argv[1:])
