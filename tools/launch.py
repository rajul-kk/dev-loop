"""Run a command under a RAM slot, detached, with a run id that `eventlog.py wait run:<id>` follows (behaviour: README.md).

CLI: python launch.py [--pin FILE]... [--fg] <dir> <job> <light|medium|heavy> <GB|auto> <expected_min> <wait_min> <log> <cmd...>
"""
import argparse
import ctypes
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import time
import traceback
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import dispatch  # noqa: E402
import eventlog  # noqa: E402
import learn  # noqa: E402
import slots  # noqa: E402

DEFAULT_GB = {"light": 1.0, "medium": 3.0, "heavy": 8.0}
HEADROOM = 1.25
HASH_MAX_BYTES = 100 * 2 ** 20  # bigger inputs are pinned by size and mtime: hashing them twice would delay the run
POLL_S, IDLE_POLLS = 5, 60  # processes left behind that stay under 1% of a core for this many polls are helpers, not work


def parse(argv):
    ap = argparse.ArgumentParser(prog="launch.py", description=__doc__.splitlines()[0])
    ap.add_argument("--pin", action="append", default=[], help="a file the run reads that cmd doesn't name (repeat)")
    ap.add_argument("--fg", action="store_true", help="run in this process instead of detaching")
    ap.add_argument("--run", help=argparse.SUPPRESS)
    ap.add_argument("--pinned", help=argparse.SUPPRESS)
    for name in ("dir", "job", "cls", "gb", "expected_min", "wait_min", "log"):
        ap.add_argument(name)
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.error("no command to run")
    if a.cls not in slots.LIMIT:
        ap.error(f"class must be one of {sorted(slots.LIMIT)}")
    if missing := [p for p in a.pin if not Path(a.dir, p).is_file()]:
        ap.error(f"--pin files not found under {a.dir}: {missing}")
    return a


def fingerprint(path):
    p = Path(path)
    st = p.stat()
    if st.st_size > HASH_MAX_BYTES:
        return f"{st.st_size}:{st.st_mtime_ns}"
    return hashlib.sha256(p.read_bytes()).hexdigest()


def pins(a):
    """{path: fingerprint} of each file under dir the command names, and each --pin file wherever it is."""
    root = Path(a.dir).resolve()
    files = {f for p in a.cmd if (f := Path(a.dir, p).resolve()).is_file() and f.is_relative_to(root)}
    files |= {Path(a.dir, p).resolve() for p in a.pin}
    return {str(f): fingerprint(f) for f in sorted(files)}


def size(job, cls, gb):
    """(GB to reserve, why): a measured peak plus headroom, capped at what the machine can reserve, beats a lower guess."""
    seen = learn.peak_gb(job)
    cap = max(0.0, math.floor((slots.memory_gb()[0] - slots.effective_limits()["os_reserve_gb"]) * 10) / 10)
    want = min(round(seen * HEADROOM, 1), cap) if seen else None
    if gb == "auto":
        return (want, f"{job} peaked at {seen} GB") if want is not None else (DEFAULT_GB[cls], "no measured peak yet: class default")
    if want is not None and want > float(gb):
        return want, f"raised from {gb} GB: {job} peaked at {seen} GB"
    return float(gb), ""


def main(argv):
    a = parse(argv)
    if a.run:
        return work(a, a.run, json.loads(a.pinned))
    run, pinned = uuid.uuid4().hex[:8], pins(a)
    a.gb, why = size(a.job, a.cls, a.gb)
    eventlog.emit(a.job, "queued", run=run, cls=a.cls, ram_gb=a.gb, out=str(Path(a.dir, a.log)), pinned=len(pinned))
    print(run)
    print(f"{a.job}: {a.cls}, {a.gb} GB{f' ({why})' if why else ''}, {len(pinned)} files pinned; "
          f"wait with `eventlog.py wait run:{run}`", file=sys.stderr)
    if a.fg:
        return work(a, run, pinned)
    try:
        spawn([sys.executable, str(Path(__file__).resolve()), "--run", run, "--pinned", json.dumps(pinned), a.dir,
               a.job, a.cls, str(a.gb), a.expected_min, a.wait_min, a.log, *a.cmd])
    except OSError:
        eventlog.emit(a.job, "end", rc="launch-error", run=run)
        raise
    return 0


