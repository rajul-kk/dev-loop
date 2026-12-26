"""Isolated tests for onboard.py, slot resources and devloop onboarding CLI."""
import hashlib
import json

import dispatch
import launch
import loop
import onboard
import pytest
import slots
import stackconfig


def _env_cfg(tmp_path, monkeypatch, data=None):
    cfg_path = tmp_path / ".devstack.json"
    if data is not None:
        cfg_path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setenv("DEVSTACK_CONFIG", str(cfg_path))
    for k, v in stackconfig.load(cfg_path).items():    # in place: modules hold `from stackconfig import CFG`
        monkeypatch.setitem(stackconfig.CFG, k, v)
    return cfg_path


def test_resources_validation_and_precedence(tmp_path, monkeypatch):
    for bad in ("nope", {"unknown": 1}, {"os_reserve_gb": -1}, {"margin_gb": True},
                {"limits": {"light": 1.5}}, {"limits": {"tiny": 1}}, {"limits": {"heavy": -1}}):
        with pytest.raises(ValueError, match="resources"):
            slots.validate_resources(bad)
    monkeypatch.delenv("SLOTS_MEDIUM_LIMIT", raising=False)
    monkeypatch.delenv("SLOTS_OS_RESERVE_GB", raising=False)
    cfg = {"resources": {"os_reserve_gb": 6, "limits": {"medium": 3, "heavy": 0}}}
    eff = slots.effective_limits(cfg, env={"SLOTS_MEDIUM_LIMIT": "5"})
    assert eff["os_reserve_gb"] == 6.0 and eff["sources"]["os_reserve_gb"] == "config"
    assert eff["limits"]["medium"] == 5 and eff["sources"]["limits.medium"] == "env"
    assert eff["limits"]["heavy"] == 0
    ok, why = slots.decide("heavy", 1.0, [], 16.0, 12.0, False, eff=eff)
    assert not ok and "0 heavy slots taken" in why
    monkeypatch.setattr(slots, "memory_gb", lambda: (15.76, 12.0))
    monkeypatch.setattr(launch.learn, "peak_gb", lambda job: 20.0)
    monkeypatch.setattr(slots, "CFG", {"resources": {"os_reserve_gb": 4.0, "limits": {"heavy": 0}}})
    assert launch.size("big", "heavy", "auto")[0] == 11.7
    tid, why = dispatch.request("big", "heavy", 1.0, 5, 1, root=tmp_path, mem=lambda: (15.76, 12.0))
    assert tid is None and "0 heavy slots" in why
    monkeypatch.setattr(slots, "CFG", {"resources": {"os_reserve_gb": 16.0}})
    assert launch.size("big", "heavy", "auto")[0] == 0.0
    assert "tasks" in loop.status(None, scan=False)


def test_detect_fresh_machine_and_isolated_errors(tmp_path, monkeypatch):
    cfg_path = _env_cfg(tmp_path, monkeypatch)
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "tasks.json").write_text("{bad json", encoding="utf-8")
    git_only = tmp_path / "gitonly"
    (git_only / ".git").mkdir(parents=True)
    acct = tmp_path / "acct"
    acct.mkdir()
    (acct / "settings.json").write_text(json.dumps({
        "enabledPlugins": None,
        "hooks": {"Stop": [{"hooks": [{"command": 'python "C:/my dir/hooks.py" stop'}]}]},
    }), encoding="utf-8")
    assert onboard._probe_hooks_mode(acct) == "hooks"
    monkeypatch.setattr(onboard.resume, "graphs", lambda now=None: [proj / "tasks.json"])
    monkeypatch.setattr(onboard.resume, "transcripts", lambda prefix="": [])
    info = onboard.detect(cfg_path=cfg_path, cwd=proj, roots=[tmp_path], include_processes=False)
    assert info["config"]["exists"] is False and info["config"]["configured"] is False
    paths = {p["path"] for p in info["projects"]}
    assert git_only.resolve().as_posix() in paths
    assert any(p["path"] == proj.resolve().as_posix() and "error" in p for p in info["projects"])
    json.dumps(info, allow_nan=False)


def test_preset_override_preservation_and_force():
    raw = {"autonomy": "balanced", "stop_nudges": 3, "resume_idle_min": 30, "resume_max_per_day": 4}
    out, preserved, warnings = onboard.preset_patch("autonomous", raw)
    assert out["autonomy"] == "autonomous"
    assert out["stop_nudges"] == 3 and "stop_nudges" in preserved
    assert out["resume_idle_min"] == 15 and out["resume_max_per_day"] == 12
    assert any("resume_cmd is empty" in w for w in warnings)
    forced, preserved2, _ = onboard.preset_patch("supervised", raw, force=True)
    assert forced["stop_nudges"] == 0 and preserved2 == []


