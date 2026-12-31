"""Red-first tests of BO-4600f-1-iii: an unreadable run has unknown figures, never zeros."""

from __future__ import annotations

from tests.kernel import run_view_support as view
from tests.kernel.run_list_support import make_install, ok


def _listing(tmp_path, capsys):
    install, log_root = make_install(tmp_path)
    view.write_cut_off(log_root)
    view.write_hub(log_root)
    return ok(["list"], install, capsys)


def test_unreadable_run_carries_id_marker_and_reason(tmp_path, capsys):
    # covers: BO-4600f-1-iii
    # angle: criterion
    entry = view.entries(_listing(tmp_path, capsys))[view.BROKEN]

    assert entry["name"] == view.BROKEN
    assert "unreadable" in entry["markers"]
    assert entry["reason"]["text"]


def test_unreadable_run_has_unknown_figures_never_zero_or_empty(tmp_path, capsys):
    # covers: BO-4600f-1-iii
    # angle: boundary
    entry = view.entries(_listing(tmp_path, capsys))[view.BROKEN]

    for field in ("status", "progress", "waiting_for", "failed_leaf_count"):
        assert field in entry, f"'{field}' is not given at all"
        assert entry[field] is None, (field, entry[field])


def test_readable_run_keeps_its_figures_next_to_a_broken_one(tmp_path, capsys):
    # covers: BO-4600f-1-iii
    # angle: failure
    entry = view.readable(_listing(tmp_path, capsys), view.HUB)

    assert entry["name"] == view.HUB_NAME
    assert entry["progress"] == view.progress(4, 19)
    assert "Review the mock data" in (entry["waiting_for"] or "")
