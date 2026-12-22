"""Tests for the automatic lint checks: each fires on the recorded mistake and stays quiet on its fix."""
import hashlib
import json
import os
from pathlib import Path

import autolint
import claimcheck
import hooks
import learn
import memlint
import pytest
import stackconfig


@pytest.mark.parametrize("suffix, lint, bad, good", [
    (".py", "L143", 'subprocess.run(["bash", "x.sh"])', "subprocess.run([sys.executable, 'x.py'])"),
    (".py", "L162", 'raw = cfg.get("loop") or {}', 'raw = cfg.get("loop", {})'),
    (".py", "L162", 'raw = config["agents"] or []', "names = found or []"),
    (".py", "L162", "x = cfg.get(n) or {}", "x = (cfg.get(n) or {}) if isinstance(cfg.get(n), dict) else {}"),
    (".sh", "L72", "#!/bin/bash\npip install .\npytest\necho done\n", "#!/bin/bash\nset -euo pipefail\npip install .\npytest\n"),
    (".sh", "L72", "#!/bin/bash\nmake a\nmake b\n", "#!/bin/bash\nset -u\ncd x\ndocker run \\\n  image \\\n  cmd\n"),
])
def test_each_check_fires_on_the_mistake_and_not_on_the_fix(suffix, lint, bad, good):
    assert [i for _, i, _ in autolint.check_text(suffix, bad)] == [lint]
    assert autolint.check_text(suffix, good) == []


def test_unparsable_python_gives_nothing():
    assert autolint.check_text(".py", "def f(:\n") == []


@pytest.mark.parametrize("pins, line", [("run/pins.sha256", "{h}  drafts/p2.md\n"), ("gates/f1/pins.json", '{{"drafts/p2.md": "{h}"}}')])
def test_an_edit_to_a_pinned_file_is_reported_until_it_is_restored(tmp_path, pins, line):
    (tmp_path / "tasks.json").write_text("{}", encoding="utf-8")
    doc = tmp_path / "drafts" / "p2.md"
    doc.parent.mkdir()
    doc.write_bytes(b"draft")
    p = tmp_path / pins
    p.parent.mkdir(parents=True)
    p.write_text(line.format(h=hashlib.sha256(b"draft").hexdigest()), encoding="utf-8")
    assert autolint.check_edit(doc, "draft") == []
    doc.write_bytes(b"draft with a note")
    assert [i for i, _ in autolint.check_edit(doc, "")] == ["L83"]


@pytest.mark.skipif(os.name != "nt", reason="junctions are a Windows link")
def test_a_broken_folder_link_does_not_stop_the_pin_search(tmp_path):
    import _winapi
    (tmp_path / "tasks.json").write_text("{}", encoding="utf-8")
    (tmp_path / "target").mkdir()
    (tmp_path / "data").mkdir()
    _winapi.CreateJunction(str(tmp_path / "target"), str(tmp_path / "data" / "link"))
    (tmp_path / "target").rmdir()
    doc = tmp_path / "a.md"
    doc.write_bytes(b"new")
    (tmp_path / "pins.sha256").write_text("0" * 64 + "  a.md", encoding="utf-8")
    assert autolint.broken_pins(doc) == ["pins.sha256"]


def test_the_edit_hook_reports_only_lines_the_edit_wrote_and_logs_the_hit(tmp_path):
    f = tmp_path / "a.py"
    f.write_text('import subprocess\nsubprocess.run(["bash", "old.sh"])\nsubprocess.run(["bash", "new.sh"])\n', encoding="utf-8")
    out = hooks.comment_check({"tool_input": {"file_path": str(f), "new_string": 'subprocess.run(["bash", "new.sh"])'}})
    text = out["hookSpecificOutput"]["additionalContext"]
    assert "L143 line 3" in text and "line 2" not in text
    assert learn.report(entries=[])["hits"] == {"L143": 1}


def test_a_crash_in_autolint_keeps_the_comment_findings(monkeypatch, capsys):
    monkeypatch.setattr(autolint, "check_edit", lambda *a: 1 / 0)
    out = hooks.comment_check({"tool_input": {"file_path": "b.py", "new_string": "y = 2  # was fixed 8 Nov"}})
    assert "Trim now" in out["hookSpecificOutput"]["additionalContext"]
    assert "ZeroDivisionError" in capsys.readouterr().err


def test_a_file_outside_any_project_does_not_search_the_home_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    (tmp_path / "notes").mkdir()
    doc = tmp_path / "notes" / "a.md"
    doc.write_bytes(b"new")
    (tmp_path / "pins.sha256").write_text("0" * 64 + "  notes/a.md", encoding="utf-8")
    assert autolint.broken_pins(doc) == []


