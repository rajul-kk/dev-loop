"""Isolated tests for dashboard.py read-only HTTP server and JSON API."""
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import dashboard
import learn
import loop
import stackconfig


def _setup_project(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    proj.mkdir()
    graph = proj / "tasks.json"
    graph.write_text(json.dumps({"tasks": {"a": {"what": "do <script>x</script>", "status": "todo", "owner": "student"},
                                           "b": {"what": "after a", "deps": ["a"], "status": "todo"}},
                                 "ambitions": {}}), encoding="utf-8")
    (proj / "handoff.md").write_text("Owner: pick option A\nBody line\n", encoding="utf-8")
    (proj / "context.md").write_text("- line 1\n- line 2\n", encoding="utf-8")
    (proj / "decisions.md").write_text("| D1 | 2026-12-19 | owner | ok |\n", encoding="utf-8")
    cfg_path = tmp_path / ".devstack.json"
    cfg_path.write_text(json.dumps({
        "tasks": str(graph),
        "modules": [],
        "orchestration": [],
        "resume_env": {"SECRET_TOKEN": "top-secret-value"},
        "notify": ["/usr/bin/notify", "--token=super-secret"],
    }), encoding="utf-8")
    monkeypatch.setenv("DEVSTACK_CONFIG", str(cfg_path))
    monkeypatch.setattr(stackconfig, "CFG", stackconfig.load(cfg_path))
    monkeypatch.setattr(dashboard.onboard.resume, "graphs", lambda now=None: [graph])
    monkeypatch.setattr(dashboard.onboard.resume, "transcripts", lambda prefix="": [])
    monkeypatch.setattr(loop, "TASKS", str(graph))
    return graph


def test_dashboard_http_endpoints_headers_and_read_only(tmp_path, monkeypatch):
    graph = _setup_project(tmp_path, monkeypatch)
    learn_before = learn.LOG.read_text(encoding="utf-8") if learn.LOG.exists() else None
    server = ThreadingHTTPServer(("127.0.0.1", 0), dashboard.make_handler(dashboard.State(str(graph))))
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/") as r:
            body = r.read().decode("utf-8")
            assert r.status == 200 and "Content-Security-Policy" in r.headers
            assert r.headers["X-Content-Type-Options"] == "nosniff"
            assert "dev-loop dashboard" in body
            assert "join('\\n')" in body and "join('\n')" not in body
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/overview") as r:
            raw = r.read().decode("utf-8")
            assert "top-secret-value" not in raw and "super-secret" not in raw
            ov = json.loads(raw)
            assert ov["config_summary"]["resume_env_configured"] is True
            assert ov["config_summary"]["notify_configured"] is True
            proj_idx = next(i for i, p in enumerate(ov["detect"]["projects"]) if p["path"] == graph.parent.resolve().as_posix())
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/inbox") as r:
            inb = json.loads(r.read().decode("utf-8"))
            assert inb["scope"].startswith("core ")
            assert len(inb["approvals"]) == 1 and len(inb["decisions"]) == 1
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/tasks?project={proj_idx}") as r:
            tk = json.loads(r.read().decode("utf-8"))
            assert tk["ready"] == ["a"] and len(tk["waves"]) == 2
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/context?project={proj_idx}&task=a") as r:
            cx = json.loads(r.read().decode("utf-8"))
            assert cx["owner_lines"] == ["pick option A"] and cx["brief"]["task"] == "a"
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ps") as r:
            ps_data = json.loads(r.read().decode("utf-8"))
            assert ps_data["scope"] == "core"
        for bad_url in (f"http://127.0.0.1:{port}/api/tasks?project=99",
                        f"http://127.0.0.1:{port}/api/context?project=../../etc/passwd"):
            try:
                urllib.request.urlopen(bad_url)
                raise AssertionError(f"expected 400 for {bad_url}")
            except urllib.error.HTTPError as exc:
                assert exc.code == 400
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/overview", method="POST", data=b"{}")
        try:
            urllib.request.urlopen(req)
            raise AssertionError("expected 405 for POST")
        except urllib.error.HTTPError as exc:
            assert exc.code == 405
        learn_after = learn.LOG.read_text(encoding="utf-8") if learn.LOG.exists() else None
        assert learn_after == learn_before
    finally:
        server.shutdown()
        server.server_close()
        t.join(timeout=2)


def test_dashboard_once_outputs_strict_json(tmp_path, monkeypatch, capsys):
    graph = _setup_project(tmp_path, monkeypatch)
    assert dashboard.main(["--once", "--tasks", str(graph)]) == 0
    snap = json.loads(capsys.readouterr().out)
    assert "overview" in snap and "inbox" in snap


def test_dashboard_malformed_tasks_returns_error_object(tmp_path, monkeypatch):
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "tasks.json").write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(dashboard.onboard.resume, "graphs", lambda now=None: [bad / "tasks.json"])
    monkeypatch.setattr(dashboard.onboard.resume, "transcripts", lambda prefix="": [])
    st = dashboard.State(str(bad / "tasks.json"))
    idx = next(i for i, p in enumerate(st.projects(False)) if p["path"] == bad.resolve().as_posix())
    res = st.tasks_view(str(idx))
    assert "error" in res and res["project"] == bad.resolve().as_posix()
