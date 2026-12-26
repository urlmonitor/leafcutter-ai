"""Red-first tests of BO-4600f-2-i: a run without criteria has the priority none and comes last.

Kernel decision runs are not started through the run command yet (DK-1000c-1); the decision run
here is a recorded run folder of kind "decision", which the list already shows.
"""

from __future__ import annotations

from kernel.contracts.enums import RunStatus
from tests.kernel import run_priority_support as ranks
from tests.kernel import run_view_support as view
from tests.kernel.run_list_support import make_install, ok

HUB, DECIDE, MEDIUM = view.HUB, "run-3e91d07a5c2b48f1", "pf-20261222-7e20"


def _listing(tmp_path, capsys):
    install, log_root = make_install(tmp_path)
    wanted = ranks.ids("UXP-500a", 2)
    ranks.make_repo(install.parent, dict.fromkeys(wanted, "medium"))
    ranks.write_ranked(log_root, HUB, "2026-12-22T08:25:00Z", [], run_kind="planning")
    ranks.write_ranked(log_root, DECIDE, "2026-12-22T08:14:00Z", [],
                       RunStatus.WAITING_HUMAN, run_kind="decision")
    # started after both, so sorting by start alone goes red
    ranks.write_ranked(log_root, MEDIUM, "2026-12-22T09:00:00Z", wanted, run_kind="planning")
    return ok(["list"], install, capsys)


def test_run_without_criteria_has_priority_none_never_a_default(tmp_path, capsys):
    # covers: BO-4600f-2-i
    # angle: criterion
    listing = _listing(tmp_path, capsys)

    for run_id in (HUB, DECIDE):
        entry = view.readable(listing, run_id)
        assert (entry["priority"], entry["priority_status"]) == (None, "none"), run_id


def test_runs_without_priority_come_last_earlier_start_first(tmp_path, capsys):
    # covers: BO-4600f-2-i
    # angle: boundary
    listing = _listing(tmp_path, capsys)

    view.readable(listing, MEDIUM)
    assert ranks.places(listing) == [(MEDIUM, 1), (DECIDE, 2), (HUB, 3)]
    assert [e["run_id"] for e in listing["runs"]] == [MEDIUM, DECIDE, HUB]
