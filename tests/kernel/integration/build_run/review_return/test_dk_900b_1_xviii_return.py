"""DK-900b-1-xviii: serious findings of the review go back to the author who can repair them."""

# criterion: DK-900b-1-xviii
from __future__ import annotations

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run.review_return import _runs as rv

pytestmark = pytest.mark.shared_layout_reader

FIRST = ["test-writer", "python-coder", "pr-reviewer"]
LINE = ["write_failing_tests", "red_gate", "implement", "green_gate", "review"]
_RUNS: dict[str, rv.Seen] = {}


def _both(install, factory) -> rv.Seen:
    """Findings on code, on tests and on no file in one review; the next one is clean."""
    if "both" not in _RUNS:
        _RUNS["both"] = rv.run(install, factory.mktemp("both"), [
            rv.high(rv.ON_TESTS, rv.ON_CODE, rv.NO_FILE, medium=(rv.MEDIUM,)), rv.CLEAN])
    return _RUNS["both"]


def test_test_findings_go_word_for_word_to_the_test_writer(install, tmp_path_factory):
    # covers: DK-900b-1-xviii
    # angle: criterion
    seen = _both(install, tmp_path_factory)

    assert seen.roles == [*FIRST, *FIRST, "test-breaker"], seen.project.record().failure
    told = seen.told("test-writer")[1]
    assert rv.ON_TESTS in told
    assert rv.ON_CODE not in told and rv.NO_FILE not in told and rv.MEDIUM not in told
    assert "# tests 1" in told, "its latest draft is shown, as in every other return"


def test_other_findings_go_word_for_word_to_the_coder(install, tmp_path_factory):
    # covers: DK-900b-1-xviii
    # angle: criterion
    seen = _both(install, tmp_path_factory)

    first, second = seen.told("python-coder")
    assert rv.ON_CODE in second and rv.NO_FILE in second
    assert rv.ON_TESTS not in second and rv.MEDIUM not in second
    assert "previous_code" not in first
    # The draft the findings name lines of, as the reviewer saw it.
    assert "+# code 1" in second and '-    return "in-stock"' in second
    assert "# code 2" in seen.text(rv.SOURCE), "the coder is really called again"


def test_the_run_is_neither_failed_nor_waiting_for_a_person(install, tmp_path_factory):
    # covers: DK-900b-1-xviii
    # angle: reachability
    seen = _both(install, tmp_path_factory)

    assert (seen.outcome.status, seen.outcome.gate) == ("waiting_host", None)
    assert seen.project.record().failure is None
    assert "open_gate_review" not in seen.steps()
    assert seen.project.requirement()["work_status"] == "done"
    assert seen.steps("changelog_entry", "commit") == ["changelog_entry", "commit"]


def test_checks_and_review_run_again_on_the_new_change(install, tmp_path_factory):
    # covers: DK-900b-1-xviii
    # angle: seam
    seen = _both(install, tmp_path_factory)

    assert seen.steps(*LINE, "changelog_entry") == [*LINE, *LINE, "changelog_entry"]
    before, after = seen.diffs
    assert "# code 1" in before and "# tests 1" in before
    assert "# code 2" in after and "# tests 2" in after
    assert "# code 1" not in after and "# tests 1" not in after


def test_test_findings_alone_keep_the_coders_draft(install, tmp_path):
    # covers: DK-900b-1-xviii
    # angle: discrimination
    seen = rv.run(install, tmp_path, [rv.high(rv.ON_TESTS), rv.CLEAN])

    assert seen.outcome.status == "waiting_host", seen.project.record().failure
    assert seen.roles == [*FIRST, "test-writer", "pr-reviewer", "test-breaker"]
    assert seen.steps("red_gate", "green_gate") == ["red_gate", "green_gate"] * 2
    assert "# code 1" in seen.diffs[1] and "# tests 2" in seen.diffs[1]


