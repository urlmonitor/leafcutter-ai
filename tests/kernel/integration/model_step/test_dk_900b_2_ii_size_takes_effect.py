"""
MODULE: tests.kernel.integration.model_step.test_dk_900b_2_ii_size_takes_effect
GOAL: Red-first tests of DK-900b-2-ii: each model step runs on the model size set for it, and
    the run shows the size asked for next to the model that answered.
BUSINESS CONTEXT: The size was recorded and never applied: every step ran on the account's
    default model.
ARCHITECTURE: Offline; only the claude process is replaced (tests.kernel.model_size_support).
"""

from __future__ import annotations

import json
import os

from kernel.graphs.build_run import preflight as build_preflight
from kernel.graphs.model_step import load_step_settings
from kernel.graphs.model_step_settings import DEFAULTS_FILE
from kernel.graphs.planning import routing
from kernel.persistence.base import StepRun
from kernel.persistence.run_store import FileRunStore
from kernel.standalone_agent.ba import claude_host
from tests.kernel import model_size_support as size
from tests.kernel import run_usage_support as sup
from unit_tests.standalone_agent.conftest import deployed  # noqa: F401  (fixture)

SIZES = {"implement": "smart", "prepare_wrong_versions": "standard"}
ASKED = ("requested_tier", "requested_model", "requested_effort")


def _store(tmp_path):
    return sup.new_run(FileRunStore(tmp_path / "root"), sup.BUILD)


def _asked(fake, index):
    argv = fake.argvs[index]
    return size.flag(argv, "--model"), size.flag(argv, "--effort")


def _both_steps(folder, install_root, fake, override):
    """Run the two steps of the AC; return what their two calls asked for."""
    store, first = _store(folder), len(fake.argvs)
    size.live_step(folder, install_root, store, "implement", override)
    size.live_step(folder, install_root, store, "prepare_wrong_versions", override)
    return [_asked(fake, first), _asked(fake, first + 1)]


