"""BO-4600f-3: the maker's `list` reads HEAD from the files and agrees with git's verdict.

Every repository is real; one `list` of the deployed maker covers all cases at once.
"""

from __future__ import annotations

import pytest

from unit_tests.build_orchestration import _bo_4600f_3_head_cases as cases

#: slug -> (how it is damaged, the record's state, what `list` must say)
RECORDS = {
    "clearing-healthy": (cases.branch, "clearing", cases.HALF),
    "clearing-damaged": (cases.commit_object_gone, "clearing", cases.HALF),
    "creating-healthy": (cases.branch, "creating", "incomplete"),
    "creating-damaged": (cases.commit_object_gone, "creating", "incomplete"),
}


@pytest.fixture(scope="module")
def answers(tmp_path_factory):
    """slug -> (certainly_readable, is_half_cleared, listed state), and the listed order."""
    world = cases.World(tmp_path_factory.mktemp("head-files").resolve())
    landing = world.landing.parent / "cases"
    built = {}
    for case in (*cases.READABLE, *cases.HANDED_OVER):
        ws = world.copy(landing, cases.slug_of(case))
        case(ws)
        built[cases.slug_of(case)] = ws
    for slug, (damage, state, _) in RECORDS.items():
        built[slug] = world.copy(landing, slug, state)
        damage(built[slug])
    asked = world.ask(list(built.values()))
    listed = world.listed(landing)
    states = {entry["slug"]: entry["state"] for entry in listed}
    assert sorted(states) == sorted(built), "every case is listed"
    return ({slug: (*asked[str(ws)], states[slug]) for slug, ws in built.items()},
            [entry["slug"] for entry in listed])


@pytest.mark.parametrize("case", cases.READABLE, ids=cases.slug_of)
def test_a_healthy_repository_is_read_from_its_files(answers, case):
    # covers: BO-4600f-3
    # angle: criterion
    certain, _, state = answers[0][cases.slug_of(case)]
    assert certain is True, "git would be started for a healthy workspace"
    assert state == cases.READABLE[case]


@pytest.mark.parametrize("case", cases.HANDED_OVER, ids=cases.slug_of)
def test_anything_damaged_or_not_understood_is_left_to_git(answers, case):
    # covers: BO-4600f-3
    # angle: boundary
    certain, _, state = answers[0][cases.slug_of(case)]
    assert certain is False
    if cases.HANDED_OVER[case] is not None:
        assert state == cases.HANDED_OVER[case]


@pytest.mark.parametrize(
    "slug", [cases.slug_of(c) for c in (*cases.READABLE, *cases.HANDED_OVER)])
def test_list_says_what_is_half_cleared_says(answers, slug):
    # covers: BO-4600f-3
    # angle: discrimination
    _, half, state = answers[0][slug]
    assert state == (cases.HALF if half else cases.READY)


@pytest.mark.parametrize("slug", RECORDS)
def test_a_record_that_is_not_ready_is_reported_as_before(answers, slug):
    # covers: BO-4600f-3
    # angle: boundary
    assert answers[0][slug][2] == RECORDS[slug][2]


def test_list_keeps_the_order_of_the_folders(answers):
    # covers: BO-4600f-3
    # angle: criterion
    assert answers[1] == sorted(answers[1])
