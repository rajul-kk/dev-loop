"""Everything the agent loop checks at the start of a step, in one call.

CLI: python loop.py status [--tasks <tasks.json>] [--json]
"""
import json
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import agents  # noqa: E402
import dispatch  # noqa: E402
import eventlog  # noqa: E402
import flags  # noqa: E402
import handoffs  # noqa: E402
import stackconfig  # noqa: E402
from stackconfig import CFG  # noqa: E402
import memlint  # noqa: E402
import services  # noqa: E402
import skillcheck
import slots  # noqa: E402
from stalelock import lock_held  # noqa: E402
import taskgraph  # noqa: E402

TASKS = CFG["tasks"]
SCHED = Path(os.environ.get("COMMIT_SCHEDULE", CFG["commit_schedule"]))


def tasks_section(path):
    if not path:
        return {"error": 'not set up: set "tasks" in ~/.devstack.json or pass --tasks'}
    doc = taskgraph.load_doc(path)
    t = doc["tasks"]
    problems = taskgraph.check(t) + taskgraph.ambition_problems(doc)
    ready = taskgraph.ready(t)
    _, holds = taskgraph.blocked(t)
    return dict(problems=problems,
                agent=[f"{k}: {t[k].get('what', '')}" for k in ready if t[k].get("owner", "agent") != "student"],
                student=[f"{k}: {t[k].get('what', '')}" for k in ready if t[k].get("owner") == "student"],
                running=[k + (f" ({s[1]}{', EXPIRED' if s[0] == 'expired' else ''})"
                              if (s := taskgraph.claim_state(v)) else "")
                         for k, v in t.items() if v.get("status") == "running"],
                bottlenecks=list(holds.items())[:3],
                hashout=[f"{a}: {v['what']}" for a, v in taskgraph.ambition_view(doc).items()
                         if v["state"] in ("needs-hash-out", "goals-done")])


def jobs_section(log=None):
    return {j: {k: v for k, v in r.items() if k != "job"} for j, r in eventlog.state(log).items()
            if not j.startswith("timer")}


def disks(drives=None, usage=shutil.disk_usage):
    """{drive: free GB} for the configured drives; job outputs can fill a drive and block every write."""
    return {d.rstrip("/\\") or "/": round(usage(d).free / 2**30, 1) for d in drives or CFG["disks"]}


def machine_section(root=slots.ROOT, mem=slots.memory_gb, disk=disks):
    total, free = mem()
    owner = root / "heavy" / "owner.txt"
    heavy = None
    if (root / "heavy").exists():
        lines = owner.read_text(encoding="utf-8").splitlines() if owner.exists() else []
        heavy = next((ln[5:] for ln in lines if ln.startswith("job: ")), "held (no owner.txt)")[:100]
    return dict(free_gb=round(free, 1), total_gb=round(total, 1), heavy=heavy, disk_free_gb=disk(),
                slots=[f"{h['id']} {h['cls']} {h['ram_gb']} GB {h['job']}{slots.holder_label(h)}" for h in slots.holders(root, prune=False)],
                queue=[f"{t['job']} {t['cls']} {t['ram_gb']} GB" for t in dispatch.waiting(root)])


