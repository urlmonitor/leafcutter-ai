"""DK-900d-3: a revising authoring step is measured against its own configured allowance.

A revision is sent the draft and the feedback on top of everything the first draft was sent, so
the same step needs more room. First drafts keep the allowance they had."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from kernel.graphs import model_step_settings as settings
from tests.kernel.integration.planning_run.edit.test_dk_900d_3_other_gates import (
    _at_gate,
    _hand_back,
)

pytestmark = pytest.mark.shared_layout_reader

AUTHORS = tuple(f"author_{stage}" for stage in
                ("mockdata", "mockup", "flow", "po", "ba", "itpo", "test_design"))
CEILING = 160_000


def _override(path: Path, steps: dict[str, Any]) -> Path:
    path.write_text(json.dumps({"steps": steps}), encoding="utf-8")
    return path


@pytest.mark.parametrize("step", AUTHORS)
def test_every_authoring_step_ships_a_revision_allowance_below_the_ceiling(step):
    # covers: DK-900d-3
    # covers: DK-900b-2
    # angle: criterion
    first = settings.load_step_settings(step)
    again = settings.load_step_settings(step, revising=True)

    assert first.allowance_tokens < again.allowance_tokens <= CEILING
    assert (again.provider, again.model_tier) == (first.provider, first.model_tier)


@pytest.mark.parametrize("step", ["triage", "review", "implement"])
def test_a_step_that_does_not_revise_has_one_allowance(step):
    # covers: DK-900b-2
    # angle: boundary
    assert settings.load_step_settings(step, revising=True) == settings.load_step_settings(step)


def test_an_allowance_of_the_persons_own_file_holds_for_revisions_too(tmp_path):
    # covers: DK-900b-2
    # angle: boundary
    own = _override(tmp_path / "own.json", {"author_po": {"allowance_tokens": 7}})

    assert settings.load_step_settings("author_po", own, revising=True).allowance_tokens == 7


def test_a_revision_allowance_over_the_ceiling_is_refused(tmp_path):
    # covers: DK-900b-2
    # angle: failure
    own = _override(tmp_path / "own.json",
                    {"author_po": {"revision_allowance_tokens": CEILING + 1}})

    with pytest.raises(settings.ModelStepSettingsError):
        settings.load_step_settings("author_po", own, revising=True)


def test_the_revising_step_of_a_run_uses_the_revision_allowance(project, monkeypatch):
    # covers: DK-900d-3
    # angle: criterion
    outcome = _at_gate(project, monkeypatch, "po")
    found = json.loads(project.settings.read_text(encoding="utf-8"))
    found["steps"] = {"author_po": {"allowance_tokens": 1,
                                    "revision_allowance_tokens": CEILING}}
    project.settings.write_text(json.dumps(found), encoding="utf-8")

    again = _hand_back(project, outcome, "edit")

    assert again.status == "waiting_human", project.record().failure
    assert again.gate.stage == "po"


def test_raising_the_allowance_above_the_revision_allowance_takes_effect(tmp_path):
    # covers: DK-900b-2
    # angle: failure
    """The stop tells the person to raise allowance_tokens; that must lift a revision too."""
    own = _override(tmp_path / "own.json", {"author_po": {
        "allowance_tokens": CEILING + 1, "revision_allowance_tokens": CEILING}})

    again = settings.load_step_settings("author_po", own, revising=True)

    assert again.allowance_tokens == CEILING + 1
