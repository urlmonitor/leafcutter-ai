"""BO-4600f-1 with DK-900e-3 / e-5: `wait` and `result` say the same about a run's state, steps
and open failure as `list` and `status`."""

from __future__ import annotations

import pytest

from kernel.contracts.enums import RunStatus
from kernel.graphs import runtime
from kernel.persistence.run_store import FileRunStore
from tests.kernel import run_view_support as view
from tests.kernel.run_list_support import make_install, ok, write_run

_RUN = "gr-build-00000001"


@pytest.mark.parametrize(("status", "restartable"), [
    (RunStatus.FAILED, True), (RunStatus.FAILED, False), (RunStatus.WAITING_HUMAN, False),
], ids=["failed-restartable", "failed", "waiting-at-a-failure-gate"])
def test_wait_and_result_agree_with_list_and_status(tmp_path, capsys, status, restartable):
    # covers: BO-4600f-1
    # angle: seam
    install, log_root = make_install(tmp_path)
    write_run(log_root, _RUN, status, run_kind="build",
              failure=view.failure(restartable=restartable, step_answer="{}"))
    runtime.record_step(FileRunStore(log_root), _RUN, "red_gate", "code", outcome="failed")

    (entry,) = ok(["list"], install, capsys)["runs"]
    shown = ok(["status", _RUN], install, capsys)
    wake = ok(["wait", _RUN], install, capsys)
    result = ok(["result", _RUN], install, capsys)

    assert entry["status"] == shown["status"] == wake["status"] == result["outcome"]
    assert result["steps"] == shown["steps"] and result["steps"]
    full = {**shown["failure"], "resume_command": shown["resume_command"]}
    assert result["failure"] == {**full, "step_answer": "{}"}
    assert wake["failure"] == (full if status is RunStatus.FAILED else None)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-26 [python-coder]: The four commands agree about one run; asked for by the
#   coordinator when wait and result landed. (#BO-4600f-1) (#DK-900e-3) (#DK-900e-5)
# ====================================================================
