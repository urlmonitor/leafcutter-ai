"""DK-900d-1-vi through a whole planning run: the refused design is asked for once more."""

from __future__ import annotations

import pytest

from tests.kernel.integration.planning_run.gives_back.test_dk_900d_2_v_planning_run import (
    _to_the_designer,
)

pytestmark = pytest.mark.shared_layout_reader


def test_a_design_that_cannot_be_built_is_asked_for_once_more_with_the_way_out(
        project, monkeypatch):
    # covers: DK-900d-1-vi
    # angle: reachability
    def spoil(answer: dict, number: int) -> None:
        if number == 1:
            answer["records"][0]["test_spec"][0]["description"] = (
                "New file test_a.py, beside it a conftest.py.")

    outcome, calls = _to_the_designer(project, monkeypatch, spoil)

    assert (outcome.status, len(calls)) == ("waiting_human", 2), project.record().failure
    refused = calls[1]["goal"].split("## refused_answer", 1)[1]
    assert "unit_tests/shop/conftest.py" in refused
    assert "put its content into the test file" in refused