def test_an_edit_that_adds_a_second_unchecked_step_is_reported(tmp_path):
    sh = tmp_path / "a.sh"
    sh.write_text("#!/bin/bash\npip install .\npytest\n", encoding="utf-8")
    assert [i for i, _ in autolint.check_edit(sh, "pytest\n")] == ["L72"]


def test_a_drive_root_is_not_searched(tmp_path, monkeypatch):
    root = Path(tmp_path.anchor)
    monkeypatch.setattr(autolint, "project_root", lambda p: root)
    monkeypatch.setattr(Path, "home", lambda: Path("Z:/home"))
    monkeypatch.setattr(os, "walk", lambda r: pytest.fail(f"searched {r}"))
    doc = tmp_path / "a.md"
    doc.write_bytes(b"x")
    assert autolint.broken_pins(doc) == []


def test_a_pin_file_that_cannot_be_read_is_skipped_alone(tmp_path, monkeypatch):
    (tmp_path / "tasks.json").write_text("{}", encoding="utf-8")
    doc = tmp_path / "a.md"
    doc.write_bytes(b"new")
    for name in ("a_pins.sha256", "b_pins.sha256"):
        (tmp_path / name).write_text("0" * 64 + "  a.md", encoding="utf-8")
    real = Path.read_text

    def read_text(self, *a, **k):
        if self.name == "a_pins.sha256":
            raise PermissionError(self)
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "read_text", read_text)
    assert autolint.broken_pins(doc) == ["b_pins.sha256"]


def test_claimcheck_compares_a_written_sign_and_ignores_code_blocks(tmp_path):
    (tmp_path / "tasks.json").write_text("{}", encoding="utf-8")
    (tmp_path / "r.json").write_text('{"delta": -0.4215, "gain": 0.1234}', encoding="utf-8")
    doc = tmp_path / "README.md"
    doc.write_text("From `r.json`: +0.4215, -0.1234, -0.4215, fell by 0.4215.\n```\nrun `example.json`\n```\n", encoding="utf-8")
    assert claimcheck.check(doc) == ([(1, "+0.4215"), (1, "-0.1234")], 0, 4, [])


def test_claimcheck_lists_numbers_no_cited_file_holds(tmp_path):
    (tmp_path / "tasks.json").write_text("{}", encoding="utf-8")
    (tmp_path / "r.json").write_text(json.dumps({"rmse": 1.23456, "share": 0.4215}), encoding="utf-8")
    doc = tmp_path / "README.md"
    doc.write_text("From `r.json` and `gone.csv`:\nRMSE 1.2346 K, share 42.15%, gain 0.14 K, near 0.4.\n```\n9.999\n```\n", encoding="utf-8")
    assert claimcheck.check(doc) == ([(2, "0.14")], 1, 4, ["gone.csv"])


def test_a_finding_decided_twice_is_one_repeat(tmp_path):
    log = tmp_path / "l.jsonl"
    ref = learn.finding("r", "should", "renamed key", "L1", log, {"L1"})
    learn.decide(ref, "missed", "L1", "again at triage", log, {"L1"})
    r = learn.report(log, entries=[("L1", "a", "manual", "f", "")])
    assert r["repeats"] == {"L1": 1} and r["make_check"] == []


def test_a_check_that_is_often_wrong_is_named(tmp_path, monkeypatch):
    log = tmp_path / "l.jsonl"
    monkeypatch.setattr(memlint, "lint_entries", lambda *a: [])
    for _ in range(6):
        learn.hit("L1", "x.py", log)
    learn.false_alarm("L1", "fixed set", log)
    assert learn.report(log, entries=[])["noisy"] == []
    learn.false_alarm("L1", "fixed set", log)
    with pytest.raises(SystemExit, match="not a lint id"):
        learn.main(["false", "bash", "x"])
    learn.main(["false", "L143", "a lint this machine has no text for"])
    assert "often wrong, narrow or drop: L1" in learn.summary(learn.report(log, entries=[]))


@pytest.mark.parametrize("key", sorted(set(stackconfig.DEFAULTS) - {"loop"}))
def test_a_config_value_of_the_wrong_type_is_refused_by_name(tmp_path, key):
    path = tmp_path / "c.json"
    path.write_text(json.dumps({key: stackconfig.DEFAULTS[key]}), encoding="utf-8")
    stackconfig.load(path)
    for bad in (None, {"a": 1} if isinstance(stackconfig.DEFAULTS[key], list) else ["a"]):
        path.write_text(json.dumps({key: bad}), encoding="utf-8")
        with pytest.raises(ValueError, match=f"{key}: expected"):
            stackconfig.load(path)
