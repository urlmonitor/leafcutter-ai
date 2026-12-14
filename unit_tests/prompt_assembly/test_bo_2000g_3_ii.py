"""
BO-2000g-3-ii -- only an explicitly marked heading-schema illustration is exempt from the template
lint, and the mark exempts that one heading alone.

The mark's literal text is read from its definition in the signoff skill (BO-2000g-1) through the
lint's vocabulary reader; it is never retyped here. Tests that need the real files as shipped are red
until BO-2000g-1 defines and places the mark; the synthetic tests pin the lint's own exemption rule
and are green at baseline. Templates are never edited: every changed copy lives under tmp_path.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _bo_2000g_3_support as lint_mod  # noqa: E402
from _bo_2000g_3_fixtures import MARK, NOTE_LINE, example_block, make_tree  # noqa: E402

TEMPLATES = lint_mod.TEMPLATES
SIGNOFF_TEXT = "### YYYY-MM-DD HH:MM — <agent-name> (status: ok|blocker|question|handoff)"
ROUTING_TEXT = "### YYYY-MM-DD HH:MM — <agent> (status: ok|handoff|blocker|question)"
ILLUSTRATIONS = (
    ("templates/skills/signoff/SKILL.md", SIGNOFF_TEXT),
    ("templates/skills/ticket-authoring/SKILL.md", SIGNOFF_TEXT),
    ("templates/skills/building-epics/SKILL.md", ROUTING_TEXT),
)
_UNMARKED = "### 2026-05-08 15:25 — pr-reviewer (status: blocker)"


def _line_starting(text: str, prefix: str) -> int | None:
    """1-based number of the first line whose indentation-stripped text starts with ``prefix``."""
    for number, line in enumerate(text.splitlines(), start=1):
        if line.lstrip().startswith(prefix):
            return number
    return None


def _require_mark_defined() -> str:
    vocab = lint_mod.read_vocabulary(TEMPLATES)
    mark_problems = [p for p in vocab.missing if "mark" in p]
    assert not mark_problems and vocab.mark, f"the heading-schema-illustration mark is not defined in the signoff skill: {vocab.missing}"
    return vocab.mark


def test_the_three_marked_illustrations_do_not_fail_the_lint() -> None:
    # covers: BO-2000g-3-ii
    # angle: criterion
    """Run on the real files as shipped, each of the three illustrations (signoff skill, ticket-authoring skill,
    building-epics routing illustration) is found by file and heading text and counted as exempted, so a run in
    which one is missing fails instead of passing on the other two. RED until BO-2000g-1 lands the mark."""
    _require_mark_defined()
    result = lint_mod.lint(TEMPLATES)
    exempted = {(e["file"], e["heading_line"]) for e in result["exempted_examples"]}
    failed = {(f["file"], f["heading_line"]) for f in result["failures"]}

    problems = []
    for rel, heading in ILLUSTRATIONS:
        text = (TEMPLATES.parent / rel).read_text(encoding="utf-8")
        line = _line_starting(text, heading)
        if line is None:
            problems.append(f"{rel}: illustration heading {heading!r} not found")
        elif (rel, line) in failed:
            problems.append(f"{rel}:{line}: the illustration fails the lint")
        elif (rel, line) not in exempted:
            problems.append(f"{rel}:{line}: the illustration is not counted as exempted (mark missing or misplaced)")
    assert not problems, "\n  ".join(["the illustrations are not exempt:", *problems])


def test_removing_the_mark_makes_the_signoff_illustration_fail(tmp_path: Path) -> None:
    # covers: BO-2000g-3-ii
    # angle: discrimination
    """On a tmp copy of the real signoff skill, the mark is taken out of the heading-schema illustration only.
    The lint then fails that heading although its agent slot is <agent-name>, its status tag lists four values and
    nothing follows it inside its fenced block. RED until the real skill carries the mark."""
    mark = _require_mark_defined()
    real = (TEMPLATES / lint_mod.SIGNOFF_REL).read_text(encoding="utf-8")
    lines = real.splitlines()
    index = next((i for i, ln in enumerate(lines) if ln.lstrip().startswith(SIGNOFF_TEXT)), None)
    assert index is not None, "the signoff skill's heading-schema illustration was not found"
    assert lines[index + 1].strip() == "```", "nothing follows the illustration inside its fenced block"

    if mark in lines[index]:
        lines[index] = lines[index].replace(mark, "").rstrip()
    else:
        assert mark in lines[index - 1], "the real illustration does not carry the mark on its line or the line above it"
        del lines[index - 1]
        index -= 1
    marked_root = make_tree(tmp_path / "marked")
    (marked_root / lint_mod.SIGNOFF_REL).write_text(real, encoding="utf-8")
    unmarked_root = make_tree(tmp_path / "unmarked")
    (unmarked_root / lint_mod.SIGNOFF_REL).write_text("\n".join(lines) + "\n", encoding="utf-8")

    control = lint_mod.lint(marked_root)
    changed = lint_mod.lint(unmarked_root)

    rel = f"templates/{lint_mod.SIGNOFF_REL.as_posix()}"
    assert (rel, index + 1) in {(e["file"], e["heading_line"]) for e in control["exempted_examples"]}, "the unchanged copy must exempt it"
    assert (rel, index + 1) in {(f["file"], f["heading_line"]) for f in changed["failures"]}, (
        "with the mark removed the illustration must fail: it is not exempted by its placeholder agent slot, "
        "its multi-value status tag or the empty rest of its block"
    )


def test_the_mark_exempts_only_the_one_heading_it_annotates(tmp_path: Path) -> None:
    # covers: BO-2000g-3-ii
    # angle: discrimination
    """One file holds a marked illustration and, further down, an unmarked heading followed by prose: the lint
    fails the unmarked one and names its line. The mark never covers the rest of its fenced block, the file, or a
    heading it is merely near."""
    illustration = "### YYYY-MM-DD HH:MM — <agent-name> (status: ok|blocker)"
    text = (
        f"```\n{MARK}\n{illustration}\n```\n\nSome prose.\n\n"
        f"```\n{_UNMARKED}\nThe reviewer found a regression.\n```\n"
    )
    result = lint_mod.lint(make_tree(tmp_path / "file", {"skills/one/SKILL.md": text}))
    unmarked_line = _line_starting(text, _UNMARKED)
    assert [f["heading_line"] for f in result["failures"]] == [unmarked_line]
    assert result["examined"] == 2 and result["exempted"] == 1, "a file-wide exemption would exempt both"

    same_block = f"```\n{MARK}\n{illustration}\n{_UNMARKED}\nprose\n```\n"
    block_result = lint_mod.lint(make_tree(tmp_path / "block", {"skills/one/SKILL.md": same_block}))
    assert [f["heading_line"] for f in block_result["failures"]] == [4], "a block-wide exemption would hide the unmarked heading"
    assert block_result["exempted"] == 1

    near = f"```\n{MARK}\nsome line between\n{_UNMARKED}\nprose\n```\n"
    near_result = lint_mod.lint(make_tree(tmp_path / "near", {"skills/one/SKILL.md": near}))
    assert [f["heading_line"] for f in near_result["failures"]] == [4], "a mark two lines away does not annotate the heading"

    below = f"```\n{_UNMARKED}\n{MARK}\nprose\n```\n"
    below_result = lint_mod.lint(make_tree(tmp_path / "below", {"skills/one/SKILL.md": below}))
    assert [f["heading_line"] for f in below_result["failures"]] == [2], "a mark on the line below annotates nothing"


def test_a_heading_quoted_mid_sentence_is_not_an_example(tmp_path: Path) -> None:
    # covers: BO-2000g-3-ii
    # angle: discrimination
    """The real sentence in templates/agents/_signoff_block.md (the exactly `### ...` quotation in item 3) and a
    synthetic sentence are not examined: examined does not count them and no failure names them."""
    real = (TEMPLATES / "agents" / "_signoff_block.md").read_text(encoding="utf-8")
    quote_line = _line_starting(real, "3. **Comment heading")
    quoted = [n for n, ln in enumerate(real.splitlines(), start=1) if "exactly `### YYYY-MM-DD HH:MM — <your-name> (status: ok)`" in ln]
    assert quote_line is not None and quoted, "the real quotation sentence was not found in _signoff_block.md"
    assert [e for e in lint_mod.scan_text(real, "x", MARK) if e.heading_line in quoted] == []

    synthetic = "A prose sentence that says the heading is `### 2026-05-08 15:12 — python-coder (status: ok)` and goes on.\n"
    files = {
        "agents/_signoff_block.md": real,
        "skills/prose/SKILL.md": synthetic,
        "skills/real/SKILL.md": example_block("### 2026-05-08 15:12 — python-coder (status: ok)", [NOTE_LINE]),
    }
    result = lint_mod.lint(make_tree(tmp_path, files))
    assert result["examined"] == 1, f"only the one real example is examined, not the quotations: {result}"
    assert result["failures"] == []


def test_exemption_is_reached_through_a_fresh_interpreter_run_over_the_real_tree() -> None:
    # covers: BO-2000g-3-ii
    # angle: reachability
    """The lint run as a fresh python -I process from the repo root over the real templates tree: exit 0,
    exempted of at least three, and no failure at any of the three illustration headings. RED until the mark lands."""
    support = Path(lint_mod.__file__).resolve()
    done = subprocess.run(
        [sys.executable, "-I", str(support), str(TEMPLATES)], cwd=str(lint_mod.REPO_ROOT),
        capture_output=True, text=True, timeout=60, check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    report = json.loads(done.stdout)

    assert report["exempted"] >= 3, f"expected the three marked illustrations to be exempted, got {report['exempted']}"
    failing = {(f["file"], f["heading_line"]) for f in report["failures"]}
    for rel, heading in ILLUSTRATIONS:
        line = _line_starting((TEMPLATES.parent / rel).read_text(encoding="utf-8"), heading)
        assert (rel, line) not in failing, f"{rel}:{line}: the illustration still fails the lint"
