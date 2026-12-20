"""Tests for the read-only dashboard server (dashboard.py) and the MCP server that shows the same page (mcp_server.py)."""
import json
import threading
import urllib.error
import urllib.request
from contextlib import contextmanager

import dashboard
import learn
import loop
import mcp_server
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
    monkeypatch.setattr(stackconfig, "CFG", stackconfig.load(cfg_path))
    monkeypatch.setattr(dashboard.onboard.resume, "graphs", lambda now=None: [path])
    monkeypatch.setattr(dashboard.onboard.resume, "transcripts", lambda prefix="": [])
    monkeypatch.setattr(loop, "TASKS", str(path))
    return path


@contextmanager
def serving(graph):
    server = dashboard.Server(("127.0.0.1", 0), dashboard.make_handler(dashboard.State(str(graph))))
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
        def request(path, method="GET", headers=None):
            req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method, headers=headers or {})
            try:
                with urllib.request.urlopen(req) as r:
                    return r.status, r.headers, r.read().decode("utf-8")
            except urllib.error.HTTPError as exc:
                return exc.code, exc.headers, exc.read().decode("utf-8")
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
    assert (learn.LOG.read_text(encoding="utf-8") if learn.LOG.exists() else None) == learn_before


def test_dashboard_shows_task_edits_at_once_and_unchanged_data_as_304(graph, get):
    tag = {"If-None-Match": get("/api/snapshot")[1]["ETag"]}
    assert get("/api/snapshot", headers=tag)[0] == 304
    graph.write_text(graph.read_text(encoding="utf-8").replace('"free"', '"renamed"'), encoding="utf-8")
    code, _, raw = get("/api/snapshot", headers=tag)
    assert code == 200 and "renamed" in raw


def test_dashboard_page_inlines_the_snapshot_safely(get):
    assert 'id="boot">null</script>' in get("/")[2]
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
    assert page["mimeType"] == mcp_server.MIME and 'id="boot">{' in page["text"]
    assert "error" in got[5] and "error" in got[6]
