"""Run the same trusted pytest profile on a Git reference and the working tree in disposable directories.

CLI: python quality.py REPO REF PROFILE OUTPUT
"""
import argparse
import ast
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import boundaries
import codegraph
from buildreport import INHERIT, WORKER, assess, digest, fingerprint, profile, snapshot


def environment(folder, work, roots):
    cfg = folder / "config.json"
    cfg.write_text(json.dumps({"account_dirs": [], "events_log": str(folder / "events.jsonl")}), encoding="utf-8")
    env = {k: os.environ[k] for k in INHERIT if k in os.environ}
    return dict(env, PYTHONPATH=os.pathsep.join(str(work / r) for r in roots), HOME=str(folder), USERPROFILE=str(folder), TEMP=str(folder), TMP=str(folder), TMPDIR=str(folder),
                DEVSTACK_CONFIG=str(cfg), EVENTLOG=str(folder / "events.jsonl"), SLOTS_DIR=str(folder / "slots"),
                PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")


def materialize(root, files):
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def run(files, config):
    with tempfile.TemporaryDirectory(prefix="quality check ") as tmp:
        root = Path(tmp).resolve()
        work = root / "source"
        materialize(work, files)
        if any((work / name).exists() for name in config["outputs"]):
            raise ValueError("outputs must be generated, not snapshot inputs")
        result = root / "result.json"
        cmd = [sys.executable, "-B", "-c", WORKER, str(result), *config["tests"]]
        start = time.monotonic()
        try:
            proc = subprocess.run(cmd, cwd=work, env=environment(root, work, config["roots"]), check=False, capture_output=True, timeout=600)
        except subprocess.TimeoutExpired:
            return {"rc": "timeout"}
        info = json.loads(result.read_text(encoding="utf-8")) if result.exists() else {}
        outputs = {}
        for name in config["outputs"]:
            path = work / name
            outputs[name] = digest(path.read_bytes()) if path.is_file() else None
        return dict(info, rc=proc.returncode, seconds=time.monotonic() - start, outputs=outputs,
                    log_sha256=digest(proc.stdout + proc.stderr))


def maintenance(scan, endpoints=None):
    graph = codegraph.graph_of(scan, ('eager', 'deferred'))
    nodes = {name for name in graph if not codegraph.is_test(name)}
    endpoints = nodes if endpoints is None else nodes & endpoints
    pairs = 0
    for start in endpoints:
        seen, todo = {start}, [start]
        while todo:
            for other in (graph[todo.pop()] & nodes) - seen:
                seen.add(other)
                todo.append(other)
        pairs += len(seen & endpoints) - 1
    n = len(endpoints)
    return {'modules': n, 'reachable_pairs': pairs, 'possible_pairs': n * (n - 1)}


def readability(node):
    """Count control decisions and their deepest nesting within a function."""
    decisions = depth = 0
    todo = [(child, 0) for child in node.body]
    while todo:
        child, level = todo.pop()
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        if isinstance(child, (ast.If, ast.IfExp, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.match_case)):
            decisions += 1
            level += 1
            depth = max(depth, level)
        for item in ast.iter_child_nodes(child):
            same_indent = isinstance(child, ast.If) and isinstance(item, ast.If) and item.col_offset == child.col_offset
            todo.append((item, level - 1 if same_indent else level))
    return dict(line=node.lineno, lines=node.end_lineno - node.lineno + 1, decisions=decisions, depth=depth)


def definitions(tree, prefix):
    for node in ast.iter_child_nodes(tree):
        key = prefix
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if not isinstance(node, ast.ClassDef):
                yield prefix + node.name, readability(node)
            key += node.name + '.'
        if isinstance(node, (ast.stmt, ast.ExceptHandler, ast.match_case)):
            yield from definitions(node, key)


def changed_functions(base, candidate):
    before, after = base['functions'], candidate['functions']
    fields = ('lines', 'decisions', 'depth')
    return {key: {'before': before.get(key), 'after': after.get(key)}
            for key in sorted(before.keys() | after.keys())
            if any(before.get(key, {}).get(k) != after.get(key, {}).get(k) for k in fields)}


def inspect_source(files, config):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        materialize(root, files)
        api, functions = {}, {}
        for name, data in files.items():
            if name.endswith(".py") and not codegraph.is_test(name):
                try:
                    tree = ast.parse(data)
                except (SyntaxError, ValueError):
                    continue
                functions.update(definitions(tree, name + ':'))
                for node in tree.body:
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
                        api[name + ":" + node.name] = ast.unparse(node.args)
        scan = codegraph.scan(root, config["paths"], config["roots"])
        scan["unresolved"] = [item for item in scan["unresolved"]
                              if item.rsplit(": ", 1)[-1].split(".")[0] not in config["external"]]
        return dict(scan=scan, api=api, functions=functions, maintenance=maintenance(scan), files={k: digest(v) for k, v in files.items()})


def compare(repo, ref, config, frozen=None):
    a, b = [snapshot(repo, revision, config["paths"]) for revision in (ref, None)]
    if frozen is not None and any(Path(k).name.lower() == 'conftest.py' for k in a.keys() | b.keys()):
        raise ValueError('unreviewed pytest configuration')
    base, candidate = [inspect_source(files, config) for files in (a, b)]
    policy = boundaries.compare(base["scan"], candidate["scan"], config["policy"])
    for side, files in ((base, a), (candidate, b)):
        tested = files if frozen is None else files | frozen
        side.update(environment=fingerprint(), runs=[run(tested, config) for _ in range(2)])
    first, second = base["runs"][0], candidate["runs"][0]
    shared = set(base['scan']['files']).intersection(candidate['scan']['files'])
    changes = {'functions': changed_functions(base, candidate),
               'shared_maintenance': {k: maintenance(side['scan'], shared)
                                      for k, side in [('base', base), ('candidate', candidate)]}}
    for key, left, right in [("api", base["api"], candidate["api"]), ("files", base["files"], candidate["files"]),
                             ("tests", first.get("tests", {}), second.get("tests", {}))]:
        changes[key] = sorted(k for k in left.keys() | right.keys() if left.get(k) != right.get(k))
    changes["line_endings_only"] = sorted(
        name for name in a.keys() & b.keys() if a[name] != b[name] and b"\0" not in a[name]
        and a[name].replace(b"\r\n", b"\n") == b[name].replace(b"\r\n", b"\n"))
    changes["files"] = sorted(set(changes["files"]) - set(changes["line_endings_only"]))
    changes["warnings"] = first.get("warnings") != second.get("warnings")
    report = dict(changes=changes, ref=ref, profile=config, base=base, candidate=candidate, architecture=policy, outcome=assess(base, candidate))
    return report


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("repo", "ref", "profile", "output"):
        ap.add_argument(name)
    ap.add_argument('--task')
    ap.add_argument('--attempt')
    args = ap.parse_args(argv)
    if bool(args.task) != bool(args.attempt):
        ap.error('task and attempt must be supplied together')
    repo = Path(args.repo).resolve()
    config = profile(json.loads(Path(args.profile).read_text(encoding="utf-8")))
    ref = codegraph.git(repo, "rev-parse", "--verify", "--end-of-options", args.ref + "^{commit}").strip()
    if Path(args.output).exists():
        raise FileExistsError(args.output)
    report = compare(repo, ref, config)
    if args.task:
        report.update(task=args.task, attempt=args.attempt)
    with Path(args.output).open("x", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(report["outcome"], args.output)


if __name__ == "__main__":
    main(sys.argv[1:])
