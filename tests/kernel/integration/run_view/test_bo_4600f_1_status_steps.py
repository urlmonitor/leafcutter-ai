"""Test of BO-4600f-1: status gives the recorded step list and the step the run is at."""

from __future__ import annotations

from tests.kernel import run_view_support as view
from tests.kernel.run_list_support import make_install, ok


def test_status_gives_the_step_list_and_the_current_step(tmp_path, capsys):
    # covers: BO-4600f-1
    # angle: seam
    """Contract with BO-4600g-3: the recorded steps in run order and the step waited at."""
    install, log_root = make_install(tmp_path)
    view.write_hub(log_root)

    shown = ok(["status", view.HUB], install, capsys)

    recorded = view.mock_steps(view.HUB)
    assert shown["current_step_id"] == "pt-gate-mockdata"
    assert shown["step_list"] == [
        {**step, "is_subgraph": False, "level_id": None} for step in recorded]
