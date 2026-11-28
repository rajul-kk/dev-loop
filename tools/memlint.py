"""Memory lint: finds drift in the memory files before it turns into a wrong rule.

Checks:
- copies: an INDEX.md line that differs from its copy in an account's MEMORY.md (same link title);
- ranges: "L1-Lnn" / "A1-Ann" in INDEX.md or a MEMORY.md that does not match the last lint in code-lints.md /
  architecture-lints.md;
- duplicates: two memory files sharing a run of SHINGLE words (one rule written twice drifts; link instead).
Links to memories not yet written are not errors (they mark memories worth writing).

Cost: one pass over about 20 small files; shingles are hashed into one dict, O(total words).
- repeated ids: one lint id used twice.
`lints` prints the lint table (id, title, how it is enforced), built from the lint files each time.

CLI: python memlint.py [--fix]   (exit 1 if anything is found; --fix first rewrites the MEMORY.md copies)
     python memlint.py lints
"""
import re
import sys
from pathlib import Path

from stackconfig import CFG

SHARED = Path(CFG["memory_dir"])
SHINGLE = 14


def memory_indexes():
    return sorted(m for acct in CFG["account_dirs"] for m in Path(acct).glob("projects/*/memory/MEMORY.md"))


def index_lines(path):
    out = {}
    for ln in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"- \[([^\]]+)\]\(([^)]*claude-shared-(?:memory|skills)[^)]*)\)", ln)
        if m:
            out[m.group(1)] = ln
    return out


def copies(index=SHARED / "INDEX.md", mems=None):
    ref = index_lines(index)
    return [f"{m}: '{t}' differs from INDEX.md" for m in (mems or memory_indexes())
            for t, ln in index_lines(m).items() if t in ref and ln != ref[t]]


def ranges(shared=SHARED, mems=None):
    last = {}
    for letter in "LA":
        nums = [int(n) for f in lint_files(shared)
                for n in re.findall(rf"\*\*{letter}(\d+)\b", f.read_text(encoding="utf-8"))]
        last[letter] = max(nums, default=0)
    out = []
    for f in [shared / "INDEX.md", *(mems or memory_indexes())]:
        for letter, n in re.findall(r"\b([LA])1-[LA](\d+)\b", f.read_text(encoding="utf-8")):
            if int(n) != last[letter]:
                out.append(f"{f}: {letter}1-{letter}{n}, last is {letter}{last[letter]}")
    return out


def words(path):
    text = path.read_text(encoding="utf-8")
    text = text.split("---", 2)[-1] if text.startswith("---") else text      # drop frontmatter
    return re.findall(r"[a-z0-9]+", text.lower())


def duplicates(files=None):
    seen, pairs = {}, {}
    for f in files or sorted(SHARED.glob("*.md")):
        if f.name == "INDEX.md":
            continue
        w = words(f)
        for i in range(len(w) - SHINGLE + 1):
            other = seen.setdefault(hash(tuple(w[i:i + SHINGLE])), f)
            if other != f:
                pairs[(other.name, f.name)] = pairs.get((other.name, f.name), 0) + 1
    return [f"{a} and {b} share {n} runs of {SHINGLE} words" for (a, b), n in sorted(pairs.items())]


def lint_files(shared=SHARED):
    """code-lints.md (rules and index) plus its topic files code-lints-*.md (split 28 Nov 2026), then the
    architecture lints."""
    return [*sorted(shared.glob("code-lints*.md")), shared / "architecture-lints.md"]


def lint_entries(shared=SHARED):
    """[(id, title, enforced, file name)] from the lint files: the table is derived, the bullets stay the one source.
    `enforced` is the text after "Enforced by" in the entry, else "manual"."""
    out = []
    for f in lint_files(shared):
        text = f.read_text(encoding="utf-8")
        for m in re.finditer(r"^- \*\*([LA]\d+) (.+?)\*\*(.*?)(?=^- \*\*|^#|\Z)", text, re.M | re.S):
            how = re.search(r"Enforced by:? (.+?)(?:\.\s|\.$|$)", " ".join(m.group(3).split()))
            out.append((m.group(1), m.group(2).rstrip("."), how.group(1) if how else "manual", f.name))
    return out


def repeated_ids(shared=SHARED):
    ids = [e[0] for e in lint_entries(shared)]
    return [f"lint id {i} is used {ids.count(i)} times" for i in sorted(set(ids)) if ids.count(i) > 1]


def lint_table(shared=SHARED):
    rows = sorted(lint_entries(shared), key=lambda e: (e[0][0] == "A", int(e[0][1:])))
    auto = sum(not e[2].startswith("manual") for e in rows)
    return "\n".join([f"{auto} of {len(rows)} lints are enforced by a tool; the rest rely on review.", "",
                      "| Id | Lint | Enforced by | File |", "|---|---|---|---|",
                      *(f"| {i} | {t} | {h} | {f} |" for i, t, h, f in rows)])


def fix_copies(index=SHARED / "INDEX.md", mems=None):
    """Rewrite each MEMORY.md's shared lines from INDEX.md (the copies are derived; INDEX.md is the source)."""
    ref, changed = index_lines(index), 0
    for m in mems or memory_indexes():
        lines = m.read_text(encoding="utf-8").splitlines()
        new = [ref.get(t.group(1), ln) if (t := re.match(r"- \[([^\]]+)\]\([^)]*claude-shared-(?:memory|skills)", ln)) else ln
               for ln in lines]
        if new != lines:
            m.write_text("\n".join(new) + "\n", encoding="utf-8")
            changed += 1
    return changed


def lint():
    return [*copies(), *ranges(), *duplicates(), *repeated_ids()]


def main():
    if "lints" in sys.argv:
        print(lint_table())
        return
    if "--fix" in sys.argv:
        print(f"rewrote {fix_copies()} MEMORY.md files from INDEX.md")
    found = lint()
    print("\n".join(found) or "memory ok")
    sys.exit(1 if found else 0)


if __name__ == "__main__":
    main()
