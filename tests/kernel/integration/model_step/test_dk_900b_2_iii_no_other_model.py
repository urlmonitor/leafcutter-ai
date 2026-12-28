"""
MODULE: tests.kernel.integration.model_step.test_dk_900b_2_iii_no_other_model
GOAL: Red-first tests of DK-900b-2-iii: a model step whose model cannot be used stops and says
    so; no other model steps in unnoticed.
BUSINESS CONTEXT: Only forwarding a size is not enough: the CLI can switch models by itself.
ARCHITECTURE: Offline; only the claude process is replaced (tests.kernel.model_size_support).
    Refusal and restart are shown on the build-run project; planning's are in planning_run.
"""

from __future__ import annotations

import json

import pytest

from kernel.graphs.model_step import load_step_settings
from kernel.persistence.run_store import FileRunStore
from kernel.standalone_agent.errors import StandaloneAgentError
from tests.kernel import model_size_support as size
from tests.kernel import run_usage_support as sup
from tests.kernel.integration.build_run import _support as build_run
from tests.kernel.integration.build_run._support import install, project  # noqa: F401
from unit_tests.standalone_agent.conftest import deployed  # noqa: F401  (fixture)

pytestmark = pytest.mark.shared_layout_reader

STEP = "prepare_wrong_versions"
STANDARD = {STEP: "standard"}


def _build_settings(made, **sizes):
    """Every step of the build offline, the named ones on claude with the given size."""
    made.settings.write_text(json.dumps({
        "default": {"provider": "scripted", "model_tier": "tier-under-test"},
        "steps": {step: {"provider": "claude", "model_tier": tier}
                  for step, tier in sizes.items()}}), encoding="utf-8")


def _stopped(tmp_path, install_root, override):
    """Run the step expecting a refusal; return the store and what it raised."""
    store = sup.new_run(FileRunStore(tmp_path / "root"), sup.BUILD)
    with pytest.raises(StandaloneAgentError) as stopped:
        size.live_step(tmp_path, install_root, store, STEP, override)
    return store, stopped.value


def _published(tmp_path):
    results = tmp_path / STEP / f"consumer for {sup.build.CODER}" / "results"
    return [path for path in results.rglob("*") if path.is_file()]