def test_each_steps_call_asks_for_the_model_and_effort_of_its_size(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-ii
    # angle: discrimination
    fake = size.FakeClaude(monkeypatch)

    shipped = _both_steps(tmp_path / "a", deployed, fake,
                          size.settings_file(tmp_path, SIZES))
    assert shipped == [("opus", "medium"), ("sonnet", "medium")]

    # One replaced size: effort follows the table, and the other shipped size stays.
    replaced = size.settings_file(
        tmp_path, SIZES, models={"claude": {"smart": {"model": "fable", "effort": "high"}}},
        name="replaced")
    assert _both_steps(tmp_path / "b", deployed, fake, replaced) == [
        ("fable", "high"), ("sonnet", "medium")]


def test_effort_level_of_the_parent_environment_does_not_reach_the_process(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-ii
    # angle: boundary
    fake = size.FakeClaude(monkeypatch)
    monkeypatch.setenv("CLAUDE_CODE_EFFORT_LEVEL", "low")
    monkeypatch.setenv("LEAFCUTTER_KEPT_MARKER", "kept")

    size.live_step(tmp_path, deployed, _store(tmp_path), "implement",
                   size.settings_file(tmp_path, SIZES))

    (env,) = fake.environments
    assert "CLAUDE_CODE_EFFORT_LEVEL" not in env
    assert env["LEAFCUTTER_KEPT_MARKER"] == "kept", "a copy of the environment, not a new one"
    assert _asked(fake, 0) == ("opus", "medium")
    assert os.environ["CLAUDE_CODE_EFFORT_LEVEL"] == "low", "the kernel's own stays"

    # Without a requested size (`leafcutter agent run`) the call stays as it was.
    claude_host.run_claude("role", "evidence", seconds=30, tokens=100_000)
    assert _asked(fake, 1) == (None, None)
    assert fake.environments[1]["CLAUDE_CODE_EFFORT_LEVEL"] == "low"


def test_record_shows_requested_size_model_and_effort_beside_the_answering_model(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-ii
    # angle: seam
    store = _store(tmp_path)
    during = []
    size.FakeClaude(monkeypatch, during=lambda: during.append(
        size.served(store.read_step_runs(sup.BUILD)[-1]).get("requested")))

    size.live_step(tmp_path, deployed, store, "prepare_wrong_versions",
                   size.settings_file(tmp_path, SIZES))

    asked = size.requested("standard", "sonnet")
    assert during == [asked], "a call that never returns still shows what was asked for"
    again = FileRunStore(tmp_path / "root")
    (step,) = again.read_step_runs(sup.BUILD)
    assert size.served(step).get("requested") == asked
    assert step.usage[0].model_id == size.SONNET
    (row,) = sup.shown(again, sup.BUILD)["steps"]
    for shown in (row, sup.records(again, sup.BUILD)[0]):
        assert [shown.get(name) for name in (*ASKED, "model_id")] == [
            "standard", "sonnet", "medium", size.SONNET]


def test_step_record_without_a_request_loads_and_dumps_unchanged(tmp_path):
    # covers: DK-900b-2-ii
    # angle: boundary
    old = {
        "id": "inv-1", "node_id": "implement", "node_kind": "model", "model_called": True,
        "context_tokens": 5, "state_keys_read": [], "outcome": "completed", "attempt": 1,
        "seq": 0, "usage": [sup.usage_of(1, 2, 3, 4).model_dump(mode="json")],
        "served": {"agent": "python-coder", "provider": "claude", "usage_kind": "live",
                   "source": "provider-response", "unknown_reason": None}}
    loaded = StepRun.model_validate(old)
    assert loaded.model_dump(mode="json") == old

    store = _store(tmp_path)
    store.append_step_run(sup.BUILD, loaded)
    (record,) = sup.records(store, sup.BUILD)

    assert {name: record.get(name, "absent") for name in ASKED} == dict.fromkeys(ASKED)


def test_reply_without_a_model_leaves_the_answering_model_unknown(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-ii
    # angle: discrimination
    size.FakeClaude(monkeypatch, answering=None)
    store = _store(tmp_path)

    step = size.live_step(tmp_path, deployed, store, "prepare_wrong_versions",
                          size.settings_file(tmp_path, SIZES))

    assert step.outcome == "completed"
    assert size.served(step).get("requested") == size.requested("standard", "sonnet")
    assert step.usage[0].model_id is None
    record = sup.records(store, sup.BUILD)[0]
    assert (record["model_id"], record.get("requested_model")) == (None, "sonnet")


def test_offline_stand_in_requests_and_records_no_model(
        tmp_path, deployed):  # noqa: F811
    # covers: DK-900b-2-ii
    # angle: criterion
    override = size.settings_file(
        tmp_path, {"implement": "any-size-word"}, provider="scripted")
    store = _store(tmp_path)

    step = size.live_step(tmp_path, deployed, store, "implement", override)

    assert load_step_settings("implement", override).requested is None
    (stored,) = FileRunStore(tmp_path / "root").read_step_runs(sup.BUILD)
    assert step.outcome == "completed"
    assert "requested" not in size.served(stored)
    assert sup.shown(store, sup.BUILD)["steps"][0].get("requested_model") is None


def test_every_shipped_model_step_asks_for_the_size_standard(tmp_path):
    # covers: DK-900b-2-ii
    # angle: real_artifact
    shipped = json.loads(DEFAULTS_FILE.read_text(encoding="utf-8"))
    steps = {*shipped["steps"], *build_preflight._STEPS, "triage", "classify",
             *(f"author_{stage}" for stage in routing.STAGES), "a_step_without_an_entry"}

    found = {step: getattr(load_step_settings(step), "requested", None) for step in steps}

    assert {step: asked and (asked.tier, asked.model, asked.effort)
            for step, asked in found.items()} == dict.fromkeys(
                steps, ("standard", "sonnet", "medium"))
    for tier, model in (("fast", "haiku"), ("smart", "opus")):
        override = size.settings_file(tmp_path, {"implement": tier}, name=tier)
        asked = load_step_settings("implement", override).requested
        assert (asked.tier, asked.model, asked.effort) == (tier, model, "medium")


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-28 [test-writer]: Red-first tests of the size taking effect. (#DK-900b-2-ii)
# ====================================================================
