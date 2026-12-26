"""Tests for the dashboard server (dashboard.py) and the MCP server that shows the same page (mcp_server.py)."""
import json
import sqlite3
import subprocess
import threading
import urllib.error
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timedelta

import dashboard
import eventlog
import flags
import learn
import loop
import mcp_server
import onboard
import pytest
import stackconfig


@pytest.fixture
def graph(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    proj.mkdir()
    path = proj / "tasks.json"
    claim = {"agent": "x:1", "until": "2999-01-01T00:00:00+00:00", "attempt": "claim-token"}
    path.write_text(json.dumps({"tasks": {
        "a": {"what": "do </script><b>x</b>", "status": "todo", "owner": "student"},
        "b": {"what": "after a", "deps": ["a"], "status": "todo"},
        "c": {"what": "held", "status": "todo", "claim": claim},
        "d": {"what": "free", "status": "todo"},
        "e": {"what": "old", "status": "done"}}, "ambitions": {}}), encoding="utf-8")
    (proj / "handoff.md").write_text("Owner: pick option A\nBody line\n", encoding="utf-8")
    (proj / "context.md").write_text("- line 1\n- line 2\n", encoding="utf-8")
    cfg_path = tmp_path / ".devstack.json"
    cfg_path.write_text(json.dumps({
        "tasks": str(path), "modules": [], "orchestration": [],
        "resume_env": {"SECRET_TOKEN": "top-secret-value"}, "notify": ["/usr/bin/notify", "--token=super-secret"],
    }), encoding="utf-8")
    monkeypatch.setenv("DEVSTACK_CONFIG", str(cfg_path))
    for k, v in stackconfig.load(cfg_path).items():    # in place: modules hold `from stackconfig import CFG`
        monkeypatch.setitem(stackconfig.CFG, k, v)
    monkeypatch.setattr(dashboard.onboard.resume, "graphs", lambda now=None: [path])
    monkeypatch.setattr(dashboard.onboard.resume, "transcripts", lambda prefix="": [])
    monkeypatch.setattr(loop, "TASKS", str(path))
    monkeypatch.setattr(eventlog, "LOG", tmp_path / "events.jsonl")
    monkeypatch.setattr(dashboard, "t3_threads", lambda: {"env": "E", "threads": {
        "1": {"id": "T1", "title": "holder"}, "zz": {"id": "T2", "title": "other"}}})
    return path


TOKEN = "test-token"


@contextmanager
def serving(graph):
    server = dashboard.Server(("127.0.0.1", 0), dashboard.make_handler(dashboard.State(str(graph)), TOKEN))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@pytest.fixture
def get(graph):
    with serving(graph) as port:
        def request(path, method="GET", headers=None, body=None):
            req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method, headers=headers or {},
                                         data=None if body is None else json.dumps(body).encode())
            try:
                with urllib.request.urlopen(req) as r:
                    return r.status, r.headers, r.read().decode("utf-8")
            except urllib.error.HTTPError as exc:
                return exc.code, exc.headers, exc.read().decode("utf-8")
        request.origin = f"http://127.0.0.1:{port}"
        yield request


def test_dashboard_snapshot_has_no_secrets_or_side_effects(graph, get):
    learn_before = learn.LOG.read_text(encoding="utf-8") if learn.LOG.exists() else None
    code, headers, raw = get("/api/snapshot")
    assert code == 200 and headers["X-Content-Type-Options"] == "nosniff" and "Content-Security-Policy" in headers
    assert not [s for s in ("top-secret-value", "super-secret", "claim-token") if s in raw]
    snap = json.loads(raw)
    project = next(p for p in snap["projects"] if p["path"] == graph.parent.resolve().as_posix())
    assert {k: t["state"] for k, t in project["tasks"].items()} == {
        "a": "you", "b": "waiting", "c": "running", "d": "ready", "e": "done"}
    assert "pick option A" in snap["inbox"]["decisions"][0]["text"]
    assert snap["t3"] == {"env": "E", "threads": {"1": {"id": "T1", "title": "holder"}}}
    assert project["waves"] == [["a", "c", "d"], ["b"]] and project["stuck"] == []
    assert {"Question from proj: pick option A", "proj: a is waiting for you"} <= {
        a["text"] for a in snap["alerts"]}
    assert (learn.LOG.read_text(encoding="utf-8") if learn.LOG.exists() else None) == learn_before


