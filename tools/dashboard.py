"""Local read-only dashboard: what needs the owner, what is running, every project's tasks, notes and the machine.

CLI: python dashboard.py [--port 8765] [--tasks <tasks.json>] [--no-open | --app | --once | --shortcut]
     --app opens its own window and stops the server 10 minutes after that window closes;
     --shortcut adds that command to the Windows Start menu.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import agents
import dispatch
import handoffs
import launch
import loop
import onboard
import services
import slots
import stackconfig
import taskgraph
from dashboard_page import ICON, PAGE

CSP = ("default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; "
       "img-src 'self'; manifest-src 'self'; frame-ancestors 'none'")
HOSTS = ("127.0.0.1", "localhost")
MANIFEST = {"name": "dev-loop", "short_name": "dev-loop", "id": "/", "start_url": "/", "display": "standalone",
            "background_color": "#17211f", "theme_color": "#17211f",
            "icons": [{"src": "/icon.svg", "type": "image/svg+xml", "sizes": "any"}]}
FRESH_S, STALE_S = 30, 120
IDLE_CHECK_S, IDLE_CHECKS = 30, 20


def _core_ps_rows(now):
    rows = []
    sources = [
        ("agents", lambda: [("agent", n, "", f"down until {downs[n]['until']}" if n in downs else "in service",
                             f"{', '.join(e['roles'])} via {e['channel'] or '?'}")
                            for downs in [agents.downs(now)] for n, e in sorted(agents.registry().items())]),
        ("handoffs", lambda: [("handoff", h, "", handoffs.state(x, now),
                               f"{x['agent']} {x['kind']}" + (f" for {x['task']}" if x.get("task") else ""))
                              for h, x in sorted(handoffs.load().items()) if x["state"] in handoffs.OPEN]),
        ("jobs", lambda: [("job", h["job"], "", h.get("stale", "overdue, reserved" if h.get("overdue") else "running"),
                           f"{h['cls']} slot {h['id']}, {h['ram_gb']:g} GB")
                          for h in slots.holders(slots.ROOT, prune=False)]),
        ("queue", lambda: [("queued", t["job"], "", "waiting", f"{t['cls']} {t['ram_gb']:g} GB")
                           for t in dispatch.waiting(slots.ROOT)]),
        ("services", lambda: [("service", n, "", s, "") for n, s in sorted(services.view(now).items())]),
    ]
    for name, fn in sources:
        try:
            rows.extend(fn())
        except Exception as exc:  # noqa: BLE001
            rows.append(("error", name, "", "error", f"{type(exc).__name__}: {exc}"))
    return [{"kind": r[0], "id": r[1], "project": r[2], "state": r[3], "detail": r[4]} for r in rows]


def project_view(path, now=None):
    """One project's tasks, each with the state the page shows: done, dropped, running, you, ready or waiting."""
    path = Path(path)
    out = {"name": path.name, "path": path.as_posix(), "tasks": {}, "ambitions": {}, "problems": [], "clashes": {}}
    if not (path / "tasks.json").is_file():
        return out
    try:
        doc = taskgraph.load_doc(path / "tasks.json")
        tasks = doc["tasks"]
        ready = set(taskgraph.ready(tasks))
        for tid, t in tasks.items():
            claim, status = taskgraph.claim_state(t, now), t.get("status", "todo")
            live = bool(claim) and claim[0] == "live"
            if status != "todo":
                state = status
            elif live:
                state = "running"
            elif tid not in ready:
                state = "waiting"
            else:
                state = "ready" if t.get("owner", "agent") == "agent" else "you"
            out["tasks"][tid] = {
                "state": state, "what": t.get("what", ""), "deps": t.get("deps", []), "uses": t.get("uses", []),
                "serves": t.get("serves", []), "ended_by": t.get("ended_by", ""),
                "claim": {"agent": claim[1], "until": claim[2], "live": live} if claim else None}
        out["ambitions"] = {aid: {k: a[k] for k in ("what", "confidence", "state")}
                            for aid, a in taskgraph.ambition_view(doc).items()}
        out["problems"] = taskgraph.check(tasks) + taskgraph.ambition_problems(doc)
        out["clashes"] = taskgraph.clashes(tasks, sorted(ready))
    except Exception as exc:  # noqa: BLE001
        out["error"] = f"{type(exc).__name__}: {exc}"
    return out


