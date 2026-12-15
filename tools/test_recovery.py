"""Recovery: claim transitions enumerated against a spec, a queue timeout racing a grant, lock loss and a holder killed mid-write."""
import contextlib
import itertools
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import dispatch
import evidence
import pytest
import resumestate
import slots
import taskgraph as tg

START = datetime(2026, 12, 14, 9, 0).astimezone()
END = START + timedelta(hours=1)
TIMES = (END - timedelta(seconds=1), END, END + timedelta(seconds=1), END + timedelta(hours=1, seconds=1))
STEPS = list(itertools.product(("claim", "renew", "done", "dropped", "release"), "ab", TIMES))


def expected(task, protected, action, worker, mine, when):
    """The README's claim rules as an independent predicate on the state before one step."""
    c = task.get("claim")
    live = bool(c) and datetime.fromisoformat(c["until"]) > when
    others_live = live and c["agent"] != worker
    own_attempt = bool(c) and mine is not None and mine == c["attempt"]
    if action == "claim":
        return task["status"] not in ("done", "dropped") and not (live if protected else others_live)
    if action == "renew":
        return bool(c) and c["agent"] == worker and task["status"] not in ("done", "dropped") and (
            not protected or live and own_attempt)
    if others_live:
        return False
    if not protected:
        return True
    return own_attempt and (live or action == "release")


def run(path, protected, script):
    """Replay a script from `a` holding a one-hour claim; the steps whose outcome breaks the spec."""
    task = {"status": "todo", **({"acceptance": {"manifest": "m.json", "pin": "p"}} if protected else {})}
    tg.save(path, {"t": task})
    mine = {"a": tg.claim(path, "t", "a", hours=1, at=START)["attempt"], "b": None}
    breaks = []
    for action, worker, when in script:
        before = tg.load(path)["t"]
        want = expected(before, protected, action, worker, mine[worker], when)
        c = before.get("claim")
        keeps = bool(c) and (action == "renew" or c["agent"] == worker and datetime.fromisoformat(c["until"]) > when)
        try:
            if action in ("claim", "renew"):
                new = tg.claim(path, "t", worker, hours=1, renew=action == "renew", at=when,
                               attempt=mine[worker])["attempt"]
                if (new == c["attempt"] if c else False) != keeps:       # new only when it changes hands or restarts
                    breaks.append((action, worker, (when - END).total_seconds(), "attempt"))
                mine[worker] = new
            else:
                tg.finish(path, "t", {"release": "todo"}.get(action, action), worker, at=when, attempt=mine[worker])
            got = True
        except SystemExit:
            got = False
        if got != want:
            breaks.append((action, worker, (when - END).total_seconds(), got))
    return breaks


@pytest.mark.parametrize("protected", [False, True])
def test_claim_transitions_match_the_spec_for_every_two_step_script(tmp_path, monkeypatch, protected):
    store = {}
    monkeypatch.setattr(tg, "load_doc", lambda path: json.loads(store[str(path)]))  # the real transitions on in-memory I/O
    monkeypatch.setattr(tg, "write_atomic", lambda path, text: store.__setitem__(str(path), text))
    monkeypatch.setattr(tg, "locked", lambda path: contextlib.nullcontext())
    monkeypatch.setattr(tg.eventlog, "emit", lambda *a, **k: None)
    monkeypatch.setattr(evidence, "validate", lambda *a: "valid")   # refusals here come from ownership alone
    path = tmp_path / "tasks.json"
    scripts = [s for s in itertools.product(STEPS, repeat=2) if s[0][2] <= s[1][2]]
    breaks = {s: b for s in scripts if (b := run(path, protected, s))}
    assert len(scripts) == 1000 and breaks == {}


def test_queue_timeout_racing_a_grant_keeps_the_grant_or_leaves_no_holder(tmp_path, monkeypatch):
    me, high, low = os.getpid(), (lambda: (15.7, 12.0)), (lambda: (15.7, 1.0))
    granted = dispatch.request("g", "light", 0.5, 30, me, root=tmp_path, mem=high)[0]
    dispatch.tick(tmp_path, high)
    assert dispatch.wait(granted, timeout_min=0, root=tmp_path, mem=low)        # granted before the timeout read
    refused = dispatch.request("r", "light", 0.5, 30, me, root=tmp_path, mem=high)[0]
    assert dispatch.wait(refused, timeout_min=0, root=tmp_path, mem=low) is None
    assert [h["job"] for h in slots.holders(tmp_path)] == ["g"] and dispatch.waiting(tmp_path) == []


