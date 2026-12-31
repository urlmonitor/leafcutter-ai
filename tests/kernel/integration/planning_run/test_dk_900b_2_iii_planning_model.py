"""DK-900b-2-iii: a planning run refuses an unusable model as a build does."""

from __future__ import annotations

import json

import pytest

from kernel.observability import run_usage
from tests.kernel import model_size_support as size
from tests.kernel.integration.planning_run import _support as support

pytestmark = pytest.mark.shared_layout_reader


def _on_claude(project, step, tier):
    """Every step offline except ``step``, which runs on claude with the given size."""
    project.settings.write_text(json.dumps({
        "default": {"provider": "scripted", "model_tier": "tier-under-test"},
        "steps": {step: {"provider": "claude", "model_tier": tier}}}), encoding="utf-8")


def test_planning_run_with_an_unknown_size_of_a_late_step_stops_before_triage(
        project, monkeypatch):
    # covers: DK-900b-2-iii
    # angle: reachability
    support.scenario(project, monkeypatch)
    fake = size.FakeClaude(monkeypatch)
    _on_claude(project, "author_test_design", "medium")

    outcome = support.start(project)

    assert outcome.status == "failed", outcome.status
    failure = project.record().failure
    assert failure.code == "model_settings_unreadable"
    for part in ("author_test_design", "medium", "claude", "fast", "standard", "smart"):
        assert part in failure.remedy
    assert fake.argvs == [] and project.calls == [] and project.model_steps() == []


def test_planning_step_refuses_the_answer_of_another_model(project, monkeypatch):
    # covers: DK-900b-2-iii
    # angle: seam
    support.scenario(project, monkeypatch)
    fake = size.FakeClaude(monkeypatch, answering=size.OPUS)
    _on_claude(project, "triage", "standard")

    outcome = support.start(project)

    assert outcome.status == "failed", outcome.status
    failure = project.record().failure
    assert (failure.node, failure.code, failure.restartable) == (
        "triage", "provider_unavailable", True)
    assert "sonnet" in failure.remedy and size.OPUS in failure.remedy
    assert len(fake.argvs) == 1 and project.roles() == ["ac-triage"]
    (record,) = run_usage.read_records(project.store(), support.RUN_ID)
    assert (record["model_id"], record["output_tokens"]) == (size.OPUS, 7400)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-28 [test-writer]: Red-first planning-route tests. (#DK-900b-2-iii)
# ====================================================================