def test_dashboard_shows_task_edits_at_once_and_unchanged_data_as_304(graph, get):
    tag = {"If-None-Match": get("/api/snapshot")[1]["ETag"]}
    assert get("/api/snapshot", headers=tag)[0] == 304
    graph.write_text(graph.read_text(encoding="utf-8").replace('"free"', '"renamed"'), encoding="utf-8")
    code, _, raw = get("/api/snapshot", headers=tag)
    assert code == 200 and "renamed" in raw


def test_dashboard_page_inlines_the_snapshot_safely(get):
    assert 'id="boot">null</script>' in get("/")[2] and f'content="{TOKEN}"' in get("/")[2]
    get("/api/snapshot")
    body = get("/")[2]
    assert r"do \u003c/script>" in body and "do </script>" not in body


def test_dashboard_refuses_requests_outside_its_read_only_local_boundary(graph, get):
    project = graph.parent.resolve().as_posix()
    assert json.loads(get(f"/api/notes?project={project}")[2])["log"] == ["- line 1", "- line 2"]
    assert get("/api/notes?project=../../etc")[0] == 400
    assert get("/api/notes")[0] == 400
    assert get("/api/snapshot", method="POST")[0] == 405
    assert get("/api/snapshot", headers={"Host": "evil.example:8765"})[0] == 403
    assert get("/nope")[0] == 404


def test_dashboard_manifest_names_an_icon_it_serves(get):
    manifest = json.loads(get("/manifest.webmanifest")[2])
    code, headers, _ = get(manifest["icons"][0]["src"])
    assert code == 200 and headers["Content-Type"] == manifest["icons"][0]["type"]


def test_dashboard_once_prints_one_json_snapshot(graph, capsys):
    assert dashboard.main(["--once", "--tasks", str(graph)]) == 0
    assert {"projects", "inbox", "ps", "machine"} <= set(json.loads(capsys.readouterr().out))


def test_dashboard_second_start_reuses_the_running_server(graph, capsys):
    with serving(graph) as port:
        assert dashboard.main(["--no-open", "--port", str(port)]) == 0
    assert "already running" in capsys.readouterr().out


def test_dashboard_app_server_stops_when_its_window_is_gone(graph, monkeypatch):
    monkeypatch.setattr(dashboard, "IDLE_CHECK_S", 0.01)
    server = dashboard.Server(("127.0.0.1", 0), dashboard.make_handler(None))
    threading.Thread(target=server.stop_when_idle, daemon=True).start()
    server.serve_forever()
    server.server_close()
    assert server.idle_checks == dashboard.IDLE_CHECKS


def test_dashboard_malformed_tasks_is_an_error_on_that_project(tmp_path):
    (tmp_path / "tasks.json").write_text("{not json", encoding="utf-8")
    view = dashboard.project_view(tmp_path)
    assert "error" in view and view["tasks"] == {}


def test_questions_show_for_projects_without_tasks_or_not_opted_in(graph, monkeypatch):
    empty = graph.parent.with_name("empty") / "tasks.json"
    empty.parent.mkdir()
    empty.write_text('{"tasks": {}, "ambitions": {}}', encoding="utf-8")
    empty.with_name("handoff.md").write_text("Owner: which venue\n", encoding="utf-8")
    monkeypatch.setattr(dashboard.onboard.resume, "graphs", lambda now=None: [graph, empty])
    state = dashboard.State(str(graph))
    for modules, opted in (([], []), (["orchestration-ext"], [str(empty.parent)])):
        monkeypatch.setitem(stackconfig.CFG, "modules", modules)
        monkeypatch.setitem(stackconfig.CFG, "orchestration", opted)
        asked = [d["text"] for d in state.snapshot(refresh=True)["inbox"]["decisions"]]
        assert any("which venue" in t for t in asked) and any("pick option A" in t for t in asked), modules