def test_a_slow_holder_keeps_the_lock_and_a_killed_one_frees_it_leaving_the_graph_whole(tmp_path):
    path = tmp_path / "tasks.json"
    tg.save(path, {"t": {"status": "todo"}})
    before = path.read_bytes()
    code = ("import sys, time, taskgraph as t\n"
            "with t.locked(sys.argv[1]):\n"
            "    open(sys.argv[1] + '.tmp', 'w').write('{\"half')\n"
            "    print('ready', flush=True)\n"
            "    time.sleep(60)\n")
    holder = subprocess.Popen([sys.executable, "-c", code, str(path)], cwd=Path(tg.__file__).parent,
                              stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "ready"
        old = time.time() - 120                   # older than the 60 s after which the age rule broke a lock
        os.utime(f"{path}.lock", (old, old))
        with pytest.raises(SystemExit, match="is held"), tg.locked(path, wait_s=0.5):
            pytest.fail("a second writer entered while a live holder held the lock")
    finally:
        holder.kill()
        holder.wait(timeout=10)
        holder.stdout.close()
    assert path.read_bytes() == before and json.loads(before)
    with tg.locked(path, wait_s=0.5):
        pass
    assert tg.claim(path, "t", "b")["agent"] == "b" and json.loads(path.read_text())["tasks"]["t"]["status"] == "running"


def test_resume_reservations_match_the_spec_for_every_three_step_script(tmp_path, monkeypatch):
    store = {"doc": json.dumps({"parked": {}, "launches": []})}
    monkeypatch.setattr(resumestate, "read", lambda: json.loads(store["doc"]))
    monkeypatch.setattr(resumestate.taskgraph, "write_atomic", lambda path, text: store.__setitem__("doc", text))
    monkeypatch.setattr(resumestate.taskgraph, "locked", lambda path: contextlib.nullcontext())
    monkeypatch.setattr(resumestate, "path", lambda: tmp_path / "resume-state.json")
    steps = list(itertools.product("ab", (0, 29, 30, 31, 1439, 1441)))
    scripts = [s for s in itertools.product(steps, repeat=3) if s[0][1] <= s[1][1] <= s[2][1]]
    breaks = []
    for script in scripts:
        store["doc"], done = json.dumps({"parked": {}, "launches": []}), []
        for sid, minute in script:
            want = (sum(minute - m < 1440 for _, m in done) < 2
                    and not any(s == sid and minute - m < 30 for s, m in done))
            got = bool(resumestate.reserve(sid, "g", START + timedelta(minutes=minute), 2, 30))
            done += [(sid, minute)] * got
            if got != want:
                breaks.append(script)
    assert len(scripts) == 448 and breaks == []


def test_a_delayed_reservation_is_stamped_when_it_commits(tmp_path, monkeypatch):
    store = {"doc": json.dumps({"parked": {}, "launches": []})}
    monkeypatch.setattr(resumestate, "read", lambda: json.loads(store["doc"]))
    monkeypatch.setattr(resumestate.taskgraph, "write_atomic", lambda path, text: store.__setitem__("doc", text))
    monkeypatch.setattr(resumestate.taskgraph, "locked", lambda path: contextlib.nullcontext())
    monkeypatch.setattr(resumestate, "path", lambda: tmp_path / "resume-state.json")
    commit = START + timedelta(seconds=1801)     # the caller started at START, then stalled on the way in (P2 d1-784)
    monkeypatch.setattr(resumestate, "datetime", type("Clock", (), {"now": staticmethod(lambda: commit)}))
    assert resumestate.reserve("b", "g", None, 2, 30)
    assert json.loads(store["doc"])["launches"] == [[commit.isoformat(), "b"]]
    assert not resumestate.reserve("b", "g", None, 2, 30)
    resumestate.cancel("b", "1999-01-01T00:00:00")                     # another call's stamp: left alone
    assert len(json.loads(store["doc"])["launches"]) == 1
    resumestate.cancel("b", commit.isoformat())
    assert json.loads(store["doc"])["launches"] == []
    landed = commit + timedelta(seconds=1801)
    ticks = iter([commit, landed])                                 # suspended between the stamp and the write
    monkeypatch.setattr(resumestate, "datetime", type("Clock", (), {"now": staticmethod(lambda: next(ticks))}))
    assert resumestate.reserve("b", "g", None, 2, 30) == landed.isoformat()
    assert json.loads(store["doc"])["launches"] == [[landed.isoformat(), "b"]]
    monkeypatch.setattr(resumestate, "datetime", type("Clock", (), {"now": staticmethod(lambda: landed)}))
    assert not resumestate.reserve("b", "g", None, 2, 30)          # its 30 minutes count from when it landed
    store["doc"] = json.dumps({"parked": {}, "launches": []})
    ticks, writes = iter([commit, landed]), []

    def second_write_fails(path, text):
        writes.append(text)
        if len(writes) == 2:
            raise OSError("disk full")
        store["doc"] = text
    monkeypatch.setattr(resumestate, "datetime", type("Clock", (), {"now": staticmethod(lambda: next(ticks))}))
    monkeypatch.setattr(resumestate.taskgraph, "write_atomic", second_write_fails)
    with pytest.raises(OSError):
        resumestate.reserve("b", "g", None, 2, 30)
    assert json.loads(store["doc"])["launches"] == []             # a failed reservation leaves nothing behind
