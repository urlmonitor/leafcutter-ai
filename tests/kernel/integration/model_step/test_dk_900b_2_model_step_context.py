"""
MODULE: tests.kernel.integration.model_step.test_dk_900b_2_model_step_context
GOAL: Red-first tests of DK-900b-2: each model step starts fresh from named keys of the recorded
    run state, within its allowance.
BUSINESS CONTEXT: An earlier step's conversation must never grow a later step's starting context.
ARCHITECTURE: Offline. The names the tests fix are listed in tests.kernel.model_step_support.
"""

from __future__ import annotations

import importlib
import json
import logging
import os
import subprocess
import sys

import jsonschema
import pytest

from kernel.contracts.capability import Usage
from kernel.contracts.enums import RunStatus
from kernel.persistence.base import RunRecord
from kernel.standalone_agent.ba import claude_host
from tests.kernel.model_step_support import (
    CONVERSATION,
    IMPLEMENT_KEYS,
    ROOT,
    RUN_ID,
    STATE,
    WRITE_TESTS_KEYS,
    ProviderSpy,
    config_file,
    make_store,
    marks,
    recorded_count,
    run_step,
)


def test_implement_context_is_built_only_from_named_recorded_state_keys(tmp_path, monkeypatch):
    # covers: DK-900b-2
    # angle: criterion
    model_step = importlib.import_module("kernel.graphs.model_step")
    spy = ProviderSpy().install(monkeypatch)

    (tmp_path / "a").mkdir()
    result = run_step(tmp_path / "a")

    wanted, forbidden = marks(IMPLEMENT_KEYS)
    sent = json.dumps(spy.calls[0]["assignment"])
    assert {mark for mark in wanted if mark in result.context} == wanted
    assert [mark for mark in sorted(forbidden) if mark in sent + result.context] == []
    assert list(result.state_keys_read) == list(IMPLEMENT_KEYS)
    assert spy.calls[0]["assignment"]["goal"] == result.context

    # Keys the step does not name cannot change one byte of what is sent.
    changed = {**STATE, "messages": ["other"] * 50, "new_key": CONVERSATION}
    (tmp_path / "b").mkdir()
    assert run_step(tmp_path / "b", state=changed).context == result.context

    # A named key the run has not recorded refuses the step; it never starts half-informed.
    partial = {key: value for key, value in STATE.items() if key != "red_gate_report"}
    (tmp_path / "c").mkdir()
    with pytest.raises(model_step.MissingStateKey, match="red_gate_report"):
        run_step(tmp_path / "c", state=partial)
    assert len(spy.calls) == 2


def test_implement_context_measures_37800_tokens_equal_to_provider_counts(
        tmp_path, monkeypatch, caplog):
    # covers: DK-900b-2
    # angle: criterion
    model_step = importlib.import_module("kernel.graphs.model_step")
    assert model_step.load_step_settings("a_step_without_an_entry").allowance_tokens == 40_000
    ProviderSpy(7_100, 18_300, 12_400).install(monkeypatch)
    (tmp_path / "a").mkdir()

    with recorded_count(37_500):
        result = run_step(tmp_path / "a")

    assert (result.new_input_tokens, result.cache_write_tokens, result.cache_read_tokens) == (
        7_100, 18_300, 12_400)
    assert result.context_tokens == 7_100 + 18_300 + 12_400 == 37_800
    assert result.context_budget_tokens == 40_000
    assert (result.precall_tokens, result.precall_provenance) == (37_500, "recorded")
    assert result.over_allowance is False

    # The provider's figure is recorded even over the allowance: warned and flagged.
    ProviderSpy(41_000).install(monkeypatch)
    (tmp_path / "b").mkdir()
    with recorded_count(30_000), caplog.at_level(logging.WARNING):
        over = run_step(tmp_path / "b")
    assert (over.precall_tokens, over.context_tokens, over.over_allowance) == (30_000, 41_000, True)
    assert any(r.levelno == logging.WARNING and "41000" in r.getMessage().replace(",", "")
               for r in caplog.records)

    # Claude has no exact count before the call: a local estimate plus the configured overhead,
    # labelled estimated, with no process started. The formula itself is not pinned.
    ProviderSpy().install(monkeypatch)
    estimates = {}
    for overhead in (0, 1_000):
        folder = tmp_path / f"claude{overhead}"
        folder.mkdir()
        config = config_file(folder, provider="claude", overhead=overhead)
        with monkeypatch.context() as patch:
            patch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("process started"))
            with recorded_count(1):
                estimated = run_step(folder, config=config)
        assert estimated.precall_provenance == f"estimated (bytes/2 + {overhead} overhead)"
        estimates[overhead] = estimated.precall_tokens
    assert estimates[0] > 1
    assert estimates[1_000] - estimates[0] == 1_000

    # The live provider reports the three parts, so the recorded figure can be checked.
    envelope = {
        "type": "result", "subtype": "success", "is_error": False, "num_turns": 1, "result": "ok",
        "total_cost_usd": 0.1, "usage": {
            "input_tokens": 7_100, "cache_creation_input_tokens": 18_300,
            "cache_read_input_tokens": 12_400, "output_tokens": 900}}
    monkeypatch.setattr(claude_host, "find_claude", lambda: "claude")
    monkeypatch.setattr(claude_host.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(
        a, 0, stdout=json.dumps(envelope), stderr=""))
    _, usage = claude_host.run_claude("role", "evidence", seconds=30, tokens=100_000)
    assert usage.model_dump()["cache_write_tokens"] == 18_300
    assert usage.model_dump()["cache_read_tokens"] == 12_400
    assert usage.input_tokens == 37_800


