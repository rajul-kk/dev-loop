"""Local dashboard: what needs the owner, what is running, every project's tasks, plan, notes and the machine.
It changes records only when its own page answers an owner question, turns alerts off or on (the quiet flag) or
applies a change of the owner's loop.

CLI: python dashboard.py [--port 8765] [--tasks <tasks.json>] [--no-open | --app | --once | --shortcut]
     --app opens its own window and stops the server 10 minutes after that window closes;
     --shortcut adds that command to the Windows Start menu.
"""
import argparse
import difflib
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import agents
import codegraph
import dispatch
import eventlog
import flags
import handoffs
import launch
import loop
import onboard
import receipts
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
T3_DATA = Path.home() / ".t3" / "userdata"
BOOKKEEPING = ("services", "taskgraph", "resume", "inbox", "owner", "agents", "handoffs", "receipt", "stop-guard", "bench")  # event-log jobs that are not runs
STARTS = {"granted", "started"}
DECISIONS_HEAD = "# Decisions\n\n| id | date | who | decision | why | evidence | supersedes |\n|---|---|---|---|---|---|---|\n"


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


def upkeep(path, doc, now=None):
    """Loose ends a session should tidy in one project: goals out of step, idle ambitions, lapsed claims, old records."""
    out, tasks = [], doc["tasks"]
    goals = path / "goals.md"
    if goals.is_file():
        out += taskgraph.goals_check(tasks, goals.read_text(encoding="utf-8", errors="replace"))
    for aid, a in taskgraph.ambition_view(doc).items():
        if a["state"] == "needs-hash-out":
            out.append(f"Ambition {aid} has no open tasks: break it into the next ones, or ask whether it is achieved")
        elif a["state"] == "goals-done":
            out.append(f"Every task for ambition {aid} is done: set the next ones, or ask whether it is achieved")
    for tid, t in tasks.items():
        claim, status = taskgraph.claim_state(t, now), t.get("status", "todo")
        if claim and claim[0] == "expired" and status in ("todo", "running"):
            out.append(f"{tid}: the claim by {claim[1]} ran out at {claim[2][:16]}: renew it or release it")
        elif status == "running" and not claim:
            out.append(f"{tid} is marked running but nobody holds it: claim it or set it back to todo")
    log, hand = path / "context.md", path / "handoff.md"
    if log.is_file():
        with open(log, "rb") as f:
            n = sum(1 for _ in f)
        if n > 400:
            out.append(f"context.md has {n} lines: move all but the newest 100 to context-archive.md")
        if hand.is_file() and log.stat().st_mtime - hand.stat().st_mtime > 2 * 86400:
            when = datetime.fromtimestamp(hand.stat().st_mtime).strftime("%d %b")
            out.append(f"handoff.md was last written {when} and the log has moved on since: bring it up to date")
    return out


def project_view(path, now=None):
    """One project's tasks, each with the state the page shows (done, dropped, running, you, ready or waiting),
    its plan in waves and the loose ends to tidy."""
    path = Path(path)
    out = {"name": path.name, "path": path.as_posix(), "tasks": {}, "ambitions": {}, "problems": [], "clashes": {},
           "waves": [], "stuck": [], "upkeep": []}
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
                state = "you" if taskgraph.for_owner(t) else "ready"
            out["tasks"][tid] = {
                "state": state, "what": t.get("what", ""), "deps": t.get("deps", []), "uses": t.get("uses", []),
                "serves": t.get("serves", []), "ended_by": t.get("ended_by", ""),
                "claim": {"agent": claim[1], "until": claim[2], "live": live} if claim else None}
        out["ambitions"] = {aid: {k: a[k] for k in ("what", "confidence", "state")}
                            for aid, a in taskgraph.ambition_view(doc).items()}
        out["problems"] = taskgraph.check(tasks) + taskgraph.ambition_problems(doc)
        out["clashes"] = taskgraph.clashes(tasks, sorted(ready))
        out["waves"], out["stuck"] = taskgraph.waves(tasks)
        out["upkeep"] = upkeep(path, doc, now)
    except Exception as exc:  # noqa: BLE001
        out["error"] = f"{type(exc).__name__}: {exc}"
    return out