def test_code_findings_alone_keep_the_tests(install, tmp_path):
    # covers: DK-900b-1-xviii
    # angle: discrimination
    seen = rv.run(install, tmp_path, [rv.high(rv.ON_CODE), rv.CLEAN])

    assert seen.outcome.status == "waiting_host", seen.project.record().failure
    assert seen.roles == [*FIRST, "python-coder", "pr-reviewer", "test-breaker"]
    assert seen.steps("red_gate") == ["red_gate"]
    assert "# code 2" in seen.diffs[1] and "# tests 1" in seen.diffs[1]


def test_new_tests_that_rightly_fail_go_to_the_coder(install, tmp_path):
    # covers: DK-900b-1-xviii
    # angle: boundary
    """The coder used its own redraft before the review; the stricter tests need new code."""
    strict = rv.GOOD.replace(
        'assert badge(0) == "out-of-stock"',
        'assert badge(0) == "out-of-stock"\n    assert "# strict" in (\n'
        '        Path(__file__).resolve().parents[1] / "scripts/x.py").read_text()')
    wrong = {rv.SOURCE: f"# {_answers.AC_ID}\n" + _answers.BEFORE.replace("in-stock", "gone")}

    seen = rv.run(install, tmp_path, [rv.high(rv.ON_TESTS), rv.CLEAN],
                  tests=[rv.GOOD, strict], codes=[wrong, rv.code("code 2"), rv.code("strict")])

    assert seen.outcome.status == "waiting_host", seen.project.record().failure
    assert seen.roles == ["test-writer", "python-coder", "python-coder", "pr-reviewer",
                          "test-writer", "python-coder", "pr-reviewer", "test-breaker"]
    told = seen.told("python-coder")[2]
    assert "failing_tests" in told, "the green check's answer, not the review's"
    assert rv.ON_TESTS not in told and "previous_code" not in told


def test_a_return_does_not_use_up_the_returns_of_the_checks(install, tmp_path):
    # covers: DK-900b-1-xviii
    # angle: discrimination
    """After a review return, a wrong version no test notices still gives the tests back 3 times."""
    seen = rv.run(install, tmp_path, [rv.high(rv.ON_TESTS), rv.CLEAN], unnoticed=99)

    assert (seen.outcome.status, seen.outcome.gate.gate_id) == (
        "waiting_human", "gate_wrong_version_check"), seen.project.record().failure
    assert seen.roles.count("test-writer") == 1 + 1 + 3
    assert seen.roles.count("python-coder") == 1


def test_a_finding_after_the_wrong_version_check_goes_back_too(install, tmp_path):
    # covers: DK-900b-1-xviii
    # angle: seam
    """The first review is clean, a wrong version goes unnoticed, the next review finds something."""
    seen = rv.run(install, tmp_path, [rv.CLEAN, rv.high(rv.ON_CODE), rv.CLEAN], unnoticed=1)

    assert seen.outcome.status == "waiting_host", seen.project.record().failure
    assert seen.roles[:7] == [*FIRST, "test-breaker", "test-writer", "pr-reviewer",
                              "python-coder"]
    assert seen.steps("changelog_entry", "mark_done", "commit") == [
        "changelog_entry", "mark_done", "commit"]
    assert len(list((seen.project.workspace / "changelogs").glob("*.md"))) == 1


def test_a_review_without_serious_findings_goes_on_as_before(install, tmp_path):
    # covers: DK-900b-1-xviii
    # angle: discrimination
    seen = rv.run(install, tmp_path, [rv.high(medium=(rv.MEDIUM,))])

    assert seen.outcome.status == "waiting_host", seen.project.record().failure
    assert seen.roles == [*FIRST, "test-breaker"]
    body = (seen.project.log_root / "runs" / rv.sup.RUN_ID / "work" / "pr-body.md").read_text(
        encoding="utf-8")
    assert f"Review findings of medium confidence:\n- {rv.MEDIUM}" in body