def timer_section(sched=SCHED):
    folders = {}
    for d in [sched] + sorted(p for p in sched.iterdir() if p.is_dir()):
        try:
            plan = json.loads((d / "plan.json").read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if "gap_min" not in plan:
            continue
        try:
            st = json.loads((d / "state.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            st = {"next": 0}
        folders[Path(plan["repo"]).name] = dict(done=f"{st.get('next', 0)}/{len(plan['commits'])}", due=st.get("due"),
                                                unpushed=st.get("unpushed", 0))
    return dict(alive=lock_held(sched / "timer.lock") and (sched / "TIMER_RUNNING").exists(), folders=folders)


def watches_section(sched=SCHED):
    try:
        ws = json.loads((sched / "watches.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    return [dict(id=w["id"], state=f"fired {w['started']} pid {w.get('pid')}" if "started" in w else "armed") for w in ws]


SECTIONS = [("flags", lambda a: flags_section(a)), ("tasks", lambda a: tasks_section(a.tasks)), ("jobs", lambda a: jobs_section()),
            ("machine", lambda a: machine_section()), ("timer", lambda a: timer_section()),
            ("watches", lambda a: watches_section()), ("memory", lambda a: memlint.lint() if (memlint.SHARED / "INDEX.md").exists() else {"error": "no shared memory (optional)"}),
            ("skills", lambda a: skillcheck.check()), ("learning", lambda a: learning_section()),
            ("resume", lambda a: resume_section()), ("services", lambda a: sorted(services.view().items())),
            ("handoffs", lambda a: sorted(handoffs.pending().items())),
            ("agents", lambda a: sorted(agents.downs().items())), ("usage", lambda a: usage_section(a))]


def project(a):
    return Path(a.tasks).parent if getattr(a, "tasks", None) else None


def flags_section(a):
    """Live flags; `away` only where the orchestration extension is on, since nothing else honours it."""
    on = stackconfig.ext_on(project(a))
    return [f for f in flags.active() if f["name"] != "away" or on]


def usage_section(a):
    """Budget warnings, from the orchestration extension, for an opted-in project only."""
    import usage
    return usage.warnings()


def resume_section():
    import resume
    return [f"{s} ({p.parent.name}) idle {i} min, {w}" for p in resume.graphs() for s, _, i, w in resume.due(p)]


def learning_section():
    import learn
    try:
        learn.scan()
    except SystemExit as exc:    # a scan killed by a hook timeout leaves its lock for up to 60 s
        return {"line": f"{learn.summary(learn.report())} | scan skipped: {exc}"}
    return {"line": learn.summary(learn.report())}


NEEDS = {"timer": "commit-queue", "watches": "commit-queue"}  # sections shown only with their module installed
EXT_SECTIONS = {"usage"}  # shown only in a project opted in to the orchestration extension


def status(a):
    out = {}
    for name, fn in SECTIONS:
        if name in NEEDS and NEEDS[name] not in CFG["modules"]:
            continue
        if name in EXT_SECTIONS and not stackconfig.ext_on(project(a)):
            continue
        try:
            out[name] = fn(a)
        except FileNotFoundError as exc:    # a module or file this machine has not set up yet
            out[name] = {"error": f"not set up ({exc.filename} missing)"}
        except Exception as exc:  # noqa: BLE001  one broken source must not hide the others
            out[name] = {"error": f"{type(exc).__name__}: {exc}"}
    return out


def show(r):
    fl = r.get("flags", [])
    if isinstance(fl, dict):
        print("flags:", fl["error"])
        fl = []
    try:
        granted = ", ".join(flags.powers()) or "nothing"
    except ValueError as e:
        granted = f"nothing ({e})"
    say = {"pause": ("PAUSED ", ". In that scope: finish the step in hand, write the handoff, claim nothing new, then stop."),
           "away": ("AWAY ", f". In that scope I may decide: {granted} (flags.py can"
                    " <power>, tag the decisions.md row); other owner questions go in handoff.md and I work on.")}
    for f in sorted(fl, key=lambda f: list(say).index(f["name"]) if f["name"] in say else len(say)):
        head, tail = say.get(f["name"], ("flag ", ""))
        print(head + flags.describe(f) + tail)
    t = r["tasks"]
    if "error" in t:
        print("tasks:", t["error"])
    else:
        print("tasks:", "; ".join(t["problems"]) or "graph ok", "| running:", ", ".join(t["running"]) or "none",
              "| bottlenecks:", ", ".join(f"{k} ({n})" for k, n in t["bottlenecks"]) or "none")
        for k in t["agent"]:
            print("  next  ", k)
        for k in t["student"]:
            print("  ASK   ", k)
        for k in t.get("hashout", []):
            print("  HASH  ", k, "(ambition with no open goals: break it into goals)")
    print("jobs:")
    for j, e in (r["jobs"].items() if "error" not in r["jobs"] else [("error", r["jobs"]["error"])]):
        print(f"  {j}: {e}")
    m = r["machine"]
    print("machine:", m.get("error") or f"{m['free_gb']} of {m['total_gb']} GB free; heavy: {m['heavy'] or 'free'}; "
          f"slots: {', '.join(m['slots']) or 'none'}; queue: {', '.join(m['queue']) or 'empty'}")
    if "disk_free_gb" in m:
        low = CFG["disk_low_gb"]
        print("disk free:", ", ".join(f"{d} {g} GB{f' LOW (under {low:g} GB): writes may fail' if g < low else ''}"
                                      for d, g in m["disk_free_gb"].items()))
    tm = r.get("timer")
    if tm and "error" in tm:
        print("timer:", tm["error"])
    elif tm:
        print("timer:", "alive" if tm["alive"] else "NOT RUNNING")
        for repo, f in tm["folders"].items():
            print(f"  {repo}: {f['done']}, next due {f['due']}, unpushed {f['unpushed']}")
    if "watches" in r:
        w = r["watches"]
        print("watches:", w["error"] if isinstance(w, dict) else ", ".join(f"{x['id']} {x['state']}" for x in w) or "none")
    ho = r.get("handoffs", [])
    if ho:
        print("handoffs:", ho["error"] if isinstance(ho, dict) else ", ".join(
            f"{h} {s.upper() if s == 'expired' else s}" for h, s in ho) + " (devloop.py handoffs list)")
    ag = r.get("agents", [])
    if ag:
        print("agents down:", ag["error"] if isinstance(ag, dict) else ", ".join(
            f"{n} until {d['until']} ({d['reason'][:60]})" for n, d in ag))
    us = r.get("usage", [])
    if us:
        print("usage:", us["error"] if isinstance(us, dict) else "; ".join(us) + " (devloop.py usage list)")
    sv = r.get("services", [])
    if sv:
        print("services:", sv["error"] if isinstance(sv, dict) else ", ".join(f"{n} {s}" for n, s in sv))
    mm = r["memory"]
    print("memory:", mm["error"] if isinstance(mm, dict) else f"{len(mm)} problems (python memlint.py)" if mm else "ok")
    sk = r.get("skills", [])
    print("skills:", sk["error"] if isinstance(sk, dict) else f"{len(sk)} problems (python skillcheck.py)" if sk
          else "ok")
    lr = r.get("learning", {})
    print("learning:", lr.get("error") or lr.get("line", "") + " (python learn.py report)")
    rs = r.get("resume", [])
    print("resume due:", rs["error"] if isinstance(rs, dict) else "; ".join(rs) + " (python resume.py)" if rs else "none")


def main(argv):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="status", choices=["status"])
    ap.add_argument("--tasks", default=TASKS)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    r = status(a)
    if a.json:
        print(json.dumps(r, indent=1, default=str))
    else:
        show(r)


if __name__ == "__main__":
    main(sys.argv[1:])
