"""Lists a write-up's decimals found in none of the data files it cites: python claimcheck.py <doc.md...> (README.md)."""
import bisect
import re
import sys
from pathlib import Path

from autolint import project_root

CITED = re.compile(r"`([^`\s]+\.(?:jsonl|json|csv|tsv|txt|log))`")
DECIMAL = re.compile(r"(?<![\w.\-/])([-+]?\d+\.\d+)(?![\w.]*\w)")
NUMBER = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d{1,3})?")
MAX_BYTES = 20_000_000


def cited_files(doc, text):
    """(readable paths, names not read) of the data files the text cites, beside the doc or from the project root."""
    found, missing = set(), []
    for name in sorted(set(CITED.findall(text))):
        at = [p for base in (doc.parent, project_root(doc)) if (p := base / name).is_file() and p.stat().st_size <= MAX_BYTES]
        found.update(at[:1])
        missing += [] if at else [name]
    return found, missing


def check(doc):
    """(unmatched [(line, number)], weak count, total, names not read). A number matches at its printed precision, as
    it is or as a percentage, and by sign if it has one; a match under 4 digits is weak: a wrong number often matches."""
    doc = Path(doc).resolve()
    prose, fenced = [], False
    for line in doc.read_text(encoding="utf-8").splitlines():
        fence = line.lstrip().startswith("```")
        prose.append("" if fenced or fence else line)
        fenced ^= fence
    files, missing = cited_files(doc, "\n".join(prose))
    signed = {float(m) * scale for f in files for scale in (1, 100)
              for m in NUMBER.findall(f.read_text(encoding="utf-8", errors="replace"))}
    by_sign = {True: sorted(signed), False: sorted({abs(v) for v in signed})}
    unmatched, weak, total = [], 0, 0
    for n, line in enumerate(prose, 1):
        for num in DECIMAL.findall(re.sub(r"`[^`]*`", "", line)):
            total += 1
            half = 0.5000001 * 10 ** -len(num.split(".")[1])
            values = by_sign[num[0] in "+-"]
            i = bisect.bisect_left(values, float(num) - half)
            if i == len(values) or values[i] > float(num) + half:
                unmatched.append((n, num))
            elif len(num.replace(".", "").lstrip("+-0")) < 4:
                weak += 1
    return unmatched, weak, total, missing


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        raise SystemExit(__doc__)
    bad = False
    for doc in argv:
        unmatched, weak, total, missing = check(doc)
        bad = bad or bool(unmatched or missing)
        print(f"{doc}: {total} decimals, {len(unmatched)} in no cited data file, {weak} weak matches (under 4 digits: "
              "look them up too)")
        for name in missing:
            print(f"  not read (missing, or over {MAX_BYTES // 10**6} MB): {name}")
        for n, num in unmatched:
            print(f"  line {n}: {num}")
    raise SystemExit(bad)


if __name__ == "__main__":
    main(sys.argv[1:])
