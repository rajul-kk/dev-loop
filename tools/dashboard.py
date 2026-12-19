"""Local read-only web dashboard for devloop status, inbox, tasks, agents, jobs and context.

CLI: python dashboard.py [--port 8765] [--tasks <tasks.json>] [--no-open] [--once]
"""
import argparse
import json
import sys
import time
import urllib.parse
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import agents
import brief
import dispatch
import handoffs
import loop
import onboard
import services
import slots
import stackconfig
import taskgraph

CSP = ("default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
       "connect-src 'self'; img-src 'none'; frame-ancestors 'none'")

HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>dev-loop dashboard</title>
<style>
:root{--bg:#f6f7f9;--card:#fff;--fg:#181c24;--muted:#5c6575;--bd:#dce1ea;--acc:#1f5eff;--warn:#b45309;--err:#b91c1c;--ok:#15803d}
@media(prefers-color-scheme:dark){:root{--bg:#0f1218;--card:#171b24;--fg:#e6eaf2;--muted:#9aa3b2;--bd:#283040;--acc:#6ea0ff;--warn:#f59e0b;--err:#f87171;--ok:#4ade80}}
*{box-sizing:border-box}body{margin:0;font:14px/1.45 system-ui,-apple-system,Segoe UI,sans-serif;background:var(--bg);color:var(--fg)}
header{display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between;padding:12px 20px;background:var(--card);border-bottom:1px solid var(--bd)}
h1{margin:0;font-size:16px}small,.muted{color:var(--muted)}.badge{display:inline-block;padding:2px 8px;border:1px solid var(--bd);border-radius:99px;font-size:12px}
nav{display:flex;flex-wrap:wrap;gap:6px;padding:10px 20px;border-bottom:1px solid var(--bd);background:var(--card)}
button,select{font:inherit;color:var(--fg);background:var(--card);border:1px solid var(--bd);border-radius:6px;padding:5px 10px;cursor:pointer}
button.active{border-color:var(--acc);color:var(--acc);font-weight:600}
main{max-width:1180px;margin:0 auto;padding:18px 20px;display:grid;gap:14px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px}
.card{background:var(--card);border:1px solid var(--bd);border-radius:8px;padding:14px}.card.wide{grid-column:1/-1}
.card h2{margin:0 0 8px;font-size:14px}.kv{display:grid;grid-template-columns:auto 1fr;gap:4px 12px;font-size:13px}
.twrap{overflow-x:auto}table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--bd);vertical-align:top}
pre{margin:6px 0 0;white-space:pre-wrap;word-break:break-word;font:12px/1.4 ui-monospace,Consolas,monospace;background:var(--bg);padding:8px;border-radius:6px}
.warn{color:var(--warn)}.err{color:var(--err)}.ok{color:var(--ok)}.hide{display:none}
</style>
</head>
<body>
<header>
  <div><h1>dev-loop dashboard</h1><small id="meta">Loading…</small></div>
  <div style="display:flex;gap:8px;align-items:center">
    <select id="projSel" aria-label="Project"></select>
    <button id="refreshBtn" type="button">Refresh</button>
    <span class="badge">read-only</span>
  </div>
</header>
<nav id="tabs">
  <button data-tab="overview" class="active" type="button">Overview</button>
  <button data-tab="inbox" type="button">Inbox</button>
  <button data-tab="tasks" type="button">Tasks</button>
  <button data-tab="ps" type="button">Running</button>
  <button data-tab="context" type="button">Context</button>
</nav>
<main id="view"></main>
<script>
const S={tab:'overview',proj:0,projects:[],overview:null,inbox:null,tasks:null,ps:null,ctx:null};
function el(t,p,c){const n=document.createElement(t);if(p)for(const[k,v]of Object.entries(p)){if(k==='class')n.className=v;else if(k==='text')n.textContent=v;else if(k==='onclick')n.onclick=v;else n.setAttribute(k,v);}if(c)for(const x of c)if(x!=null)n.append(typeof x==='string'?document.createTextNode(x):x);return n;}
function card(title,children,wide){return el('section',{class:wide?'card wide':'card'},[el('h2',{text:title}),...(Array.isArray(children)?children:[children])]);}
function kv(pairs){const g=el('div',{class:'kv'});for(const[k,v]of pairs){g.append(el('span',{class:'muted',text:k}),el('span',{text:v==null?'—':String(v)}));}return g;}
function table(cols,rows){if(!rows.length)return el('p',{class:'muted',text:'None.'});const t=el('table');t.append(el('thead',{},[el('tr',{},cols.map(c=>el('th',{text:c})))]));const tb=el('tbody');for(const r of rows)tb.append(el('tr',{},r.map(v=>el('td',{text:v==null?'—':String(v)}))));t.append(tb);return el('div',{class:'twrap'},[t]);}
async function get(u){const r=await fetch(u);if(!r.ok)throw new Error(r.status+' '+await r.text());return r.json();}
async function load(force){
  const q=force?'?refresh=1':'';
  const [ov,inb,ps]=await Promise.all([get('/api/overview'+q),get('/api/inbox'),get('/api/ps'+q)]);
  S.overview=ov;S.inbox=inb;S.ps=ps;S.projects=ov.detect.projects||[];
  const sel=document.getElementById('projSel');sel.replaceChildren();
  if(!S.projects.length)sel.append(el('option',{value:'0',text:'No projects'}));
  S.projects.forEach((p,i)=>{const o=el('option',{value:String(i),text:p.name+' ('+p.path+')'});if(i===S.proj)o.selected=true;sel.append(o);});
  if(S.proj>=S.projects.length)S.proj=0;
  if(S.projects.length){const [tk,cx]=await Promise.all([get('/api/tasks?project='+S.proj),get('/api/context?project='+S.proj)]);S.tasks=tk;S.ctx=cx;}
  document.getElementById('meta').textContent='Updated '+ov.generated_at+' · '+(ov.ext_enabled?'orchestration-ext':'core-only')+' · autonomy: '+(ov.detect.config.autonomy||'unset');
  render();
}
function renderOverview(){
  const d=S.overview.detect,m=d.machine,c=d.config;
  const g=el('div',{class:'grid'},[
    card('Configuration',kv([['Config',c.configured?'configured':'unconfigured'],['Autonomy',c.autonomy||'unset (defaults)'],['Modules',c.modules.join(', ')||'core only'],['Extension',c.ext_installed?'installed':'off'],['Staged',c.is_staged_release?'yes':'no']])),
    card('Machine & Limits',kv([['OS / Python',m.os+' / '+m.python],['CPUs',m.cpus],['RAM free',m.ram_free_gb+' / '+m.ram_total_gb+' GB'],['Slots',JSON.stringify(m.effective_limits.limits)],['Reserve / margin',m.effective_limits.os_reserve_gb+' / '+m.effective_limits.margin_gb+' GB'],['Env overrides',m.env_overrides.join(', ')||'none']])),
    card('Status Summary',kv([['Active flags',Array.isArray(S.overview.status.flags)?S.overview.status.flags.length:'error'],['Open handoffs',Array.isArray(S.overview.status.handoffs)?S.overview.status.handoffs.length:'error'],['Down agents',Array.isArray(S.overview.status.agents)?S.overview.status.agents.length:'error'],['Resume due',Array.isArray(S.overview.status.resume)?S.overview.status.resume.length:'error'],['Learning',S.overview.status.learning&&S.overview.status.learning.line||S.overview.status.learning&&S.overview.status.learning.error||'—']]),true),
  ]);
  const projs=card('Projects ('+d.projects.length+')',table(['Name','Path','Tasks','Orch','Open','Live Claims'],d.projects.map(p=>[p.name,p.path,p.has_tasks?'yes':'no',p.in_orchestration?'yes':'no',p.open_tasks,p.live_claims.length])));
  return [g,projs];
}
function renderInbox(){
  const inb=S.inbox,out=[card('Scope',el('p',{class:'muted',text:inb.scope}))];
  for(const k of ['approvals','decisions','blockers','budgets','flags','errors']){
    const rows=inb[k]||[];
    if(rows.length)out.push(card(k+' ('+rows.length+')',table(['Kind','Source','Detail'],rows.map(x=>[x.kind,x.source,x.text]))));
  }
  if(out.length===1)out.push(card('Inbox',el('p',{class:'ok',text:'All clear.'})));
  return out;
}
function renderTasks(){
  if(!S.tasks)return [card('Tasks',el('p',{class:'muted',text:'No project selected.'}))];
  if(S.tasks.error)return [card('Tasks',el('p',{class:'err',text:S.tasks.error}))];
  const t=S.tasks;
  const rows=Object.entries(t.tasks||{}).map(([id,v])=>[id,v.status,v.owner||'agent',(v.deps||[]).join(', ')||'—',v.claim?v.claim.agent:'—',v.what||'']);
  return [
    card('Plan ('+t.project+')',kv([['Ready',t.ready.join(', ')||'none'],['Waves',(t.waves||[]).map((w,i)=>'W'+(i+1)+': '+w.join(', ')).join(' | ')||'none'],['Clashes',(t.clashes||[]).map(c=>c.resource+': '+c.tasks.join(', ')).join(' | ')||'none'],['Problems',(t.problems||[]).join('; ')||'none']])),
    card('Tasks ('+rows.length+')',table(['ID','Status','Owner','Deps','Claim','Description'],rows)),
  ];
}
function renderPs(){
  const rows=(S.ps.rows||[]).map(r=>[r.kind,r.id,r.project,r.state,r.detail]);
  return [card('Running & Registered ('+S.ps.scope+')',table(['Kind','ID','Project','State','Detail'],rows))];
}
function renderContext(){
  if(!S.ctx)return [card('Context',el('p',{class:'muted',text:'No project selected.'}))];
  return [
    card('Handoff ('+S.ctx.project+')',el('div',{},[el('small',{class:'muted',text:'Age: '+(S.ctx.handoff_age||'absent')+' · Owner lines: '+(S.ctx.owner_lines||[]).length}),el('pre',{text:S.ctx.handoff_preview||'No handoff.md'})])),
    card('Recent context.md lines',el('pre',{text:(S.ctx.context_tail||[]).join('\n')||'No context.md'})),
    card('Recent decisions.md rows',el('pre',{text:(S.ctx.decisions_tail||[]).join('\n')||'No decisions.md'})),
  ];
}
function render(){
  const v=document.getElementById('view');v.replaceChildren();
  const nodes=S.tab==='overview'?renderOverview():S.tab==='inbox'?renderInbox():S.tab==='tasks'?renderTasks():S.tab==='ps'?renderPs():renderContext();
  for(const n of nodes)v.append(n);
}
document.getElementById('tabs').onclick=e=>{if(e.target.dataset.tab){S.tab=e.target.dataset.tab;for(const b of document.querySelectorAll('#tabs button'))b.classList.toggle('active',b===e.target);render();}};
document.getElementById('projSel').onchange=async e=>{try{S.proj=Number(e.target.value)||0;if(S.projects.length){const[tk,cx]=await Promise.all([get('/api/tasks?project='+S.proj),get('/api/context?project='+S.proj)]);S.tasks=tk;S.ctx=cx;}render();}catch(err){document.getElementById('view').replaceChildren(card('Error',el('p',{class:'err',text:err.message})));}};
document.getElementById('refreshBtn').onclick=()=>load(true).catch(err=>{document.getElementById('view').replaceChildren(card('Error',el('p',{class:'err',text:err.message})));});
load(false).catch(err=>{document.getElementById('view').replaceChildren(card('Error',el('p',{class:'err',text:err.message})));});
</script>
</body>
</html>
"""


def _safe_cfg_summary(cfg):
    return {
        "autonomy": cfg.get("autonomy", ""),
        "modules": list(cfg.get("modules", [])),
        "orchestration": list(cfg.get("orchestration", [])),
        "notify_configured": bool(cfg.get("notify")),
        "resume_cmd_configured": bool(cfg.get("resume_cmd")),
        "resume_env_configured": bool(cfg.get("resume_env")),
        "block_hand_pushes": bool(cfg.get("block_hand_pushes")),
        "quiet_hours": list(cfg.get("quiet_hours", [])),
    }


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


class State:
    """Shared read-only snapshot builder with cached process discovery for the HTTP handler."""

    def __init__(self, tasks_path=None):
        self.tasks_path = tasks_path or stackconfig.CFG["tasks"]
        self._cache = {}

    def _detect(self, refresh=False):
        now_t = time.monotonic()
        hit = self._cache.get("detect")
        if not refresh and hit and now_t - hit[0] < 15:
            return hit[1]
        data = onboard.detect(include_processes=refresh)
        self._cache["detect"] = (now_t, data)
        return data

    def projects(self, refresh=False):
        return self._detect(refresh)["projects"]

    def _project_at(self, idx_str):
        projs = self.projects(False)
        try:
            idx = int(idx_str)
        except (TypeError, ValueError):
            raise ValueError("project must be an integer index") from None
        if not (0 <= idx < len(projs)):
            raise IndexError(f"project index {idx} out of range (0..{max(0, len(projs) - 1)})")
        return projs[idx]

    def overview(self, refresh=False):
        cfg = stackconfig.load()
        det = self._detect(refresh)
        args = argparse.Namespace(tasks=self.tasks_path, json=True)
        st = loop.status(args, scan=False)
        return {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "ext_enabled": stackconfig.ext_on(Path(self.tasks_path).parent if self.tasks_path else None),
            "config_summary": _safe_cfg_summary(cfg),
            "detect": det,
            "status": st,
        }

    def inbox(self):
        now = datetime.now()
        if stackconfig.ext_tools() and stackconfig.CFG["orchestration"]:
            import inbox as ext_inbox
            return ext_inbox.structured(now)
        paths = [Path(self.tasks_path)] if self.tasks_path and Path(self.tasks_path).is_file() else []
        _, buckets, _ = loop.core_inbox_items(paths, now)
        extra = loop.core_blockers(paths, now)
        return {
            "scope": f"core ({paths[0].parent.as_posix() if paths else 'no default tasks.json'})",
            "approvals": buckets["approvals"],
            "decisions": buckets["decisions"],
            "blockers": buckets["blockers"] + extra["blockers"],
            "budgets": [],
            "flags": extra["flags"],
            "errors": buckets["errors"] + extra["errors"],
        }

    def ps(self):
        if stackconfig.ext_tools() and stackconfig.CFG["orchestration"]:
            import ps as ext_ps
            rs = ext_ps.rows(datetime.now())
            return {"scope": "orchestration-ext",
                    "rows": [{"kind": r[0], "id": r[1], "project": r[2], "state": r[3], "detail": r[4]} for r in rs]}
        return {"scope": "core", "rows": _core_ps_rows(datetime.now())}

    def tasks_view(self, idx_str):
        proj = self._project_at(idx_str)
        graph = Path(proj["path"]) / "tasks.json"
        if not graph.is_file():
            return {"project": proj["path"], "error": "no tasks.json in this project"}
        try:
            doc = taskgraph.load_doc(graph)
            t = doc["tasks"]
            waves, stuck = taskgraph.waves(t)
            clash_rows = [{"resource": r, "tasks": sorted(ts)}
                          for r, ts in (taskgraph.clashes(t, waves[0]) if waves else {}).items()]
            return {
                "project": proj["path"],
                "problems": taskgraph.check(t) + taskgraph.ambition_problems(doc),
                "ready": taskgraph.ready(t),
                "waves": waves,
                "stuck": stuck,
                "clashes": clash_rows,
                "ambitions": taskgraph.ambition_view(doc),
                "tasks": t,
            }
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return {"project": proj["path"], "error": f"{type(exc).__name__}: {exc}"}

    def context_view(self, idx_str, task_id=None):
        proj = self._project_at(idx_str)
        p = Path(proj["path"])
        handoff = p / "handoff.md"
        ctx = p / "context.md"
        dec = p / "decisions.md"
        h_text = handoff.read_text(encoding="utf-8", errors="replace") if handoff.is_file() else ""
        h_age = f"{round((time.time() - handoff.stat().st_mtime) / 60)} min" if handoff.is_file() else None
        out = {
            "project": proj["path"],
            "handoff_age": h_age,
            "owner_lines": [ln[7:].strip() for ln in h_text.splitlines() if ln.startswith("Owner: ") and ln[7:].strip()],
            "handoff_preview": "\n".join(h_text.splitlines()[:40]),
            "context_tail": ctx.read_text(encoding="utf-8", errors="replace").splitlines()[-40:] if ctx.is_file() else [],
            "decisions_tail": dec.read_text(encoding="utf-8", errors="replace").splitlines()[-15:] if dec.is_file() else [],
        }
        if task_id:
            graph = p / "tasks.json"
            if not graph.is_file():
                out["brief_error"] = "no tasks.json"
            else:
                out["brief"] = brief.brief(graph, task_id)
        return out


def make_handler(state):
    """Build a read-only HTTP request handler bound to `state`."""
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002
            return

        def _headers(self, code, ctype, length):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(length))
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

        def _send(self, code, ctype, body, head_only=False):
            data = body if isinstance(body, bytes) else body.encode("utf-8")
            self._headers(code, ctype, len(data))
            if not head_only:
                self.wfile.write(data)

        def _json(self, code, obj, head_only=False):
            self._send(code, "application/json; charset=utf-8", json.dumps(obj, allow_nan=False, default=str), head_only)

        def _dispatch(self, head_only=False):
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            refresh = qs.get("refresh", ["0"])[0] == "1"
            try:
                if parsed.path in ("/", "/index.html"):
                    return self._send(200, "text/html; charset=utf-8", HTML, head_only)
                if parsed.path == "/api/overview":
                    return self._json(200, state.overview(refresh), head_only)
                if parsed.path == "/api/inbox":
                    return self._json(200, state.inbox(), head_only)
                if parsed.path == "/api/ps":
                    return self._json(200, state.ps(), head_only)
                if parsed.path == "/api/tasks":
                    return self._json(200, state.tasks_view(qs.get("project", ["0"])[0]), head_only)
                if parsed.path == "/api/context":
                    tid = qs.get("task", [None])[0]
                    return self._json(200, state.context_view(qs.get("project", ["0"])[0], tid), head_only)
                return self._json(404, {"error": "not found"}, head_only)
            except (ValueError, IndexError, SystemExit) as exc:
                return self._json(400, {"error": str(exc)}, head_only)
            except Exception as exc:  # noqa: BLE001
                return self._json(500, {"error": f"{type(exc).__name__}: {exc}"}, head_only)

        def do_GET(self):
            self._dispatch(False)

        def do_HEAD(self):
            self._dispatch(True)

        def _deny(self):
            self._json(405, {"error": "read-only dashboard"})

        do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _deny

    return Handler


def main(argv=None):
    ap = argparse.ArgumentParser(prog="dashboard.py", description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--tasks", default=None)
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--once", action="store_true")
    a = ap.parse_args(argv)
    state = State(a.tasks)
    if a.once:
        print(json.dumps({"overview": state.overview(False), "inbox": state.inbox()}, indent=2, allow_nan=False, default=str))
        return 0
    server = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(state))
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(url, flush=True)
    if not a.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