def timeline(events, holders, now, ratios=None, hours=24):
    """Runs started or ended in the last `hours`, oldest first: {job, start, end, state, note, due}. A run still going
    past its slot's expected minutes (stretched by the class's measured actual/expected ratio, never shrunk, so a
    fast class raises no early alarm) is overdue."""
    cut = (now - timedelta(hours=hours)).isoformat(timespec="seconds")
    runs, going = [], {}
    for e in events:
        job, ev = str(e.get("job", "")), e.get("event")
        if job in BOOKKEEPING or job.startswith("timer") or e.get("t", "") < cut:
            continue
        if ev in STARTS:
            going.setdefault(job, {"job": job, "start": e["t"], "end": None, "state": "running", "note": "", "due": None})
        elif ev in eventlog.FINISHED:
            failed = ev == "failed" or e.get("verdict") == "FAIL" or (
                ev in ("end", "run-end") and str(e.get("rc", "0")) not in ("0", "changed"))
            note = e.get("verdict") or (f"rc {e['rc']}" if "rc" in e else ev)
            runs.append({**going.pop(job, {"job": job, "start": None}), "end": e["t"],
                         "state": "failed" if failed else "ok", "note": str(note), "verdict": e.get("verdict"),
                         "due": None})
    ended = {r["job"]: r["end"] for r in runs}
    for h in holders:
        if h.get("stale") == "process gone" or ended.get(h["job"], "") >= h["start"]:
            going.pop(h["job"], None)
            continue
        r = going.pop(h["job"], None) or {"job": h["job"], "start": h["start"], "end": None, "state": "running",
                                          "note": "", "due": None}
        due = datetime.fromisoformat(h["start"]) + timedelta(
            minutes=float(h["expected_min"]) * max(1.0, (ratios or {}).get(h["cls"], 1.0)))
        r.update(due=due.isoformat(timespec="seconds"), note=f"{h['cls']} slot",
                 state="overdue" if now > due else "running")
        runs.append(r)
    runs += going.values()
    return sorted(runs, key=lambda r: r["start"] or r["end"])


def learning_view(now=None):
    """The learning log in numbers: open lessons, repeats, automatic checks, job estimates, and eight weekly counts."""
    import learn
    rep, recs, now = learn.report(), learn.records(), now or learn.now()
    weeks = []
    for i in range(8, 0, -1):
        lo, hi = (now - timedelta(weeks=i)).isoformat(), (now - timedelta(weeks=i - 1)).isoformat()
        got = [r for r in recs if lo <= r.get("t", "") < hi]
        weeks.append({"start": lo[:10], "found": sum(r.get("kind") == "incident" for r in got),
                      "repeats": sum(r.get("kind") == "decision" and r.get("outcome") == "missed" for r in got),
                      "lessons": sum(r.get("kind") == "decision" and r.get("outcome") in ("lint", "widened")
                                     for r in got)})
    return {"open": len(rep["open"]), "oldest_days": rep["oldest_days"], "repeats": sum(rep["repeats"].values()),
            "hits": sum(rep["hits"].values()), "enforced": rep["enforced"], "make_check": rep["make_check"],
            "timing": rep["timing"], "weeks": weeks}


def t3_threads(root=T3_DATA):
    """{"env", "threads": {session prefix: {"id", "title"}}} from T3 Code's own database (a private schema, so any
    change or absence gives {})."""
    try:
        env = (root / "environment-id").read_text(encoding="utf-8").strip()
        con = sqlite3.connect(f"file:{(root / 'statev2.sqlite').as_posix()}?mode=ro", uri=True, timeout=1)
        try:
            rows = con.execute(
                "SELECT json_extract(p.payload_json, '$.nativeThreadRef.nativeId'), t.thread_id, t.title "
                "FROM orchestration_v2_projection_provider_threads p "
                "JOIN orchestration_v2_projection_threads t ON t.thread_id = p.thread_id "
                "WHERE t.deleted_at IS NULL").fetchall()
        finally:
            con.close()
    except (OSError, sqlite3.Error):
        return {}
    return {"env": env, "threads": {str(n)[:8]: {"id": tid, "title": title} for n, tid, title in rows if n}}


