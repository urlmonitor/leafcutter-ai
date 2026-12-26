"""DK-900c-2-i: an offline practice run shows zero, is not live and is kept out of live figures."""

from __future__ import annotations

import contextlib

from kernel.persistence.run_store import FileRunStore
from tests.kernel import run_usage_support as sup
from unit_tests.standalone_agent.conftest import deployed  # noqa: F401  (fixture)


def _offline_step(folder, usage=None):
    store = sup.new_run(FileRunStore(folder), sup.OFFLINE)
    sup.add_step(store, sup.OFFLINE, "nr-0311-2", "write_failing_tests",
                 usage or sup.scripted_usage(), "scripted")
    return store


def _assert_offline_zero(record):
    assert (record["model_id"], record["usage_kind"], record["source"]) == (
        "scripted-offline", "offline-scripted", "scripted-fixture")
    assert [record[name] for name in sup.FIELDS] == [0] * 5
    assert record["unknown_reason"] is None


def test_scripted_stand_in_record_values(tmp_path):
    # covers: DK-900c-2-i
    # angle: criterion
    record = sup.records(_offline_step(tmp_path), sup.OFFLINE)[0]

    _assert_offline_zero(record)
    assert record["provider"] == "scripted"


def test_offline_record_is_not_counted_in_live_totals_and_run_kind_is_offline(tmp_path):
    # covers: DK-900c-2-i
    # angle: criterion
    store = _offline_step(tmp_path)
    # A live-looking Usage and a caller's live claim do not make the stand-in live.
    claimed = sup.usage_of(5, 5, 5, 5)
    sup.add_step(store, sup.OFFLINE, "nr-0311-3", "red_gate")
    with contextlib.suppress(TypeError, ValueError):
        sup.usage_module().record_usage(
            store, sup.OFFLINE, "nr-0311-3", agent="test-writer", provider="scripted",
            usage=[claimed], usage_kind="live")
    sup.add_step(store, sup.OFFLINE, "nr-0311-4", "write_failing_tests", claimed, "scripted")

    found = sup.records(store, sup.OFFLINE)

    assert {(r["usage_kind"], r["reported_in_live_totals"]) for r in found} == {
        ("offline-scripted", False)}
    assert sup.shown(store, sup.OFFLINE)["totals"]["usage_kind"] == "offline-scripted"

    sup.add_step(store, sup.OFFLINE, "nr-0311-5", "implement", sup.usage_of(1, 1, 1, 1))
    assert sup.shown(store, sup.OFFLINE)["totals"]["usage_kind"] != "live", "one scripted step"


def test_no_live_total_or_cross_run_summary_includes_the_offline_run(tmp_path):
    # covers: DK-900c-2-i
    # angle: criterion
    store = sup.mock_run(FileRunStore(tmp_path), sup.BUILD)
    sup.new_run(store, sup.OFFLINE)
    # Counts that are not zero, so that summing the practice run would show.
    sup.add_step(store, sup.OFFLINE, "nr-0311-2", "implement",
                 sup.usage_of(999, 999, 999, 999), "scripted")

    summary = sup.usage_module().live_summary(store)

    assert list(summary["run_ids"]) == [sup.BUILD]
    assert [summary["totals"][name] for name in sup.FIELDS] == [23400, 17000, 63600, 26900, 130900]
    assert sup.shown(store, sup.BUILD)["totals"]["usage_kind"] == "live"


def test_offline_run_names_no_baseline_and_shows_no_comparison(tmp_path):
    # covers: DK-900c-2-i
    # angle: criterion
    store = sup.mock_run(FileRunStore(tmp_path), sup.OFFLINE)

    shown = sup.shown(store, sup.OFFLINE)

    assert shown["baseline_ref"] is None
    assert sup.usage_module().comparison(store, sup.OFFLINE) is None


def test_scripted_run_through_the_runtime_is_recorded_offline(tmp_path, deployed):  # noqa: F811
    # covers: DK-900c-2-i
    # angle: reachability
    store = sup.new_run(FileRunStore(tmp_path / "root"), sup.BUILD)

    step = sup.run_live_step(tmp_path, deployed, store, "scripted")

    found = sup.records(FileRunStore(tmp_path / "root"), sup.BUILD)
    assert [(r["step_id"], r["provider"]) for r in found] == [(step.id, "scripted")]
    _assert_offline_zero(found[0])
    assert sup.shown(store, sup.BUILD)["totals"]["usage_kind"] == "offline-scripted"
