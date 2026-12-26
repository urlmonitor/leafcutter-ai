"""BO-4600f-1: a run without a recorded subject carries its run id as its name."""

from __future__ import annotations

from tests.kernel import run_view_support as view
from tests.kernel.run_list_support import make_install, ok, write_run


def test_run_without_subject_carries_its_run_id_although_a_name_is_stored(tmp_path, capsys):
    # covers: BO-4600f-1
    # angle: boundary
    """Older records store the request (planning) or the requirement id (build) as name."""
    install, log_root = make_install(tmp_path)
    write_run(log_root, "pf-20261201-0001", run_kind="planning",
              name="Let a shopper be told when a sold out plant is back.")
    write_run(log_root, "gr-build-00000002", run_kind="build", route="build-feature",
              name="UXP-920a-1", subject="")

    listing = ok(["list"], install, capsys)

    for run_id in ("pf-20261201-0001", "gr-build-00000002"):
        assert view.readable(listing, run_id)["name"] == run_id
        assert ok(["status", run_id], install, capsys)["name"] == run_id
