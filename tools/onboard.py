"""Environment detection, autonomy presets, enrollment, resource controls and onboarding wizard.

CLI: python onboard.py [--wizard]
     | status [--json]
     | detect [--roots DIR ...] [--max-depth N] [--json]
     | preset <supervised|balanced|autonomous> [--force-preset] [--apply] [--json]
     | loop <full|no-triage> [--set STEP=VALUE]... [--apply] [--json]
     | limits [--os-reserve GB] [--margin GB] [--medium-min-free GB]
              [--light N] [--medium N] [--heavy N]
              [--budget NAME:LIMIT:PER[:WARN]]... [--remove-budget NAME]... [--apply] [--json]
     | enroll-agent <name> --roles r1,r2 [--channel STR] [--apply] [--json]
     | unenroll-agent <name> [--apply] [--json]
     | enroll-project [DIR | --here] [--default-tasks] [--init-tasks] [--orchestration] [--apply] [--json]
     | unenroll-project [DIR | --here] [--apply] [--json]
     | rollback <record.json>
"""
import argparse
import difflib
import hashlib
import json
import math
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

import agents
import dispatch
import eventlog
import flags
import handoffs
import hooks
import launch
import loop
import resume
import skillcheck
import slots
import stackconfig
import taskgraph

PRESETS = {
    "supervised": {"stop_nudges": 0, "resume_idle_min": 60, "resume_max_per_day": 0},
    "balanced": {"stop_nudges": 4, "resume_idle_min": 30, "resume_max_per_day": 4},
    "autonomous": {"stop_nudges": 8, "resume_idle_min": 15, "resume_max_per_day": 12},
}
PROBE_TOOLS = ("python", "git", "pytest", "ruff", "gh", "docker", "bash", "claude", "codex")
SKIP_DIRS = {".git", "node_modules", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache"}
PLUGIN = "devloop@dev-loop"
OMIT_IF_DEFAULT = {"autonomy": "", "resources": {}, "loop": {}}


def _norm(path):
    return Path(path).resolve().as_posix()


def read_raw_config(cfg_path=None):
    """Read raw config JSON if present and verify keys against stackconfig.DEFAULTS."""
    path = Path(cfg_path) if cfg_path else stackconfig.config_path()
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: expected a JSON object")
    unknown = sorted(set(raw) - set(stackconfig.DEFAULTS))
    if unknown:
        raise ValueError(f"{path}: unknown keys {unknown}; known: {sorted(stackconfig.DEFAULTS)}")
    return raw


def _merged_cfg(raw, base=None):
    cfg = dict(stackconfig.DEFAULTS if base is None else base)
    cfg.update(raw)
    return cfg


def validate_budgets(budgets):
    """Validate CFG['budgets'] entries with the same contract as usage.budgets()."""
    if budgets is None or budgets == {}:
        return {}
    if not isinstance(budgets, dict):
        raise ValueError('budgets: must be {"<resource>": {"limit": 30, "per": "7d", "warn": 0.8}}')
    out = {}
    for name, e in budgets.items():
        try:
            assert re.fullmatch(r"\w[\w.-]*", name) and isinstance(e, dict) and set(e) <= {"limit", "per", "warn"}
            limit = e["limit"]
            warn = e.get("warn", 0.8)
            assert all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (limit, warn))
            assert math.isfinite(limit) and limit > 0 and 0 < warn <= 1
            flags.hours(e["per"])
            out[name] = dict(e)
        except (AssertionError, KeyError, TypeError, ValueError, argparse.ArgumentTypeError):
            raise ValueError(f"budgets.{name}: needs limit > 0, per like 5h or 7d, optional warn in (0, 1]; got {e!r}") from None
    return out


def validate_config_obj(raw):
    """Validate the full config values managed by onboarding."""
    if "autonomy" in raw and raw["autonomy"] not in ("", *PRESETS):
        raise ValueError(f"autonomy: expected '', {', '.join(PRESETS)}; got {raw['autonomy']!r}")
    if "loop" in raw:
        stackconfig.loop_steps(raw, strict=True)
    if "resources" in raw:
        slots.validate_resources(raw["resources"])
    if "budgets" in raw:
        validate_budgets(raw["budgets"])
    if "agents" in raw:
        agents.registry(_merged_cfg(raw))
    if "orchestration" in raw and (
        not isinstance(raw["orchestration"], list) or not all(isinstance(p, str) and p.strip() for p in raw["orchestration"])
    ):
        raise ValueError("orchestration: expected a list of absolute folder strings")


def _clean_for_write(raw):
    out = dict(raw)
    for k, default in OMIT_IF_DEFAULT.items():
        if k in out and out[k] == default:
            del out[k]
    return out