class State:
    """Read-only snapshots: task files are read on every call, slow machine discovery is cached and renewed behind it."""

    def __init__(self, tasks_path=None):
        self.tasks_path = tasks_path or stackconfig.CFG["tasks"]
        self._lock, self._busy, self._slow = threading.Lock(), False, None

    @property
    def warm(self):
        return self._slow is not None

    def _discover(self):
        det = onboard.detect(include_processes=False)
        health = loop.status(argparse.Namespace(tasks=self.tasks_path), scan=False,
                             only=("timer", "memory", "skills", "learning"))
        self._slow = (time.monotonic(), {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "project_paths": [p["path"] for p in det["projects"] if p["has_tasks"] or p["has_handoff"]],
            "machine": det["machine"],
            "config": {k: det["config"][k] for k in ("autonomy", "modules", "configured", "path")},
            "sessions": [{k: s[k] for k in ("sid8", "cwd", "idle_min")} for s in det["threads"]["sessions"]],
            "errors": det["sources_errors"],
            "health": health,
        })

    def _renew(self):
        try:
            self._discover()
        finally:
            self._busy = False

    def slow(self, refresh=False):
        """Cached discovery; a copy past FRESH_S is served while a new one is built, one past STALE_S is not."""
        with self._lock:
            age = time.monotonic() - self._slow[0] if self._slow else None
            if refresh or age is None or age > STALE_S:
                self._discover()
            elif age > FRESH_S and not self._busy:
                self._busy = True
                threading.Thread(target=self._renew, daemon=True).start()
            return self._slow[1]

    def inbox(self, graphs):
        if stackconfig.ext_tools() and stackconfig.CFG["orchestration"]:
            import inbox as ext_inbox
            return ext_inbox.structured()
        _, buckets, _ = loop.core_inbox_items(graphs)
        extra = loop.core_blockers(graphs)
        return {"decisions": buckets["decisions"], "blockers": buckets["blockers"] + extra["blockers"], "budgets": [],
                "flags": extra["flags"], "errors": buckets["errors"] + extra["errors"]}

    def ps(self):
        now = datetime.now()
        if stackconfig.ext_tools() and stackconfig.CFG["orchestration"]:
            import ps as ext_ps
            return [dict(zip(("kind", "id", "project", "state", "detail"), r)) for r in ext_ps.rows(now)]
        return _core_ps_rows(now)

    def snapshot(self, refresh=False):
        slow = self.slow(refresh)
        projects = [project_view(p) for p in slow["project_paths"]]
        graphs = [Path(p["path"]) / "tasks.json" for p in projects if p["tasks"] or "error" in p]
        return {**slow, "projects": projects, "inbox": self.inbox(graphs), "ps": self.ps()}

    def notes(self, project):
        """The plain-text records of one listed project; any other path is refused."""
        if project not in self.slow()["project_paths"]:
            raise ValueError("unknown project")

        def lines(name):
            f = Path(project) / name
            return f.read_text(encoding="utf-8", errors="replace").splitlines() if f.is_file() else []
        return {"handoff": lines("handoff.md"), "log": lines("context.md")[-60:], "decisions": lines("decisions.md")[-40:]}


def page(snapshot=None):
    """The page with `snapshot` inlined, so the first paint needs no request."""
    data = json.dumps(snapshot, allow_nan=False, default=str).replace("<", "\\u003c")
    return PAGE.replace("__SNAPSHOT__", data)


