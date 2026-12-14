"""
BO-2000g-4-i -- the proof reaches the real check: the pre-correction python-coder example is refused
by the same harness BO-2000g-4 commits through.

Variants (a) (no feedback-id line) and (b) (the id on body line 3) are FROZEN copies of the
pre-correction python-coder red-baseline example, so they stay wrong whatever BO-2000g-1 does to the
live template. The harness is BO-2000g-4's, called unchanged; its three deliberately broken copies
(``mutation=``) are the wrong versions this record exists to catch. All four tests exercise the
harness and the deployed hook, not the templates, so they are green at baseline.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _bo_2000g_3_frozen import NAMED_EXAMPLES, VARIANT_A_BODY, VARIANT_B_BODY  # noqa: E402
from _bo_2000g_4_cases import fill_heading, stamp_now  # noqa: E402
from _bo_2000g_4_support import MUTATIONS, Layout, ScratchRepo, create, locate_layout  # noqa: E402
from scripts.suite_performance.pytest_shared_reference_layout import get_or_produce_shared_layout  # noqa: E402

AGENT = "python-coder"
BLOCK_MARKER = "[check-feedback-id] BLOCK"


@pytest.fixture(scope="module")
def layout() -> Layout:
    """The one shared deployed layout (read only); a missing layout fails, it never skips."""
    return locate_layout(get_or_produce_shared_layout())


def _variants() -> dict[str, list[str]]:
    """The two frozen pre-correction entries with the heading's date and time filled."""
    heading = fill_heading(NAMED_EXAMPLES[0][2], stamp_now(), AGENT)
    return {"a": [heading, *VARIANT_A_BODY], "b": [heading, *VARIANT_B_BODY]}


def control_breaches(repo: ScratchRepo) -> list[str]:
    """Commit both variants through the harness; one line per way the negative control fails to catch them."""
    breaches = []
    for name, entry in _variants().items():
        done = repo.append_and_commit(entry, f"pre-correction variant {name}")
        if done["committed"] or done["exit_code"] == 0:
            breaches.append(f"variant {name} was committed")
        elif entry[0] not in done["hook_output"]:
            breaches.append(f"variant {name} was refused without the heading in the hook output")
    return breaches


@pytest.mark.shared_layout_reader
def test_both_pre_correction_python_coder_variants_are_refused_and_name_the_heading(layout: Layout, tmp_path: Path) -> None:
    # covers: BO-2000g-4-i
    # angle: discrimination
    """Variant (a) has no feedback-id line; variant (b) has a REAL id on body line 3. Committed the way BO-2000g-4
    commits a corrected example, both exit non-zero and the hook output carries the heading text: a harness that
    accepts (b) because the id is somewhere in the block, or asserts on the exit code alone, is caught."""
    repo = create(tmp_path, layout)
    variants = _variants()
    assert VARIANT_B_BODY.index("feedback-id: fb_2026-05-08_aa112233") == 2, "variant (b) puts the id on body line 3"
    for name, entry in variants.items():
        done = repo.append_and_commit(entry, f"pre-correction variant {name}")
        assert not done["committed"] and done["exit_code"] != 0, f"variant ({name}) was accepted by the hook"
        assert entry[0] in done["hook_output"], f"the refusal of variant ({name}) does not name the heading: {done['hook_output']!r}"


@pytest.mark.shared_layout_reader
def test_a_refused_variant_leaves_no_commit_and_no_staged_change(layout: Layout, tmp_path: Path) -> None:
    # covers: BO-2000g-4-i
    # angle: discrimination
    """Before and after each refused variant HEAD and the commit count are identical, the index holds nothing and the
    ticket is as it was, so (b) is not judged on top of (a) and a refusal shown only in the hook's text while the
    commit lands is caught by the history."""
    repo = create(tmp_path, layout)
    ticket = repo.root / repo.ticket_rel
    original = ticket.read_text(encoding="utf-8")
    for name, entry in _variants().items():
        head, count = repo.head(), repo.commit_count()
        done = repo.append_and_commit(entry, f"pre-correction variant {name}")
        assert not done["committed"]
        assert repo.head() == head == done["head_before"] == done["head_after"], f"variant ({name}) moved HEAD"
        assert repo.commit_count() == count, f"variant ({name}) left a commit in the history"
        assert repo.git("diff", "--cached", "--quiet").returncode == 0, f"variant ({name}) left a staged change"
        assert repo.git("status", "--porcelain", "--", repo.ticket_rel).stdout.strip() == "", f"variant ({name}) left a working-tree change"
        assert ticket.read_text(encoding="utf-8") == original, f"variant ({name}) left its lines in the ticket"
    assert "pre-correction variant" not in repo.history_messages()


@pytest.mark.shared_layout_reader
def test_negative_control_goes_red_when_the_harness_cannot_reach_the_hook(layout: Layout, tmp_path: Path) -> None:
    # covers: BO-2000g-4-i
    # angle: discrimination
    """Three mutated copies of the same harness (hook uninstalled, ticket outside tickets/, SKIP=check-feedback-id set)
    are run on the variants: the negative control reports a breach for each, while the unmutated harness reports none.
    This pins that BO-2000g-4 alone could pass vacuously."""
    assert control_breaches(create(tmp_path / "clean", layout)) == []

    assert set(MUTATIONS) == {"no_hook", "ticket_outside", "skip_set"}
    for mutation in MUTATIONS:
        repo = create(tmp_path / mutation, layout, mutation=mutation)
        breaches = control_breaches(repo)
        assert breaches == ["variant a was committed", "variant b was committed"], f"{mutation}: the control stayed green: {breaches}"
    skipped = create(tmp_path / "skip_check", layout, mutation="skip_set")
    assert skipped.env["SKIP"] == "check-feedback-id"
    outside = create(tmp_path / "outside_check", layout, mutation="ticket_outside")
    assert not outside.ticket_rel.startswith("tickets/")
    unhooked = create(tmp_path / "hook_check", layout, mutation="no_hook")
    assert not (unhooked.root / ".git" / "hooks" / "pre-commit").exists()


@pytest.mark.shared_layout_reader
def test_refusal_comes_from_the_deployed_hook_run_by_git_commit(layout: Layout, tmp_path: Path) -> None:
    # covers: BO-2000g-4-i
    # angle: reachability
    """A real git commit in a scratch repo whose pre-commit hook is the layout's check-feedback-id entry refuses
    variant (a), and the output carries the BLOCK line from the deployed check_feedback_id.py itself. The check
    function is not called directly and no build.py is spawned."""
    repo = create(tmp_path, layout)
    assert BLOCK_MARKER in (layout.hook_dir / "check_feedback_id.py").read_text(encoding="utf-8")
    assert "pre-commit" in (repo.root / ".git" / "hooks" / "pre-commit").read_text(encoding="utf-8")

    entry = _variants()["a"]
    done = repo.append_and_commit(entry, "pre-correction variant a")

    assert ["git", "commit", "-q", "-m", "pre-correction variant a"] in repo.commands
    assert not done["committed"] and done["exit_code"] != 0
    assert BLOCK_MARKER in done["hook_output"] and entry[0] in done["hook_output"]
    assert not any("build.py" in " ".join(argv) for argv in repo.commands)