def test_loop_presets_custom_steps_cli_and_status(tmp_path, monkeypatch, capsys):
    import agents
    full = stackconfig.LOOP_STEPS
    assert stackconfig.loop_steps({}) == full and stackconfig.loop_describe({}) == "full"
    assert stackconfig.loop_steps({"loop": {"preset": "no-triage"}}) == {**full, "triage": False}
    assert stackconfig.loop_describe({"loop": {"preset": "no-triage"}}) == "no-triage (off: triage)"
    for bad in ("no-triage", False, [], None, {"preset": "light"}, {"preset": ["no-triage"]}, {"reviews": "self"},
                {"review": "some"}, {"tests": "no"}):
        with pytest.raises(ValueError, match="loop"):
            stackconfig.loop_steps({"loop": bad}, strict=True)
        assert stackconfig.loop_steps({"loop": bad}) == full                     # a bad value runs the full loop
        assert stackconfig.loop_describe({"loop": bad}).startswith("invalid, so the full loop runs")
    lints_only = onboard.loop_patch({}, "full", ["review=off", "triage=off", "untangle=off", "learn=off", "docs=off",
                                                  "speed=off", "last_review=off", "tests=off"])
    assert {k for k, v in stackconfig.loop_steps(lints_only).items() if v not in (False, "off")} == {"lints"}
    assert onboard.loop_patch({}, "no-triage", ["review=self"])["loop"] == {"preset": "no-triage", "review": "self"}
    for sets, msg in ((["review"], "step=value"), (["preset=full"], "not the preset"), (["review=sometimes"], "loop.review"),
                      (["lint=off"], "unknown")):
        with pytest.raises(ValueError, match=msg):
            onboard.loop_patch({}, "full", sets)
    cfg = _env_cfg(tmp_path, monkeypatch, {"tasks": ""})
    assert onboard.main(["loop", "no-triage"]) == 0 and json.loads(cfg.read_text()) == {"tasks": ""}  # preview only
    assert onboard.main(["loop", "no-triage", "--apply"]) == 0
    assert json.loads(cfg.read_text())["loop"] == {"preset": "no-triage"}
    monkeypatch.setitem(agents.CFG, "agents", {"tri": {"roles": ["triage", "reviewer"]}})
    for c in (agents.CFG, stackconfig.CFG):                                       # _env_cfg swapped the module's copy
        monkeypatch.setitem(c, "loop", {"preset": "no-triage"})
    assert agents.for_role("triage") == [] and agents.for_role("reviewer") == ["tri"]
    capsys.readouterr()
    loop.show({"tasks": {"error": "x"}, "jobs": {}, "machine": {"error": "x"}, "memory": {"error": "x"}})
    assert "loop: no-triage (off: triage)" in capsys.readouterr().out
    monkeypatch.setitem(stackconfig.CFG, "loop", {"review": "some"})
    loop.show({"tasks": {"error": "x"}, "jobs": {}, "machine": {"error": "x"}, "memory": {"error": "x"}})
    assert "loop: invalid, so the full loop runs" in (out := capsys.readouterr().out) and "skip the off" not in out
    assert onboard.main(["loop", "full", "--apply"]) == 0 and "loop" not in json.loads(cfg.read_text())


def test_enroll_and_unenroll_agents_and_projects(tmp_path):
    proj = tmp_path / "alpha"
    proj2 = tmp_path / "alpha-extra"
    proj.mkdir()
    proj2.mkdir()
    raw = onboard.enroll_agent_patch({}, "rev", ["reviewer", "writer"], "channel-1")
    assert raw["agents"]["rev"]["roles"] == ["reviewer", "writer"]
    with pytest.raises(ValueError, match="agents"):
        onboard.enroll_agent_patch(raw, "bad name", ["reviewer"])
    raw, warnings = onboard.enroll_project_patch(raw, proj, orchestration=True, default_tasks=True, cfg={"modules": []})
    raw, _ = onboard.enroll_project_patch(raw, proj2, orchestration=True, cfg={"modules": ["orchestration-ext"]})
    assert any("orchestration-ext is not in modules" in w for w in warnings)
    raw = onboard.unenroll_project_patch(raw, proj)
    assert raw["orchestration"] == [proj2.resolve().as_posix()]
    with pytest.raises(ValueError, match="not registered"):
        onboard.unenroll_agent_patch(raw, "missing")