def _is_staged(tools_dir):
    p = Path(tools_dir)
    return p.name == "bin" and (p.parent / "current.json").exists()


def _probe_hooks_mode(acct):
    f = Path(acct) / "settings.json"
    if not f.is_file():
        return "none"
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "error"
    if not isinstance(data, dict):
        return "error"
    plugins = data.get("enabledPlugins")
    if isinstance(plugins, dict) and plugins.get(PLUGIN):
        return "plugin"
    hooks_map = data.get("hooks")
    if not isinstance(hooks_map, dict):
        return "none"
    for entries in hooks_map.values():
        if isinstance(entries, list) and any(
            "hooks.py " in str(h.get("command", "")).replace('"', "")
            for e in entries if isinstance(e, dict)
            for h in (e.get("hooks") or []) if isinstance(h, dict)
        ):
            return "hooks"
    return "none"


def _walk_projects(roots, max_depth):
    found = set()
    for root in roots:
        base = Path(root).resolve()
        if not base.is_dir():
            continue
        for cur, dirs, files in os.walk(base, followlinks=False):
            p = Path(cur)
            if "tasks.json" in files or ".git" in dirs or ".git" in files:
                found.add(p.resolve())
            rel_depth = len(p.relative_to(base).parts)
            dirs[:] = [] if rel_depth >= max_depth else sorted(d for d in dirs if d not in SKIP_DIRS and not (p / d).is_symlink())
    return sorted(found)


def _inspect_project(folder, orch_set):
    p = Path(folder).resolve()
    entry = {
        "path": p.as_posix(),
        "name": p.name,
        "has_git": (p / ".git").exists(),
        "has_tasks": (p / "tasks.json").is_file(),
        "has_handoff": (p / "handoff.md").is_file(),
        "has_goals": (p / "goals.md").is_file(),
        "in_orchestration": p.as_posix() in orch_set,
        "open_tasks": 0,
        "live_claims": [],
    }
    if entry["has_tasks"]:
        try:
            tasks = taskgraph.load(p / "tasks.json")
            entry["open_tasks"] = sum(v.get("status") in ("todo", "running") for v in tasks.values())
            for tid, v in sorted(tasks.items()):
                st = taskgraph.claim_state(v)
                if st and st[0] == "live":
                    entry["live_claims"].append({"task": tid, "agent": st[1], "until": st[2]})
        except Exception as exc:  # noqa: BLE001
            entry["error"] = f"{type(exc).__name__}: {exc}"
    return entry