def test_write_tests_context_uses_its_own_sources_and_measures_21000_tokens(tmp_path, monkeypatch):
    # covers: DK-900b-2
    # angle: criterion
    spy = ProviderSpy(4_000, 11_000, 6_000).install(monkeypatch)

    with recorded_count(20_900):
        result = run_step(tmp_path, "write_failing_tests")

    wanted, forbidden = marks(WRITE_TESTS_KEYS)
    assert {mark for mark in wanted if mark in result.context} == wanted
    assert [mark for mark in sorted(forbidden) if mark in result.context] == []
    assert list(result.state_keys_read) == list(WRITE_TESTS_KEYS)
    assert (result.step_id, result.role) == ("write_failing_tests", "test-writer")
    assert (result.context_tokens, result.context_budget_tokens) == (21_000, 40_000)
    assert len(spy.calls) == 1


_TWO_STEPS = """
import json, sys
from pathlib import Path
from kernel.standalone_agent import graph_node
from tests.kernel import model_step_support as s

folder = Path(sys.argv[1])
spy = graph_node.run_assignment = s.ProviderSpy()
results = []
for step in ("write_failing_tests", "implement"):
    (folder / step).mkdir()
    results.append(s.run_step(folder / step, step))
print(json.dumps({
    "sent": [c["assignment"] for c in spy.calls],
    "providers": [c["provider"] for c in spy.calls],
    "made": spy.invocations,
    "returned": [r.invocation.id for r in results],
    "contexts": [r.context for r in results],
    "tiers": [r.model_tier for r in results],
}))
"""


def test_model_step_starts_a_fresh_provider_process_through_the_graph_node_seam(tmp_path):
    # covers: DK-900b-2
    # angle: reachability
    done = subprocess.run(
        [sys.executable, "-c", _TWO_STEPS, str(tmp_path)], cwd=ROOT, capture_output=True,
        encoding="utf-8", errors="replace", timeout=300, check=False,
        env={**os.environ, "PYTHONPATH": str(ROOT)},
    )
    assert done.returncode == 0, done.stderr[-3000:]
    answer = json.loads(done.stdout.splitlines()[-1])

    assert [sent["role"] for sent in answer["sent"]] == ["test-writer", "python-coder"]
    assert [sent["goal"] for sent in answer["sent"]] == answer["contexts"]
    assert answer["providers"] == ["scripted", "scripted"]
    assert answer["tiers"] == ["tier-under-test", "tier-under-test"]
    assert answer["returned"] == answer["made"] and len(set(answer["made"])) == 2
    assert "CONVERSATION-MARK" not in json.dumps(answer["sent"])
    assert "FLOW-MARK" not in answer["sent"][1]["goal"]
    # What the step builds is what the real runner admits.
    schema = json.loads((ROOT / "docs/product-truth/schemas/"
                         "standalone-build-assignment.schema.json").read_text(encoding="utf-8"))
    for sent in answer["sent"]:
        jsonschema.validate(sent, schema)


def test_a_steps_own_settings_win_over_the_default_of_the_same_file(tmp_path):
    # covers: DK-900b-2
    # angle: discrimination
    model_step = importlib.import_module("kernel.graphs.model_step")
    override = tmp_path / "model_steps.json"
    override.write_text(json.dumps({
        "default": {"allowance_tokens": 30_000, "model_tier": "fast"},
        "steps": {"implement": {"allowance_tokens": 50_000, "provider": "scripted"}},
    }), encoding="utf-8")

    named = model_step.load_step_settings("implement", override)
    other = model_step.load_step_settings("write_failing_tests", override)

    assert (named.allowance_tokens, named.provider, named.model_tier) == (50_000, "scripted", "fast")
    assert (other.allowance_tokens, other.model_tier) == (30_000, "fast")
    assert other.provider == model_step.load_step_settings("write_failing_tests").provider

    # A mistyped key must not silently leave the default in force.
    override.write_text('{"default": {"allowance_token": 50000}}', encoding="utf-8")
    with pytest.raises(ValueError, match="allowance_token"):
        model_step.load_step_settings("implement", override)


def test_a_cancelled_run_starts_no_model_step(tmp_path, monkeypatch):
    # covers: DK-900b-2
    # angle: discrimination
    model_step = importlib.import_module("kernel.graphs.model_step")
    spy = ProviderSpy().install(monkeypatch)
    store = make_store(tmp_path)
    store.update_run(store.get_run(RUN_ID).model_copy(update={"status": RunStatus.CANCELLED}))

    with pytest.raises(model_step.ModelStepRunCancelled):
        run_step(tmp_path, store=store)

    assert spy.calls == []
    assert store.get_run(RUN_ID).status == RunStatus.CANCELLED


def test_records_without_the_new_fields_load_and_keep_their_shape():
    # covers: DK-900b-2
    # angle: discrimination
    old_usage = {"provider": "host", "input_tokens": 5}
    old_failure = {
        "node": "implement", "kind": "limit_exceeded", "code": "c", "attempt": 1,
        "input_fingerprint": "sha256:00", "handling": "M3", "restartable": True, "remedy": "r"}
    old_run = {"run_id": RUN_ID, "root_task_id": "task-0301", "failure": old_failure}

    usage = Usage.model_validate(old_usage).model_dump(mode="json")
    failure = RunRecord.model_validate_json(json.dumps(old_run)).failure.model_dump(mode="json")

    assert not {"cache_write_tokens", "cache_read_tokens"} & set(usage)
    assert not {"allowance_tokens", "measured_tokens"} & set(failure)
