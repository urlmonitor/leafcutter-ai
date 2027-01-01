"""DK-900d-1-xii through a whole planning run: the planner is asked again about such a file."""

from __future__ import annotations

import pytest

from tests.kernel.integration.planning_run.gives_back.test_dk_900d_2_vi_planner_fields import (
    _to_the_planner,
)

pytestmark = pytest.mark.shared_layout_reader

PAGE = "docs/reference/restock.md"
SETTINGS = "config/package_boundary.json"


def _declare_too(record: dict) -> None:
    record["declared_files"] = [*record["declared_files"],
                                {"path": PAGE, "state": "to_be_created"},
                                {"path": SETTINGS, "state": "to_be_created"}]


def test_the_planner_is_asked_once_more_with_the_files_and_the_way_out(project, monkeypatch):
    # covers: DK-900d-1-xii
    # angle: reachability
    def spoil(answer: dict, number: int) -> None:
        if number == 1:
            _declare_too(answer["records"][0])

    outcome, calls = _to_the_planner(project, monkeypatch, spoil)

    assert (outcome.status, len(calls)) == ("waiting_human", 2), project.record().failure
    told = calls[1]["goal"].split("## refused_answer", 1)[1]
    for words in (calls[0]["records"][0]["id"], PAGE, SETTINGS, "a requirement of its own",
                  "by hand before the build"):
        assert words in told, words
    assert "declare" in calls[0]["system"] and "new or existing" in calls[0]["system"]