def detect(cfg=None, cfg_path=None, cwd=None, roots=(), max_depth=2, include_processes=True, now=None):
    """Read-only snapshot of config, machine, tools, harnesses, projects and threads."""
    now = now or datetime.now()
    cfg_file = Path(cfg_path) if cfg_path else stackconfig.config_path()
    cfg = stackconfig.load(cfg_file) if cfg is None else cfg
    cwd = Path(cwd or os.getcwd()).resolve()
    errors = {}
    root = Path(cfg["skills_dir"])
    try:
        avail_mods = sorted(n for n, p in skillcheck.available(root).items() if p.parent.name != "core")
    except Exception as exc:  # noqa: BLE001
        avail_mods = []
        errors["modules"] = f"{type(exc).__name__}: {exc}"
    configured = cfg_file.exists() and bool(
        cfg.get("autonomy") or cfg.get("loop") or cfg.get("agents") or cfg.get("orchestration") or cfg.get("tasks")
        or cfg.get("modules") or cfg.get("services") or cfg.get("resources") or cfg.get("budgets")
    )
    cfg_info = {
        "path": cfg_file.as_posix(),
        "exists": cfg_file.exists(),
        "configured": configured,
        "autonomy": cfg.get("autonomy", ""),
        "loop": stackconfig.loop_describe(cfg),
        "skills_dir": Path(cfg["skills_dir"]).as_posix(),
        "tools_dir": Path(cfg["tools_dir"]).as_posix(),
        "local_md_exists": (root / "LOCAL.md").is_file(),
        "modules": list(cfg.get("modules", [])),
        "available_modules": avail_mods,
        "orchestration": [Path(p).resolve().as_posix() for p in cfg.get("orchestration", [])],
        "ext_installed": stackconfig.EXT in cfg.get("modules", []) and (root / "extensions" / stackconfig.EXT / "tools").is_dir(),
        "is_staged_release": _is_staged(cfg["tools_dir"]),
    }
    try:
        total, free = slots.memory_gb()
        ram_total, ram_free = round(total, 1), round(free, 1)
    except Exception as exc:  # noqa: BLE001
        ram_total, ram_free = None, None
        errors["memory"] = f"{type(exc).__name__}: {exc}"
    try:
        eff = slots.effective_limits(cfg)
    except Exception as exc:  # noqa: BLE001
        eff = {"limits": dict(slots.LIMIT), "os_reserve_gb": slots.OS_RESERVE_GB,
               "margin_gb": slots.MARGIN_GB, "medium_min_free_gb": slots.MEDIUM_MIN_FREE_GB, "sources": {}}
        errors["resources"] = f"{type(exc).__name__}: {exc}"
    try:
        disk_free = loop.disks(cfg["disks"])
    except Exception as exc:  # noqa: BLE001
        disk_free = {}
        errors["disks"] = f"{type(exc).__name__}: {exc}"
    try:
        active_slots = len(slots.holders(slots.ROOT, prune=False))
        queued_jobs = len(dispatch.waiting(slots.ROOT))
    except Exception as exc:  # noqa: BLE001
        active_slots, queued_jobs = 0, 0
        errors["slots"] = f"{type(exc).__name__}: {exc}"
    machine = {
        "os": sys.platform,
        "python": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "cpus": os.cpu_count(),
        "ram_total_gb": ram_total,
        "ram_free_gb": ram_free,
        "disks": disk_free,
        "effective_limits": {k: eff[k] for k in ("limits", "os_reserve_gb", "margin_gb", "medium_min_free_gb")},
        "limit_sources": eff["sources"],
        "env_overrides": sorted(k for k, v in eff["sources"].items() if v == "env"),
        "active_slots": active_slots,
        "queued_jobs": queued_jobs,
    }
    tools = {}
    for name in PROBE_TOOLS:
        if name == "python":
            found = sys.executable
        elif name == "bash":
            cand = launch.exe("bash")
            found = cand if cand != "bash" or shutil.which("bash") else None
        else:
            found = shutil.which(name)
        tools[name] = {"available": bool(found), "path": found}
    marker = next((m for m in cfg["agent_env_markers"] if any(k == m or k.startswith(m) for k in os.environ)), None)
    harnesses = {
        "account_dirs": [{"path": Path(p).as_posix(), "exists": Path(p).is_dir(), "hooks_mode": _probe_hooks_mode(p)}
                         for p in cfg["account_dirs"]],
        "skill_dirs": [{"path": Path(p).as_posix(), "exists": Path(p).is_dir()} for p in cfg["harness_skill_dirs"]],
        "agent_env_marker": marker,
        "detected_dirs": [p.as_posix() for name in (".claude", ".codex", ".gemini", ".cursor")
                          if (p := Path.home() / name).is_dir()],
    }
    orch_set = set(cfg_info["orchestration"])
    proj_dirs = {cwd}
    if (nearest := hooks.project_tasks(cwd, default=False)):
        proj_dirs.add(nearest.resolve().parent)
    try:
        for g in resume.graphs(now):
            proj_dirs.add(Path(g).resolve().parent)
    except Exception as exc:  # noqa: BLE001
        errors["graphs"] = f"{type(exc).__name__}: {exc}"
    for o in cfg_info["orchestration"]:
        if Path(o).is_dir():
            proj_dirs.add(Path(o).resolve())
    for p in _walk_projects(roots, max_depth):
        proj_dirs.add(p)
    projects = [_inspect_project(d, orch_set) for d in sorted(proj_dirs, key=lambda x: x.as_posix())]
    try:
        reg = agents.registry(cfg)
    except Exception as exc:  # noqa: BLE001
        reg = {}
        errors["agents"] = f"{type(exc).__name__}: {exc}"
    try:
        downs = agents.downs(now)
    except Exception as exc:  # noqa: BLE001
        downs = {}
        errors["agents_state"] = f"{type(exc).__name__}: {exc}"
    reg_list = [{"name": n, "roles": e["roles"], "channel": e["channel"],
                 "state": "down" if n in downs else "in service",
                 "until": downs[n]["until"] if n in downs else None} for n, e in sorted(reg.items())]
    running = None
    if include_processes:
        try:
            running = resume.running_cmdlines()
        except Exception as exc:  # noqa: BLE001
            errors["processes"] = f"{type(exc).__name__}: {exc}"
    sessions, sids = [], set()
    cutoff = now.timestamp() - 7 * 86400
    try:
        for tr in resume.transcripts():
            if tr.stat().st_mtime < cutoff:
                continue
            sid, tr_cwd, acct = resume.identity(tr)
            sid8 = sid[:8]
            sids.add(sid8)
            sessions.append({
                "sid8": sid8,
                "cwd": tr_cwd,
                "account": acct,
                "idle_min": round((now.timestamp() - tr.stat().st_mtime) / 60),
                "running": bool(running is not None and resume.is_running(tr, running)),
            })
    except Exception as exc:  # noqa: BLE001
        errors["sessions"] = f"{type(exc).__name__}: {exc}"
    holders = {}
    for proj in projects:
        for cl in proj["live_claims"]:
            aid = cl["agent"]
            row = holders.setdefault(aid, {"agent_id": aid, "project": proj["path"], "tasks": [],
                                           "enrollment": "unregistered"})
            row["tasks"].append(cl["task"])
            name_part = aid.split(":", 1)[0]
            sid_part = aid.rsplit(":", 1)[-1] if ":" in aid else ""
            if name_part in reg:
                row["enrollment"] = "registered"
            elif sid_part in sids:
                row["enrollment"] = "session"
    threads = {"registered_agents": reg_list, "sessions": sessions, "claim_holders": list(holders.values())}
    shared = {"events_log": Path(cfg["events_log"]).as_posix(), "slots_dir": Path(cfg["slots_dir"]).as_posix()}
    return {"config": cfg_info, "machine": machine, "tools": tools, "harnesses": harnesses,
            "projects": projects, "threads": threads, "shared_state": shared, "sources_errors": errors}


