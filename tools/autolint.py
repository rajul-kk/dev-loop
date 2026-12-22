"""Checks code for mistakes the lints record: python autolint.py <files or folders> (behaviour: README.md)."""
import ast
import hashlib
import os
import re
import sys
from pathlib import Path

RUNS = {"run", "Popen", "call", "check_call", "check_output"}
CONFIG = re.compile(r"\b(cfg|conf|config|settings)\b", re.IGNORECASE)
HANDLES_FAILURE = re.compile(r"\bset\s+(-\w+\s+)*-\w*e|errexit|\$\?|\|\||&&|\bexec\b")
SETUP = re.compile(r"\s*(#|$|set\b|cd\b|export\b|echo\b|\w+=)")    # lines whose failure is no lost step
PIN_SUFFIXES = {".json", ".sha256", ".txt"}


def bare_shell(node):
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in RUNS and node.args
            and isinstance(node.args[0], ast.List) and node.args[0].elts):
        first = node.args[0].elts[0]
        if isinstance(first, ast.Constant) and first.value in ("bash", "python", "python3"):
            return "L143", f'"{first.value}" can be missing or another program: use a full path or sys.executable'


def config_default(node):
    if (isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or) and ast.unparse(node.values[-1]) in ("{}", "[]")
            and CONFIG.search(source := ast.unparse(node.values[0])) and re.search(r"\.get\(|\[", source)):
        return "L162", f'`{source} or ...` takes false, 0 and "" as absent: check the type first'


def check_text(suffix, text):
    """[(line, lint id, message)] for one file's text; Python that does not parse gives nothing."""
    if suffix == ".sh":
        lines = text.splitlines()
        steps = [n for n, (before, ln) in enumerate(zip(["", *lines], lines), 1)
                 if not before.endswith("\\") and not SETUP.match(ln)]
        if text.startswith("#!") and len(steps) >= 2 and not HANDLES_FAILURE.search(text):
            return [(steps[-1], "L72", "no step's failure is noticed, so it can exit 0 after one: add `set -euo pipefail`")]
    if suffix != ".py":
        return []
    lines = text.splitlines()
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    return sorted((n.lineno, *hit) for n in ast.walk(tree) for f in (bare_shell, config_default)
                  if (hit := f(n)) and not (hit[0] == "L162" and "isinstance(" in lines[n.lineno - 1]))


def project_root(path):
    """The nearest parent holding .git or tasks.json, else two levels up."""
    parents = list(path.parents)
    return next((d for d in parents if (d / ".git").exists() or (d / "tasks.json").is_file()), parents[:2][-1])


def broken_pins(path):
    """Pin files up to three folders below the project root that list `path` with a hash it no longer has."""
    path = path.resolve()
    root = project_root(path)
    if root == root.parent or root in (Path.home(), *Path.home().parents):
        return []
    name = re.escape(path.relative_to(root).as_posix())
    now = hashlib.sha256(path.read_bytes()).hexdigest()
    listed = re.compile(rf'"{name}":\s*"([0-9a-f]{{64}})"|^([0-9a-f]{{64}}) [ *]{name}$', re.MULTILINE)
    out = []
    for folder, dirs, files in os.walk(root):    # skips folders it cannot list, such as a broken link
        depth = len(Path(folder).relative_to(root).parts)
        dirs[:] = [d for d in dirs if depth < 3 and d not in ("record", "node_modules") and not d.startswith(".")]
        for pins in (Path(folder, f) for f in files if "pins" in f.lower()):
            if pins.suffix.lower() not in PIN_SUFFIXES:
                continue
            try:
                want = {a or b for a, b in listed.findall(pins.read_text(encoding="utf-8", errors="replace"))}
            except OSError:
                continue
            if want and now not in want:
                out.append(pins.relative_to(root).as_posix())
    return sorted(out)


def check_edit(path, new_text):
    """[(lint id, message)] for a file just edited: only lines the edit wrote, plus pins the file no longer matches."""
    p = Path(path)
    if not p.is_file():
        return []
    text = p.read_text(encoding="utf-8", errors="replace")
    lines, wrote = text.splitlines(), {ln.strip() for ln in new_text.splitlines()}
    found = [(i, f"line {n}: {msg}") for n, i, msg in check_text(p.suffix.lower(), text) if lines[n - 1].strip() in wrote]
    return found + [("L83", f"{pins} pins another hash of this file: restore it, or re-pin it if the pinned run has "
                            "not started (a finished run's pin may stay)") for pins in broken_pins(p)]


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        raise SystemExit(__doc__)
    found = 0
    for arg in map(Path, argv):
        if not arg.exists():
            raise SystemExit(f"no such file or folder: {arg}")
        for f in sorted(arg.rglob("*")) if arg.is_dir() else [arg]:
            if f.suffix.lower() in (".py", ".sh") and f.is_file():
                for n, i, msg in check_text(f.suffix.lower(), f.read_text(encoding="utf-8", errors="replace")):
                    found += 1
                    print(f"{f.as_posix()}:{n}: {i} {msg}")
    raise SystemExit(bool(found))


if __name__ == "__main__":
    main(sys.argv[1:])
