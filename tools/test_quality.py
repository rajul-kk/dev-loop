"""Checks for the advisory engineering profile."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import codegraph  # noqa: E402


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def test_script_scan_is_root_invariant():
    tools = Path(__file__).resolve().parent
    nested = codegraph.scan(tools.parent, [tools.name])
    flat = codegraph.scan(tools)
    assert not nested["errors"] and not flat["errors"]
    assert {(a.split("/", 1)[1], b.split("/", 1)[1], p, k) for a, b, p, k in nested["edges"]} == set(flat["edges"])
    assert ("slots.py", "dispatch.py", "deferred", "bare") in flat["edges"]
    assert ("dispatch.py", "slots.py", "eager", "bare") in flat["edges"]


def test_roots_packages_and_partial_scans(tmp_path):
    put(tmp_path / "src/lib/__init__.py", "")
    put(tmp_path / "src/lib/a.py", "from .b import value\nfrom .missing import value")
    put(tmp_path / "src/lib/b.py", "if TYPE_CHECKING:\n    import lib.a")
    put(tmp_path / "app.py", "import lib.a\nimport conflict")
    put(tmp_path / "src/conflict.py", "")
    put(tmp_path / "alt/conflict.py", "")
    put(tmp_path / "broken.py", "if :")
    r = codegraph.scan(tmp_path, roots=["src", "alt"])
    assert ("src/lib/a.py", "src/lib/b.py", "eager", "relative") in r["edges"]
    assert ("src/lib/b.py", "src/lib/a.py", "type", "package") in r["edges"]
    assert ("app.py", "src/lib/a.py", "eager", "package") in r["edges"]
    assert not codegraph.cycles(codegraph.graph_of(r, ["eager"]))
    assert r["unresolved"] == ["src/lib/a.py:2: .missing"]
    assert len(r["errors"]) == 2 and "ambiguous" in r["errors"][0] and "broken.py" in r["errors"][1]


def test_architecture_debt_and_expiry():
    from datetime import date

    import boundaries

    def scan(*pairs):
        return dict(files=list("abcd"), edges=[(a, b, "eager", "bare") for a, b in pairs])

    base = scan("ab", "ba")
    new = scan("ab", "ba", "ac", "cd", "dc")
    policy = {"allowed": {"a": [], "c": ["d"]}, "exceptions": [
        dict(source="a", target="c", phase="eager", until="2026-01-02", reason="migration")]}
    before = boundaries.compare(base, new, policy, date(2026, 1, 1))
    assert before["inherited"] == [("a", "b", "eager")] and before["new"] == []
    assert before["waived"] == [("a", "c", "eager")]
    assert before["new_cycles"] == [("c", "d")] and before["inherited_cycles"] == [("a", "b")]
    after = boundaries.compare(base, new, policy, date(2026, 1, 2))
    assert after["expired"] == after["new"] == before["waived"] and not after["waived"]


def test_disposable_comparison_and_missing_checks(tmp_path, monkeypatch):
    from copy import deepcopy

    import quality
    monkeypatch.setenv("TEMP", str(tmp_path))
    config = quality.profile(dict(paths=["."], roots=["."], tests=["test_unit.py"], outputs=[], external=[], policy={}))
    files = {"test_unit.py": b"import os, pathlib\ndef test_ok():\n assert pathlib.Path(os.environ['DEVSTACK_CONFIG']).is_file()\n"}
    side = quality.inspect_source(files, config)
    side.update(environment=quality.fingerprint(), runs=[quality.run(files, config) for _ in range(2)])
    assert quality.assess(side, side) == "clean", side["runs"]
    changed = deepcopy(side)
    changed["environment"] = {}
    assert quality.assess(side, changed) == "environment-mismatch"
    for code, expected in [("def test_ok(): assert False", "regression"), ("def test_else(): pass", "missing-check"),
                           ("import pytest\ndef test_ok(): pytest.skip()", "missing-check")]:
        candidate = quality.run({"test_unit.py": code.encode()}, config)
        assert quality.assess(side, dict(side, runs=[candidate, candidate])) == expected
        assert quality.assess(side, dict(side, runs=[side["runs"][0], candidate])) == "unstable"


def test_partial_scan_and_package_root(tmp_path):
    put(tmp_path / "src/lib/__init__.py", "HELPER = 1")
    put(tmp_path / "src/lib/a.py", "from . import HELPER\nfrom .b import x")
    put(tmp_path / "src/lib/b.py", "x = 1")
    put(tmp_path / "src/ns/item.py", "")
    put(tmp_path / "tests/t.py", "import lib.a\nfrom ns import item")
    partial = codegraph.scan(tmp_path, ["tests"], ["src/lib/.."])
    assert not partial["errors"] and not partial["unresolved"]
    assert codegraph.graph_of(partial)["tests/t.py"] == {"src/lib/a.py", "src/ns/item.py"}
    package = codegraph.scan(tmp_path / "src/lib")
    assert not package["errors"] and not package["unresolved"]
    assert codegraph.graph_of(package)["a.py"] == {"__init__.py", "b.py"}


def test_profile_compares_snapshots_in_isolation(tmp_path, monkeypatch):
    import json
    import tempfile

    import quality

    put(tmp_path / "pytest.ini", "[pytest]\naddopts = --bad-external-option")
    put(tmp_path / "conftest.py", "raise AssertionError('foreign conftest')")
    alias = tmp_path / "alias"
    alias.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(alias / ".."))
    repo = tmp_path / "my repo"
    test = """import warnings, sample
