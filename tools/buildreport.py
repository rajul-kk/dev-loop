"""Shared snapshot, worker identity and verdict checks for build reports."""
import hashlib
import importlib.metadata
import json
import os
import platform
import subprocess
import sys
from pathlib import Path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def profile(data):
    fields = {"paths", "roots", "tests", "outputs", "external"}
    if not isinstance(data, dict) or set(data) != fields | {"policy"} or not isinstance(data["policy"], dict):
        raise ValueError("expected paths, roots, tests, outputs, external and policy")
    for field in fields:
        values = data[field]
        if not isinstance(values, list) or not all(isinstance(x, str) and x.strip() for x in values):
            raise ValueError(f"invalid {field}")
        if field in {"paths", "roots", "tests"} and not values:
            raise ValueError(f"empty {field}")
        for x in values:
            if Path(x).anchor or ".." in Path(x).parts or x.startswith(("-", ":")):
                raise ValueError(f"expected relative path or name: {x}")
    return data


def snapshot(repo, ref, paths):
    repo = Path(repo).resolve()
    def git(*args):
        return subprocess.check_output(["git", "-C", repo, "--literal-pathspecs", *args])

    args = ("ls-tree", "-rz", ref) if ref else ("ls-files", "-z", "-co", "--exclude-standard")
    names = git(*args, "--", *paths).decode("utf-8").split("\0")
    result = {}
    for name in sorted(set(names) - {""}):
        if ref:
            header, name = name.split("\t", 1)
            mode, kind, _ = header.split()
            if mode not in ("100644", "100755") or kind != "blob":
                raise ValueError(f"linked input: {name}")
            result[name] = git("cat-file", "--filters", f"{ref}:./{name}")
            continue
        source = repo / name
        if source.is_symlink() or not source.resolve().is_relative_to(repo):
            raise ValueError(f"linked input: {name}")
        elif source.is_file():
            result[name] = source.read_bytes()
    if not result:
        raise ValueError("no source files selected")
    return result


INHERIT = ("SYSTEMROOT", "COMSPEC", "PATH", "PATHEXT", "WINDIR", "LANG")


WORKER = """
import json, pytest, sys, tracemalloc
from pathlib import Path
class Report:
    def pytest_runtest_logreport(self, report):
        if report.when == 'call' or report.outcome != 'passed':
            outcomes[report.nodeid] = report.outcome
    def pytest_warning_recorded(self, warning_message, when, nodeid):
        text = str(warning_message.message)
        for prefix in (str(tmp), tmp.as_posix(), repr(str(tmp))[1:-1]):
            text = text.replace(prefix, '<tmp>')
        warnings.append([nodeid, warning_message.category.__name__, text])
tmp = Path(sys.argv[1]).parent
ini = tmp / 'pytest.ini'
ini.write_text('[pytest]')
outcomes, warnings = {}, []
tracemalloc.start(1)
rc = pytest.main(['-c', str(ini), '--rootdir=.', '--confcutdir=.', '-q', '-p', 'no:cacheprovider', '--', *sys.argv[2:]], plugins=[Report()])
Path(sys.argv[1]).write_text(json.dumps(dict(tests=outcomes, warnings=sorted(warnings),
    peak_python_bytes=tracemalloc.get_traced_memory()[1])), encoding='utf-8')
sys.exit(rc)
"""


def fingerprint():
    packages = sorted((d.name, d.version) for d in importlib.metadata.distributions() if d.name)
    return dict(inherit={k: digest(os.environ[k].encode()) for k in INHERIT if k in os.environ}, seed=0,
                python=sys.version, platform=platform.platform(), executable=digest(Path(sys.executable).read_bytes()),
                dependencies=digest(json.dumps(packages).encode()), worker=digest(WORKER.encode()))


def assess(base, candidate):
    if base["environment"] != candidate["environment"]:
        return "environment-mismatch"
    for side in (base, candidate):
        if side["scan"]["errors"] or side["scan"]["unresolved"]:
            return "incomplete-scan"
        first, second = side["runs"]
        if any(first.get(k) != second.get(k) for k in ("rc", "tests", "outputs", "warnings")):
            return "unstable"
        if first["rc"] == "timeout":
            return "timeout"
        if first["rc"] in (4, 5) or (not first["rc"] and (None in first.get("outputs", {}).values() or
                "passed" not in first.get("tests", {}).values())):
            return "missing-check"
        if first["rc"] not in (0, 1) or not first.get("tests"):
            return "execution-error"
    a, b = base["runs"][0], candidate["runs"][0]
    if a["rc"]:
        return "baseline-failed"
    if any(k not in b["tests"] or (v == "passed" and b["tests"][k] == "skipped") for k, v in a["tests"].items()):
        return "missing-check"
    if b["rc"] or a["outputs"] != b["outputs"]:
        return "regression"
    return "clean"


def passed(runs, expected):
    return (len(runs) == 2 and bool(runs[0].get('tests')) and runs[0]['tests'] == runs[1].get('tests')
            and runs[0].get('warnings') == runs[1].get('warnings')
            and set(runs[0]['tests']) == set(expected)
            and all(run['rc'] == 0 and set(run['tests'].values()) == {'passed'} for run in runs))
