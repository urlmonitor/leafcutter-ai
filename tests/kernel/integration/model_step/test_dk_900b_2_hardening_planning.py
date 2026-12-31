"""
MODULE: tests.kernel.integration.model_step.test_dk_900b_2_hardening_planning
GOAL: Regression test: a planning run waiting at a gate whose later step got an unknown size
    stops with the settings refusal, not as a crash.
BUSINESS CONTEXT: DK-900b-2-iii.
ARCHITECTURE: Offline. It lies here, not in planning_run, which holds its 15 files.
"""

from __future__ import annotations

import json

import pytest

from tests.kernel import model_size_support as size
from tests.kernel.integration.planning_run import _support as support
from tests.kernel.integration.planning_run._support import install, project  # noqa: F401

pytestmark = pytest.mark.shared_layout_reader


def test_waiting_planning_run_with_a_size_changed_to_unknown_is_refused(
        project, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-iii
    support.scenario(project, monkeypatch)
    fake = size.FakeClaude(monkeypatch)
    project.settings.write_text(json.dumps(
        {"default": {"provider": "scripted", "model_tier": "tier-under-test"}}), encoding="utf-8")
    outcome = support.start(project)
    assert outcome.status == "waiting_human", (outcome.status, project.record().failure)
    project.settings.write_text(json.dumps(
        {"default": {"provider": "claude", "model_tier": "medium"}}), encoding="utf-8")

    for _ in range(3):
        if outcome.status != "waiting_human":
            break
        outcome = support.answer(project, outcome)

    failure = project.record().failure
    assert outcome.status == "failed", outcome.status
    assert (failure.code, failure.restartable) == ("model_settings_unreadable", True)
    assert failure.node.startswith("author_") and "medium" in failure.remedy
    assert fake.argvs == []


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-28 [python-coder]: Regression test of the review finding. (#DK-900b-2-iii)
# ====================================================================