def spawn(cmd, cwd=None, out=subprocess.DEVNULL, env=None):
    """Start `cmd` so it outlives this shell and the agent's tool call."""
    kw = dict(stdin=subprocess.DEVNULL, stdout=out, stderr=out, close_fds=True, cwd=cwd, env=env)
    if os.name != "nt":
        return subprocess.Popen(cmd, start_new_session=True, **kw)
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    try:    # out of the caller's job object, which may kill its processes when the tool call ends
        return subprocess.Popen(cmd, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **kw)
    except OSError:
        return subprocess.Popen(cmd, creationflags=flags, **kw)


WAIT_CAP_MIN = 720    # shortcut: a fixed 12 h cap on waiting past wait_min; make it a flag if a job needs longer


def work(a, run, pinned):
    log, sid, late = Path(a.dir, a.log), None, {}
    log.parent.mkdir(parents=True, exist_ok=True)

    def end(rc, note=None, **details):
        if note:
            log.write_text(note + "\n", encoding="utf-8")
        eventlog.emit(a.job, "end", rc=str(rc), run=run, out=str(log), **details)
        return 0 if rc == 0 else 1

    def outlived(rc, left):
        if not late:
            eventlog.emit(a.job, "outlived", run=run, rc=str(rc), left=left)
        late["left"] = left
    try:
        tid, why = dispatch.request(a.job, a.cls, a.gb, a.expected_min, os.getpid(), root=slots.ROOT, mem=slots.memory_gb)
        if not tid:
            return end("no-slot", f"no slot: {why}")
        sid = dispatch.wait(tid, float(a.wait_min), root=slots.ROOT, mem=slots.memory_gb, withdraw=False)
        if not sid:  # keep its place in line and say so, rather than lose the turn and requeue at the back
            eventlog.emit(a.job, "waiting", run=run, ticket=tid, minutes=a.wait_min)
            sid = dispatch.wait(tid, max(WAIT_CAP_MIN - float(a.wait_min), 0), root=slots.ROOT, mem=slots.memory_gb)
        if not sid:
            return end("no-slot", f"no slot within {max(WAIT_CAP_MIN, float(a.wait_min)):g} min; relaunch when RAM frees")
        if changed := [p for p, f in pinned.items() if not Path(p).is_file() or fingerprint(p) != f]:
            slots.release(sid, root=slots.ROOT, rc="changed")
            return end("changed", f"not started: changed after launch, relaunch to run them: {changed}", changed=changed)
        eventlog.emit(a.job, "started", run=run, slot=sid)
        keep_awake()
        with open(log, "w", encoding="utf-8") as out:
            rc, peak = run_measured([exe(a.cmd[0]), *a.cmd[1:]], a.dir, out, outlived)
        with open(log, "a", encoding="utf-8") as out:
            out.write(f"rc={rc}\n")
        slots.release(sid, root=slots.ROOT, rc=str(rc))
        if peak is not None:
            learn.peak(a.job, peak, rc)
        return end(rc, peak_gb=None if peak is None else round(peak, 2), **late)
    except Exception:  # noqa: BLE001  a launch that dies must still say so in its log and the event log
        with open(log, "a", encoding="utf-8") as out:
            out.write(traceback.format_exc())
        if sid:
            slots.release(sid, root=slots.ROOT, rc="launch-error")
        return end("launch-error")


def exe(name):
    """On Windows `bash` would find WSL's in System32 first; prefer Git's, which the job scripts are written for."""
    if os.name == "nt" and name in ("bash", "sh") and (git := shutil.which("git")):
        b = Path(git).resolve().parents[1] / "bin" / "bash.exe"
        if b.is_file():
            return str(b)
    return shutil.which(name) or (sys.executable if name == "python" else name)    # some systems have only python3


