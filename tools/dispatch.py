"""First-come RAM queue in front of slots.py: jobs get slots in request order (behaviour: README.md).

CLI: python dispatch.py status | request <job> <light|medium|heavy> <ram_gb> <expected_min> <pid>
     | wait <ticket> [--timeout-min N]
"""
import json
import sys
import time
import uuid
from datetime import datetime, timedelta

import eventlog
import slots
import taskgraph


def _queue(root):
    return root / "queue"


def _tickets(root):
    out = []
    for f in _queue(root).glob("*.json"):
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda t: (t["t"], t["id"]))


def _write(root, t):
    _queue(root).mkdir(parents=True, exist_ok=True)
    taskgraph.write_atomic(_queue(root) / f"{t['id']}.json", json.dumps(t))


def request(job, cls, ram_gb, expected_min, pid, root=slots.ROOT, mem=slots.memory_gb):
    """Ticket id, or None and why when the job could never get a slot."""
    eff = slots.effective_limits()
    if cls not in eff["limits"]:
        return None, f"unknown class {cls}"
    if eff["limits"][cls] <= 0:
        return None, f"all 0 {cls} slots taken"
    if float(ram_gb) > mem()[0] - eff["os_reserve_gb"]:
        return None, f"{ram_gb} GB is more than this machine can ever reserve"
    t = {"id": uuid.uuid4().hex[:8], "job": job, "cls": cls, "ram_gb": float(ram_gb),
         "expected_min": float(expected_min), "pid": int(pid)}
    with slots._Mutex(_queue(root)):
        # Windows clocks tick in milliseconds, so back-to-back requests could tie and fall to the random id
        t["t"] = max(time.time_ns(), max((x["t"] for x in _tickets(root)), default=0) + 1)
        _write(root, t)
    return t["id"], "queued"


def tick(root=slots.ROOT, mem=slots.memory_gb):
    """Grant slots in request order; a job short of RAM holds back every later one, a full class only its own."""
    granted, full = [], set()
    with slots._Mutex(_queue(root)):
        with slots._Mutex(root):    # clear dead holders, then adopt grants a dead tick made but never recorded
            live = {h["id"]: h for h in slots.holders(root)}
        for t in _tickets(root):
            h = live.get(t["id"])
            if not t.get("sid") and h and (h["job"], h["pid"]) == (t["job"], t["pid"]):
                owner = root / "heavy" / "owner.txt"
                if h["cls"] == "heavy" and f"slot: {h['id']}" not in (owner.read_text(encoding="utf-8")
                                                                     if owner.exists() else ""):  # died before it
                    with slots._Mutex(root):
                        (root / "heavy").mkdir(exist_ok=True)
                        slots.write_owner(root, h)
                _write(root, dict(t, sid=t["id"]))
                eventlog.emit(t["job"], "granted", slot=t["id"], ticket=t["id"], adopted=True)
                granted.append((t["id"], t["id"]))
        for t in _tickets(root):
            if slots.pid_alive(t["pid"]) is False:
                (_queue(root) / f"{t['id']}.json").unlink(missing_ok=True)
                continue
            if t.get("sid") or t["cls"] in full:
                continue
            sid = slots.acquire(t["job"], t["cls"], t["ram_gb"], t["expected_min"], t["pid"], root=root, mem=mem,
                                from_queue=True, sid=t["id"])[0]
            if sid:
                try:
                    _write(root, dict(t, sid=sid))
                except OSError:
                    slots.release(sid, root=root, rc="1")
                    raise
                eventlog.emit(t["job"], "granted", slot=sid, ticket=t["id"])
                granted.append((t["id"], sid))
                continue
            live = slots.holders(root, prune=False)    # deleting dead holders needs the slot mutex
            if sum(h["cls"] == t["cls"] for h in live) < slots.effective_limits()["limits"][t["cls"]] and not (
                    t["cls"] == "heavy" and (root / "heavy").exists()):
                granted += _backfill(root, mem, t, full)
                break
            full.add(t["cls"])  # an older ticket of this class waits, so a slot freed mid-pass stays its
    return granted


BACKFILL_STOP_MIN = 60    # starvation guard: once the head has waited this long, nothing passes it


def _ends(h):
    return datetime.fromisoformat(h["start"]) + timedelta(minutes=float(h["expected_min"]))


