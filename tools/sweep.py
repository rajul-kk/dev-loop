"""Resume a sweep by finished case: an append-only JSONL of results keyed on each case's inputs and the code's hash.

Usage (from a sweep script):
    code = sweep.code_hash(__file__, "model.py")
    done = sweep.finished("out/results.jsonl", code)
    for case in cases:
        key = sweep.case_key(case)
        if key not in done:
            sweep.save("out/results.jsonl", key, code, run(case))
"""
import hashlib
import json
import os
from pathlib import Path

import eventlog


def code_hash(*files):
    """sha256 over the bytes of the files the results depend on: change one and every case runs again."""
    h = hashlib.sha256()
    for f in files:
        h.update(Path(f).read_bytes())
    return h.hexdigest()


def case_key(inputs):
    """sha256 of the case's inputs as canonical JSON."""
    return hashlib.sha256(json.dumps(inputs, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def finished(path, code, registered=False, allow_resume=False, job="sweep"):
    """{key: row} already done under this code. A row cut off mid-append is dropped (L117) and that case runs again.

    A registered run never resumes silently: with any rows present it refuses unless `allow_resume`, and logs a resume.
    shortcut: one writer per results file (no lock), give parallel workers a file each; add a lock if they must share.
    """
    p = Path(path)
    text = p.read_text(encoding="utf-8") if p.exists() else ""
    if text and not text.endswith("\n"):
        text = text[:text.rfind("\n") + 1]
        p.write_text(text, encoding="utf-8")
    rows = [json.loads(x) for x in text.splitlines()]
    done = {r["key"]: r for r in rows if r.get("code") == code}
    if rows and registered:
        if not allow_resume:
            raise SystemExit(f"{p}: a registered run with {len(rows)} saved cases; move the file aside as an "
                             "interrupted record and start again, or resume only with the owner's yes recorded")
        eventlog.emit(job, "resumed", results=str(p), finished=len(done))
    return done


def save(path, key, code, row):
    """Append one finished case and force it to disk before the next case starts."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps({"key": key, "code": code, **row}) + "\n")
        f.flush()
        os.fsync(f.fileno())
