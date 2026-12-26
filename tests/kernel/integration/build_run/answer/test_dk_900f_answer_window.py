"""DK-900f-5-v: an answer given while the run is still asking its question waits for the asker."""

from __future__ import annotations

import threading
import time

import pytest

from tests.kernel.integration.build_run.answer import _support as ans

pytestmark = pytest.mark.shared_layout_reader

#: How long the asking process stays between "the run waits" and letting go of the run.
_ASKING_SECONDS = 1.5


def test_an_answer_given_before_the_asker_let_go_is_not_overwritten_by_it(waiting):
    # covers: DK-900f-5-v
    # angle: boundary
    """The record says "waiting" before the asking process has finished with the run."""
    from kernel.graphs import runtime, worker

    run = waiting(ans.RED)
    run.accepted({"choice_id": "retry"}, worker=ans.DEAD_WORKER)
    asked_args = [run.run_id, "--resume", run.interaction_id]
    in_window, codes, real = threading.Event(), [], runtime.record_step

    def slow(*args, **kwargs):
        if args[2] == "open_gate_red_gate":
            in_window.set()
            time.sleep(_ASKING_SECONDS)
        return real(*args, **kwargs)

    run.monkeypatch.setattr(runtime, "record_step", slow)
    asker = threading.Thread(
        target=lambda: codes.append(worker.main(asked_args, install_root=run.project.install)))
    asker.start()
    assert in_window.wait(timeout=240)

    run.accepted({"choice_id": "redraft"}, interaction_id=run.question(),
                 worker=ans.DEAD_WORKER)
    asker.join(timeout=240)

    assert codes == [0] and run.record().status.value == "running", run.record().failure
    assert run.carry_on().status == "waiting_host", run.record().failure
    run.assert_delivered_once()
