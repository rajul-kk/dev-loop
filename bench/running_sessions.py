"""Benchmark: find a running process by its command line, as the dashboard's process list does on every refresh. CLI: python bench/running_sessions.py"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import resume  # noqa: E402

MARK = "bench-session-0123"
child = subprocess.Popen([sys.executable, "-c", "input()", MARK], stdin=subprocess.PIPE)
try:
    print("found" if MARK in resume.running_cmdlines() else "missing")
finally:
    child.communicate(b"\n")
