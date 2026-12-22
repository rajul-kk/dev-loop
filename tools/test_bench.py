"""Tests for the benchmark comparison (bench.py)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import bench
import eventlog
import pytest

CODE = {"before": dict.fromkeys(bench.TANGLES, 1), "after": dict.fromkeys(bench.TANGLES, 1)}


def runs(seconds, gb=1.0, output="x"):
    return [{"seconds": seconds + d, "peak_gb": gb, "output": output} for d in (-0.02, 0, 0.02, 0.01, -0.01)]


@pytest.mark.parametrize("new, code, verdict", [
    (runs(0.5), CODE, "faster"),
    (runs(0.98), CODE, "no change"),
    (runs(1.5), CODE, "slower"),
    (runs(0.5, output="y"), CODE, "output changed"),
    (runs(0.5, gb=1.1), CODE, "more memory"),
    (runs(0.5), {**CODE, "after": {**CODE["after"], "cycles": 2}}, "more tangled"),
])
def test_only_a_change_beyond_noise_with_nothing_worse_is_a_win(new, code, verdict):
    assert bench.judge(runs(1.0)[::-1], new, code)["verdict"] == verdict


def test_a_busy_spell_that_slows_both_sides_does_not_hide_a_regression():
    base, new = runs(1.0)[::-1], runs(1.35)
    for side in (base, new):
        side[3]["seconds"] += 0.5
    assert bench.judge(base, new, CODE)["verdict"] == "slower"


def test_output_that_varies_in_the_old_code_cannot_prove_anything():
    assert bench.judge(runs(1.0)[:-1] + runs(1.0, output="z")[-1:], runs(0.5), CODE)["verdict"] == "unstable output"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    top = tmp_path / "proj"
    top.mkdir()
    (top / "work.py").write_text("import time\ntime.sleep(1.5)\nprint('answer')\n", encoding="utf-8")
    (top / "bench.json").write_text(json.dumps({"work": {"cmd": [sys.executable, "work.py"]}}), encoding="utf-8")
    for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
        subprocess.run(["git", "-C", str(top), *args], check=True, capture_output=True)
    monkeypatch.chdir(top)
    return top


def test_a_faster_working_tree_wins_and_is_logged(repo, capsys):
    (repo / "work.py").write_text("print('answer')\n", encoding="utf-8")
    assert bench.main(["--repeats", "5", "--json", "work"]) == 0
    assert json.loads(capsys.readouterr().out)["verdict"] == "faster"
    event = eventlog.tail(0)[-1]
    assert (event["job"], event["event"], event["name"]) == ("bench", "faster", "work")
    assert event["seconds"]["before"] - event["seconds"]["after"] > 0.75


def test_each_side_runs_its_own_program_and_never_borrows_the_other_sides(repo):
    name = "build/tool" + (".cmd" if os.name == "nt" else "")
    (repo / "build").mkdir()
    (repo / name).write_text("")
    (repo / name).chmod(0o755)
    assert Path(bench.argv(repo, ["build/tool", "x"])[0]).samefile(repo / name)
    with pytest.raises(SystemExit, match="missing"):
        bench.argv(repo.parent / "base", ["build/tool"])


def test_a_sample_measures_memory_and_refuses_a_stale_output_or_a_failed_run(repo):
    big = bench.sample(repo, {"cmd": [sys.executable, "-c", "x = b'1' * (200 * 2 ** 20)"]})["peak_gb"]
    assert big is None or 0.19 < big < 0.4
    write = {"cmd": [sys.executable, "-c", "open('out.txt', 'w').write('1')"], "outputs": ["out.txt"]}
    assert bench.sample(repo, write)["output"] == bench.sample(repo, write)["output"]
    with pytest.raises(SystemExit, match="did not write"):
        bench.sample(repo, {"cmd": [sys.executable, "-c", ""], "outputs": ["out.txt"]})
    with pytest.raises(SystemExit, match="exit 3"):
        bench.sample(repo, {"cmd": [sys.executable, "-c", "raise SystemExit(3)"]})


def test_bench_json_with_an_unknown_field_is_refused(repo):
    (repo / "bench.json").write_text('{"work": {"cmd": ["x"], "output": ["y"]}}', encoding="utf-8")
    with pytest.raises(SystemExit, match="work needs"):
        bench.main(["list"])