def alerts(snap):
    """What a desktop alert may announce, each under an id that stays the same while it is open."""
    out = [{"id": x["id"], "text": f"Question from {Path(x['source']).name}: {x['text'][len(x['source']) + 2:]}"}
           for x in snap["inbox"]["decisions"]]
    out += [{"id": f"you:{p['path']}:{tid}", "text": f"{p['name']}: {tid} is waiting for you"}
            for p in snap["projects"] for tid, t in p["tasks"].items() if t["state"] == "you"]
    out += [{"id": x["id"], "text": x["text"]} for x in snap["inbox"]["blockers"]
            if x["kind"] in ("agent_down", "expired_handoff")]
    out += [{"id": f"run:{r['job']}:{r['end'] or r['start']}:{r['state']}",
             "text": f"{r['job']}: " + {"failed": "failed", "overdue": "is past its expected end"}.get(
                 r["state"], "result") + (f" ({r['note']})" if r["note"] else "")}
            for r in snap["timeline"] if r["state"] in ("failed", "overdue") or r.get("verdict")]
    return out


def code_health(path, cache, events):
    """A git project's code-graph counts (rescanned when its commit or Python files change), last untangle passes and speed checks."""
    path = Path(path).resolve()
    if not (path / ".git").exists():
        return None
    try:
        head = codegraph.git(path, "rev-parse", "--verify", "HEAD").strip()
    except subprocess.CalledProcessError:                   # no commit yet
        return None
    key = (head, tuple((f, s.st_mtime_ns, s.st_size) for f in codegraph.py_files(path) for s in [(path / f).stat()]))
    if cache.get(path, (None,))[0] != key:
        cache[path] = (key, codegraph.counts(path))
    passes = [{"t": r["t"], **r["graph"]} for r in eventlog.tail(0, receipts.LOG, tail_bytes=1 << 22)
              if r.get("job") == "receipt" and r.get("event") == "untangle" and r.get("repo") == str(path)
              and "before" in r.get("graph", {})]
    speed = [{"t": r["t"], "verdict": r["event"], **{k: r[k] for k in ("name", "seconds", "peak_gb")}}
             for r in events if r.get("job") == "bench" and r.get("repo") == str(path)]
    return {"now": cache[path][1], "passes": passes[-5:], "speed": speed[-5:]}


def _guarded(errors, name, fn, default):
    """fn(), or `default` with the error recorded under `name`, so one bad source leaves the rest of the view."""
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001
        errors[name] = f"{type(exc).__name__}: {exc}"
        return default


