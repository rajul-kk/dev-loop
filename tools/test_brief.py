"""Restart brief: cold restart, the byte bound, late replies, changed evidence and damaged sources."""
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import brief
import eventlog
import evidence
import flags
import handoffs
import pytest
import taskgraph as tg
from test_evidence import evidence as build_evidence

START = datetime(2026, 12, 14, 9, 0).astimezone()


@pytest.fixture
def graph(tmp_path, monkeypatch):
    monkeypatch.setattr(handoffs.agents, "registry", lambda: {"rev": {}})
    path = tmp_path / "tasks.json"
    tg.save(path, {"demo": {"status": "todo", "what": "port the brief"}})
    (tmp_path / "goals.md").write_text("## Brief [task: demo]\nDone when the tests pass.\n\n## Other [task: x]\nno\n")
    (tmp_path / "decisions.md").write_text("| D1 | owner | demo first |\n| D2 | owner | other |\n")
    (tmp_path / "context.md").write_text("- old demo line\n- unrelated\n- new demo line\n")
    return path


def test_cold_restart_reads_only_current_records(graph, tmp_path):
    c = tg.claim(graph, "demo", "a")
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    env = dict(os.environ, EVENTLOG=str(tmp_path / "events.jsonl"))
    r = subprocess.run([sys.executable, str(Path(brief.__file__)), str(graph), "demo"], capture_output=True,
                       env=env, timeout=60, check=False)
    assert r.returncode == 0, r.stderr
    b = json.loads(r.stdout)
    assert len(r.stdout) <= brief.LIMIT and r.stdout.endswith(b"}\n") and not r.stdout.endswith(b"\r\n")
    assert (b["owner"], b["attempt"], b["lease"], b["evidence"], b["paused"]) == ("a", c["attempt"], "live", "none", None)
    assert (b["goal"], b["decisions"], b["log"]) == ("Done when the tests pass.", ["D1"],
                                                     ["- new demo line", "- old demo line"])
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_oversized_sources_are_dropped_and_named(graph, tmp_path):
    tg.claim(graph, "demo", "a")
    (tmp_path / "goals.md").write_text("## B [task: demo]\n" + "goal " * 300)
    (tmp_path / "context.md").write_text("demo " * 300)
    b = brief.brief(graph, "demo")
    assert len(brief.text(b).encode()) <= brief.LIMIT
    assert "goal" in b["omitted"] and len(json.dumps(b["log"][0])) == brief.LINE and "decisions" in b and b["attempt"]


def test_late_reply_to_an_earlier_attempt_is_labelled_and_receipt_is_separate(graph):
    tg.claim(graph, "demo", "a", hours=1, at=START)
    handoffs.send("r1", "rev", task="demo", graph=graph, now=START.replace(tzinfo=None) + timedelta(minutes=5))
    tg.claim(graph, "demo", "b", at=START + timedelta(hours=2))
    handoffs.mark("r1", "replied", now=START.replace(tzinfo=None) + timedelta(hours=3))
    handoffs.send("r2", "rev", task="demo", graph=graph, now=START.replace(tzinfo=None) + timedelta(hours=3))
    rows = brief.brief(graph, "demo", at=START + timedelta(hours=3))["handoffs"]
    assert rows["r1"] == {"state": "replied", "attempt": "earlier", "ended": False}
    assert rows["r2"]["attempt"] == "current"
    eventlog.emit("handoff-r1", "end", findings=0)
    assert brief.brief(graph, "demo", at=START + timedelta(hours=3))["handoffs"]["r1"]["ended"] is True