from pathlib import Path
def test_value():
    warnings.warn(str(Path.cwd()))
    Path('result').write_text(str(sample.VALUE))
"""
    base = {"src/sample.py": "VALUE = 1", "tests/test_it.py": test, "src/removed.py": ""}
    put(repo / "src/sample.py", "VALUE = 2")
    put(repo / "src/added.py", "")
    put(repo / "tests/test_it.py", test.replace("\n", "\r\n"))
    put(repo / "src/ignored.py", "")
    def git(args):
        if "ls-tree" in args:
            return b"".join(f"100644 blob abc\t{name}\0".encode() for name in base)
        if "ls-files" in args:
            return "\0".join([*base, "src/added.py"]).encode()
        assert "--filters" in args
        return base[args[-1].split(":./")[1]].encode()
    monkeypatch.setattr(quality.subprocess, "check_output", git)
    monkeypatch.setattr(quality, "fingerprint", lambda: {})
    monkeypatch.setattr(codegraph, "git", lambda *args: "abc")
    config = tmp_path / "profile.json"
    put(config, json.dumps(dict(paths=["src", "tests"], roots=["src"], tests=["tests"], outputs=["result"],
                                external=[], policy={})))
    report = tmp_path / "compare.json"
    quality.main([str(repo), "HEAD", str(config), str(report)])
    result = json.loads(report.read_text())
    assert result["outcome"] == "regression"
    assert result["changes"]["files"] == ["src/added.py", "src/removed.py", "src/sample.py"]
    assert result["changes"]["line_endings_only"] == ["tests/test_it.py"]
    assert not result["changes"]["warnings"] and not result["architecture"]["new"]
    assert not (repo / "result").exists()


def test_package_root_and_namespace_members(tmp_path):
    pkg = tmp_path / "pkg"
    put(pkg / "__init__.py", "")
    put(pkg / "pkg.py", "")
    put(pkg / "client.py", "import pkg")
    default = codegraph.scan(pkg)
    assert not default["errors"] and codegraph.graph_of(default)["client.py"] == {"__init__.py"}
    put(pkg / "src/ns/item.py", "")
    put(pkg / "client.py", "import pkg.src.ns.item\nfrom ns import item, missing\nfrom .src.ns import item, missing")
    explicit = codegraph.scan(pkg, roots=["src"])
    assert explicit["unresolved"] == ["client.py:1: pkg.src.ns.item", "client.py:2: ns.missing",
                                      "client.py:3: .src.ns.missing"]
    assert codegraph.graph_of(explicit)["client.py"] == {"src/ns/item.py"}


def test_frozen_test_catches_weakened_candidate(monkeypatch):
    import buildreport
    import pytest
    import quality
    config = dict(paths=['.'], roots=['.'], external=[], tests=['test_value.py'], outputs=[], policy={})
    frozen = {'test_value.py': b'import sample\ndef test_value(): assert sample.x == 1'}
    base = dict(frozen, **{'sample.py': b'x=1'})
    changed = {'sample.py': b'x=2', 'test_value.py': b'def test_value(): pass'}
    monkeypatch.setattr(quality, 'snapshot', lambda repo, ref, paths: base if ref else changed)
    monkeypatch.setattr(quality, 'fingerprint', dict)
    report = quality.compare(None, 'base', config, frozen)
    assert report['outcome'] == 'regression'
    assert report['candidate']['files']['test_value.py'] == quality.digest(changed['test_value.py'])
    assert not buildreport.passed([{'rc': 'timeout'}] * 2, ['one'])
    assert not buildreport.passed([dict(rc=0, tests={'one': 'passed'})] * 2, ['one', 'two'])
    changed['conftest.py'] = b'raise AssertionError()'
    with pytest.raises(ValueError, match='configuration'):
        quality.compare(None, 'base', config, frozen)


def test_core_imports_the_extension_only_lazily():
    repo = Path(__file__).resolve().parents[1]
    roots = ["tools", "extensions/orchestration-ext/tools"]
    if not (repo / roots[1]).is_dir():
        return                                                       # a staged release holds the core only
    r = codegraph.scan(repo, roots, roots)
    into_ext = {(a, b, p) for a, b, p, _ in r["edges"] if a.startswith("tools/") and b.startswith("extensions/")}
    assert into_ext and all(p == "deferred" for _, _, p in into_ext), into_ext
