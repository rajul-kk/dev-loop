"""One table of what runs: sessions and their claims, agents, open handoffs, jobs in slots and services (README.md).

CLI: python ps.py [--json]
"""
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))  # the core tools

import agents
import dispatch
import flags
import handoffs
import resume
import services
import slots
import stackconfig
import taskgraph

COLS = ("kind", "id", "project", "state", "detail")


def sessions(paths, now, running, open_handoffs):
    """A row per agent id holding claims in each graph: its session's state, tasks and the handoffs it waits on."""
    out = []
    for path in paths:
        held = {}
        for tid, v in taskgraph.load(path).items():
            if st := taskgraph.claim_state(v):
                held.setdefault(st[1], []).append(tid if st[0] == "live" else f"{tid} (expired)")
        for aid, tids in sorted(held.items()):
            tr = resume.transcript(aid.rsplit(":", 1)[-1]) if ":" in aid else None
            state = ("no session here" if tr is None else "running" if resume.is_running(tr, running())
                     else f"idle {round((now.timestamp() - tr.stat().st_mtime) / 60)} min")
            if flags.get("pause", flags.pause_scopes(path), now, aid):
                state += " PAUSED"
            graph = Path(path).resolve().as_posix()
            waits = [h for h, x in open_handoffs.items()
                     if x.get("graph") == graph and x.get("task") in {t.split()[0] for t in tids}]
            out.append(("session" if tr else "claim", aid, Path(path).resolve().parent.name, state,
                        f"holds {', '.join(tids)}" + (f"; waits on {', '.join(waits)}" if waits else "")))
    return out


def agent_rows(now, open_handoffs):
    downs = agents.downs(now)
    out = []
    for n, e in agents.registry().items():
        state = (f"down until {downs[n]['until']}" if n in downs else "in service") + (
            " PAUSED" if flags.get("pause", ("all",), now, n) else "")
        mine = [h for h, x in open_handoffs.items() if x["agent"] == n]
        out.append(("agent", n, "", state, f"{', '.join(e['roles'])} via {e['channel'] or '?'}"
                    + (f"; has {', '.join(mine)}" if mine else "")))
    return out


def rows(now=None, graphs=None):
    """[(kind, id, project, state, detail)] across `graphs` (default: all resume.py finds); never writes."""
    now, cmdlines = now or datetime.now(), []
    def running():
        if not cmdlines:
            cmdlines.append(resume.running_cmdlines())
        return cmdlines[0]
    try:
        open_handoffs = {h: x for h, x in handoffs.load().items() if x["state"] in handoffs.OPEN}
    except Exception:  # noqa: BLE001  its own source below reports it
        open_handoffs = {}
    sources = [
        ("sessions", lambda: sessions([p for p in (resume.graphs(now) if graphs is None else graphs)
                                       if stackconfig.ext_project(Path(p).parent)],
                                      now, running, open_handoffs)),
        ("agents", lambda: agent_rows(now, open_handoffs)),
        ("handoffs", lambda: [("handoff", h, "", handoffs.state(x, now),
                               f"{x['agent']} {x['kind']}" + (f" for {x['task']}" if x.get("task") else ""))
                              for h, x in sorted(handoffs.load().items()) if x["state"] in handoffs.OPEN]),
        ("jobs", lambda: [("job", h["job"], "", h.get("stale", "overdue, reserved" if h.get("overdue") else "running"),
                           f"{h['cls']} slot {h['id']}, {h['ram_gb']:g} GB, since {h['start']}, expected {h['expected_min']:g} min")
                          for h in slots.holders(slots.ROOT, prune=False)]),
        ("queue", lambda: [("queued", t["job"], "", "waiting", f"{t['cls']} {t['ram_gb']:g} GB")
                           for t in dispatch.waiting(slots.ROOT)]),
        ("services", lambda: [("service", n, "", s, "") for n, s in sorted(services.view(now).items())]),
    ]
    out = []
    for name, fn in sources:
        try:
            out += fn()
        except Exception as exc:  # noqa: BLE001  one broken source must not hide the others
            out.append(("error", name, "", "error", f"{type(exc).__name__}: {exc}"))
    return out


def main(argv):
    if argv not in ([], ["--json"]):
        raise SystemExit(__doc__)
    rs = rows()
    if argv:
        print(json.dumps([dict(zip(COLS, r)) for r in rs], indent=1))
    else:
        w = [max(len(str(r[i])) for r in [COLS, *rs]) for i in range(4)]
        for r in [tuple(c.upper() for c in COLS), *rs]:
            print("  ".join(str(c).ljust(n) for c, n in zip(r, w)), r[4])


if __name__ == "__main__":
    main(sys.argv[1:])
