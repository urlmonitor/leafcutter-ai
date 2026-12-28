"""
MODULE: tests.kernel.integration.model_step.test_dk_900b_2_hardening
GOAL: Regression tests of the review findings on the model size per step: silent remaps, a
    longer version number, unknown model and provider words, and a settings change under a
    run that is continued.
BUSINESS CONTEXT: DK-900b-2-ii, -iii.
ARCHITECTURE: Offline; only the claude process is replaced (tests.kernel.model_size_support).
"""

from __future__ import annotations

import json

import pytest

from kernel.graphs.model_step import load_step_settings
from kernel.graphs.model_step_settings import ModelStepSettingsError
from kernel.persistence.run_store import FileRunStore
from kernel.standalone_agent.errors import ProviderUnavailableError
from tests.kernel import model_size_support as size
from tests.kernel import run_usage_support as sup
from tests.kernel.integration.build_run import _support as build_run
from tests.kernel.integration.build_run._support import install, project  # noqa: F401
from unit_tests.standalone_agent.conftest import deployed  # noqa: F401  (fixture)

STEP = "prepare_wrong_versions"


def _override(folder, model, name="sizes"):
    return size.settings_file(
        folder, {STEP: "standard"}, name=name,
        models={"claude": {"standard": {"model": model, "effort": "medium"}}})


def _run(folder, install_root, override):
    store = sup.new_run(FileRunStore(folder / "root"), sup.BUILD)
    return size.live_step(folder, install_root, store, STEP, override)


def test_claude_is_told_not_to_remap_retired_model_names(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-iii
    fake = size.FakeClaude(monkeypatch)

    _run(tmp_path, deployed, size.settings_file(tmp_path, {STEP: "standard"}))

    assert fake.environments[0].get("CLAUDE_CODE_DISABLE_LEGACY_MODEL_REMAP") == "1"


@pytest.mark.parametrize(("asked", "answering"), [
    ("claude-opus-4", "claude-opus-4-8"),
    ("claude-sonnet-5", "claude-sonnet-5-5"),
], ids=["opus-4-8", "sonnet-5-5"])
def test_a_longer_version_number_is_another_model(
        tmp_path, deployed, monkeypatch, asked, answering):  # noqa: F811
    # covers: DK-900b-2-iii
    size.FakeClaude(monkeypatch, answering=answering)

    with pytest.raises(ProviderUnavailableError, match=answering):
        _run(tmp_path, deployed, _override(tmp_path, asked))


@pytest.mark.parametrize(("asked", "answering"), [
    ("claude-opus-4", "claude-opus-4-20250514"),
    ("claude-haiku-4-5", "claude-haiku-4-5"),
], ids=["date-suffix", "itself"])
def test_a_full_name_matches_itself_and_its_dated_form(
        tmp_path, deployed, monkeypatch, asked, answering):  # noqa: F811
    # covers: DK-900b-2-iii
    size.FakeClaude(monkeypatch, answering=answering)

    step = _run(tmp_path, deployed, _override(tmp_path, asked))

    assert step.outcome == "completed"


@pytest.mark.parametrize("word", ["Sonnet", "best", "opusplan", "gpt-6-luna"])
def test_a_word_that_names_no_model_is_refused_when_loaded(tmp_path, monkeypatch, word):
    # covers: DK-900b-2-iii
    monkeypatch.delenv("ANTHROPIC_DEFAULT_SONNET_MODEL", raising=False)

    with pytest.raises(ModelStepSettingsError) as refused:
        load_step_settings(STEP, _override(tmp_path, word))

    for part in (word, "fable", "opus", "sonnet", "haiku", "claude-"):
        assert part in str(refused.value)


def test_aliases_full_names_and_mapped_names_load(tmp_path, monkeypatch):
    # covers: DK-900b-2-iii
    monkeypatch.setenv("ANTHROPIC_DEFAULT_SONNET_MODEL", "team-prod[1m]")

    for number, model in enumerate(
            ("fable", "sonnet[1m]", "claude-opus-4-0", "claude-haiku-4-5[1m]", "team-prod")):
        asked = load_step_settings(STEP, _override(tmp_path, model, str(number))).requested
        assert asked.model == model


def test_a_mistyped_provider_key_is_refused(tmp_path):
    # covers: DK-900b-2-iii
    override = size.settings_file(
        tmp_path, {STEP: "standard"}, models={"Claude": {"standard": {"model": "opus"}}})

    with pytest.raises(ModelStepSettingsError) as refused:
        load_step_settings(STEP, override)

    for part in ("Claude", "'claude'", "'codex'", "'scripted'"):
        assert part in str(refused.value)


@pytest.mark.shared_layout_reader
def test_build_run_continued_with_an_unknown_size_is_refused_restartably(
        project, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-iii
    build_run.scenario(project, monkeypatch)
    fake = size.FakeClaude(monkeypatch, error=size.REASON, exit_code=1)
    settings = {"default": {"provider": "scripted", "model_tier": "tier-under-test"},
                "steps": {"write_failing_tests": {"provider": "claude", "model_tier": "standard"}}}
    project.settings.write_text(json.dumps(settings), encoding="utf-8")
    assert build_run.start(project).status == "failed"
    settings["steps"]["write_failing_tests"]["model_tier"] = "medium"
    project.settings.write_text(json.dumps(settings), encoding="utf-8")

    outcome = build_run.graph().continue_build_run(
        build_run.RUN_ID, install_root=project.install)

    failure = project.record().failure
    assert outcome.status == "failed"
    assert (failure.node, failure.code, failure.restartable) == (
        "write_failing_tests", "model_settings_unreadable", True)
    assert "medium" in failure.remedy
    assert len(fake.argvs) == 1


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-28 [python-coder]: Regression tests of the review findings. (#DK-900b-2-ii) (#DK-900b-2-iii)
# ====================================================================
