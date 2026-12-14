"""Recovery checks for queue grants, handoff attempts and owner powers."""
import os
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path

import dispatch
import flags
import handoffs
import pytest
import slots
import stackconfig
import taskgraph


@pytest.mark.parametrize("partial", [False, True])
def test_queue_grant_whose_ticket_write_fails_is_not_granted_twice(tmp_path, monkeypatch, partial):
    def memory():
        return 15.7, 12.0

    ticket, _ = dispatch.request("job", "light", 0.5, 30, os.getpid(), root=tmp_path, mem=memory)
    write = Path.write_text

    def disk_full(path, text, **kwargs):
        if path.parent == tmp_path / "queue":
            if partial:
                write(path, text[:5], **kwargs)
            raise OSError("disk full")
        return write(path, text, **kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(Path, "write_text", disk_full)
        with pytest.raises(OSError, match="disk full"):
            dispatch.tick(tmp_path, memory)
    grants = dispatch.tick(tmp_path, memory)
    assert len(grants) == 1
    assert [(ticket, holder["id"]) for holder in slots.holders(tmp_path)] == grants


START = datetime.fromisoformat("2030-01-01T00:00:00")
DUE = timedelta(minutes=45)
MARKS = ("replied", "quota", "failed", "triaged")
STEPS = ("new", "reuse", "advance", *MARKS)
ALLOWED = {"sent": {"replied", "quota", "failed"}, "replied": {"triaged", "failed"}, "failed": {"replied"}}


@pytest.fixture
def worker(monkeypatch):
    monkeypatch.setattr(handoffs.agents, "registry", lambda cfg=None: {"worker": {"roles": ["review"]}})
    monkeypatch.setattr(stackconfig, "ext_on", lambda cwd=None: False)
    return "worker"


@pytest.mark.parametrize("initial", ("sent", *MARKS))
@pytest.mark.parametrize("script", list(product(STEPS, repeat=2)))
def test_handoff_scripts(worker, initial, script):
    """Marks target the old attempt, even after a fresh retry."""
    now = START
    handoffs.send("old", worker, now=now)
    if initial == "triaged":
        handoffs.mark("old", "replied", now=now)
    if initial != "sent":
        handoffs.mark("old", initial, now=now)
    expected = {"old": initial}
    due = {"old": now + DUE}
    for index, step in enumerate(script):
        if step == "advance":
            now += DUE + timedelta(seconds=1)
        elif step == "new":
            fresh = f"retry{index}"
            handoffs.send(fresh, worker, now=now)
            expected[fresh] = "sent"
            due[fresh] = now + DUE
        elif step == "reuse":
            with pytest.raises(SystemExit, match="new id"):
                handoffs.send("old", worker, now=now)
        elif step in ALLOWED.get(expected["old"], ()):
            handoffs.mark("old", step, now=now)
            expected["old"] = step
        else:
            with pytest.raises(SystemExit, match="can become"):
                handoffs.mark("old", step, now=now)
        records = handoffs.load()
        assert {hid: record["state"] for hid, record in records.items()} == expected
        for hid, state in expected.items():
            expired = state == "sent" and now > due[hid]
            assert handoffs.state(records[hid], now=now) == ("expired" if expired else state)


@pytest.mark.parametrize("scope", ["all", "agent:worker", "agent:other", "project:other"])
def test_pause_scope_and_expiry(worker, scope):
    flags.set_flag("pause", "hold", scope, hours=1, now=START)
    blocked = scope in ("all", "agent:worker")
    assert bool(flags.get("pause", agent=worker, now=START)) == blocked
    if blocked:
        with pytest.raises(SystemExit, match="paused"):
            handoffs.send("blocked", worker, now=START)
        assert not handoffs.load()
    else:
        handoffs.send("allowed", worker, now=START)
    handoffs.send("later", worker, now=START + timedelta(hours=1))


def test_power_requires_live_matching_grant(monkeypatch, tmp_path):
    monkeypatch.setattr(stackconfig, "ext_on", lambda: True)
    monkeypatch.setitem(flags.CFG, "away_powers", ["retry"])
    scope = flags.project_scope(tmp_path / "tasks.json")
    scopes = ("all", scope)
    assert flags.can("retry", scopes, now=START) is None
    grant = flags.set_flag("away", "test", scope, hours=1, now=START)
    assert flags.can("retry", scopes, now=START) == grant
    assert flags.can("retry", ("all", "project:other"), now=START) is None
    assert flags.can("approve", scopes, now=START) is None
    assert flags.can("retry", scopes, now=START + timedelta(hours=1)) is None


@pytest.mark.parametrize("crashed", ["agents-state.json", "handoffs.json"])
def test_quota_crash_keeps_agent_out_of_selection(worker, monkeypatch, crashed):
    """A crash at either write never leaves a quota handoff whose agent is still selectable, and the retry completes."""
    write = taskgraph.write_atomic

    def crash(path, text):
        if Path(path).name == crashed:
            raise OSError("write interrupted")
        write(path, text)

    handoffs.send("old", worker, now=START)
    with monkeypatch.context() as fault:
        fault.setattr(taskgraph, "write_atomic", crash)
        with pytest.raises(OSError, match="write interrupted"):
            handoffs.mark("old", "quota", now=START)
    quota = handoffs.load()["old"]["state"] == "quota"
    assert not (quota and worker in handoffs.agents.for_role("review", now=START))
    handoffs.mark("old", "quota", now=START)
    assert handoffs.load()["old"]["state"] == "quota" and worker not in handoffs.agents.for_role("review", now=START)
