"""DK-900b-2-vii: a planning author whose files its check refuses is told why, asked once more.

The product-owner calls are the third and the fourth; see _stub for the calls before them.
"""

from __future__ import annotations

import re

from kernel.observability import run_usage
from kernel.persistence.base import RunStatus
from tests.kernel.integration.planning_run import _support as support
from tests.kernel.integration.planning_run.asked_again import _stub as stub


def test_a_refused_draft_is_asked_for_once_more_with_the_reason(project, monkeypatch):
    # covers: DK-900b-2-vii
    # angle: discrimination
    calls = stub.drive(project, monkeypatch, [stub.foreign(), stub.good()])

    support.start(project)

    assert len(calls) == 4
    assert "## refused_answer" not in calls[2]["input"]
    assert "## refused_answer" in calls[3]["input"]
    assert "bogus_field" in calls[3]["input"].split("## refused_answer", 1)[1]
    assert stub.model(calls[2]["argv"]) == stub.model(calls[3]["argv"])


def test_the_product_owner_is_told_every_reason(project, monkeypatch):
    # covers: DK-900b-2-vii
    # angle: criterion
    both = stub.answer(stub.record("UXP-1000", "L0", bogus_field=1, work_status="done"),
                   stub.record("UXP-1001", "L2"))
    calls = stub.drive(project, monkeypatch, [both, stub.good()])

    support.start(project)

    assert len(calls) == 4
    told = calls[3]["input"].split("## refused_answer", 1)[1]
    assert "UXP-1000" in told and "bogus_field" in told
    assert "claims what a new draft may not: work_status" in told
    assert "UXP-1001" in told and "L2" in told


def test_the_second_answer_is_used_and_both_calls_are_recorded(project, monkeypatch):
    # covers: DK-900b-2-vii
    # angle: reachability
    calls = stub.drive(project, monkeypatch, [stub.foreign(), stub.good()])

    outcome = support.start(project)

    assert len(calls) == 4
    assert outcome.status == "waiting_human"
    assert outcome.gate.stage == "po"
    assert any("UXP-1000" in path for path in outcome.gate.paths)
    records = run_usage.read_records(project.store(), support.RUN_ID)
    assert len(records) == 4
    names = ("input_tokens", "output_tokens", "cache_write_tokens", "cache_read_tokens")
    keys = ("input_tokens", "output_tokens", "cache_creation_input_tokens",
            "cache_read_input_tokens")
    for number, record in enumerate(records, start=1):
        assert [record[n] for n in names] == [stub.usage(number)[k] for k in keys]


def test_a_second_refusal_stops_without_a_third_call(project, monkeypatch):
    # covers: DK-900b-2-vii
    # angle: discrimination
    calls = stub.drive(project, monkeypatch, [stub.foreign("first_bad"), stub.foreign("second_bad")])

    outcome = support.start(project)

    assert outcome.status == "failed"
    assert len(calls) == 4  # triage, classify and exactly two product-owner calls
    assert "## refused_answer" in calls[3]["input"]


def test_a_refusal_not_about_the_content_is_not_asked_again(project, monkeypatch):
    # covers: DK-900b-2-vii
    # angle: discrimination
    escaped = stub.answer(stub.record("UXP-1000", "L0"), names={"UXP-1000": "../escape.yaml"})
    calls = stub.drive(project, monkeypatch, [escaped, stub.good()])

    outcome = support.start(project)

    assert outcome.status == "failed"
    assert len(calls) == 3  # triage, classify and exactly one product-owner call


def _measured(project, monkeypatch) -> int:
    """What the product owner's first call measures: a tiny allowance stops it and says so."""
    stub.drive(project, monkeypatch, [stub.good()], allowance=1000)
    assert support.start(project, run_id="pf-20261224-0a21").status == "failed"
    remedy = project.store().get_run("pf-20261224-0a21").failure.remedy
    found = re.search(r"measures (\d+) tokens", remedy)
    assert found, remedy
    return int(found.group(1))


def test_no_repeat_when_cancelled_or_over_the_allowance(project, monkeypatch):
    # covers: DK-900b-2-vii
    # angle: boundary
    def cancel(number: int) -> None:
        if number == 3:
            store = project.store()
            record = store.get_run(support.RUN_ID)
            store.compare_and_update(
                record.model_copy(update={"status": RunStatus.CANCELLED}),
                record.state_revision)

    calls = stub.drive(project, monkeypatch, [stub.foreign(), stub.good()], on_call=cancel)
    support.start(project)
    assert len(calls) == 3

    # the reason added to the context takes it over the step's allowance
    allowance = _measured(project, monkeypatch) + 300

    calls = stub.drive(project, monkeypatch, [stub.foreign(), stub.good()], allowance=allowance)
    support.start(project, run_id="pf-20261224-0a22")
    assert len(calls) == 4  # a short reason fits, so the step is asked again

    calls = stub.drive(
        project, monkeypatch, [stub.foreign("x" * 6000), stub.good()], allowance=allowance)
    outcome = support.start(project, run_id="pf-20261224-0a20")
    assert len(calls) == 3
    assert outcome.status == "failed"
