"""Red-first tests of BO-4600f-2-ii: main line when the branch is gone, unknown when nothing
can be read."""

from __future__ import annotations

from tests.kernel import run_priority_support as ranks
from tests.kernel import run_view_support as view
from tests.kernel.run_list_support import make_install, ok, strings

ISOLATED, OTHER = "isolated-ba-evaluation-20261220", "pf-20261222-4d1a"


def _listing(tmp_path, capsys, *, on_main: bool):
    """The isolated run's branch does not exist; its criteria are on main or nowhere."""
    install, log_root = make_install(tmp_path)
    six, others = ranks.ids("BA-500a", 6), ranks.ids("UXP-500a", 2)
    ranks.make_repo(install.parent, dict.fromkeys(six, "medium") if on_main else {},
                    {ranks.RESUME_BRANCH: dict.fromkeys(others, "high")})
    ranks.write_ranked(log_root, ISOLATED, "2026-12-20T22:58:00Z", six, branch=ranks.GONE_BRANCH)
    ranks.write_ranked(log_root, OTHER, "2026-12-22T07:20:00Z", others,
                       branch=ranks.RESUME_BRANCH)
    return ok(["list"], install, capsys)


def test_priority_falls_back_to_the_main_line_and_says_so(tmp_path, capsys):
    # covers: BO-4600f-2-ii
    # angle: criterion
    entry = view.readable(_listing(tmp_path, capsys, on_main=True), ISOLATED)

    assert (entry["priority"], entry["priority_status"]) == ("medium", "set")
    assert entry["priority_basis"]["read_from"] in ("main", "origin/main")


def test_criteria_found_nowhere_read_unknown_with_reason(tmp_path, capsys):
    # covers: BO-4600f-2-ii
    # angle: boundary
    entry = view.readable(_listing(tmp_path, capsys, on_main=False), ISOLATED)

    assert (entry["priority"], entry["priority_status"]) == (None, "unknown")
    reason = " ".join(strings(entry["priority_reason"])).lower()
    assert "not found" in reason or "not_found" in reason, reason


def test_missing_branch_of_one_run_leaves_the_others_listed(tmp_path, capsys):
    # covers: BO-4600f-2-ii
    # angle: failure
    for number, on_main in enumerate((True, False)):
        listing = _listing(tmp_path / str(number), capsys, on_main=on_main)

        other = view.readable(listing, OTHER)
        assert (other["priority"], other["queue_position"]) == ("high", 1), on_main
        assert len(listing["runs"]) == 2