def preset_patch(name, raw_cfg, force=False):
    """Build updated config setting `autonomy` preset while preserving owner overrides."""
    if name not in PRESETS:
        raise ValueError(f"unknown preset {name!r}; expected {', '.join(PRESETS)}")
    out = dict(raw_cfg)
    old = raw_cfg.get("autonomy", "")
    old_vals = PRESETS.get(old, {})
    preserved, warnings = [], []
    out["autonomy"] = name
    for k, target in PRESETS[name].items():
        if force or k not in raw_cfg or raw_cfg[k] == stackconfig.DEFAULTS[k] or raw_cfg[k] == old_vals.get(k):
            out[k] = target
        else:
            preserved.append(k)
    if preserved:
        warnings.append(f"preserved custom overrides: {', '.join(preserved)} (use --force-preset to replace)")
    if name == "autonomous" and not out.get("resume_cmd"):
        warnings.append("resume_cmd is empty: automatic idle relaunch stays off until you set it")
    return out, preserved, warnings


def loop_patch(raw_cfg, preset, sets=()):
    """Config with `loop` set to `preset` plus `step=value` changes (on/off, or a review mode), checked before use."""
    new = {} if preset == "full" else {"preset": preset}
    for s in sets:
        k, eq, v = s.partition("=")
        if not eq or k == "preset":
            raise ValueError(f"--set expects step=value for a step, not the preset; got {s!r}")
        new[k] = v if k == "review" else {"on": True, "true": True, "off": False, "false": False}.get(v.lower(), v)
    out = {**raw_cfg, "loop": new}
    stackconfig.loop_steps(out, strict=True)
    return out


def _parse_budget_spec(spec):
    parts = spec.split(":")
    if len(parts) not in (3, 4):
        raise ValueError(f"budget {spec!r}: expected NAME:LIMIT:PER[:WARN]")
    name, lim_s, per = parts[:3]
    try:
        entry = {"limit": float(lim_s), "per": per}
        if len(parts) == 4:
            entry["warn"] = float(parts[3])
    except ValueError:
        raise ValueError(f"budget {spec!r}: limit and warn must be numbers") from None
    validate_budgets({name: entry})
    return name, entry


def limits_patch(raw_cfg, *, os_reserve_gb=None, margin_gb=None, medium_min_free_gb=None,
                 light=None, medium=None, heavy=None, add_budgets=(), remove_budgets=(),
                 total_ram_gb=None, cfg=None):
    """Build updated config for `resources` and `budgets` with validation and warnings."""
    out = dict(raw_cfg)
    warnings = []
    res = json.loads(json.dumps(slots.validate_resources(raw_cfg.get("resources", {}))))
    for k, v in (("os_reserve_gb", os_reserve_gb), ("margin_gb", margin_gb), ("medium_min_free_gb", medium_min_free_gb)):
        if v is not None:
            res[k] = float(v)
    lim = dict(res.get("limits", {}))
    for k, v in (("light", light), ("medium", medium), ("heavy", heavy)):
        if v is not None:
            lim[k] = int(v)
    if lim:
        res["limits"] = lim
    slots.validate_resources(res)
    if res:
        out["resources"] = res
    elif "resources" in out:
        del out["resources"]
    budgets = dict(raw_cfg.get("budgets", {}))
    for spec in add_budgets:
        name, entry = _parse_budget_spec(spec)
        budgets[name] = entry
    for name in remove_budgets:
        if name not in budgets:
            raise ValueError(f"budget {name!r} is not configured")
        del budgets[name]
    if budgets or "budgets" in out:
        out["budgets"] = budgets
    eff_cfg = _merged_cfg(out, cfg)
    eff = slots.effective_limits(eff_cfg)
    if env_keys := [k for k, v in eff["sources"].items() if v == "env"]:
        warnings.append(f"SLOTS_* env overrides config for: {', '.join(env_keys)}")
    if total_ram_gb is not None and eff["os_reserve_gb"] >= total_ram_gb:
        warnings.append(f"os_reserve_gb ({eff['os_reserve_gb']:g}) >= total RAM ({total_ram_gb:g}): no jobs can fit")
    if all(v == 0 for v in eff["limits"].values()):
        warnings.append("all slot limits are 0: no jobs can run")
    if out.get("budgets") and not stackconfig.ext_tools():
        warnings.append("budgets configured while orchestration-ext is off: warnings take effect once enabled")
    return out, warnings