def keep_awake():
    if os.name == "nt":   # cleared by Windows when this process exits
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)


def run_measured(cmd, cwd, out, outlived=None):
    """(first process's exit code, peak RAM in GB: the whole tree on Windows, its largest process on POSIX; or None).

    On Windows, `outlived(rc, left)` asks to wait for the processes the first one left behind, and hears how many remain.
    """
    if os.name != "nt":
        proc = subprocess.Popen(cmd, cwd=cwd, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        _, status, used = os.wait4(proc.pid, 0)    # this child only: RUSAGE_CHILDREN keeps the peak of every earlier one
        proc.returncode = os.waitstatus_to_exitcode(status)
        return proc.returncode, used.ru_maxrss / (2 ** 30 if sys.platform == "darwin" else 2 ** 20)    # bytes on macOS
    k, job = _kernel32(), None
    proc = subprocess.Popen(cmd, cwd=cwd, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW | 0x4)   # suspended until it is in the job
    try:
        job = k.CreateJobObjectW(None, None)
        if not (job and k.AssignProcessToJobObject(job, int(proc._handle))):
            job = None
    finally:
        k.NtResumeProcess(int(proc._handle))
        rc = proc.wait()
    if not job:
        return rc, None
    if outlived:
        _wait_for_rest(k, job, lambda left: outlived(rc, left))
    info = _JobInfo()
    ok = k.QueryInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info), None)  # extended limit info
    k.CloseHandle(job)
    return rc, info.PeakJobMemoryUsed / 2 ** 30 if ok else None


def _wait_for_rest(k, job, tell):
    """Until the job has no process left or the rest sit idle; `tell` gets the count at each poll."""
    info, used, idle = _JobAccounting(), None, 0

    def left():
        ok = k.QueryInformationJobObject(job, 1, ctypes.byref(info), ctypes.sizeof(info), None)
        return info.ActiveProcesses if ok else 0
    for _ in range(10):    # a console host closes just after the last program does
        if not left():
            return
        time.sleep(0.1)
    while (n := left()) or used is not None:
        tell(n)
        cpu = info.TotalUserTime + info.TotalKernelTime    # in 100 ns
        # polls, not time: a laptop asleep is not an idle job
        idle = idle + 1 if used is not None and cpu - used < POLL_S * 1e5 else 0
        if not n or idle >= IDLE_POLLS:
            return
        used = cpu
        time.sleep(POLL_S)


def _kernel32():
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = wintypes.HANDLE
    k.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    k.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    k.QueryInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p)
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    k.NtResumeProcess = ctypes.WinDLL("ntdll").NtResumeProcess
    k.NtResumeProcess.argtypes = (wintypes.HANDLE,)
    return k


class _JobAccounting(ctypes.Structure):
    """JOBOBJECT_BASIC_ACCOUNTING_INFORMATION."""
    _fields_ = [("TotalUserTime", ctypes.c_int64), ("TotalKernelTime", ctypes.c_int64),
                ("ThisPeriodTotalUserTime", ctypes.c_int64), ("ThisPeriodTotalKernelTime", ctypes.c_int64),
                ("TotalPageFaultCount", ctypes.c_uint32), ("TotalProcesses", ctypes.c_uint32),
                ("ActiveProcesses", ctypes.c_uint32), ("TotalTerminatedProcesses", ctypes.c_uint32)]


class _JobInfo(ctypes.Structure):
    """JOBOBJECT_EXTENDED_LIMIT_INFORMATION."""
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", ctypes.c_uint32), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", ctypes.c_uint32),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", ctypes.c_uint32), ("SchedulingClass", ctypes.c_uint32),
                *[(f"Io{i}", ctypes.c_uint64) for i in range(6)], ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t)]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