class State:
    """Snapshots: task files are read on every call, slow machine discovery is cached and renewed behind it."""

    def __init__(self, tasks_path=None, scan_code=True):
        self.tasks_path = tasks_path or stackconfig.CFG["tasks"]
        self._lock, self._busy, self._slow = threading.Lock(), False, None
        self._events = (None, [])
        self._scan, self._code, self._code_lock, self._code_cache = scan_code, {}, threading.Lock(), {}

    def events(self):
        """The event log's tail, read again only when the file has changed (each poll would read a megabyte)."""
        try:
            st = Path(eventlog.LOG).stat()
            key = (st.st_mtime_ns, st.st_size)
        except OSError:
            key = None
        if key is None or key != self._events[0]:
            self._events = (key, eventlog.tail(0))
        return self._events[1]

    @property
    def warm(self):
        return self._slow is not None

    def _discover(self):
        det = onboard.detect(include_processes=False)
        health = loop.status(argparse.Namespace(tasks=self.tasks_path), scan=False,
                             only=("timer", "memory", "skills", "learning"))
        errors = dict(det["sources_errors"])
        self._slow = (time.monotonic(), {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "project_paths": [p["path"] for p in det["projects"] if p["has_tasks"] or p["has_handoff"]],
            "machine": det["machine"],
            "config": {k: det["config"][k] for k in ("autonomy", "loop", "modules", "configured", "path")},
            "sessions": [{k: s[k] for k in ("sid8", "cwd", "idle_min")} for s in det["threads"]["sessions"]],
            "loop_form": loop_form(),
            "errors": errors,
            "health": health,
            "learning": _guarded(errors, "learning", learning_view, None),
            "t3": t3_threads(),
        })
        if self._scan and self._code_lock.acquire(blocking=False):
            threading.Thread(target=self._scan_code, args=(self._slow[1]["project_paths"],), daemon=True).start()

    def _scan_code(self, paths):
        """Each project's code health, off the request path (a scan takes seconds), one scan at a time."""
        try:
            out = {}
            for p in paths:
                try:
                    out[p] = code_health(p, self._code_cache, self.events())
                except Exception as exc:  # noqa: BLE001
                    out[p] = {"error": f"{type(exc).__name__}: {exc}"}
            self._code = out
        finally:
            self._code_lock.release()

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
            return ext_inbox.structured(graphs=graphs)
        _, buckets, _ = loop.core_inbox_items(graphs)
        extra = loop.core_blockers(graphs)
        return {"decisions": buckets["decisions"], "blockers": buckets["blockers"] + extra["blockers"], "budgets": [],
                "flags": extra["flags"], "errors": buckets["errors"] + extra["errors"]}

    def ps(self, graphs=None):
        now = datetime.now()
        if stackconfig.ext_tools() and stackconfig.CFG["orchestration"]:
            import ps as ext_ps
            return [dict(zip(("kind", "id", "project", "state", "detail"), r)) for r in ext_ps.rows(now, graphs)]
        return _core_ps_rows(now)

    def snapshot(self, refresh=False):
        slow = self.slow(refresh)
        errors, now = dict(slow["errors"]), datetime.now()
        projects = [{**project_view(p), "code": self._code.get(p)} for p in slow["project_paths"]]
        graphs = [Path(p["path"]) / "tasks.json" for p in projects if p["tasks"] or "error" in p]
        ratios = {c: m for c, (_, m) in (slow["learning"] or {}).get("timing", {}).items()}
        claimed = {t["claim"]["agent"].split(":")[-1][:8] for p in projects for t in p["tasks"].values() if t["claim"]}
        t3 = slow["t3"] or {}
        snap = {**slow, "errors": errors, "projects": projects, "inbox": self.inbox(graphs), "ps": self.ps(graphs),
                "timeline": _guarded(errors, "timeline", lambda: timeline(
                    self.events(), slots.holders(slots.ROOT, prune=False), now, ratios), []),
                "quiet": _guarded(errors, "flags", lambda: flags.get("quiet") is not None, False),
                "t3": {"env": t3.get("env"), "threads": {s: v for s, v in t3.get("threads", {}).items() if s in claimed}}}
        snap["alerts"] = alerts(snap)
        return snap

    def listed(self, project):
        """`project` as the snapshot spells it, if it is a listed project; any other path is refused."""
        for p in self.slow()["project_paths"]:
            if isinstance(project, str) and project and Path(project).resolve() == Path(p).resolve():
                return Path(p)
        raise ValueError("unknown project")

    def notes(self, project):
        """The plain-text records of one listed project."""
        root = self.listed(project)

        def lines(name):
            f = root / name
            return f.read_text(encoding="utf-8", errors="replace").splitlines() if f.is_file() else []
        return {"handoff": lines("handoff.md"), "log": lines("context.md")[-60:], "decisions": lines("decisions.md")[-40:]}

    def trail(self, project, tid):
        """Every record that names task `tid` of one listed project: its events, decisions, log lines and commits."""
        root = self.listed(project)
        task = taskgraph.load(root / "tasks.json").get(tid)
        if task is None:
            raise ValueError("unknown task")
        word = re.compile(rf"(?<![\w-]){re.escape(tid)}(?![\w-])", re.IGNORECASE)
        graph = (root / "tasks.json").resolve()
        low = tid.lower()
        events = [e for e in self.events() if (e.get("task") == tid and Path(e.get("tasks") or graph).resolve() == graph)
                  or str(e.get("job", "")).lower() == low or str(e.get("job", "")).lower().startswith(low + "-")]

        def lines(name):
            f = root / name
            text = f.read_text(encoding="utf-8", errors="replace") if f.is_file() else ""
            return [ln for ln in text.splitlines() if word.search(ln)]
        return {"acceptance": task.get("acceptance"), "events": events[-40:], "decisions": lines("decisions.md")[-20:],
                "log": lines("context.md")[-30:], "commits": commits(root, tid)}

    def answer(self, project, question, text):
        """Record the owner's answer to a handoff `Owner:` question: a decisions.md row, then the question's line
        removed, both under the project's task lock; LookupError once the question is gone."""
        root = self.listed(project)
        text = " ".join(str(text or "").split())
        if not isinstance(question, str) or not question.strip() or not text or len(text) > 2000:
            raise ValueError("send the question and an answer of at most 2000 characters")
        hand, dec = root / "handoff.md", root / "decisions.md"
        with taskgraph.locked(root / "tasks.json"):
            lines = hand.read_text(encoding="utf-8").splitlines(keepends=True) if hand.is_file() else []
            keep = [ln for ln in lines if not (ln.startswith("Owner: ") and ln[7:].strip() == question.strip())]
            if len(keep) == len(lines):
                raise LookupError("that question is no longer open")
            old = dec.read_text(encoding="utf-8") if dec.is_file() else ""
            n = max((int(m) for m in re.findall(r"^\|\s*D(\d+)\s*\|", old, re.MULTILINE)), default=0) + 1
            q, a = (s.replace("|", "\\|") for s in (" ".join(question.split()), text))
            row = f'| D{n} | {date.today().isoformat()} | owner, in the dashboard: "{a}" | {q}: {a} | ' \
                  f'the owner\'s answer to the handoff question | handoff.md | - |\n'
            rows = old.splitlines(keepends=True)
            last = max((i for i, ln in enumerate(rows) if ln.startswith("|")), default=None)
            if last is None:
                rows.append(("\n" if old.endswith("\n") else "\n\n" if old else "") + DECISIONS_HEAD)
                last = len(rows) - 1
            rows[last] += "" if rows[last].endswith("\n") else "\n"
            taskgraph.write_atomic(dec, "".join(rows[:last + 1] + [row] + rows[last + 1:]))
            taskgraph.write_atomic(hand, "".join(keep))
        eventlog.emit("inbox", "answered", project=root.as_posix(), decision=f"D{n}")
        return {"decision": f"D{n}"}


