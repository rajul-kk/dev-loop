"""Tests for the orchestration-ext extension: away powers, inbox, usage budgets, ps and staged releases."""
import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2] / "tools")]
import hooks
import slots
import stackconfig
import taskgraph
from test_looptools import _learn_log, graph  # noqa: F401  shared fixtures


@pytest.fixture(autouse=True)
def _ext_on(tmp_path, monkeypatch):
    """The extension installed and every project under tmp_path opted in."""
    monkeypatch.setitem(stackconfig.CFG, "skills_dir", str(HERE.parents[2]))
    monkeypatch.setitem(stackconfig.CFG, "modules", [stackconfig.EXT])
    monkeypatch.setitem(stackconfig.CFG, "orchestration", [str(tmp_path)])
    monkeypatch.chdir(tmp_path)


def test_away_grants_only_the_configured_powers_in_scope(graph, monkeypatch, capsys):  # noqa: F811
    import devloop
    import flags
    import loop
    monkeypatch.setitem(flags.CFG, "away_powers", ["resend-review"])
    monkeypatch.chdir(graph.parent)
    with pytest.raises(SystemExit):
        flags.main(["can", "resend-review"])                                       # not away
    devloop.main(["away", "--here", "--for", "2d", "travelling"])
    flags.main(["can", "resend-review"])                                            # the cwd's project counts
    assert "away:resend-review" in capsys.readouterr().out
    for argv in (["can", "pass-bars"], ["can", "resend-review", "note"]):
        with pytest.raises(SystemExit):
            flags.main(argv)                                                        # not granted; extra words
    monkeypatch.chdir(graph.parent.parent)
    monkeypatch.setitem(flags.CFG, "tasks", "")
    with pytest.raises(SystemExit):
        flags.main(["can", "resend-review"])                                       # away is another project's
    assert flags.can("resend-review", ("all", flags.project_scope(graph)), datetime.now() + timedelta(days=3)) is None
    devloop.main(["pause", "--scope", flags.project_scope(graph)])
    loop.show(loop.status(None))
    out = capsys.readouterr().out
    assert out.index("PAUSED pause") < out.index("AWAY away")                      # the pause reads first
    devloop.main(["unpause", "--scope", flags.project_scope(graph)])
    monkeypatch.setitem(flags.CFG, "away_powers", "resend-review")
    with pytest.raises(SystemExit):
        flags.main(["can", "resend-review", "--scope", flags.project_scope(graph)])
    loop.show(loop.status(None))
    assert "may decide: nothing (away_powers" in capsys.readouterr().out
    monkeypatch.chdir(graph.parent)
    devloop.main(["back", "--here"])
    assert flags.get("away", (flags.project_scope(graph),)) is None

def test_ps_joins_sessions_agents_handoffs_jobs_and_services_without_writing(graph, tmp_path, monkeypatch, capsys):  # noqa: F811
    import agents
    import devloop
    import handoffs
    import ps
    import resume
    import services
    taskgraph.claim(graph, "b", "rev:thread12")                                    # a delegated claim
    tr = tmp_path / "abcd1234-0000.jsonl"
    tr.write_text("", encoding="utf-8")
    monkeypatch.setattr(resume, "graphs", lambda now=None: [graph])
    monkeypatch.setattr(resume, "transcript", lambda sid8: tr if sid8 == "abcd1234" else None)
    monkeypatch.setattr(resume, "running_cmdlines", lambda: "claude --resume abcd1234-0000")
    monkeypatch.setitem(agents.CFG, "agents", {"rev": {"roles": ["reviewer"], "channel": "thread 12"}})
    handoffs.send("a-review", "rev", task="a", graph=graph)
    handoffs.send("other-review", "rev", task="a", graph=tmp_path / "elsewhere" / "tasks.json")
    devloop.main(["pause", "--scope", "agent:rev"])
    monkeypatch.setattr(slots, "ROOT", tmp_path / "slots-root")
    stale = slots.ROOT / "slots" / "s1.json"
    stale.parent.mkdir(parents=True)
    stale.write_text(json.dumps({"id": "s1", "job": "j", "cls": "medium", "ram_gb": 2, "expected_min": 1,
                                 "pid": None, "start": "2026-01-01T00:00:00"}), encoding="utf-8")
    monkeypatch.setattr(services, "view", lambda now=None: 1 / 0)
    monkeypatch.setattr(ps.dispatch, "waiting", lambda root: [{"job": "next", "cls": "light", "ram_gb": 1.0}])
    rows = {(r[0], r[1]): r for r in ps.rows()}
    assert rows["queued", "next"][3:] == ("waiting", "light 1 GB")
    assert rows["session", "opus:abcd1234"][2:] == ("proj", "running", "holds a; waits on a-review")
    assert rows["claim", "rev:thread12"][3:] == ("no session here PAUSED", "holds b")
    assert rows["agent", "rev"][3:] == ("in service PAUSED", "reviewer via thread 12; has a-review, other-review")
    assert rows["handoff", "a-review"][3:] == ("sent", "rev review for a")
    assert rows["job", "j"][3] == "overdue" and stale.exists()                     # shown, not cleaned up
    assert rows["error", "services"][3:] == ("error", "ZeroDivisionError: division by zero")
    handoffs.path().write_text("{", encoding="utf-8")
    rows = {(r[0], r[1]): r for r in ps.rows()}
    assert rows["error", "handoffs"][3] == "error" and ("session", "opus:abcd1234") in rows
    capsys.readouterr()
    devloop.main(["ps"])
    assert capsys.readouterr().out.startswith("KIND ")
    with pytest.raises(SystemExit):
        devloop.main(["ps", "--nope"])

