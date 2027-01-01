"""DK-900b-2-xii: a coder whose answer names a file it may not give is asked once more.

Build run gr-build-85053841 stopped after its coder gave a new module nobody had declared.
"""

from __future__ import annotations

import json
import math

import pytest

from kernel.contracts.base import utc_now
from kernel.graphs.model_step import ModelStepRunCancelled, ModelStepStopped
from kernel.persistence.base import CancelInfo
from kernel.standalone_agent.errors import OutputRejectedError
from tests.kernel import run_usage_support as sup
from tests.kernel.integration.model_step.test_dk_900b_2_ix_incomplete_answer import (
    _answer, _drive, _files, _outcomes, _published, _store,
)
from tests.kernel.integration.model_step.test_dk_900b_2_v_asked_once_more import _boundary
from unit_tests.standalone_agent.build_pair import _build_pair_support as build
from unit_tests.standalone_agent.conftest import deployed  # noqa: F401  (fixture: the install root)

CODER, WRITER = build.CODER, build.WRITER
NEW_MODULE = "src/shop/folder_density.py"
HOOK = ".leafcutter/scripts/hook.py"

REFUSED_FILES = {
    "undeclared-module": {NEW_MODULE: build.code_text()},
    "undeclared-beside-the-target": {
        build.TARGET: build.code_text(), NEW_MODULE: build.code_text()},
    "a-supplied-test": {build.SUPPLIED: build.code_text()},
    "protected-place": {HOOK: build.code_text()},
    "beside-an-empty-target": {build.TARGET: "", NEW_MODULE: build.code_text()},
    "two-files": {NEW_MODULE: build.code_text(), HOOK: build.code_text()},
}


def _told(calls) -> str:
    return json.loads(calls[1]["input"])["goal"].split("## refused_answer", 1)[1]


@pytest.mark.parametrize("files", REFUSED_FILES.values(), ids=REFUSED_FILES)
def test_a_coder_is_asked_once_more_with_the_reason_and_the_names(
        tmp_path, deployed, monkeypatch, files):  # noqa: F811
    # covers: DK-900b-2-xii
    # angle: criterion
    calls = _boundary(monkeypatch, [_files(CODER, files), build.reply(CODER)])
    store = _store(tmp_path)

    _drive(tmp_path, deployed, store)

    assert len(calls) == 2
    assert "## refused_answer" not in calls[0]["input"]
    told = _told(calls)
    for name in files:
        if name != build.TARGET:
            assert name in told, name
    assert build.TARGET in told
    assert build.assignment(CODER)["goal"] in calls[1]["input"]
    assert _outcomes(store) == ["failed", "completed"]
    assert _published(tmp_path, CODER) == [build.TARGET]
    recorded = sup.records(store, sup.BUILD)
    assert len(recorded) == 2


@pytest.mark.parametrize("second", [
    _files(CODER, {NEW_MODULE: build.code_text()}),
    _files(CODER, {HOOK: build.code_text()}),
    _files(CODER, {build.TARGET: ""}),
    build.reply(CODER)[:-2],
], ids=["the-same-file", "another-file", "incomplete", "damaged-json"])
def test_a_second_refusal_of_any_kind_stops_without_a_third_call(
        tmp_path, deployed, monkeypatch, second):  # noqa: F811
    # covers: DK-900b-2-xii
    # angle: boundary
    calls = _boundary(monkeypatch, [_files(CODER, {NEW_MODULE: build.code_text()}), second])
    store = _store(tmp_path)

    with pytest.raises(OutputRejectedError):
        _drive(tmp_path, deployed, store)

    assert len(calls) == 2
    assert _outcomes(store) == ["failed", "failed"]
    assert _published(tmp_path, CODER) == []


def test_a_first_refusal_of_another_kind_keeps_the_one_repeat(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-xii
    # angle: boundary
    calls = _boundary(monkeypatch, [
        _files(CODER, {build.TARGET: ""}), _files(CODER, {NEW_MODULE: build.code_text()})])

    with pytest.raises(OutputRejectedError, match=NEW_MODULE):
        _drive(tmp_path, deployed, _store(tmp_path))

    assert len(calls) == 2


NOT_REPEATED = {
    "test-writer-outside-its-folders": (
        WRITER, _files(WRITER, {build.TARGET: build.code_text()}), "Only designed test files"),
    "claimed-run-beside-an-undeclared-file": (
        CODER, build.reply(CODER, {NEW_MODULE: build.code_text()},
                           evidence={**build.UNOBSERVED, "available": True}),
        "No run was observed"),
    "unknown-field-beside-an-undeclared-file": (
        CODER, _answer(CODER, output={"files": [NEW_MODULE], "commit": "now"},
                       contents={NEW_MODULE: build.code_text()},
                       without=[f"contents/{build.TARGET}"]), "commit"),
}


@pytest.mark.parametrize(("role", "answer", "reason"), NOT_REPEATED.values(), ids=NOT_REPEATED)
def test_no_other_refusal_gains_a_second_call(
        tmp_path, deployed, monkeypatch, role, answer, reason):  # noqa: F811
    # covers: DK-900b-2-xii
    # angle: discrimination
    calls = _boundary(monkeypatch, [answer])

    with pytest.raises(OutputRejectedError, match=reason):
        _drive(tmp_path, deployed, _store(tmp_path), role)

    assert len(calls) == 1


def test_no_second_call_when_cancelled_or_over_the_allowance(
        tmp_path, deployed, monkeypatch):  # noqa: F811
    # covers: DK-900b-2-xii
    # angle: failure
    refused = _files(CODER, {NEW_MODULE: build.code_text()})
    calls = _boundary(monkeypatch, [refused])
    with pytest.raises(OutputRejectedError):
        _drive(tmp_path, deployed, _store(tmp_path))
    measured = math.ceil(len((calls[0]["system"] + calls[0]["input"]).encode("utf-8")) / 2)

    calls = _boundary(monkeypatch, [refused])
    with pytest.raises(ModelStepStopped):
        _drive(tmp_path, deployed, _store(tmp_path, "root allowance"), allowance=measured)
    assert len(calls) == 1

    store = _store(tmp_path, "root cancel")

    def cancel() -> None:
        record = store.get_run(sup.BUILD)
        assert store.compare_and_update(
            record.model_copy(update={"cancel": CancelInfo(by="test", at=utc_now())}),
            record.state_revision)

    calls = _boundary(monkeypatch, [refused], during=cancel)
    with pytest.raises(ModelStepRunCancelled):
        _drive(tmp_path, deployed, store)
    assert len(calls) == 1
