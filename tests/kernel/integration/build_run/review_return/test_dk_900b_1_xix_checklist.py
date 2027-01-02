"""DK-900b-1-xix: the review of a build run ticks off every line of the requirement."""

# criterion: DK-900b-1-xix
from __future__ import annotations

from typing import Any

import pytest

from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.producers import _page_support as pages
from tests.kernel.integration.build_run.review_return import _checked as ck
from tests.kernel.integration.build_run.review_return import _runs as rv

pytestmark = pytest.mark.shared_layout_reader

FOUR = ["test-writer", "python-coder", "pr-reviewer", "test-breaker"]
OLD_TEST = "unit_tests/test_old.py"
WHY = f"the shop window still decides on its own{rv.TAIL}"


def test_every_line_and_every_untouched_file_is_put_to_the_reviewer(install, tmp_path):
    # covers: DK-900b-1-xix
    # angle: reachability
    seen = ck.made(install, tmp_path)
    reviewer = ck.Reviewer(ck.nothing)

    outcome = ck.run(seen, reviewer)

    assert outcome.status == "waiting_host", seen.project.record().failure
    assert ck.roles(seen) == FOUR
    [asked] = reviewer.asked
    assert list(asked) == ["C1", "C2", "T1", "T2", "F2"], "the changed file F1 is not asked about"
    assert (asked["C1"], asked["C2"]) == ck.OUTCOMES
    assert (asked["T1"], asked["T2"]) == ck.TECHNICAL
    assert ck.OTHER in asked["F2"]


def test_the_pull_request_shows_the_ticked_list(install, tmp_path):
    # covers: DK-900b-1-xix
    # angle: seam
    seen = ck.made(install, tmp_path)

    ck.run(seen, ck.Reviewer(ck.nothing, medium=(f"{rv.SOURCE}:3 a name could be clearer",)))

    body = ck.pull_request(seen)
    assert f"C1 {ck.OUTCOMES[0]}: {rv.SOURCE}:3, {ck.TEST_NAME}" in body
    assert f"F2 {ck.OTHER}" in body and "nothing in it depends on the badge" in body
    assert "a name could be clearer" in body


def test_an_unmet_technical_requirement_goes_to_the_coder(install, tmp_path):
    # covers: DK-900b-1-xix
    # angle: criterion
    """The observed case: the reviewer had only medium findings besides."""
    seen = ck.made(install, tmp_path)
    reviewer = ck.Reviewer(ck.unmet("T2", WHY, f"{rv.SOURCE}:3"), ck.nothing,
                           medium=(f"{rv.SOURCE}:3 a name could be clearer",))

    outcome = ck.run(seen, reviewer)

    assert outcome.status == "waiting_host", seen.project.record().failure
    assert ck.roles(seen) == [*FOUR[:3], "python-coder", *FOUR[2:]]
    goal = ck.told(seen, "python-coder")[1]
    assert ck.TECHNICAL[1] in goal and WHY in goal
    assert ck.TECHNICAL[0] not in goal.partition("open_review_findings")[2].partition(
        "previous_code")[0], "only what is not met goes back"
    assert seen.project.nodes().count("commit") == 1


def test_an_unmet_line_about_the_tests_goes_to_the_test_writer(install, tmp_path):
    # covers: DK-900b-1-xix
    # angle: discrimination
    seen = ck.made(install, tmp_path)
    reviewer = ck.Reviewer(ck.unmet("C2", "no test reads the word twice", f"{rv.TEST}:16"),
                           ck.nothing)

    outcome = ck.run(seen, reviewer)

    assert outcome.status == "waiting_host", seen.project.record().failure
    assert ck.roles(seen) == [*FOUR[:3], "test-writer", *FOUR[2:]]
    goal = ck.told(seen, "test-writer")[1]
    assert ck.OUTCOMES[1] in goal and "no test reads the word twice" in goal


def test_a_line_placed_in_any_test_file_goes_to_the_test_writer(install, tmp_path):
    # covers: DK-900b-1-xix
    # angle: discrimination
    """The place is a test file the run neither wrote nor declared: the coder may not write it."""
    seen = ck.made(install, tmp_path)
    ck.commit_file(seen.project, OLD_TEST, "def test_old():\n    assert True\n")

    outcome = ck.run(seen, ck.Reviewer(ck.unmet("C2", "it belongs here", f"{OLD_TEST}:1"), ck.nothing))

    assert outcome.status == "waiting_host", seen.project.record().failure
    assert ck.roles(seen) == [*FOUR[:3], "test-writer", *FOUR[2:]]
    assert f"{OLD_TEST}:1" in ck.told(seen, "test-writer")[1]


def test_an_unmet_outcome_without_a_place_is_asked_for_its_place(install, tmp_path):
    # covers: DK-900b-1-xix
    # angle: failure
    """Without a place nobody could tell that only the test is missing."""
    seen = ck.made(install, tmp_path)
    missing = "no test shows it"
    reviewer = ck.Reviewer(ck.unmet("C2", missing), ck.unmet("C2", missing, f"{rv.TEST}:16"), ck.nothing)

    outcome = ck.run(seen, reviewer)

    assert outcome.status == "waiting_host", seen.project.record().failure
    assert ck.roles(seen) == [*FOUR[:3], "pr-reviewer", "test-writer", *FOUR[2:]]
    assert "C2" in ck.told(seen, "pr-reviewer")[1].partition("refused_answer")[2]
    assert missing in ck.told(seen, "test-writer")[1]