def test_changed_evidence_shows_stale(graph, tmp_path):
    tasks = tg.load(graph)
    tasks["demo"]["acceptance"] = {}
    tg.save(graph, tasks)
    attempt = tg.claim(graph, "demo", "a")["attempt"]
    build_evidence(tmp_path, attempt)
    tasks = tg.load(graph)
    tasks["demo"]["acceptance"] = {"manifest": "manifest.json",
                                   "pin": evidence.digest((tmp_path / "manifest.json").read_bytes())}
    tg.save(graph, tasks)
    assert brief.brief(graph, "demo")["evidence"] == "valid"
    (tmp_path / "helper.py").write_text("changed")
    assert brief.brief(graph, "demo")["evidence"] == "stale"


def test_damaged_sources_become_omissions(graph, tmp_path):
    tg.claim(graph, "demo", "a")
    handoffs.path().write_text("[]")
    (tmp_path / "decisions.md").write_bytes(b"\xff\xfe bad")
    b = brief.brief(graph, "demo")
    assert "handoffs (handoffs.json unreadable)" in b["omitted"]
    assert "decisions (decisions.md unreadable)" in b["omitted"] and b["goal"]


def test_reclaiming_a_live_claim_keeps_the_attempt_and_its_handoffs_current(graph):
    first = tg.claim(graph, "demo", "a", at=START)
    handoffs.send("r1", "rev", task="demo", graph=graph, now=START.replace(tzinfo=None) + timedelta(minutes=5))
    again = tg.claim(graph, "demo", "a", at=START + timedelta(minutes=10))
    assert (again["attempt"], again["at"]) == (first["attempt"], first["at"])
    assert brief.brief(graph, "demo", at=START + timedelta(minutes=11))["handoffs"]["r1"]["attempt"] == "current"


def test_ids_match_whole_words_sections_keep_subheadings_and_long_text_is_cut(graph, tmp_path, monkeypatch):
    tasks = tg.load(graph)
    tasks["demo-suite"] = {"status": "todo"}
    tg.save(graph, tasks)
    tg.claim(graph, "demo", "a")
    (tmp_path / "goals.md").write_text("## B [task: demo]\nGoal.\n### Steps\n1. x\n\n## C [task: demo-suite]\nno\n")
    (tmp_path / "decisions.md").write_text("| D1 | demo-suite only |\n| D2 | demo → first |\n", encoding="utf-8")
    (tmp_path / "context.md").write_text("- demo-suite only\n" + "".join(f"- demo {i} {'x' * 600}\n" for i in range(3)))
    flags.set_flag("pause", "r" * 2000)
    b = brief.brief(graph, "demo")
    assert b["goal"] == "Goal.\n### Steps\n1. x" and b["decisions"] == ["D2"]
    assert [line[:8] for line in b["log"]] == ["- demo 2", "- demo 1"] and "older log" in b["omitted"]
    assert b["paused"].startswith("pause") and len(brief.text(b).encode()) <= brief.LIMIT
    brief.text(b).encode("ascii")
    with pytest.raises(SystemExit, match="no task nope"):
        brief.brief(graph, "nope")


def test_newest_decisions_kept_rotated_receipts_seen_and_wide_text_bounded(graph, tmp_path):
    tg.claim(graph, "demo", "a")
    (tmp_path / "goals.md").write_text("## B [task: demo] (active)\nGoal.\n")
    (tmp_path / "decisions.md").write_text("".join(f"| D{i} | demo |\n" for i in range(1, 201)))
    (tmp_path / "context.md").write_text("- demo.v2 complete\n- x.demo shipped\n- demo done.\n")
    handoffs.send("r1", "rev", task="demo", graph=graph)
    flags.set_flag("pause", "\u7a0d" * 160)
    eventlog.emit("handoff-r1", "end", findings=0)
    eventlog.LOG.rename(eventlog.LOG.with_name(eventlog.LOG.stem + ".1.jsonl"))
    b = brief.brief(graph, "demo")
    assert len(brief.text(b).encode()) < brief.LIMIT and b["paused"] and b["goal"] == "Goal."
    assert b["decisions"][0] == "D200" and b["log"] == ["- demo done."]
    assert b["handoffs"]["r1"]["ended"] is True