def commits(root, tid, limit=20):
    """Commits whose message names `tid` as a whole word, in the project's repo or else the repos one level below it."""
    word = re.compile(rf"(?<![\w-]){re.escape(tid)}(?![\w-])", re.IGNORECASE)

    def log(repo):
        # git's fixed-string grep finds candidates on every build (-P needs PCRE); the word match is done here
        r = subprocess.run(["git", "-C", str(repo), "log", "--all", "-F", "-i", f"--grep={tid}", "-n", str(10 * limit),
                            "--date=short", "--format=%h%x09%ad%x09%s%x1f%B%x00"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=10)
        recs = [rec.strip("\n").split("\x1f", 1) for rec in r.stdout.split("\x00") if "\x1f" in rec]
        return r.returncode, [dict(zip(("sha", "date", "subject", "repo"), [*head.split("\t", 2), repo.name]))
                              for head, msg in recs if head.count("\t") >= 2 and word.search(msg)]
    try:
        rc, found = log(root)
        if rc != 0:
            found = [c for d in sorted(root.iterdir()) if (d / ".git").exists() for c in log(d)[1]]
    except (OSError, subprocess.SubprocessError):
        return []
    return found[:limit]


def set_quiet(on):
    """Turn every dev-loop alert off (the quiet flag, scope all) or back on."""
    if on:
        flags.set_flag("quiet", "alerts turned off in the dashboard")
    else:
        flags.clear("quiet")


def loop_form():
    """What the loop picker offers: the current preset and steps, each preset's steps and the review modes."""
    cfg = stackconfig.load()
    try:
        stackconfig.loop_steps(cfg, strict=True)
        preset = cfg["loop"].get("preset", "full")
    except ValueError:
        preset = "full"
    return {"preset": preset, "steps": stackconfig.loop_steps(cfg),
            "presets": {k: {**stackconfig.LOOP_STEPS, **v} for k, v in stackconfig.LOOP_PRESETS.items()},
            "review": stackconfig.REVIEW_MODES}


def set_loop(body):
    """Preview a loop change or, given back the `diff` it showed, write it; LookupError if the config changed since."""
    sets = body.get("set")
    if not isinstance(sets, list) or not all(isinstance(s, str) for s in sets):
        raise ValueError("send `set` as a list of step=value strings")
    path = stackconfig.config_path()
    raw = onboard.read_raw_config(path)
    new = onboard.loop_patch(raw, body.get("preset"), sets)
    # The rest of the config can hold secrets, so the diff covers only the loop.
    old, now = (json.dumps({"loop": c.get("loop", {})}, indent=2).splitlines() for c in (raw, new))
    diff = "\n".join(list(difflib.unified_diff(old, now, n=99, lineterm=""))[3:])
    out = {"diff": diff, "warnings": onboard.release_warning(raw, new, stackconfig.load(path)), "applied": False}
    if "diff" in body:
        if not diff or body["diff"] != diff:
            raise LookupError("the config changed since this preview; preview it again")
        rec = onboard.apply_config(path, new, expect=raw)
        eventlog.emit("owner", "loop", loop=stackconfig.loop_describe(new), source="dashboard", record=rec.as_posix())
        out["applied"] = True
    return out


def page(snapshot=None, token=""):
    """The page with `snapshot` inlined, so the first paint needs no request; without `token` it offers no writes."""
    data = json.dumps(snapshot, allow_nan=False, default=str).replace("<", "\\u003c")
    return PAGE.replace("__TOKEN__", token).replace("__SNAPSHOT__", data)


def make_handler(state, token=None):
    """Build the HTTP request handler bound to `state`; writes need `token`, which only the served page carries."""
    token = token or secrets.token_urlsafe(24)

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
                    return self._send(200, "text/html; charset=utf-8", page(state.snapshot() if state.warm else None, token))
                if url.path == "/api/snapshot":
                    return self._json(200, state.snapshot(qs.get("refresh") == "1"))
                if url.path == "/api/notes":
                    return self._json(200, state.notes(qs.get("project")))
                if url.path == "/api/trail":
                    return self._json(200, state.trail(qs.get("project"), qs.get("task")))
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
            self._json(405, {"error": "this dashboard changes records only through its own page"})

        do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _deny

        def do_POST(self):
            self.server.idle_checks = 0
            path, host = urllib.parse.urlsplit(self.path).path, self.headers.get("Host", "")
            if path not in ("/api/answer", "/api/quiet", "/api/loop"):
                return self._deny()
            # Any web page can POST to 127.0.0.1; only this server's own page sends its origin and token.
            if (urllib.parse.urlsplit("//" + host).hostname not in HOSTS or self.headers.get("Origin") != f"http://{host}"
                    or not hmac.compare_digest(self.headers.get("X-Devloop-Token", ""), token)
                    or self.headers.get_content_type() != "application/json"):
                return self._json(403, {"error": "only this dashboard's own page may change records"})
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if not 0 < size <= 16384:
                    raise ValueError("send a JSON body of at most 16 KB")
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict):
                    raise ValueError("send a JSON object")
                if path == "/api/answer":
                    return self._json(200, state.answer(body.get("project"), body.get("question"), body.get("answer")))
                if path == "/api/loop":
                    return self._json(200, set_loop(body))
                set_quiet(body.get("on") is True)
                return self._json(200, {"quiet": body.get("on") is True})
            except LookupError as exc:
                return self._json(409, {"error": str(exc)})
            except ValueError as exc:
                return self._json(400, {"error": str(exc)})
            except SystemExit as exc:    # a held record lock
                return self._json(503, {"error": str(exc)})
            except Exception as exc:  # noqa: BLE001
                return self._json(500, {"error": f"{type(exc).__name__}: {exc}"})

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
    state = State(a.tasks, scan_code=not a.once)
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