def test_apply_config_backup_and_rollback_spares_edits(tmp_path):
    cfg_path = tmp_path / ".devstack.json"
    rec_dir = tmp_path / "state"
    cfg_path.write_text(json.dumps({"stop_nudges": 2}) + "\n", encoding="utf-8")
    new_raw = {"stop_nudges": 4, "autonomy": "", "resources": {}}
    rec_path = onboard.apply_config(cfg_path, new_raw, record_dir=rec_dir, init_tasks=tmp_path / "newproj" / "tasks.json")
    written = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert written == {"stop_nudges": 4}
    assert (tmp_path / "newproj" / "tasks.json").is_file()
    assert onboard.render_diff({}, {}, cfg_path) == ""
    assert onboard.render_diff({"autonomy": ""}, {"resources": {}}, cfg_path) == ""
    onboard.rollback_config(rec_path)
    assert json.loads(cfg_path.read_text(encoding="utf-8")) == {"stop_nudges": 2}
    assert not (tmp_path / "newproj" / "tasks.json").exists()
    init_only = tmp_path / "initonly" / "tasks.json"
    rec_init = onboard.apply_config(cfg_path, {}, record_dir=rec_dir, init_tasks=init_only, write_cfg=False)
    assert json.loads(cfg_path.read_text(encoding="utf-8")) == {"stop_nudges": 2}
    init_only.write_text('{"tasks": {"edited": {}}, "ambitions": {}}\n', encoding="utf-8")
    with pytest.raises(SystemExit, match="changed since onboarding"):
        onboard.rollback_config(rec_init)
    assert init_only.exists()
    rec2 = onboard.apply_config(cfg_path, {"stop_nudges": 6}, record_dir=rec_dir)
    cfg_path.write_text(json.dumps({"stop_nudges": 99}) + "\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="changed since onboarding"):
        onboard.rollback_config(rec2)
    assert json.loads(cfg_path.read_text(encoding="utf-8")) == {"stop_nudges": 99}
    rec_obj = json.loads(rec2.read_text(encoding="utf-8"))
    assert rec_obj["sha"] != hashlib.sha256(cfg_path.read_bytes()).hexdigest()


def test_wizard_preview_abort_and_apply(tmp_path, monkeypatch):
    cfg_path = _env_cfg(tmp_path, monkeypatch, {})
    proj = tmp_path / "p"
    proj.mkdir()
    monkeypatch.setattr(onboard.resume, "graphs", lambda now=None: [])
    monkeypatch.setattr(onboard.resume, "transcripts", lambda prefix="": [])
    out_lines = []
    answers = iter(["balanced", "no-triage", "n", "", "n", "n"])
    assert onboard.wizard(cfg_path=cfg_path, cwd=proj, inp=lambda _: next(answers), out=out_lines.append) == 0
    assert json.loads(cfg_path.read_text(encoding="utf-8")) == {}
    answers = iter(["balanced", "no-triage", "n", "", "n", "y"])
    assert onboard.wizard(cfg_path=cfg_path, cwd=proj, inp=lambda _: next(answers), out=out_lines.append) == 0
    written = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert written["autonomy"] == "balanced" and written["loop"] == {"preset": "no-triage"}
    cfg_path.write_text(json.dumps({"loop": {"review": "self"}}), encoding="utf-8")
    answers = iter(["", "", "n", "", "y", "y"])
    assert onboard.wizard(cfg_path=cfg_path, cwd=proj, inp=lambda _: next(answers), out=out_lines.append) == 0
    assert json.loads(cfg_path.read_text(encoding="utf-8")) == {"loop": {"review": "self"}, "block_hand_pushes": True}
    eof_lines = []
    def _eof(_):
        raise EOFError
    assert onboard.wizard(cfg_path=cfg_path, cwd=proj, inp=_eof, out=eof_lines.append) == 0
    assert any("aborted" in x for x in eof_lines)


def test_onboard_cli_invalid_combos_and_preview_is_read_only(tmp_path, monkeypatch, capsys):
    cfg_path = _env_cfg(tmp_path, monkeypatch)
    monkeypatch.setattr(onboard.resume, "graphs", lambda now=None: [])
    monkeypatch.setattr(onboard.resume, "transcripts", lambda prefix="": [])
    with pytest.raises(SystemExit):
        onboard.main(["--wizard", "--json"])
    assert onboard.main(["preset", "balanced", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["applied"] is False and payload["changed"] is True
    assert not cfg_path.exists()
    with pytest.raises(SystemExit):
        onboard.main(["enroll-project", str(tmp_path), "--here"])
    assert onboard.main(["limits", "--budget", "runs:10:7d:0.8", "--json"]) == 0
    lim_payload = json.loads(capsys.readouterr().out)
    assert any("orchestration-ext is off" in w for w in lim_payload["warnings"])