def fits_at(t, root, mem):
    """When the ticket would fit if slot holders end on time; None when RAM outside the slots holds it back."""
    live = sorted(slots.holders(root, prune=False), key=_ends)
    total, free = mem()
    for i, h in enumerate(live):
        free += h["ram_gb"]
        if slots.decide(t["cls"], t["ram_gb"], live[i + 1:], total, free, False)[0]:
            return max(datetime.now(), _ends(h))
    return None


def _backfill(root, mem, head, full):
    """Grant later tickets expected to end before the RAM-starved head could start (EASY backfill)."""
    if time.time_ns() - head["t"] > BACKFILL_STOP_MIN * 60e9 or not (shadow := fits_at(head, root, mem)):
        return []
    granted = []
    for t in _tickets(root):
        if (t["t"] <= head["t"] or t.get("sid") or t["cls"] in full or slots.pid_alive(t["pid"]) is False
                or datetime.now() + timedelta(minutes=t["expected_min"]) > shadow):
            continue
        sid = slots.acquire(t["job"], t["cls"], t["ram_gb"], t["expected_min"], t["pid"], root=root, mem=mem,
                            from_queue=True, sid=t["id"])[0]
        if sid:
            try:
                _write(root, dict(t, sid=sid))
            except OSError:
                slots.release(sid, root=root, rc="1")
                raise
            eventlog.emit(t["job"], "granted", slot=sid, ticket=t["id"], backfill=head["id"])
            granted.append((t["id"], sid))
    return granted


def wait(ticket, timeout_min=60, poll_s=30, root=slots.ROOT, mem=slots.memory_gb, withdraw=True):
    """Slot id once granted; None after the timeout, withdrawing the ticket unless withdraw=False keeps its place."""
    f = _queue(root) / f"{ticket}.json"
    end = time.monotonic() + timeout_min * 60
    while True:
        try:
            tick(root, mem)
            last = time.monotonic() >= end
            with slots._Mutex(_queue(root)):
                try:
                    sid = json.loads(f.read_text(encoding="utf-8")).get("sid")
                except (OSError, ValueError):
                    return None
                if sid or (last and withdraw):
                    f.unlink()
                    return sid
                if last:
                    return None
        except TimeoutError:  # a waiter killed mid-tick leaves the lock until it goes stale; withdraw after that
            pass
        time.sleep(poll_s)


def join(job, cls, ram_gb, expected_min, pid, root=slots.ROOT, mem=slots.memory_gb):
    """For a caller polling slots.acquire: files its ticket on the first call, returns its slot once granted."""
    with slots._Mutex(_queue(root)):  # a ticket read mid-rewrite would look missing and be filed twice
        mine = next((t for t in _tickets(root) if t["pid"] == int(pid) and t["job"] == job), None)
    tid, why = (mine["id"], "") if mine else request(job, cls, ram_gb, expected_min, pid, root, mem)
    if not tid:
        return None, why
    tick(root, mem)
    f = _queue(root) / f"{tid}.json"
    with slots._Mutex(_queue(root)):
        try:
            sid = json.loads(f.read_text(encoding="utf-8")).get("sid")
        except (OSError, ValueError):
            return None, "ticket gone"
        if sid:
            f.unlink()
            return sid, "ok"
        ahead = [t["id"] for t in waiting(root)]
    return None, f"queued: {ahead.index(tid) + 1} of {len(ahead)}"


def waiting(root=slots.ROOT):
    """Tickets still in line; one whose launcher died is left out (the next tick deletes it)."""
    return [t for t in _tickets(root) if not t.get("sid") and slots.pid_alive(t["pid"]) is not False]


def main(argv):
    cmd = argv[0] if argv else "status"
    if cmd == "status":
        for n, t in enumerate(waiting(), 1):
            print(f"  {n}. {t['id']} {t['cls']:6s} {t['ram_gb']:4.1f} GB  {t['job']}")
        print(f"{len(waiting())} waiting")
    elif cmd == "request" and len(argv) == 6:
        tid, why = request(argv[1], argv[2], float(argv[3]), float(argv[4]), int(argv[5]))
        print(tid or f"refused: {why}")
        sys.exit(0 if tid else 1)
    elif cmd == "wait" and len(argv) in (2, 4):
        mins = float(argv[3]) if len(argv) == 4 and argv[2] == "--timeout-min" else 60
        sid = wait(argv[1], mins)
        print(sid or f"no slot within {mins:g} min")
        sys.exit(0 if sid else 1)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