def test_mcp_server_shows_the_page_and_tells_the_model_little(graph):
    ask = [{"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}},
           {"method": "notifications/initialized"},
           {"id": 2, "method": "tools/list"},
           {"id": 3, "method": "tools/call", "params": {"name": "devloop_dashboard", "arguments": {}}},
           {"id": 4, "method": "resources/read", "params": {"uri": mcp_server.URI}},
           {"id": 5, "method": "resources/read", "params": {"uri": "file:///etc/passwd"}},
           {"id": 6, "method": "tools/call", "params": {"name": "other"}}]
    out = []
    mcp_server.serve(dashboard.State(str(graph)), ["not json\n", "\n", *(json.dumps(m) + "\n" for m in ask)], out.append)
    assert out[0]["error"]["code"] == -32700
    got = {m["id"]: m for m in out[1:]}
    assert sorted(got) == [1, 2, 3, 4, 5, 6]
    assert got[1]["result"]["protocolVersion"] == "2025-11-25"
    assert got[2]["result"]["tools"][0]["_meta"]["ui"]["resourceUri"] == mcp_server.URI
    text = got[3]["result"]["content"][0]["text"]
    assert "proj: needs the user: a; running: c; ready: d" in text and len(text) < 500
    page = got[4]["result"]["contents"][0]
    assert page["mimeType"] == mcp_server.MIME and 'id="boot">{' in page["text"] and 'devloop-token" content=""' in page["text"]
    assert "error" in got[5] and "error" in got[6]


def post(get, path, body, **headers):
    """A POST as the served page sends it; keyword headers override."""
    sent = {"Content-Type": "application/json", "X-Devloop-Token": TOKEN, "Origin": get.origin,
            **{k.replace("_", "-"): v for k, v in headers.items()}}
    return get(path, "POST", {k: v for k, v in sent.items() if v is not None}, body)


def test_dashboard_answer_records_a_decision_and_clears_the_question(graph, get):
    project, ask = graph.parent.resolve().as_posix(), {"question": "pick option A", "answer": "A | because cheap"}
    for bad in ({"X_Devloop_Token": None}, {"X_Devloop_Token": "wrong"}, {"Origin": "http://evil.example"},
                {"Content_Type": "text/plain"}):
        assert post(get, "/api/answer", {"project": project, **ask}, **bad)[0] == 403
    assert not (graph.parent / "decisions.md").exists()
    assert post(get, "/api/answer", {"project": "../../etc", **ask})[0] == 400
    assert post(get, "/api/answer", {"project": project, "question": "pick option A", "answer": " "})[0] == 400
    code, _, raw = post(get, "/api/answer", {"project": project, **ask})
    assert code == 200 and json.loads(raw) == {"decision": "D1"}
    rows = (graph.parent / "decisions.md").read_text(encoding="utf-8").splitlines()
    assert rows[0] == "# Decisions" and rows[-1].startswith("| D1 |") and "A \\| because cheap" in rows[-1]
    assert (graph.parent / "handoff.md").read_text(encoding="utf-8") == "Body line\n"
    assert post(get, "/api/answer", {"project": project, **ask})[0] == 409
    assert json.loads(get("/api/snapshot")[2])["inbox"]["decisions"] == []
    assert get("/api/answer", "PUT")[0] == 405


def test_dashboard_quiet_switch_turns_every_alert_off_and_on(get):
    assert post(get, "/api/quiet", {"on": True})[0] == 200
    assert flags.get("quiet") and json.loads(get("/api/snapshot")[2])["quiet"] is True
    assert post(get, "/api/quiet", {"on": False})[0] == 200
    assert flags.get("quiet") is None and json.loads(get("/api/snapshot")[2])["quiet"] is False
    assert post(get, "/api/quiet", {"on": True}, X_Devloop_Token=None)[0] == 403 and flags.get("quiet") is None


def test_dashboard_trail_gathers_events_decisions_and_log_lines(graph, get):
    project = graph.parent.resolve().as_posix()
    (graph.parent / "decisions.md").write_text("| D1 | x | owner | do d first | | | - |\n| D2 | about dd |\n",
                                                encoding="utf-8")
    (graph.parent / "context.md").write_text("- started d\n- odd line\n", encoding="utf-8")
    eventlog.emit("taskgraph", "claimed", task="d", tasks=str(graph))
    eventlog.emit("D-run", "end", rc=0)
    eventlog.emit("dd", "end", rc=0)
    t = json.loads(get(f"/api/trail?project={project}&task=d")[2])
    assert [e["job"] for e in t["events"]] == ["taskgraph", "D-run"]
    assert t["decisions"] == ["| D1 | x | owner | do d first | | | - |"] and t["log"] == ["- started d"]
    assert get(f"/api/trail?project={project}&task=nope")[0] == 400


def test_answer_rows_stay_inside_the_decisions_table(graph):
    state, dec = dashboard.State(str(graph)), graph.parent / "decisions.md"
    project = graph.parent.resolve().as_posix()
    dec.write_text(dashboard.DECISIONS_HEAD + "| D4 | x | y | z | w | v | - |\n\n## Notes\nkeep me\n", encoding="utf-8")
    assert state.answer(project, "pick option A", "B") == {"decision": "D5"}
    lines = dec.read_text(encoding="utf-8").splitlines()
    assert lines[4].startswith("| D4 |") and lines[5].startswith("| D5 |") and lines[-2:] == ["## Notes", "keep me"]
    dec.write_text("Some notes\n", encoding="utf-8")
    (graph.parent / "handoff.md").write_text("Owner: pick option A\n", encoding="utf-8")
    state.answer(project, "pick option A", "C")
    assert dec.read_text(encoding="utf-8").splitlines()[0] == "Some notes"
    assert dec.read_text(encoding="utf-8").splitlines()[-1].startswith("| D1 |")


def test_commits_match_the_task_id_as_a_whole_word(tmp_path):
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), *a], check=True, capture_output=True)
    git("init", "-q")
    for msg in ("feat: a1 first", "feat: a10 other", "fix(a1): second"):
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", msg)
    assert sorted(c["subject"] for c in dashboard.commits(tmp_path, "a1")) == ["feat: a1 first", "fix(a1): second"]


