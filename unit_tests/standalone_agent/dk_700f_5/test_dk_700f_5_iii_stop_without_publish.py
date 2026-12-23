"""DK-700f-5-iii: a spent budget or an unsound check stops without publishing."""

from __future__ import annotations

import pytest

from unit_tests.standalone_agent._graph_support import install_root
from unit_tests.standalone_agent.dk_700f_5 import _lint_support as s

pytestmark = pytest.mark.shared_layout_reader


def _setup(shared_reference_layout, tmp_path):
    root = install_root(shared_reference_layout)
    loop = s.require_api(root, tmp_path, "ba_lint_loop")
    return root, loop


def _missing_hook_install(root, tmp_path):
    broken = s.copied_install(root, tmp_path)
    (broken / "scripts" / "commit_guardian" / "check_ac_pattern_refs.py").unlink()
    return broken


def _both_stops(root, loop, tmp_path, monkeypatch):
    """Run the fail-twice case and the first-round checker failure; yield both with their calls."""
    broken = _missing_hook_install(root, tmp_path)
    results = {}
    for name, install, mutate in (("spent", root, s.stale), ("unsound", broken, None)):
        workspace, base = s.make_repo(tmp_path, name)
        with monkeypatch.context() as patch:
            calls = s.script_specialist(patch, mutate)
            run = s.run_loop(loop, install, workspace, base)
        results[name] = (run, len(calls), workspace)
    return results


def test_spent_budget_rejects_and_unsound_check_stops_without_publish(
    shared_reference_layout, tmp_path, monkeypatch,
):
    # covers: DK-700f-5-iii
    # angle: discrimination
    root, loop = _setup(shared_reference_layout, tmp_path)
    results = _both_stops(root, loop, tmp_path, monkeypatch)

    run, calls, workspace = results["spent"]
    assert (run.disposition, calls, s.published(workspace)) == ("rejected-with-evidence", 2, [])
    run, calls, workspace = results["unsound"]
    assert (run.disposition, calls, s.published(workspace)) == ("stopped-checker-failure", 1, [])


def test_evidence_covers_exactly_the_rounds_run(shared_reference_layout, tmp_path, monkeypatch):
    # covers: DK-700f-5-iii
    # angle: criterion
    root, loop = _setup(shared_reference_layout, tmp_path)
    results = _both_stops(root, loop, tmp_path, monkeypatch)

    for name, kinds in (("spent", ["draft", "correction"]), ("unsound", ["draft"])):
        run, _calls, workspace = results[name]
        assert [r["kind"] for r in run.rounds] == kinds
        files = sorted(p.name for p in (workspace / "evidence").glob("round-*.json"))
        assert files == [f"round-{i}.json" for i in range(1, len(kinds) + 1)]


@pytest.mark.parametrize("verdict", ["passed", "skipped", "fail-open"])
def test_records_checked_zero_is_never_a_pass_or_a_correction_trigger(
    shared_reference_layout, tmp_path, monkeypatch, verdict,
):
    # covers: DK-700f-5-iii
    # angle: discrimination
    root, loop = _setup(shared_reference_layout, tmp_path)
    broken = s.copied_install(root, tmp_path)
    s.stub_rule_check(broken, verdict=verdict, records_checked=0, exit_code=0)
    workspace, base = s.make_repo(tmp_path)
    calls = s.script_specialist(monkeypatch)
    run = s.run_loop(loop, broken, workspace, base)

    assert run.disposition == "stopped-checker-failure"
    assert len(calls) == 1
    assert s.published(workspace) == []

    # A hook that reports this verdict over zero records, beside a passing and then a
    # BA-fixable rule check: the zero alone must stop the run, with no correction.
    s.override_hook_result(
        monkeypatch, "check-ac-pattern-refs", verdict=verdict, records_checked=0)
    for name, mutate in (("zero-clean", None), ("zero-fixable", s.stale)):
        hook_ws, hook_base = s.make_repo(tmp_path, name)
        with monkeypatch.context() as patch:
            hook_calls = s.script_specialist(patch, mutate)
            stopped = s.run_loop(loop, root, hook_ws, hook_base)
        assert (stopped.disposition, len(hook_calls), s.published(hook_ws)) == (
            "stopped-checker-failure", 1, [])


def test_stop_dispositions_are_reachable_through_loop_entry(
    shared_reference_layout, tmp_path, monkeypatch,
):
    # covers: DK-700f-5-iii
    # angle: reachability
    root, loop = _setup(shared_reference_layout, tmp_path)
    results = _both_stops(root, loop, tmp_path, monkeypatch)

    for name, disposition in (("spent", "rejected-with-evidence"), ("unsound", "stopped-checker-failure")):
        run, _calls, workspace = results[name]
        assert run.disposition == disposition
        assert s.evidence(workspace)[-1]["disposition"] == run.rounds[-1]["disposition"]
        assert s.published(workspace) == []


def test_round_evidence_is_written_and_read_back(shared_reference_layout, tmp_path, monkeypatch):
    # covers: DK-700f-5-iii
    # angle: real_artifact
    root, loop = _setup(shared_reference_layout, tmp_path)
    workspace, base = s.make_repo(tmp_path)
    calls = s.script_specialist(monkeypatch, s.stale)
    s.run_loop(loop, root, workspace, base)

    rounds = s.evidence(workspace)
    assert [r["round_index"] for r in rounds] == [1, 2]
    assert [r["invocation_id"] for r in rounds] == [c["invocation"].id for c in calls]
    for round_, call in zip(rounds, calls, strict=True):
        assert round_["input_fingerprint"] == call["invocation"].input_fingerprint
        assert {c["check_name"] for c in round_["checks"]} == s.CHECKS
        assert round_["usage"]
        assert round_["disposition"]