@pytest.mark.parametrize("path, role", [
    (ck.OTHER, "python-coder"), ("unit_tests/test_existing.py", "test-writer")])
def test_an_untouched_file_that_had_to_change_goes_back(install, tmp_path, path, role):
    # covers: DK-900b-1-xix
    # angle: criterion
    seen = ck.made(install, tmp_path, declared_files=[
        {"path": rv.SOURCE, "state": "existing"}, {"path": path, "state": "existing"}])
    reviewer = ck.Reviewer(ck.unmet("F2", "it still holds the old words"), ck.nothing)

    outcome = ck.run(seen, reviewer)

    assert outcome.status == "waiting_host", seen.project.record().failure
    assert ck.roles(seen) == [*FOUR[:3], role, *FOUR[2:]]
    assert path in ck.told(seen, role)[1]
    assert "it still holds the old words" in ck.told(seen, role)[1]


def test_after_two_returns_a_person_is_asked_about_the_unmet_line(install, tmp_path):
    # covers: DK-900b-1-xix
    # angle: boundary
    seen = ck.made(install, tmp_path)

    outcome = ck.run(seen, ck.Reviewer(ck.unmet("T1", WHY)))

    assert (outcome.status, outcome.gate.gate_id) == ("waiting_human", rv.GATE)
    assert ck.roles(seen).count("python-coder") == 3
    assert ck.TECHNICAL[0] in seen.question() and WHY in seen.question()
    assert seen.project.step_calls("commit") == []
    assert seen.project.requirement()["work_status"] == "in_progress"


def _without_t2(answers: dict[str, dict[str, Any]]) -> None:
    del answers["T2"]


def _no_list(answers: dict[str, dict[str, Any]]) -> Any:
    return ck.NO_LIST


@pytest.mark.parametrize("change, said", [(_without_t2, "T2"), (_no_list, "checklist")])
def test_an_incomplete_list_is_refused_and_asked_for_once_more(install, tmp_path, change, said):
    # covers: DK-900b-1-xix
    # angle: failure
    seen = ck.made(install, tmp_path)

    outcome = ck.run(seen, ck.Reviewer(change, ck.nothing))

    assert outcome.status == "waiting_host", seen.project.record().failure
    assert ck.roles(seen) == [*FOUR[:3], *FOUR[2:]], "only the reviewer is asked again"
    first, again = ck.told(seen, "pr-reviewer")
    repeat = again.partition("refused_answer")[2]
    assert "refused_answer" not in first
    assert said in repeat and "files" not in repeat, "a reviewer answers no files"


def test_a_list_that_stays_incomplete_stops_the_run_before_the_done_mark(install, tmp_path):
    # covers: DK-900b-1-xix
    # angle: failure
    seen = ck.made(install, tmp_path)

    assert ck.run(seen, ck.Reviewer(_without_t2)).status == "failed"

    failure = seen.project.record().failure
    assert (failure.node, failure.code, failure.restartable) == ("review", "output_rejected", True)
    assert "mark_done" not in seen.project.nodes()
    assert ck.go_on(seen, ck.Reviewer(ck.nothing)).status == "waiting_host"


@pytest.mark.parametrize("place", [f"{pages.PAGE}:14", f"{OLD_TEST}:1"])
def test_a_page_is_ticked_off_without_tests(install, tmp_path, monkeypatch, place):
    # covers: DK-900b-1-xix
    # angle: seam
    """The page's author gets every unmet line, for a page has no test writer."""
    from kernel.standalone_agent.families.planning.family import STAGES
    from tests.kernel.integration.build_run import _answers

    monkeypatch.setattr(_answers, "NOT_STANDALONE", ("test-breaker",))
    project = pages.make_page_project(install, tmp_path)
    ck.commit_file(project, OLD_TEST, "def test_old():\n    assert True\n")
    author = pages.answer_with(project, monkeypatch, {pages.PAGE: pages.GOOD},
                               {pages.PAGE: pages.GOOD + "\nThe badge is beside the plant.\n"})

    def on_the_page(answers: dict[str, dict[str, Any]]) -> None:
        for answer in answers.values():
            answer.update(where=f"{pages.PAGE}:14", test="")

    def first(answers: dict[str, dict[str, Any]]) -> None:
        on_the_page(answers)
        answers["C1"].update(met=False, why="the page does not say it", where=place)

    reviewer = ck.Reviewer(first, on_the_page)
    monkeypatch.setitem(STAGES, "review", STAGES["review"]._replace(stand_in=reviewer))

    outcome = sup.start(project)

    assert outcome.status == "waiting_host", pages.failure(project)
    assert "test-writer" not in [call["role"] for call in project.calls]
    assert len(author.roles) == 2 and len(reviewer.asked) == 2
    goal = [call for call in project.calls if call["role"] == "how-to-author"][1]["goal"]
    assert reviewer.asked[0]["C1"] in goal and "the page does not say it" in goal
