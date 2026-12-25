"""Architecture lints keep their four parts, and a new registration names the lints it was checked against."""
import memlint
import pytest

GOOD = ("- **A5 A name means the same thing at every stage.**\n"
        "  - **Applies when:** a step renames ids a later step looks up.\n"
        "  - **Check:** pass a renamed and a split name through and look each up.\n"
        "  - **Catches:** scopes lost in G96.\n"
        "  - **Not:** a label nothing looks up.\n")


@pytest.fixture
def shared(tmp_path):
    (tmp_path / "architecture-lints.md").write_text(GOOD + "- **A6 Old style.** Free text.\n", encoding="utf-8")
    (tmp_path / "code-lints-gates.md").write_text("- **L23 One population.** Text.\n", encoding="utf-8")
    return tmp_path


def test_a_four_part_lint_passes_and_an_old_one_is_only_counted(shared):
    assert memlint.shape(shared) == ([], ["A6"])


@pytest.mark.parametrize(("old", "new", "said"), [
    ("  - **Not:** a label nothing looks up.\n", "", "A5 has no 'Not' part"),
    ("a label nothing looks up.", "", "A5 has no 'Not' part"),
    ("a label nothing looks up.", "\n  - **Enforced by:** a script.", "A5 has no 'Not' part"),
    ("scopes lost in G96.", "word " * 121, "words, over 120"),
])
def test_a_missing_empty_or_overlong_part_is_named(shared, old, new, said):
    f = shared / "architecture-lints.md"
    f.write_text(f.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
    assert len(found := memlint.shape(shared)[0]) == 1 and said in found[0]


@pytest.mark.parametrize("text", [
    "Lints checked: A5 (names are kept through the join); L23 one population for both arms.\n",
    "## Lints checked\n\n- A5/L23: both arms read the same ids\n\n## Bar\nx\n",
    "**Lints checked:** A5, L23 match tasks and preserve incident ids.\n",
    "Intro text.\n\n## Lints checked\n\nA5 (two solvers), L23 (one\npopulation).\n\n## Next\n",
    "**Lints checked:**\n\n| Lints | Treatment |\n|---|---|\n| A5\u2013A6, L23 | one adapter for all |\n",
    "## Lints checked\n\n| Lint | What the design does |\n|---|---|\n| A5 | ids are kept through scoring |\n",
    "## Lints checked\n\n| Lints | Treatment |\n|---|---|\n| A5, L23 | the draft cites file:line (A5). |\n",
    "**Lints checked:**\n\n- Same population for both arms (L23).\n",
    "## Lints checked\n\n1. Both arms use one population (L23).\n2. Ids stay stable (A5).\n",
    "**Lints checked:** `A5`, `L23` both arms read the same ids.\n",
    "**Lints checked** A5, L23.\n\n| Lints | Use |\n|---|---|\n| A5, L23 | one adapter |\n",
    "## Lints checked\n\n### Architecture\n\nA5: ids are kept.\n\n## Bar\nx\n",
    "- [Lints checked](#lints-checked)\n\n## Lints checked\n\nA5: ids are kept.\n",
])
def test_a_registration_that_names_lints_with_reasons_passes(shared, text):
    assert memlint.lints_checked(text, shared) == []


@pytest.mark.parametrize(("text", "said"), [
    ("# Registration\nBar: 5\n", "no 'Lints checked'"),
    ("Lints checked: all of them were read in full.\n", "names no lint"),
    ("Lints checked: A5, L23.\n", "no reason after A5, L23"),
    ("Lints checked: A5 (ids are kept throughout), L23.\n", "no reason after L23"),
    ("Lints checked: A5 (ids are kept throughout), A99 is applied here too.\n", "no such lint: A99"),
    ("Lints checked: A5 (kept), A6; L23 (one population).\n", "no reason after A6"),
    ("**Lints checked:** A5, L23\n**Bar:** five percent gain\n", "no reason after A5, L23"),
    ("**Lints checked**: A5, L23\n**Bar**: five percent gain\n", "no reason after A5, L23"),
    ("Lints checked: A5, L23\n\n| Arm | Tasks |\n|---|---|\n| plain | twelve |\n", "no reason after A5, L23"),
    ("## Lints checked\n\n- A5 and L23\n", "no reason after A5, L23"),
    ("## Lints checked\n\n- A5; L23: one population\n", "no reason after A5"),
    ("## Lints checked\n\n- A5\n- L23: one population\n", "no reason after A5"),
    ("Lints checked: none yet\n\nLater text says A5 keeps the ids of everything.\n", "names no lint"),
])
def test_a_registration_without_real_lints_and_reasons_is_refused(shared, text, said):
    assert len(got := memlint.lints_checked(text, shared)) == 1 and said in got[0]


def test_a_draft_beside_the_registration_may_hold_the_line(shared, tmp_path):
    gate = tmp_path / "g1"
    gate.mkdir()
    (gate / "draft_old.md").mkdir()
    (gate / "registration.md").write_text("Bar: 5\n", encoding="utf-8")
    assert memlint.registration_gaps(gate / "registration.md", shared)
    (gate / "draft.md").write_text("Lints checked: A5 (ids are kept throughout)\n", encoding="utf-8")
    assert memlint.registration_gaps(gate / "registration.md", shared) == []
