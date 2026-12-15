"""Skill-stack check: the skills folder is complete and linked into every harness.

CLI: python skillcheck.py   (exit 1 if anything is found)
"""
import os
import re
import sys
from pathlib import Path

from stackconfig import CFG


def available(root):
    """{name: folder} of every skill on disk: core/*, modules/* and extensions/*."""
    return {p.name: p for part in ("core", "modules", "extensions") if (root / part).is_dir()
            for p in sorted((root / part).iterdir()) if p.is_dir() and not p.name.startswith(".")}


def installed(root, modules):
    on_disk = available(root)
    core = {n: p for n, p in on_disk.items() if p.parent.name == "core"}
    return core | {m: on_disk[m] for m in modules if m in on_disk}


def frontmatter(path):
    text = path.read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n", text, re.DOTALL)
    return dict(re.findall(r"^(\w+): *(.+)$", m.group(1), re.MULTILINE)) if m else {}


def same_dir(a, b):
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def is_link(p):
    return p.is_symlink() or (hasattr(p, "is_junction") and p.is_junction()) or (
        os.name == "nt" and p.exists() and os.path.realpath(p) != os.path.abspath(p))


def check(root=None, harnesses=None, modules=None):
    root = Path(root or CFG["skills_dir"])
    if harnesses is None:    # a plugin's hook: the harness loads the skills from the plugin, not from links
        harnesses = [] if os.environ.get("CLAUDE_PLUGIN_ROOT") else CFG["harness_skill_dirs"]
    harnesses = [Path(h) for h in harnesses]
    modules = CFG["modules"] if modules is None else modules
    out, on_disk = [], available(root)
    out += [f"module {m!r} in the config does not exist under {root / 'modules'} or {root / 'extensions'}"
            for m in modules if m not in on_disk]
    for n, d in on_disk.items():
        f = d / "SKILL.md"
        if not f.exists():
            out.append(f"{n}: no SKILL.md")
            continue
        fm = frontmatter(f)
        if fm.get("name") != n:
            out.append(f"{n}: frontmatter name is {fm.get('name')!r}")
        if not fm.get("description"):
            out.append(f"{n}: no description")
    if not (root / "LOCAL.md").exists():
        out.append(f"no {root / 'LOCAL.md'}: copy LOCAL.example.md and fill it in")
    want = installed(root, modules)
    for h in harnesses:
        if not h.exists():
            continue
        for n, src in want.items():
            if not os.path.lexists(h / n) or not (h / n).exists():
                out.append(f"{h}: no link to {n}")
            elif not same_dir(h / n, src):
                kind = "a link to somewhere else" if is_link(h / n) else "a separate copy"
                out.append(f"{h / n} is {kind}, not a link to {src}")
        out += [f"{p}: dangling link" for p in sorted(h.iterdir()) if os.path.lexists(p) and not p.exists()]
    router = on_disk.get("devloop")
    if router and (router / "SKILL.md").exists():
        text = (router / "SKILL.md").read_text(encoding="utf-8")
        for n in sorted(set(re.findall(r"\|[^|\n]*\|\s*`([\w-]+)`", text))):
            if n not in on_disk:
                out.append(f"devloop names skill {n!r}, which does not exist")
        named = set(re.findall(r"`([\w-]+)`", text))
        out += [f"{n}: devloop never names it, so no loop step runs it" for n in on_disk
                if n != "devloop" and n not in named]
    return out


def main():
    found = check()
    print("\n".join(found) or "skills ok")
    sys.exit(1 if found else 0)


if __name__ == "__main__":
    main()
