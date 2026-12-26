"""DK-900c-1-i: a live response without usage counts is recorded as unknown, never as zero."""

from __future__ import annotations

import logging

from kernel.persistence.run_store import FileRunStore
from tests.kernel import run_usage_support as sup
from unit_tests.standalone_agent.conftest import deployed  # noqa: F401  (fixture)

REASON = "provider response carried no usage"
KNOWN = (6200, 3900, 14800, 0)


def _unknown_step(folder, *, also_known=False):
    store = sup.new_run(FileRunStore(folder), sup.BUILD)
    if also_known:
        sup.add_step(store, sup.BUILD, "nr-0301-2", "write_failing_tests", sup.usage_of(*KNOWN))
    sup.add_step(store, sup.BUILD, "nr-0301-4", "implement", sup.missing_usage())
    return store


def _assert_unknown(row):
    """Unknown is a value of its own: not a number, so not 0 either."""
    for name in sup.FIELDS:
        assert not isinstance(row[name], int), (name, row[name])


def test_missing_provider_usage_marks_all_four_counts_unknown_with_reason(tmp_path):
    # covers: DK-900c-1-i
    # angle: criterion
    record = sup.records(_unknown_step(tmp_path), sup.BUILD)[0]

    _assert_unknown(record)
    assert record["unknown_reason"] == REASON
    assert (record["step_id"], record["model_id"], record["usage_kind"]) == (
        "nr-0301-4", "claude-opus-5-5", "live")


def test_run_total_is_incomplete_and_names_the_step_with_missing_usage(tmp_path):
    # covers: DK-900c-1-i
    # angle: criterion
    totals = sup.shown(_unknown_step(tmp_path, also_known=True), sup.BUILD)["totals"]

    assert totals["incomplete"] is True
    assert totals["incomplete_steps"] == ["nr-0301-4"]
    assert {name: totals[name] for name in sup.FIELDS} == dict(
        zip(sup.FIELDS, (*KNOWN, 24900), strict=True))


def test_unknown_usage_is_never_recorded_or_summed_as_zero(tmp_path, caplog):
    # covers: DK-900c-1-i
    # angle: criterion
    with caplog.at_level(logging.WARNING):
        store = _unknown_step(tmp_path / "live")

    warned = [r.getMessage() for r in caplog.records
              if r.levelno == logging.WARNING and "nr-0301-4" in r.getMessage()]
    assert len(warned) == 1 and sup.BUILD in warned[0], warned
    shown = sup.shown(store, sup.BUILD)
    _assert_unknown(shown["steps"][0])
    assert shown["totals"]["incomplete"] is True
    assert all(shown["totals"][name] != 0 for name in sup.FIELDS), shown["totals"]

    offline = sup.new_run(FileRunStore(tmp_path / "offline"), sup.OFFLINE)
    sup.add_step(offline, sup.OFFLINE, "nr-0311-2", "implement", sup.scripted_usage(), "scripted")
    control = sup.shown(offline, sup.OFFLINE)["totals"]
    assert (control["total_tokens"], control["incomplete"]) == (0, False)


def test_live_step_without_usage_is_recorded_through_the_graph_runtime_and_run_continues(
        tmp_path, deployed, monkeypatch, caplog):  # noqa: F811
    # covers: DK-900c-1-i
    # angle: reachability
    calls = sup.fake_claude(monkeypatch, None)
    store = sup.new_run(FileRunStore(tmp_path / "root"), sup.BUILD)

    with caplog.at_level(logging.WARNING):
        step = sup.run_live_step(tmp_path, deployed, store, "claude")

    assert len(calls) == 1 and step.outcome == "completed"
    assert store.get_run(sup.BUILD).failure is None
    assert [getattr(step.usage[0], name) for name in sup.COUNTS] == [None] * 4
    record = sup.records(store, sup.BUILD)[0]
    assert (record["step_id"], record["unknown_reason"]) == (step.id, REASON)
    _assert_unknown(record)
    assert any(step.id in r.getMessage() and sup.BUILD in r.getMessage()
               for r in caplog.records if r.levelno == logging.WARNING)