def make_handler(state):
    """Build a read-only HTTP request handler bound to `state`."""
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _send(self, code, ctype, body):
            data = body.encode("utf-8")
            tag = f'"{hashlib.sha1(data).hexdigest()}"'
            if code == 200 and self.headers.get("If-None-Match") == tag:
                code, data = 304, b""
            self.send_response(code)
            for k, v in (("Content-Type", ctype), ("Content-Length", str(len(data))), ("ETag", tag),
                         ("Content-Security-Policy", CSP), ("X-Content-Type-Options", "nosniff"),
                         ("Cache-Control", "no-cache")):
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def _json(self, code, obj):
            self._send(code, "application/json; charset=utf-8", json.dumps(obj, allow_nan=False, default=str))

        def do_GET(self):
            self.server.idle_checks = 0
            url = urllib.parse.urlsplit(self.path)
            qs = dict(urllib.parse.parse_qsl(url.query))
            try:
                if urllib.parse.urlsplit("//" + self.headers.get("Host", "")).hostname not in HOSTS:
                    return self._json(403, {"error": "this dashboard answers only to 127.0.0.1 and localhost"})
                if url.path == "/":
                    return self._send(200, "text/html; charset=utf-8", page(state.snapshot() if state.warm else None))
                if url.path == "/api/snapshot":
                    return self._json(200, state.snapshot(qs.get("refresh") == "1"))
                if url.path == "/api/notes":
                    return self._json(200, state.notes(qs.get("project")))
                if url.path == "/manifest.webmanifest":
                    return self._send(200, "application/manifest+json", json.dumps(MANIFEST))
                if url.path == "/icon.svg":
                    return self._send(200, "image/svg+xml", ICON)
                return self._json(404, {"error": "not found"})
            except ValueError as exc:
                return self._json(400, {"error": str(exc)})
            except Exception as exc:  # noqa: BLE001
                return self._json(500, {"error": f"{type(exc).__name__}: {exc}"})

        do_HEAD = do_GET

        def _deny(self):
            self._json(405, {"error": "read-only dashboard"})

        do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _deny

    return Handler


class Server(ThreadingHTTPServer):
    """One server per port: on Windows, address reuse would let a second one bind the same port."""
    allow_reuse_address = os.name != "nt"
    daemon_threads = True
    idle_checks = 0

    def stop_when_idle(self):
        """Counts checks, not clock time, so waking from sleep does not stop the server of an open window."""
        while self.idle_checks < IDLE_CHECKS:
            time.sleep(IDLE_CHECK_S)
            self.idle_checks += 1
        self.shutdown()


def already_running(url):
    try:
        with urllib.request.urlopen(url + "manifest.webmanifest", timeout=1) as r:
            return json.load(r).get("name") == MANIFEST["name"]
    except (OSError, ValueError):
        return False


def open_window(url, app):
    """Open `url` in a Chromium window of its own for `app`, else in the default browser."""
    roots = [os.environ.get(k) for k in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")]
    found = [Path(r, p) for p in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe")
             for r in roots if r]
    found += [Path(w) for n in ("microsoft-edge", "google-chrome", "chromium") if (w := shutil.which(n))]
    browser = next((b for b in found if b.is_file()), None)
    if app and browser:
        launch.spawn([str(browser), f"--app={url}"])
    else:
        webbrowser.open(url)


def add_shortcut(folder=None):
    """Write a Start menu shortcut that runs `dashboard --app` without a console; returns its path."""
    if sys.platform != "win32":
        raise SystemExit("--shortcut is for Windows; elsewhere install the open page from the browser's menu")
    link = Path(folder or Path(os.environ["APPDATA"], "Microsoft/Windows/Start Menu/Programs")) / "dev-loop.lnk"
    script = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:DL_LINK);$s.TargetPath=$env:DL_EXE;"
              "$s.Arguments=$env:DL_ARGS;$s.Description='dev-loop dashboard';$s.Save()")
    tool = Path(stackconfig.CFG["tools_dir"]) / "devloop.py"
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True, env={
        **os.environ, "DL_LINK": str(link), "DL_EXE": str(Path(sys.executable).with_name("pythonw.exe")),
        "DL_ARGS": f'"{tool}" dashboard --app'})
    return link


def main(argv=None):
    ap = argparse.ArgumentParser(prog="dashboard.py", description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--tasks", default=None)
    mode = ap.add_mutually_exclusive_group()
    for flag in ("--no-open", "--app", "--once", "--shortcut"):
        mode.add_argument(flag, action="store_true")
    a = ap.parse_args(argv)
    if a.shortcut:
        print(f"added {add_shortcut()}")
        return 0
    state = State(a.tasks)
    if a.once:
        print(json.dumps(state.snapshot(), indent=2, allow_nan=False, default=str))
        return 0
    url = f"http://127.0.0.1:{a.port}/"
    if already_running(url):
        print(f"{url} (already running)")
        if not a.no_open:
            open_window(url, a.app)
        return 0
    try:
        server = Server(("127.0.0.1", a.port), make_handler(state))
    except OSError as exc:
        raise SystemExit(f"port {a.port} is taken by another program ({exc}); choose one with --port")
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    threading.Thread(target=state.slow, daemon=True).start()
    print(url, flush=True)
    if not a.no_open:
        open_window(url, a.app)
    if a.app:
        threading.Thread(target=server.stop_when_idle, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
