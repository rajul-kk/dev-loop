"""Test and publish versioned tools behind stable entry points.

CLI: python releases.py ROOT stage VERSION | activate VERSION | rollback | status
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))  # the core tools

import stackconfig
import taskgraph
from stalelock import try_lock

SOURCE = Path(__file__).resolve().parents[3] / "tools"
SHELL = """#!/bin/bash
script=$(python "$(dirname "$0")/release_entry.py" "$0") || exit 1
exec bash "$script" "$@"
"""


def files(folder):
    return sorted(p for p in folder.iterdir() if p.suffix in (".py", ".sh", ".ps1") and p.is_file())


def manifest(folder):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files(folder)}


def run_suite(folder):
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        config = tmp / "config.json"
        config.write_text(
            json.dumps(
                {
                    "account_dirs": [],
                    "memory_dir": str(tmp / "memory"),
                    "skills_dir": str(tmp / "skills"),
                    "harness_skill_dirs": [],
                    "instruction_files": [],
                    "events_log": str(tmp / "events.jsonl"),
                    "learn_log": str(tmp / "learn.jsonl"),
                    "commit_schedule": str(tmp / "schedule"),
                    "push_schedule": str(tmp / "push"),
                }
            )
        )
        env = dict(
            os.environ,
            DEVSTACK_CONFIG=str(config),
            EVENTLOG=str(tmp / "events.jsonl"),
            SLOTS_DIR=str(tmp / "slots"),
            COMMIT_SCHEDULE=str(tmp / "schedule"),
            PYTEST_ADDOPTS="",
            PYTHONDONTWRITEBYTECODE="1",
            PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
        )
        subprocess.run(
            [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "test_looptools.py"],
            cwd=folder,
            env=env,
            timeout=600,
            check=True,
        )


def stage(root, target):
    if target.exists():
        raise SystemExit("version already exists")
    with tempfile.TemporaryDirectory(dir=root) as d:
        candidate = Path(d) / "tools"
        candidate.mkdir()
        for p in files(SOURCE):
            shutil.copy2(p, candidate)
        before = manifest(candidate)
        run_suite(candidate)
        if before != manifest(candidate):
            raise SystemExit("candidate changed during testing")
        (candidate / "tested.json").write_text(json.dumps(before), encoding="utf-8")
        candidate.rename(target)


def validate(folder):
    if not (folder / "tested.json").is_file():
        raise SystemExit(f"{folder.name}: no tested version")
    if manifest(folder) != json.loads((folder / "tested.json").read_text(encoding="utf-8")):
        raise SystemExit(f"{folder.name}: files changed since testing")
    env = dict(os.environ, DEVSTACK_CONFIG=str(stackconfig.config_path().resolve()))
    subprocess.run(
        [sys.executable, "-B", "-c", "import stackconfig, devloop, gitguard, services"],
        cwd=folder,
        env=env,
        check=True,
        timeout=20,
    )


def switch(root, version, current):
    target = root / "versions" / version
    validate(target)
    entry = (target / "release_entry.py").read_bytes()
    missing = {}
    for p in files(target):
        if p.name.startswith("test_") or p.suffix == ".ps1":
            continue
        stub = root / "bin" / p.name
        data = SHELL.encode() if p.suffix == ".sh" else entry
        if stub.exists():
            if stub.read_bytes() != data:
                raise SystemExit(f"incompatible launcher: {stub}")
        else:
            missing[stub] = data
    for stub, data in missing.items():
        temp = stub.with_suffix(stub.suffix + ".tmp")
        temp.write_bytes(data)
        if stub.suffix == ".sh":
            temp.chmod(0o755)
        os.replace(temp, stub)
    taskgraph.write_atomic(root / "current.json", json.dumps({"current": version, "previous": current}))


def main(argv):
    if len(argv) < 2:
        raise SystemExit(__doc__)
    base, cmd, *args = argv
    root = Path(base).expanduser().resolve()
    pointer = root / "current.json"
    if cmd == "status" and not args:
        print(pointer.read_text(encoding="utf-8") if pointer.exists() else "no active version")
        return
    if cmd in ("stage", "activate") and len(args) == 1 and re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", args[0]):
        version = args[0]
    elif cmd != "rollback" or args:
        raise SystemExit(__doc__)
    if cmd == "stage" and (SOURCE / "tested.json").exists():
        raise SystemExit("stage from the source checkout, not an installed release")
    root.mkdir(parents=True, exist_ok=True)
    lock = try_lock(root / "release.lock")
    if lock is None:
        raise SystemExit("another release is running")
    with lock:
        for name in ("bin", "versions"):
            (root / name).mkdir(exist_ok=True)
        state = json.loads(pointer.read_text(encoding="utf-8")) if pointer.exists() else {}
        if cmd == "stage":
            stage(root, root / "versions" / version)
        else:
            if cmd == "rollback":
                version = state.get("previous")
                if not version:
                    raise SystemExit("no previous release")
            if state.get("current") != version:
                if cmd == "activate" and state.get("current"):
                    validate(root / "versions" / state["current"])
                switch(root, version, state.get("current"))
        print(f"{cmd}: {version}")


if __name__ == "__main__":
    main(sys.argv[1:])