def enroll_agent_patch(raw_cfg, name, roles, channel=""):
    """Add or update an agent entry in config after validating via agents.registry."""
    out = dict(raw_cfg)
    ag = dict(raw_cfg.get("agents", {}))
    entry = {"roles": list(roles)}
    if channel:
        entry["channel"] = channel
    ag[name] = entry
    out["agents"] = ag
    agents.registry(_merged_cfg(out))
    return out


def unenroll_agent_patch(raw_cfg, name):
    """Remove `name` from config agents, warning about open handoffs."""
    ag = dict(raw_cfg.get("agents", {}))
    if name not in ag:
        raise ValueError(f"agent {name!r} is not registered")
    del ag[name]
    out = dict(raw_cfg)
    out["agents"] = ag
    warnings = []
    try:
        open_ho = [h for h, x in handoffs.load().items() if x.get("agent") == name and x.get("state") in handoffs.OPEN]
        if open_ho:
            warnings.append(f"{name} has open handoffs: {', '.join(open_ho)}")
    except Exception:  # noqa: BLE001
        pass
    return out, warnings


def enroll_project_patch(raw_cfg, folder, *, default_tasks=False, orchestration=False, cfg=None):
    """Add a project to default `tasks` and/or `orchestration` without touching `modules`."""
    p = Path(folder).resolve()
    if not p.is_dir():
        raise ValueError(f"project folder does not exist: {p}")
    out = dict(raw_cfg)
    warnings = []
    if default_tasks:
        out["tasks"] = (p / "tasks.json").as_posix()
    if orchestration:
        cur = [_norm(o) for o in raw_cfg.get("orchestration", [])]
        target = p.as_posix()
        if target not in cur:
            cur.append(target)
        out["orchestration"] = cur
        eff_cfg = _merged_cfg(out, cfg)
        if stackconfig.EXT not in eff_cfg.get("modules", []):
            warnings.append("orchestration-ext is not in modules; enable it with install.py --modules ...,orchestration-ext")
    return out, warnings


def unenroll_project_patch(raw_cfg, folder):
    """Remove exact resolved folder match from `orchestration`."""
    target = _norm(folder)
    cur = list(raw_cfg.get("orchestration", []))
    kept = [o for o in cur if _norm(o) != target]
    if len(kept) == len(cur):
        raise ValueError(f"project {target} is not in orchestration")
    out = dict(raw_cfg)
    out["orchestration"] = kept
    return out


def render_diff(old_raw, new_raw, cfg_path):
    """Unified diff between serialized old and new config dicts."""
    old_c, new_c = _clean_for_write(old_raw), _clean_for_write(new_raw)
    if old_c == new_c:
        return ""
    old_txt = json.dumps(old_c, indent=2) + "\n" if old_c else ""
    new_txt = json.dumps(new_c, indent=2) + "\n" if new_c else ""
    return "".join(difflib.unified_diff(
        old_txt.splitlines(True), new_txt.splitlines(True),
        fromfile=f"{cfg_path} (current)", tofile=f"{cfg_path} (proposed)",
    ))


