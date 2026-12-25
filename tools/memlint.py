"""Memory lint: drift in the memory files and lint lists (behaviour: README.md).

CLI: python memlint.py [--fix]   (exit 1 if anything is found)
     python memlint.py lints | next L|A | prune [logs...] | retire <id> "<why>" | shape | checked <registration.md>
"""
import re
import sys
from datetime import datetime
from pathlib import Path

from stackconfig import CFG

SHARED = Path(CFG["memory_dir"])
SHINGLE = 14
ENTRY = re.compile(r"^- \*\*([LA]\d+) (.+?)\*\*(.*?)(?=^- \*\*|^#|\Z)", re.MULTILINE | re.DOTALL)
PARTS, MAX_WORDS = ("Applies when", "Check", "Catches", "Not"), 120
CHECKED = re.compile(r"^(#+)?[^\w\n]*Lints checked\b[^\w\n]*", re.MULTILINE | re.IGNORECASE)
STOP = {"a", "an", "the", "of", "to", "in", "on", "and", "or", "is", "are", "be", "its", "it", "for", "by", "with",
        "from", "that", "not", "no", "every", "each", "one", "only", "before", "after", "as", "at", "never", "than"}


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
        nums = [int(n) for f in id_files(shared)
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
    return [*sorted(shared.glob("code-lints*.md")), *shared.glob("architecture-lints.md")]


def retired_file(shared=SHARED):
    return shared / "lints-retired.md"


def id_files(shared=SHARED):
    """Every file that holds a lint id, retired ones included: ids are never reused."""
    return [*lint_files(shared), *[p for p in [retired_file(shared)] if p.exists()]]


def lint_entries(shared=SHARED, files=None):
    """[(id, title, enforced, file name, body)] from the lint files: the table is derived, the bullets stay the one
    source. `enforced` is the text after "Enforced by" in the entry, else "manual"."""
    out = []
    for f in lint_files(shared) if files is None else files:
        for m in ENTRY.finditer(f.read_text(encoding="utf-8")):
            body = " ".join(m.group(3).split())
            how = re.search(r"Enforced by:? (.+?)(?:\.\s|\.$|$)", body)
            out.append((m.group(1), m.group(2).rstrip("."), how.group(1) if how else "manual", f.name, body))
    return out


def shape(shared=SHARED):
    """(problems in four-part architecture lints, ids of those still in free text)."""
    bad, old = [], []
    for i, title, _, _, body in lint_entries(shared, [f for f in [shared / "architecture-lints.md"] if f.exists()]):
        parts = {k: v.strip(" -") for k, v in re.findall(rf"\*\*({'|'.join(PARTS)}):\*\*(.*?)(?=\*\*[^*]+:\*\*|$)", body)}
        if not parts:
            old.append(i)
            continue
        bad += [f"{i} has no '{p}' part" for p in PARTS if not parts.get(p)]
        if (n := len(f"{title} {body}".split())) > MAX_WORDS:
            bad.append(f"{i} has {n} words, over {MAX_WORDS}: move its history to architecture-lints-notes.md")
    return bad, old


def lints_checked(text, shared=SHARED):
    """What is wrong with a design's "Lints checked" part: missing, no lint named, an id that does not exist, no reason."""
    found = [_part_gaps(text, m, shared) for m in CHECKED.finditer(text)]
    return min(found, key=len) if found else ["no 'Lints checked' part"]


def _part_gaps(text, m, shared):
    level = len(m.group(1) or "#" * 6)
    part = re.split(rf"^#{{1,{level}}}(?!#)", text[m.end():], maxsplit=1, flags=re.MULTILINE)[0]
    if not m.group(1):    # a line in running text: its paragraph or the block after it, up to the next bold label, and a table of lints
        part = re.match(r"\s*(?:(?!\*\*(?![LA]\d)[^*\n]+(?::\*\*|\*\*:)).+\n?)*(?:\s*(?=(?:\|.*\n)+?\|.*\b[LA]\d)(?:\|.*\n?)+)?", part).group(0)
    ids = re.compile(r"\b[LA]\d{1,3}\b")
    if not (cited := ids.findall(part)):
        return ["'Lints checked' names no lint"]
    known = {e[0] for e in lint_entries(shared, id_files(shared))}
    out = [f"no such lint: {i}" for i in dict.fromkeys(cited) if i not in known]
    # ids side by side in one bullet or row (A4/L23, or A7, A9) share the reason that follows them
    for group in re.finditer(r"\b[LA]\d{1,3}\b(?:(?:[ \t/,&+|`*\u2013-]|\n(?!\s*[-*|])|\band\b)+[LA]\d{1,3}\b)*", part):
        reason = ids.split(part[group.end():], maxsplit=1)[0]
        before = part[part.rfind("\n", 0, group.start()) + 1:group.start()]
        if re.match(r"\s*([|*-]|\d+\.)", before):    # a row or list item may give its reason before the id
            reason += ids.split(before)[-1]
        if not re.search(r"[A-Za-z]{3,}", reason):
            out.append(f"no reason after {', '.join(ids.findall(group.group(0)))}")
    return out


def registration_gaps(path, shared=SHARED):
    """[] when the registration, or a draft beside it, names the lints it was checked against; else what is wrong."""
    path = Path(path)
    found = [lints_checked(f.read_text(encoding="utf-8", errors="replace"), shared)
             for f in [path, *sorted(f for f in path.parent.glob("draft*.md") if f.is_file())]]
    return [] if [] in found else next((f for f in found if "no 'Lints checked' part" not in f), found[0])


def lints_for(paths, top=15, shared=SHARED):
    """[(score, id, title, shared words)] ranking lints by the rare words they share with the files (TF-IDF-lite)."""
    import math

    def words(s):
        return {w for w in re.findall(r"[a-z_][a-z0-9_.-]{3,}", s.lower()) if w not in STOP}
    files = [Path(p) for p in paths if Path(p).is_file()]
    have = set().union(*(words(f.read_text(encoding="utf-8", errors="replace") + " " + f.name) for f in files))
    entries = lint_entries(shared)
    terms = {e[0]: words(e[1] + " " + e[4]) for e in entries}
    df = {}
    for ts in terms.values():
        for w in ts:
            df[w] = df.get(w, 0) + 1
    out = []
    for i, title, _, _, body in entries:
        hits = terms[i] & have
        named = any(Path(p).name.lower() in body.lower() for p in paths)    # new files count by name
        score = sum(math.log(len(entries) / df[w]) for w in hits) / math.sqrt(len(terms[i]) or 1) + 10 * named
        out.append((round(score, 2), i, title, sorted(hits, key=lambda w: df[w])[:5]))
    return sorted(out, key=lambda x: -x[0])[:top]


def next_id(letter, shared=SHARED):
    return f"{letter}{max((int(e[0][1:]) for e in lint_entries(shared, id_files(shared)) if e[0][0] == letter), default=0) + 1}"


def cited(logs):
    """{lint id: times cited} over the log files (context.md lines such as "Lints applied: L15, A27")."""
    counts = {}
    for p in logs:
        try:
            text = Path(p).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for i in re.findall(r"\b([LA]\d{1,3})\b", text):
            counts[i] = counts.get(i, 0) + 1
    return counts


def title_words(title):
    return {w for w in re.findall(r"[a-z0-9]+", title.lower()) if w not in STOP and len(w) > 2}


def prune(shared=SHARED, logs=None):
    """Candidates to shorten the active list; an agent or the owner decides each one (merge, retire, tag)."""
    rows = lint_entries(shared)
    counts = cited(CFG["lint_logs"] if logs is None else logs)
    out = [f"uncited: {i} {t} ({f}); no log cites it and no tool enforces it: merge, retire or keep with a reason"
           for i, t, how, f, _ in rows if not counts.get(i) and how.startswith("manual")]
    for n, (i, t, *_rest) in enumerate(rows):
        for j, u, *_more in rows[n + 1:]:
            a, b = title_words(t), title_words(u)
            if a and b and len(a & b) / len(a | b) >= 0.5:
                out.append(f"merge?: {i} and {j} have near-identical titles")
    tool = re.compile(r"\bruff\b[^.]*?\b[A-Z]{1,4}\d{3,4}\b|\bhooks\.py\b|\bgitguard\.py\b|\btest_\w+")
    out += [f"tag: {i} names a tool or test ({m.group(0)[:40]}) but has no 'Enforced by'"
            for i, _t, how, _f, body in rows if how.startswith("manual") and (m := tool.search(body))]
    return out


def retire(lint_id, why, shared=SHARED, today=None):
    """Move one entry to lints-retired.md with the reason; its id stays taken."""
    for f in lint_files(shared):
        text = f.read_text(encoding="utf-8")
        m = next((m for m in ENTRY.finditer(text) if m.group(1) == lint_id), None)
        if m:
            break
    else:
        raise SystemExit(f"no active lint {lint_id}")
    dest = retired_file(shared)
    head = "" if dest.exists() else ("# Retired lints\n\nIds here stay taken (`memlint.py next` reads them); reviews "
                                     "skip this file. Each entry ends with when and why it was retired.\n\n")
    entry = m.group(0).rstrip("\n") + f"\n  Retired {(today or datetime.now().astimezone().date()).isoformat()}: {why}\n"
    with dest.open("a", encoding="utf-8", newline="\n") as out:
        out.write(head + entry)
    f.write_text(text[:m.start()] + text[m.end():], encoding="utf-8", newline="\n")
    return f"{lint_id} moved from {f.name} to {dest.name}"


def repeated_ids(shared=SHARED):
    ids = [e[0] for e in lint_entries(shared, id_files(shared))]
    return [f"lint id {i} is used {ids.count(i)} times" for i in sorted(set(ids)) if ids.count(i) > 1]


def lint_table(shared=SHARED):
    rows = sorted((e[:4] for e in lint_entries(shared)), key=lambda e: (e[0][0] == "A", int(e[0][1:])))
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
    return [*copies(), *ranges(), *duplicates(), *repeated_ids(), *shape()[0]]


def main():
    cmd, args = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("", [])
    if cmd == "lints" and args[:1] == ["--for"]:
        for score, i, title, hits in lints_for(args[1:]):
            print(f"{i} ({score}) {title}  [{', '.join(hits)}]")
        return
    if cmd == "lints":
        print(lint_table())
        return
    if cmd == "next":
        print(next_id(args[0].upper()))
        return
    if cmd == "shape":
        bad, old = shape()
        print("\n".join([*bad, f"{len(old)} architecture lints are not in the four-part form yet: {', '.join(old)}"]))
        sys.exit(1 if bad else 0)
    if cmd == "checked":
        gaps = registration_gaps(args[0])
        print("\n".join(gaps) or "lints named, each with a reason")
        sys.exit(1 if gaps else 0)
    if cmd == "prune":
        print("\n".join(prune(logs=args or None)) or "nothing to prune")
        return
    if cmd == "retire":
        print(retire(args[0], " ".join(args[1:]) or sys.exit("retire needs a reason")))
        return
    if "--fix" in sys.argv:
        print(f"rewrote {fix_copies()} MEMORY.md files from INDEX.md")
    found = lint()
    print("\n".join(found) or "memory ok")
    sys.exit(1 if found else 0)


if __name__ == "__main__":
    main()