def test_code_health_rescans_only_on_change_and_lists_untangle_passes(tmp_path, monkeypatch):
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True,
                       capture_output=True)
    git("init", "-q")
    (tmp_path / "a.py").write_text("import b\n")
    (tmp_path / "b.py").write_text("X = 1\n")
    git("add", ".")
    git("commit", "-qm", "init")
    real, scans = dashboard.codegraph.counts, []
    monkeypatch.setattr(dashboard.codegraph, "counts", lambda r, ref=None: scans.append(ref) or real(r, ref))
    monkeypatch.setattr(dashboard.receipts, "LOG", tmp_path / "receipts.jsonl")
    cache = {}
    first = dashboard.code_health(tmp_path, cache, [])
    assert first["now"]["files"] == 2 and first["now"]["edges"] == 1 and first["passes"] == []
    assert dashboard.code_health(tmp_path, cache, []) == first and scans == [None]
    (tmp_path / "b.py").write_text("import a\n")                    # a <-> b: a cycle at startup
    assert dashboard.code_health(tmp_path, cache, [])["now"]["eager_cycles"] == 1 and scans == [None, None]
    dashboard.receipts.record("untangle", tmp_path, ["b.py"], log=dashboard.receipts.LOG)
    slow = {"before": 1.0, "after": 0.5, "change": -0.5, "noise": 0.1}
    eventlog.emit("bench", "faster", name="load", repo=str(tmp_path.resolve()), against="HEAD", seconds=slow, peak_gb=None)
    [s] = dashboard.code_health(tmp_path, cache, eventlog.tail(0))["speed"]
    assert (s["name"], s["verdict"], s["seconds"]) == ("load", "faster", slow)
    [p] = dashboard.code_health(tmp_path, cache, [])["passes"]
    assert (p["before"]["eager_cycles"], p["after"]["eager_cycles"]) == (0, 1)
    assert dashboard.code_health(tmp_path / "missing", cache, []) is None
    subprocess.run(["git", "init", "-q", str(tmp_path / "fresh")], check=True)
    assert dashboard.code_health(tmp_path / "fresh", cache, []) is None                 # no commit yet: no tab


