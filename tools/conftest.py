"""Every test's event, learning, flag and handoff records go to its own tmp_path, never the machine's live logs."""
import eventlog
import learn
import pytest


@pytest.fixture(autouse=True)
def _private_logs(tmp_path, monkeypatch):
    monkeypatch.setattr(eventlog, "LOG", tmp_path / "events.jsonl")
    monkeypatch.setattr(learn, "LOG", tmp_path / "learning.jsonl")
