"""BO-4600i-1-vii: a process that dies while asking leaves one question, under its first id."""

from __future__ import annotations

from typing import Any

import pytest

from kernel.contracts import HumanQuestion
from kernel.contracts.enums import RunStatus
from kernel.persistence.run_store import FileRunStore
from tests.kernel.integration.build_run.merge_question import _support as mq

pytestmark = [pytest.mark.shared_layout_reader, mq.LINUX_ONLY]


class Killed(BaseException):
    """The process ends here; no `except Exception` can swallow it."""


def _die(patch: pytest.MonkeyPatch, point: str, asked: list[str]) -> None:
    """End the process at one write of the asking, wherever the code asks from."""
    save = FileRunStore.save_interaction

    def saving(store: Any, run_id: str, packet: Any) -> Any:
        asked.append(packet.id)
        if point == "before_the_question_is_saved":
            raise Killed
        done = save(store, run_id, packet)
        if point == "after_the_question_is_saved":
            raise Killed
        return done

    patch.setattr(FileRunStore, "save_interaction", saving)
    if point != "at_the_waiting_status":
        return
    for name in ("update_run", "compare_and_update"):
        real = getattr(FileRunStore, name)

        def writing(store: Any, record: Any, *rest: Any, _real: Any = real) -> Any:
            if record.status is RunStatus.WAITING_HUMAN:
                raise Killed
            return _real(store, record, *rest)

        patch.setattr(FileRunStore, name, writing)


def _questions(run: mq.MergeRun) -> list[str]:
    from kernel.graphs import run_facts

    packets = run_facts.load(run.project.store(), run.run_id).packets
    return [key for key, packet in packets.items() if isinstance(packet, HumanQuestion)]


@pytest.mark.parametrize("point", [
    "before_the_question_is_saved", "after_the_question_is_saved", "at_the_waiting_status",
])
def test_a_process_that_dies_while_asking_finishes_the_same_question_under_the_same_id(
    point, started,
):
    # covers: BO-4600i-1-vii
    # angle: discrimination
    run = started()
    asked: list[str] = []
    with pytest.MonkeyPatch.context() as dying:
        _die(dying, point, asked)
        with pytest.raises(Killed):
            run.tell()
    assert asked, "no question was being written"
    run.assert_nothing_merged()

    run.carry_on()

    assert run.record().status.value == "waiting_human", run.record().failure
    assert run.record().failure is None
    (listed,) = run.listed()
    assert listed["interaction_id"] == asked[0] and mq.QUESTION in listed["question"], listed
    assert _questions(run) == [asked[0]], "a second question was written"
    run.assert_nothing_merged()

    from types import SimpleNamespace

    run.outcome = SimpleNamespace(
        run_id=run.run_id, gate=SimpleNamespace(interaction_id=asked[0]))
    run.accepted({"choice_id": "merge"}, channel="atlas")
    assert run.settled() == "completed", run.record().failure
    assert len(run.merges()) == 1 and len(run.merge_calls()) == 1