def test_timeline_marks_failures_results_and_late_jobs():
    now = datetime(2026, 1, 2, 12, 0)
    events = [{"t": "2026-01-01T09:00:00", "job": "old", "event": "end", "rc": "1"},
              {"t": "2026-01-02T08:00:00", "job": "a", "event": "started"},
              {"t": "2026-01-02T09:00:00", "job": "a", "event": "end", "rc": "2"},
              {"t": "2026-01-02T09:30:00", "job": "g", "event": "recorded", "verdict": "PASS"},
              {"t": "2026-01-02T09:40:00", "job": "oom", "event": "failed", "reason": "oom"},
              {"t": "2026-01-02T09:50:00", "job": "done", "event": "end", "rc": "0"},
              {"t": "2026-01-02T07:59:00", "job": "dead", "event": "started"},
              {"t": "2026-01-02T10:10:00", "job": "handoffs", "event": "failed", "id": "h1"},
              {"t": "2026-01-02T10:00:00", "job": "taskgraph", "event": "done"}]
    holders = [{"job": "slow", "start": "2026-01-02T11:00:00", "expected_min": 60, "cls": "medium"},
               {"job": "quick", "start": "2026-01-02T11:30:00", "expected_min": 60, "cls": "light"},
               {"job": "dead", "start": "2026-01-02T08:00:00", "expected_min": 5, "cls": "light", "stale": "process gone"},
               {"job": "nopid", "start": "2026-01-02T09:00:00", "expected_min": 5, "cls": "light", "stale": "overdue"},
               {"job": "done", "start": "2026-01-02T09:00:00", "expected_min": 5, "cls": "light"}]
    runs = {r["job"]: r for r in dashboard.timeline(events, holders, now, {"medium": 1.5, "light": 0.1})}
    assert sorted(runs) == ["a", "done", "g", "nopid", "oom", "quick", "slow"] and runs["nopid"]["state"] == "overdue"
    assert runs["oom"]["state"] == "failed" and runs["done"]["state"] == "ok"
    assert runs["a"]["state"] == "failed" and runs["a"]["start"] == "2026-01-02T08:00:00"
    assert runs["g"]["state"] == "ok" and runs["g"]["verdict"] == "PASS"
    assert runs["slow"]["state"] == "running" and runs["slow"]["due"] == "2026-01-02T12:30:00"
    assert runs["quick"]["state"] == "running" and runs["quick"]["due"] == "2026-01-02T12:30:00"
    assert dashboard.timeline([], holders[:1], now + timedelta(hours=1))[0]["state"] == "overdue"