def apply_config(cfg_path, new_raw, *, record_dir=None, init_tasks=None, write_cfg=True, expect=None):
    """Validate, back up, atomically write config and record a sha256 rollback entry; LookupError, with nothing
    written, if the config is no longer `expect`."""
    path = Path(cfg_path).resolve()
    validate_config_obj(new_raw)
    cleaned = _clean_for_write(new_raw)
    text = json.dumps(cleaned, indent=2) + "\n"
    rec_root = Path(record_dir) if record_dir else Path(eventlog.LOG).parent
    rec_root.mkdir(parents=True, exist_ok=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S-%f")
    rec = {"time": stamp, "path": path.as_posix(), "wrote_config": bool(write_cfg), "existed": False, "backup": None, "sha": None}
    if write_cfg:
        with taskgraph.locked(path):
            if expect is not None and read_raw_config(path) != expect:
                raise LookupError("the config changed since this preview; preview it again")
            existed = path.exists()
            backup = None
            if existed:
                bdir = rec_root / f"backup-onboard-{stamp}"
                bdir.mkdir(parents=True, exist_ok=True)
                backup = bdir / path.name
                shutil.copy2(path, backup)
            taskgraph.write_atomic(path, text)
            rec.update(existed=existed, backup=backup.as_posix() if backup else None,
                       sha=hashlib.sha256(path.read_bytes()).hexdigest())
    if init_tasks is not None:
        tp = Path(init_tasks).resolve()
        if not tp.exists():
            tp.parent.mkdir(parents=True, exist_ok=True)
            taskgraph.write_atomic(tp, json.dumps({"tasks": {}, "ambitions": {}}, indent=2) + "\n")
            rec["init_tasks"] = {"path": tp.as_posix(), "sha": hashlib.sha256(tp.read_bytes()).hexdigest()}
    rec_path = rec_root / f"onboard-{stamp}.json"
    taskgraph.write_atomic(rec_path, json.dumps(rec, indent=2) + "\n")
    return rec_path


def rollback_config(record_path):
    """Restore config and remove created tasks.json from a record unless edited since apply."""
    rec = json.loads(Path(record_path).read_text(encoding="utf-8"))
    path = Path(rec["path"])
    if rec.get("wrote_config", True):
        with taskgraph.locked(path):
            if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() != rec.get("sha"):
                raise SystemExit(f"kept, changed since onboarding: {path} (backup: {rec.get('backup') or 'none'})")
            if rec.get("existed") and rec.get("backup"):
                taskgraph.write_atomic(path, Path(rec["backup"]).read_text(encoding="utf-8"))
            elif not rec.get("existed") and path.exists():
                path.unlink()
    if init := rec.get("init_tasks"):
        tp = Path(init["path"])
        if tp.exists():
            if hashlib.sha256(tp.read_bytes()).hexdigest() != init.get("sha"):
                raise SystemExit(f"kept, changed since onboarding: {tp}")
            tp.unlink()
    return path


def release_warning(raw, new_raw, cfg):
    added = [k for k in OMIT_IF_DEFAULT if k not in raw and k in _clean_for_write(new_raw)]
    if added and _is_staged(cfg["tools_dir"]):
        return [f"staged release detected: writing {added} requires rollback targets with updated stackconfig.py"]
    return []


def _format_detect(d):
    c, m, t = d["config"], d["machine"], d["tools"]
    lines = [
        f"config: {c['path']} ({'configured' if c['configured'] else 'unconfigured' if c['exists'] else 'absent'})"
        f" | autonomy: {c['autonomy'] or 'unset'} | loop: {c['loop']} | modules: {', '.join(c['modules']) or 'core only'}",
        f"machine: {m['os']}, py {m['python']}, {m['cpus']} CPUs, RAM {m['ram_free_gb']}/{m['ram_total_gb']} GB free,"
        f" slots {m['active_slots']} active / {m['queued_jobs']} queued",
        f"limits: {m['effective_limits']['limits']} reserve={m['effective_limits']['os_reserve_gb']} GB"
        f" margin={m['effective_limits']['margin_gb']} GB"
        + (f" (env overrides: {', '.join(m['env_overrides'])})" if m["env_overrides"] else ""),
        "tools: " + ", ".join(k for k, v in t.items() if v["available"]),
        f"projects ({len(d['projects'])}):",
    ]
    for p in d["projects"]:
        marks = [x for x, ok in (("tasks", p["has_tasks"]), ("orch", p["in_orchestration"]), ("git", p["has_git"])) if ok]
        lines.append(f"  - {p['path']} [{','.join(marks) or 'dir'}] open={p['open_tasks']} claims={len(p['live_claims'])}")
    lines.append(f"agents: {len(d['threads']['registered_agents'])} registered, "
                 f"{len(d['threads']['sessions'])} recent sessions, {len(d['threads']['claim_holders'])} claim holders")
    if d["sources_errors"]:
        lines.append("errors: " + ", ".join(f"{k}={v}" for k, v in d["sources_errors"].items()))
    return "\n".join(lines)


def _preview_or_apply(cfg_file, raw, new_raw, warnings, *, apply=False, as_json=False, init_tasks=None, cfg=None):
    warnings = list(warnings) + release_warning(raw, new_raw, cfg or stackconfig.load(cfg_file))
    diff = render_diff(raw, new_raw, cfg_file)
    will_init = Path(init_tasks).resolve().as_posix() if init_tasks is not None else None
    changed = bool(diff or will_init)
    rec = None
    if apply and changed:
        rec = apply_config(cfg_file, new_raw, init_tasks=init_tasks, write_cfg=bool(diff))
    payload = {"path": cfg_file.as_posix(), "applied": bool(rec), "changed": changed,
               "diff": diff, "init_tasks": will_init, "warnings": warnings,
               "record": rec.as_posix() if rec else None}
    if as_json:
        print(json.dumps(payload, indent=2, allow_nan=False))
        return 0
    if diff:
        print(diff)
    if will_init:
        print(f"would create {will_init}" if not rec else f"created {will_init}")
    if not changed:
        print("no config changes")
    for w in warnings:
        print(f"warning: {w}")
    if rec:
        print(f"applied; rollback record: {rec}")
    elif changed:
        print("preview only (re-run with --apply to write)")
    return 0


def wizard(cfg=None, cfg_path=None, cwd=None, inp=input, out=print):
    """Interactive stdlib onboarding wizard; writes nothing until explicit confirmation."""
    cfg_file = Path(cfg_path) if cfg_path else stackconfig.config_path()
    raw = read_raw_config(cfg_file)
    cur_cfg = _merged_cfg(raw, cfg) if cfg is not None else stackconfig.load(cfg_file)
    info = detect(cur_cfg, cfg_file, cwd=cwd, include_processes=False)
    out(_format_detect(info))
    new_raw = dict(raw)
    warnings = []

    def ask(prompt):
        try:
            ans = inp(prompt)
        except (EOFError, KeyboardInterrupt):
            return None
        return None if ans.strip().lower() == "q" else ans.strip()

    ans = ask("\nAutonomy preset [supervised/balanced/autonomous, Enter to keep, q to abort]: ")
    if ans is None:
        out("aborted; nothing written")
        return 0
    if ans:
        new_raw, _, w = preset_patch(ans, new_raw)
        warnings.extend(w)

    ans = ask(f"Loop preset [{'/'.join(sorted(stackconfig.LOOP_PRESETS))}, Enter to keep]: ")
    if ans is None:
        out("aborted; nothing written")
        return 0
    if ans:
        new_raw = loop_patch(new_raw, ans)

    proj_dir = Path(cwd or os.getcwd()).resolve()
    ans = ask(f"Enroll project {proj_dir.as_posix()} in orchestration? [y/N]: ")
    if ans is None:
        out("aborted; nothing written")
        return 0
    if ans.lower() == "y":
        new_raw, w = enroll_project_patch(new_raw, proj_dir, orchestration=True, cfg=cur_cfg)
        warnings.extend(w)

    ans = ask("Set OS RAM reserve in GB (Enter to keep): ")
    if ans is None:
        out("aborted; nothing written")
        return 0
    if ans:
        new_raw, w = limits_patch(new_raw, os_reserve_gb=float(ans), total_ram_gb=info["machine"]["ram_total_gb"], cfg=cur_cfg)
        warnings.extend(w)

    ans = ask("Block hand git pushes in all repos? [y/N/Enter to keep]: ")
    if ans is None:
        out("aborted; nothing written")
        return 0
    if ans.lower() in ("y", "n"):
        new_raw["block_hand_pushes"] = ans.lower() == "y"

    diff = render_diff(raw, new_raw, cfg_file)
    if not diff:
        out("no changes selected; nothing written")
        return 0
    out("\n" + diff)
    for w in warnings + release_warning(raw, new_raw, cur_cfg):
        out(f"warning: {w}")
    confirm = ask(f"Apply changes to {cfg_file.as_posix()}? [y/N]: ")
    if confirm and confirm.lower() == "y":
        rec = apply_config(cfg_file, new_raw)
        out(f"applied; rollback record: {rec}")
    else:
        out("not applied; nothing written")
    return 0


def _resolve_project_arg(ap, folder, here, init_tasks=False, allow_init=False):
    if folder and here:
        ap.error("use either a folder path or --here, not both")
    if here:
        found = hooks.project_tasks(os.getcwd(), default=False)
        if found:
            return found.resolve().parent
        if init_tasks:
            return Path(os.getcwd()).resolve()
        hint = " (pass --init-tasks or a folder)" if allow_init else " (pass a folder)"
        ap.error(f"--here found no tasks.json above the current folder{hint}")
    return Path(folder or os.getcwd()).resolve()


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv in ([], ["--wizard"]):
        if "--wizard" in argv or sys.stdin.isatty():
            try:
                return wizard()
            except ValueError as exc:
                raise SystemExit(str(exc)) from None
        argv = ["status"]
    if "--wizard" in argv:
        raise SystemExit("onboard: --wizard cannot be combined with subcommands or other flags")
    ap = argparse.ArgumentParser(prog="onboard.py", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("status")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("detect")
    p.add_argument("--roots", nargs="*", default=[])
    p.add_argument("--max-depth", type=int, default=2)
    p.add_argument("--no-processes", action="store_true")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("preset")
    p.add_argument("name", choices=sorted(PRESETS))
    p.add_argument("--force-preset", action="store_true")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("loop")
    p.add_argument("preset", choices=sorted(stackconfig.LOOP_PRESETS))
    p.add_argument("--set", action="append", default=[], metavar="STEP=VALUE")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("limits")
    p.add_argument("--os-reserve", type=float)
    p.add_argument("--margin", type=float)
    p.add_argument("--medium-min-free", type=float)
    p.add_argument("--light", type=int)
    p.add_argument("--medium", type=int)
    p.add_argument("--heavy", type=int)
    p.add_argument("--budget", action="append", default=[])
    p.add_argument("--remove-budget", action="append", default=[])
    p.add_argument("--apply", action="store_true")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("enroll-agent")
    p.add_argument("name")
    p.add_argument("--roles", required=True)
    p.add_argument("--channel", default="")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("unenroll-agent")
    p.add_argument("name")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("enroll-project")
    p.add_argument("folder", nargs="?")
    p.add_argument("--here", action="store_true")
    p.add_argument("--default-tasks", action="store_true")
    p.add_argument("--init-tasks", action="store_true")
    p.add_argument("--orchestration", action="store_true")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("unenroll-project")
    p.add_argument("folder", nargs="?")
    p.add_argument("--here", action="store_true")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("rollback")
    p.add_argument("record")

    a = ap.parse_args(argv)
    cfg_file = stackconfig.config_path()
    try:
        if a.cmd == "rollback":
            print(f"restored: {rollback_config(a.record)}")
            return 0
        raw = read_raw_config(cfg_file)
        if a.cmd in ("status", "detect"):
            roots = a.roots if a.cmd == "detect" else ()
            depth = a.max_depth if a.cmd == "detect" else 2
            procs = not a.no_processes if a.cmd == "detect" else False
            info = detect(cfg_path=cfg_file, roots=roots, max_depth=depth, include_processes=procs)
            print(json.dumps(info, indent=2, allow_nan=False) if a.json else _format_detect(info))
            return 0
        if a.cmd == "preset":
            new_raw, _, warnings = preset_patch(a.name, raw, force=a.force_preset)
            return _preview_or_apply(cfg_file, raw, new_raw, warnings, apply=a.apply, as_json=a.json)
        if a.cmd == "loop":
            return _preview_or_apply(cfg_file, raw, loop_patch(raw, a.preset, a.set), [], apply=a.apply, as_json=a.json)
        if a.cmd == "limits":
            ram = slots.memory_gb()[0]
            new_raw, warnings = limits_patch(
                raw, os_reserve_gb=a.os_reserve, margin_gb=a.margin, medium_min_free_gb=a.medium_min_free,
                light=a.light, medium=a.medium, heavy=a.heavy,
                add_budgets=a.budget, remove_budgets=a.remove_budget, total_ram_gb=ram,
            )
            return _preview_or_apply(cfg_file, raw, new_raw, warnings, apply=a.apply, as_json=a.json)
        if a.cmd == "enroll-agent":
            roles = [r.strip() for r in a.roles.split(",") if r.strip()]
            new_raw = enroll_agent_patch(raw, a.name, roles, a.channel)
            return _preview_or_apply(cfg_file, raw, new_raw, [], apply=a.apply, as_json=a.json)
        if a.cmd == "unenroll-agent":
            new_raw, warnings = unenroll_agent_patch(raw, a.name)
            return _preview_or_apply(cfg_file, raw, new_raw, warnings, apply=a.apply, as_json=a.json)
        if a.cmd == "enroll-project":
            target = _resolve_project_arg(ap, a.folder, a.here, a.init_tasks, allow_init=True)
            new_raw, warnings = enroll_project_patch(raw, target, default_tasks=a.default_tasks, orchestration=a.orchestration)
            init_path = (target / "tasks.json") if a.init_tasks and not (target / "tasks.json").exists() else None
            if a.init_tasks and init_path is None:
                warnings.append(f"{target / 'tasks.json'} already exists; left untouched")
            return _preview_or_apply(cfg_file, raw, new_raw, warnings, apply=a.apply, as_json=a.json, init_tasks=init_path)
        if a.cmd == "unenroll-project":
            target = _resolve_project_arg(ap, a.folder, a.here)
            new_raw = unenroll_project_patch(raw, target)
            return _preview_or_apply(cfg_file, raw, new_raw, [], apply=a.apply, as_json=a.json)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    return 0


if __name__ == "__main__":
    sys.exit(main())
