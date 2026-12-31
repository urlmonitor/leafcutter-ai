"""DK-900b-2-ii: a planning run applies the sizes of its steps as a build does."""

from __future__ import annotations

import json

import pytest

from tests.kernel import model_size_support as size
from tests.kernel.integration.planning_run import _support as support

pytestmark = pytest.mark.shared_layout_reader


@pytest.mark.parametrize("step", ["triage", "author_ba"])
def test_planning_step_call_carries_its_size(project, monkeypatch, step):
    # covers: DK-900b-2-ii
    # angle: reachability
    """triage is authored by the planning family, author_ba by the business-analyst family."""
    support.scenario(project, monkeypatch)
    fake = size.FakeClaude(monkeypatch)
    project.settings.write_text(json.dumps({
        "default": {"provider": "scripted", "model_tier": "tier-under-test"},
        "steps": {step: {"provider": "claude", "model_tier": "smart"}}}), encoding="utf-8")

    outcome = support.start(project)
    while outcome.status == "waiting_human" and not fake.argvs:
        outcome = support.answer(project, outcome)

    assert fake.argvs, (outcome.status, project.record().failure)
    argv = fake.argvs[0]
    assert (size.flag(argv, "--model"), size.flag(argv, "--effort")) == ("opus", "medium")
    (stored,) = [run for run in project.steps() if run.node_id == step]
    assert size.served(stored).get("requested") == size.requested("smart", "opus")


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-28 [test-writer]: Red-first planning-route test. (#DK-900b-2-ii)
# ====================================================================