def test_usage_counts_runs_in_a_window_and_warns_before_a_budget(monkeypatch, capsys):
    import agents
    import devloop
    import handoffs
    import loop
    import usage
    t0 = datetime.now().replace(microsecond=0)                                         # `usage list` reads the clock
    monkeypatch.setitem(usage.CFG, "budgets", {"rev": {"limit": 5, "per": "5h"}, "gpu": {"limit": 30, "per": "7d", "warn": 0.5}})
    monkeypatch.setitem(agents.CFG, "agents", {"rev": {"roles": ["reviewer"]}})
    usage.add("rev", 1, "old", now=t0 - timedelta(hours=5, seconds=1))           # just outside the window
    for i in range(4):
        handoffs.send(f"r{i}", "rev", now=t0 - timedelta(hours=4))                  # each send counts one run
    with pytest.raises(SystemExit):
        handoffs.send("r0", "rev")                                                  # a refused send counts nothing
    with monkeypatch.context() as m, pytest.raises(SystemExit, match="lock held"):
        m.setattr(usage, "add", lambda *a, **k: (_ for _ in ()).throw(SystemExit("lock held")))
        handoffs.send("r9", "rev", now=t0 - timedelta(hours=4))
    assert "r9" not in handoffs.load()
    with monkeypatch.context() as m, pytest.raises(OSError):
        m.setattr(taskgraph, "write_atomic", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
        handoffs.send("retry", "rev", now=t0)
    assert usage.used("rev", 5, t0) == 4
    handoffs.send("retry", "rev", now=t0 - timedelta(hours=6))
    assert usage.used("rev", 7, t0) == 6
    assert usage.used("rev", 5, t0) == 4
    assert usage.report(t0) == [("gpu", 0, 30, "7d", "ok"), ("rev", 4, 5, "5h", "warn")]
    assert usage.warnings(t0) == ["rev 4 of 5 in 5h (80%)"]
    usage.add("gpu", 15, "kaggle run", now=t0)
    assert usage.warnings(t0) == ["gpu 15 of 30 in 7d (50%)", "rev 4 of 5 in 5h (80%)"]  # exactly at its warn
    usage.add("rev", 1, now=t0)
    assert usage.report(t0)[1][4] == "over"
    usage.add("misc", 2, now=t0)
    devloop.main(["usage", "list"])
    out = capsys.readouterr().out
    assert "rev: 5 of 5 in 5h OVER" in out and "misc: 2 in the last 1d (no budget)" in out
    r = loop.status(type("A", (), {"tasks": None})())
    assert r["usage"] == ["gpu 15 of 30 in 7d (50%)", "rev 5 of 5 in 5h (100%) OVER"]
    for bad in ([], {"x y": {"limit": 1, "per": "1d"}}, {"r": {"limit": 0, "per": "1d"}}, {"r": {"limit": 1, "per": "1"}},
                {"r": {"limit": 1, "per": "1d", "warn": 2}}, {"r": {"limit": True, "per": "1d"}}, {"r": {"limit": float("inf"), "per": "1d"}},
                {"r": {"limit": 1}}):
        monkeypatch.setitem(usage.CFG, "budgets", bad)
        with pytest.raises(ValueError, match="budgets"):
            usage.budgets()
    assert "error" in loop.status(type("A", (), {"tasks": None})())["usage"]
    for _ in range(10):
        usage.add("tenth", 0.1, now=t0)
    monkeypatch.setitem(usage.CFG, "budgets", {"tenth": {"limit": 1, "per": "1d"}, "r": {"limit": 3, "per": "1d"}, "s": {"limit": 0.3333333, "per": "1d"}})
    usage.add("r", 2.4, now=t0)
    usage.add("s", 0.3333333, now=t0)
    assert [x[4] for x in usage.report(t0)] == ["warn", "over", "over"]   # r at 2.4 of 3 is 80%; floats must not slip under
    for argv in (["usage", "add"], ["usage", "add", "x", "-1"], ["usage", "add", "x", "inf"], ["usage", "nope"]):
        with pytest.raises(SystemExit):
            devloop.main(argv)

def test_can_is_bound_to_actual_graph_and_bad_flags_fail_closed(tmp_path, monkeypatch):
    import flags
    monkeypatch.setitem(flags.CFG, "away_powers", ["decide"])
    a, b = (tmp_path / x / "same folder" / "tasks.json" for x in ("a", "b"))
    for p in (a, b):
        p.parent.mkdir(parents=True)
        p.write_text(json.dumps({"tasks": {}}))
    monkeypatch.chdir(a.parent)
    with pytest.raises(SystemExit):
        flags.main(["set", "pause", "--scope", "project:ambiguous"])
    flags.main(["set", "pause", "--here"])
    assert hooks.session_pause(a, "s") and not hooks.session_pause(b, "s")
    flags.main(["clear", "pause", "--here"])
    flags.main(["set", "away", "--here"])
    flags.main(["can", "decide"])
    monkeypatch.chdir(b.parent)
    for opts in ([], ["--scope", flags.project_scope(a)]):
        with pytest.raises(SystemExit):
            flags.main(["can", "decide", *opts])
    for damaged in ([], {"pause|all": None}, {"away|all": {"name": "away", "scope": "all", "reason": "x", "t": "?", "until": 1}}):
        flags.path().write_text(json.dumps(damaged))
        assert flags.get("pause") and not flags.can("decide")
        with pytest.raises(SystemExit):
            flags.set_flag("away", "x")
        assert json.loads(flags.path().read_text()) == damaged
        flags.clear("pause")
        assert not flags.active()

def test_inbox_is_read_only_and_notifies_once_per_observed_episode(tmp_path, monkeypatch, capsys):
    import devloop
    import inbox
    import services
    import usage

    graph = tmp_path / "tasks.json"  # noqa: F811
    graph.write_text(
        json.dumps(
            {"tasks": {"ask": {"owner": "student", "what": "choose"}, "later": {"owner": "student", "deps": ["ask"]}}}
        )
    )
    graph.with_name("handoff.md").write_text("Owner: pick a date\nOwner: pick a date\n")
    bad = tmp_path / "bad.json"
    bad.write_text("{")
    monkeypatch.setattr(inbox.resume, "graphs", lambda now: [graph, bad])
    monkeypatch.setattr(inbox.handoffs, "pending", lambda now: {"late": "expired", "ok": "sent"})
    log = tmp_path / "delivered"
    cmd = [sys.executable, "-c", "import sys; open(sys.argv[1], 'ab').write(sys.stdin.buffer.read())", str(log)]
    for key, value in {
        "notify": cmd,
        "quiet_hours": ["22:00", "08:00"],
        "services": {},
        "budgets": {"runs": {"limit": 5, "per": "1d"}},
    }.items():
        monkeypatch.setitem(inbox.CFG, key, value)
    night = datetime(2026, 1, 1, 22)
    day = night + timedelta(hours=10)
    usage.add("runs", 4, now=night)
    devloop.main(["inbox", "--json"])
    rows = json.loads(capsys.readouterr().out)
    assert "expired:late" in rows and f"error:{bad.resolve()}" in rows and "later" not in str(rows)
    assert not (tmp_path / "notified.json").exists()
    services.tick(night)
    assert not log.exists()
    monkeypatch.setitem(inbox.CFG, "notify", [sys.executable, "-c", "raise SystemExit(1)"])
    services.tick(day)
    assert not (tmp_path / "notified.json").exists()
    monkeypatch.setitem(inbox.CFG, "notify", cmd)
    services.tick(day)
    services.tick(day)
    usage.add("runs", now=day)
    services.tick(day)
    services.tick(day + timedelta(days=2))
    usage.add("runs", 5, now=day + timedelta(days=2))
    services.tick(day + timedelta(days=2))
    text = log.read_text(encoding="utf-8")
    assert all(text.count(s) == 1 for s in ["choose", "pick a date", "WARN:", "Expired handoff: late"])
    assert text.count("OVER:") == 2


def test_quiet_flag_stops_inbox_alerts_and_leaves_no_backlog(tmp_path, monkeypatch):
    import flags
    import inbox

    graph = tmp_path / "tasks.json"  # noqa: F811
    graph.write_text(json.dumps({"tasks": {}}))
    hand = graph.with_name("handoff.md")
    hand.write_text("Owner: pick a date\n")
    monkeypatch.setattr(inbox.resume, "graphs", lambda now: [graph])
    monkeypatch.setattr(inbox.handoffs, "pending", lambda now: {})
    log = tmp_path / "delivered"
    monkeypatch.setitem(inbox.CFG, "notify", [sys.executable, "-c", "import sys; open(sys.argv[1], 'ab').write(sys.stdin.buffer.read())", str(log)])
    monkeypatch.setitem(inbox.CFG, "quiet_hours", [])
    monkeypatch.setitem(inbox.CFG, "budgets", {})
    day = datetime(2026, 1, 1, 12)
    flags.set_flag("quiet", "test")
    inbox.notify(day)
    assert not log.exists()
    flags.clear("quiet")
    inbox.notify(day)
    assert not log.exists()
    hand.write_text("Owner: pick a date\nOwner: pick a venue\n")
    inbox.notify(day)
    text = log.read_text(encoding="utf-8")
    assert "pick a venue" in text and "pick a date" not in text


def test_inbox_grouped_categorizes_and_core_status_scan_false(tmp_path, monkeypatch, capsys):
    import devloop
    import inbox
    import learn
    import loop
    import usage

    g = tmp_path / "tasks.json"
    g.write_text(json.dumps({"tasks": {"ask": {"owner": "student", "what": "approve"}}, "ambitions": {}}))
    g.with_name("handoff.md").write_text("Owner: pick preset\n")
    monkeypatch.setattr(inbox.resume, "graphs", lambda now: [g])
    monkeypatch.setitem(inbox.CFG, "budgets", {"runs": {"limit": 2, "per": "1d"}})
    usage.add("runs", 2)
    devloop.main(["inbox", "--grouped", "--json"])
    grouped = json.loads(capsys.readouterr().out)
    assert grouped["scope"].startswith("orchestration-ext")
    assert len(grouped["approvals"]) == 1 and len(grouped["decisions"]) == 1
    assert len(grouped["budgets"]) == 1
    monkeypatch.setattr(inbox.resume, "graphs", lambda now: 1 / 0)              # a given list skips discovery
    assert len(inbox.structured(graphs=[g])["approvals"]) == 1
    before = learn.LOG.read_text(encoding="utf-8") if learn.LOG.exists() else None
    import argparse
    loop.status(argparse.Namespace(tasks=str(g), json=True), scan=False)
    after = learn.LOG.read_text(encoding="utf-8") if learn.LOG.exists() else None
    assert after == before

@pytest.mark.parametrize("hours", [["22:00", "22:00"], ["12:60", "02:00"], "00:00", [1, 2]])
def test_inbox_refuses_invalid_quiet_hours(hours, monkeypatch):
    import inbox

    monkeypatch.setitem(inbox.CFG, "quiet_hours", hours)
    with pytest.raises(ValueError, match="quiet_hours"):
        inbox.quiet(datetime.now())

def test_release_only_switches_tested_compatible_versions(tmp_path, monkeypatch):
    import shutil

    import devloop
    import releases

    root = tmp_path / "release root"
    cfg = tmp_path / "config.json"
    cfg.write_text("{}")
    monkeypatch.setenv("DEVSTACK_CONFIG", str(cfg))
    monkeypatch.setenv("EVENTLOG", str(tmp_path / "events.jsonl"))
    source = tmp_path / "source"
    source.mkdir()
    for p in releases.files(releases.SOURCE):
        shutil.copy2(p, source)
    monkeypatch.setattr(releases, "SOURCE", source)
    args = ["releases", str(root)]
    pointer = root / "current.json"

    def run():
        return subprocess.check_output([sys.executable, "-B", str(root / "bin" / "probe.py")], text=True).strip()

    (source / "probe.py").write_text("import stackconfig; print('v1', stackconfig.CFG['tools_dir'])")
    (source / "test_looptools.py").write_text("def test_snapshot(): assert False")
    with pytest.raises(subprocess.CalledProcessError):
        devloop.main(args + ["stage", "bad"])
    assert not pointer.exists() and not (root / "versions" / "bad").exists()
    (source / "test_looptools.py").write_text(
        "import os, pathlib\ndef test_snapshot(): assert pathlib.Path(os.environ['DEVSTACK_CONFIG']).exists()"
    )
    devloop.main(args + ["stage", "one"])
    assert not pointer.exists()
    devloop.main(args + ["activate", "one"])
    assert run() == f"v1 {root / 'bin'}"
    for name in ("hook.sh", "with_slot.sh"):
        script = subprocess.check_output([sys.executable, "-B", str(root / "bin" / "release_entry.py"), f"x/{name}"], text=True)
        assert script == (root / "versions" / "one" / name).as_posix()
    cfg.write_text('{"tools_dir":"stable-alias"}')
    assert run() == "v1 stable-alias"
    cfg.write_text("{}")
    staged = subprocess.run([sys.executable, str(root / "bin" / "devloop.py"), *args, "stage", "duplicate"],
                            capture_output=True, text=True)
    assert staged.returncode and "orchestration-ext" in staged.stderr and not (root / "versions" / "duplicate").exists()
    (source / "probe.py").write_text("print('v2')")
    config = source / "stackconfig.py"
    config.write_text(config.read_text().replace("DEFAULTS = {", 'DEFAULTS = {"future": True,'))
    devloop.main(args + ["stage", "two"])
    cfg.write_text('{"future":true}')
    with pytest.raises(subprocess.CalledProcessError):
        devloop.main(args + ["activate", "two"])
    assert json.loads(pointer.read_text())["current"] == "one"
    cfg.write_text("{}")
    devloop.main(args + ["activate", "two"])
    assert run() == "v2"
    (root / "versions" / "two" / "probe.py").write_text("print(3)")
    devloop.main(args + ["rollback"])
    assert run().startswith("v1 ")
    with pytest.raises(SystemExit, match="changed"):
        devloop.main(args + ["activate", "two"])
    assert run().startswith("v1 ")

def test_inbox_distinguishes_unreadable_from_resolved(tmp_path, monkeypatch):
    import inbox

    graph, note = tmp_path / "tasks.json", tmp_path / "handoff.md"  # noqa: F811
    graph.write_text('{"tasks":{"ask":{"owner":"student","what":"choose"}}}')
    note.write_bytes(b"\xff")
    monkeypatch.setattr(inbox.resume, "graphs", lambda now: [graph])
    monkeypatch.setitem(inbox.CFG, "notify", ["send"])
    monkeypatch.setitem(inbox.CFG, "budgets", {})
    messages = []
    monkeypatch.setattr(inbox.subprocess, "run", lambda *a, **kw: messages.append(kw["input"]))
    now = datetime.now()
    inbox.notify(now)
    assert "choose" in messages[0] and "handoff.md" in messages[0]
    original = graph.read_text()
    graph.write_text("{")
    note.write_text("Owner: when?")
    inbox.notify(now)
    assert "when?" in messages[-1]
    graph.write_text(original)
    inbox.notify(now)
    assert len(messages) == 2

def test_inbox_rearms_after_resolution_even_if_another_delivery_fails(tmp_path, monkeypatch):
    import inbox

    monkeypatch.setattr(inbox.resume, "graphs", lambda now: [])
    monkeypatch.setitem(inbox.CFG, "budgets", {})
    monkeypatch.setitem(inbox.CFG, "notify", [sys.executable, "-c", "raise SystemExit(1)"])
    monkeypatch.setattr(inbox.handoffs, "pending", lambda now: {"new": "expired"})
    path = tmp_path / "notified.json"
    path.write_text('["expired:old"]')
    with pytest.raises(subprocess.CalledProcessError):
        inbox.notify(datetime.now())
    assert json.loads(path.read_text()) == []
    path.write_text("[[]]")
    monkeypatch.setitem(inbox.CFG, "notify", [sys.executable, "-c", "pass"])
    inbox.notify(datetime.now())
    assert json.loads(path.read_text()) == ["expired:new"]