def test_build_start_with_an_unknown_size_is_refused_before_any_call(
        project, tmp_path, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-iii
    # angle: criterion
    build_run.scenario(project, monkeypatch)
    fake = size.FakeClaude(monkeypatch)
    _build_settings(project, prepare_wrong_versions="medium")

    outcome = build_run.start(project)

    failure = project.record().failure
    assert outcome.status == "failed", outcome.status
    assert failure.code == "model_settings_unreadable"
    for part in (STEP, "medium", "claude", "fast", "standard", "smart"):
        assert part in failure.remedy
    assert fake.argvs == [] and project.calls == []
    assert [step for step in project.steps() if step.model_called] == []
    # The stand-in asks for no model; codex keeps its own refusal for a later point.
    for provider in ("scripted", "codex"):
        other = size.settings_file(tmp_path, {STEP: "medium"}, provider=provider, name=provider)
        assert load_step_settings(STEP, other).model_tier == "medium"


@pytest.mark.parametrize("exit_code", [1, 0], ids=["exit-1", "exit-0-is-error"])
def test_refused_model_stops_the_step_with_size_model_and_claudes_reason(
        project, monkeypatch, exit_code):  # noqa: F811
    # covers: DK-900b-2-iii
    # angle: failure
    build_run.scenario(project, monkeypatch)
    fake = size.FakeClaude(
        monkeypatch, error=size.REASON + " " + "x" * 2000, exit_code=exit_code)
    _build_settings(project, write_failing_tests="standard")

    outcome = build_run.start(project)

    failure = project.record().failure
    assert outcome.status == "failed"
    assert (failure.code, failure.restartable) == ("provider_unavailable", True)
    for part in ("standard", "sonnet", "It may not exist"):
        assert part in failure.remedy
    assert "x" * 301 not in failure.remedy, "Claude's reason is cut at 300 characters"
    assert len(fake.argvs) == 1
    (step,) = [step for step in project.steps() if step.model_called]
    assert (step.node_id, step.outcome) == ("write_failing_tests", "failed")
    assert size.served(step).get("requested") == size.requested("standard", "sonnet")
    assert (step.usage[0].input_tokens, step.usage[0].output_tokens) == (None, None)


@pytest.mark.parametrize(("environment", "model", "answering", "auxiliary"), [
    (None, None, size.OPUS, None),
    (None, None, size.OPUS, size.SONNET),
    ("team-prod", None, size.SONNET, None),
    (None, size.SONNET, "claude-sonnet-5-6", None),
], ids=["other-model", "asked-one-on-the-side", "not-the-custom-name", "other-full-name"])
def test_answer_of_another_model_is_refused_and_its_usage_kept(
        project, tmp_path, deployed, monkeypatch,  # noqa: F811
        environment, model, answering, auxiliary):
    # covers: DK-900b-2-iii
    # angle: discrimination
    fake = size.FakeClaude(monkeypatch, answering=answering, auxiliary=auxiliary)
    if environment:
        monkeypatch.setenv("ANTHROPIC_DEFAULT_SONNET_MODEL", environment)
    models = {"claude": {"standard": {"model": model, "effort": "medium"}}} if model else None
    asked = model or "sonnet"

    store, stopped = _stopped(
        tmp_path, deployed, size.settings_file(tmp_path, STANDARD, models=models))

    assert asked in str(stopped) and answering in str(stopped)
    assert _published(tmp_path) == []
    assert len(fake.argvs) == 1
    (step,) = store.read_step_runs(sup.BUILD)
    assert (step.outcome, step.model_called) == ("failed", True)
    assert step.usage[0].model_id == answering
    assert step.usage[0].output_tokens >= 7400
    assert size.served(step).get("requested") == size.requested("standard", asked)

    # The same answer in a build run stops it restartably.
    build_run.scenario(project, monkeypatch)
    _build_settings(project, write_failing_tests="standard")
    if models:
        data = json.loads(project.settings.read_text(encoding="utf-8"))
        project.settings.write_text(json.dumps({**data, "models": models}), encoding="utf-8")

    outcome = build_run.start(project)

    failure = project.record().failure
    assert outcome.status == "failed"
    assert (failure.code, failure.restartable) == ("provider_unavailable", True)
    assert asked in failure.remedy and answering in failure.remedy


@pytest.mark.parametrize(("environment", "model", "answering", "auxiliary"), [
    (None, None, size.SONNET, size.HAIKU),
    ("team-prod", None, "team-prod", size.HAIKU),
    ("team-prod[1m]", None, "team-prod", None),
    (None, size.SONNET, size.SONNET + "-20261201", None),
], ids=["extra-haiku-call", "custom-name", "custom-name-1m", "full-name"])
def test_custom_deployment_name_and_the_extra_haiku_call_are_accepted(
        tmp_path, deployed, monkeypatch,  # noqa: F811
        environment, model, answering, auxiliary):
    # covers: DK-900b-2-iii
    # angle: boundary
    fake = size.FakeClaude(monkeypatch, answering=answering, auxiliary=auxiliary)
    if environment:
        monkeypatch.setenv("ANTHROPIC_DEFAULT_SONNET_MODEL", environment)
    models = {"claude": {"standard": {"model": model, "effort": "medium"}}} if model else None
    store = sup.new_run(FileRunStore(tmp_path / "root"), sup.BUILD)

    step = size.live_step(tmp_path, deployed, store, STEP,
                          size.settings_file(tmp_path, STANDARD, models=models))

    assert step.outcome == "completed"
    assert size.flag(fake.argvs[0], "--model") == (model or "sonnet")


def test_claude_is_started_without_any_way_to_switch_models(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-iii
    # angle: criterion
    fake = size.FakeClaude(monkeypatch, error=size.REASON, exit_code=1)
    monkeypatch.setenv("CLAUDE_CODE_DISABLE_MODEL_ACCESS_FALLBACK", "0")
    monkeypatch.delenv("CLAUDE_CODE_DISABLE_REFUSAL_FALLBACK", raising=False)

    _stopped(tmp_path, deployed, size.settings_file(tmp_path, STANDARD))

    (env,), (argv,) = fake.environments, fake.argvs  # one start: nothing is tried again
    assert env.get("CLAUDE_CODE_DISABLE_MODEL_ACCESS_FALLBACK") == "1"
    assert env.get("CLAUDE_CODE_DISABLE_REFUSAL_FALLBACK") == "1"
    assert "--fallback-model" not in argv
    assert size.flag(argv, "--model") == "sonnet"


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-28 [test-writer]: Red-first tests of no other model stepping in. (#DK-900b-2-iii)
# ====================================================================