def test_dashboard_loop_change_previews_then_applies_exactly_what_it_showed(graph, get):
    cfg = stackconfig.config_path()
    before = cfg.read_bytes()
    ask = {"preset": "no-triage", "set": ["review=self"]}
    assert post(get, "/api/loop", ask, X_Devloop_Token=None)[0] == 403
    code, _, raw = post(get, "/api/loop", ask)
    shown = json.loads(raw)
    assert code == 200 and not shown["applied"] and '+    "preset": "no-triage"' in shown["diff"]
    assert "super-secret" not in raw and "top-secret-value" not in raw and cfg.read_bytes() == before
    assert post(get, "/api/loop", {**ask, "diff": "something else"})[0] == 409 and cfg.read_bytes() == before
    assert json.loads(post(get, "/api/loop", {**ask, "diff": shown["diff"]})[2])["applied"]
    assert json.loads(cfg.read_text(encoding="utf-8")) == {**json.loads(before), "loop": {"preset": "no-triage", "review": "self"}}
    event = eventlog.tail(0)[-1]
    assert event["job"] == "owner" and event["event"] == "loop" and event["source"] == "dashboard" and onboard.rollback_config(event["record"]) is not None
    assert cfg.read_bytes() == before
    assert post(get, "/api/loop", {**ask, "diff": shown["diff"]})[0] == 200
    snap = json.loads(get("/api/snapshot?refresh=1")[2])
    assert snap["config"]["loop"].startswith("no-triage with changes")
    assert snap["loop_form"]["preset"] == "no-triage" and snap["loop_form"]["steps"]["review"] == "self"
    assert json.loads(post(get, "/api/loop", ask)[2])["diff"] == ""
    assert post(get, "/api/loop", {**ask, "diff": shown["diff"]})[0] == 409
    full = {"preset": "full", "set": []}
    back = json.loads(post(get, "/api/loop", full)[2])["diff"]
    assert post(get, "/api/loop", {**full, "diff": back})[0] == 200 and "loop" not in json.loads(cfg.read_text(encoding="utf-8"))


def test_config_changed_since_it_was_read_is_not_overwritten(graph):
    cfg = stackconfig.config_path()
    before = cfg.read_bytes()
    with pytest.raises(LookupError):
        onboard.apply_config(cfg, {"loop": {"docs": False}}, expect={"tasks": "older"})
    assert cfg.read_bytes() == before


def test_loop_form_offers_the_full_loop_for_an_invalid_setting(graph):
    stackconfig.config_path().write_text('{"loop": {"preset": "no-triage", "docs": "maybe"}}', encoding="utf-8")
    form = dashboard.loop_form()
    assert form["preset"] == "full" and form["steps"] == stackconfig.LOOP_STEPS


@pytest.mark.parametrize("body", [{"preset": None, "set": []}, {"preset": "full", "set": "x"},
                                  {"preset": "full", "set": ["review=maybe"]}, {"preset": "full", "set": [5]}])
def test_dashboard_loop_change_refuses_bad_input(get, body):
    assert post(get, "/api/loop", body)[0] == 400


def test_upkeep_lists_loose_ends_in_the_records(tmp_path):
    claim = {"agent": "x:1", "until": "2000-01-01T00:00:00+00:00", "attempt": "t"}
    (tmp_path / "tasks.json").write_text(json.dumps({"tasks": {
        "a": {"what": "x", "status": "todo", "claim": claim}, "b": {"what": "y", "status": "running"}},
        "ambitions": {}}), encoding="utf-8")
    (tmp_path / "context.md").write_text("- x\n" * 401, encoding="utf-8")
    out = dashboard.project_view(tmp_path)["upkeep"]
    assert len(out) == 3 and out[0].startswith("a") and "b is marked running but nobody holds it" in out[1]
    assert "context.md has 401 lines" in out[2]


def test_t3_threads_reads_session_titles_and_tolerates_no_database(tmp_path):
    assert dashboard.t3_threads(tmp_path) == {}
    (tmp_path / "environment-id").write_text("env1\n", encoding="utf-8")
    con = sqlite3.connect(tmp_path / "statev2.sqlite")
    con.executescript("""
        CREATE TABLE orchestration_v2_projection_provider_threads (thread_id TEXT, payload_json TEXT);
        CREATE TABLE orchestration_v2_projection_threads (thread_id TEXT, title TEXT, deleted_at TEXT);
        INSERT INTO orchestration_v2_projection_provider_threads VALUES
          ('t1', '{"nativeThreadRef": {"nativeId": "abcdef1234"}}'), ('t2', '{"nativeThreadRef": {"nativeId": "gone9999"}}'),
          ('t3', '{}');
        INSERT INTO orchestration_v2_projection_threads VALUES ('t1', 'Live', NULL), ('t2', 'Gone', '2026'),
          ('t3', 'No id', NULL);
    """)
    con.commit()
    con.close()
    assert dashboard.t3_threads(tmp_path) == {"env": "env1", "threads": {"abcdef12": {"id": "t1", "title": "Live"}}}
