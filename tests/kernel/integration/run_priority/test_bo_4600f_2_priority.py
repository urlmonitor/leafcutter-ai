"""Red-first tests of BO-4600f-2: the priority of each run and the order of the unfinished ones."""

from __future__ import annotations

from kernel.contracts.enums import RunStatus
from tests.kernel import run_priority_support as ranks
from tests.kernel import run_view_support as view
from tests.kernel.run_list_support import make_install, ok, snapshot

RESUME, SHIP, ISOLATED, DONE = (
    "pf-20261222-4d1a", "wf_9e362833-4f2", "isolated-ba-evaluation-20261220", "wf_f8df284d-7cc")


def _listed(tmp_path, capsys, main, branches=None, runs=()):
    install, log_root = make_install(tmp_path)
    project = ranks.make_repo(install.parent, main, branches)
    for run in runs:
        ranks.write_ranked(log_root, *run[0], **run[1])
    return ok(["list"], install, capsys), project, log_root, install


def _run(*args, **kwargs):
    return args, kwargs


def test_priority_counts_and_branch_read_from_committed_criteria(tmp_path, capsys):
    # covers: BO-4600f-2
    # angle: criterion
    """main says all medium, the working tree says all critical, the branch says one high."""
    wanted = ranks.ids("UXP-500a", 4)
    install, log_root = make_install(tmp_path)
    project = ranks.make_repo(
        install.parent, dict.fromkeys(wanted, "medium"),
        {ranks.RESUME_BRANCH: {wanted[0]: "high"}})
    ranks.put_criteria(project, dict.fromkeys(wanted, "critical"))  # not committed
    ranks.write_ranked(log_root, RESUME, "2026-12-22T07:20:00Z", wanted,
                       branch=ranks.RESUME_BRANCH)

    entry = view.readable(ok(["list"], install, capsys), RESUME)

    assert (entry["priority"], entry["priority_status"]) == ("high", "set")
    assert entry["priority_basis"] == {
        "ac_count": 4, "counts": {"high": 1, "medium": 3}, "read_from": ranks.RESUME_BRANCH}


def test_unfinished_runs_are_ordered_by_priority_then_start(tmp_path, capsys):
    # covers: BO-4600f-2
    # angle: criterion
    ship, resume, isolated = (ranks.ids("BO-500a", 35), ranks.ids("UXP-500a", 4),
                              ranks.ids("BA-500a", 6))
    main = {**dict.fromkeys(ship, "high"), **dict.fromkeys(resume, "medium"),
            **dict.fromkeys(isolated, "medium"), resume[0]: "high"}
    listing, *_ = _listed(tmp_path, capsys, main, runs=[
        _run(ISOLATED, "2026-12-20T22:58:00Z", isolated),
        _run(RESUME, "2026-12-22T07:20:00Z", resume),
        _run(SHIP, "2026-12-21T17:59:00Z", ship)])

    for run_id in (SHIP, RESUME, ISOLATED):
        view.readable(listing, run_id)
    assert ranks.places(listing) == [(SHIP, 1), (RESUME, 2), (ISOLATED, 3)]
    assert [e["run_id"] for e in listing["runs"]] == [SHIP, RESUME, ISOLATED]
    assert {e["list_section"] for e in listing["runs"]} == {"queue"}


def test_order_uses_critical_high_medium_low_not_text_order(tmp_path, capsys):
    # covers: BO-4600f-2
    # angle: boundary
    levels = ("critical", "high", "medium", "low")
    main = {f"UXP-600a-{n}": level for n, level in enumerate(levels, 1)}
    runs = [_run(f"gr-plan-0000000{n}", f"2026-12-22T0{9 - n}:00:00Z", [f"UXP-600a-{n}"])
            for n in (4, 2, 3, 1)]
    listing, *_ = _listed(tmp_path, capsys, main, runs=runs)

    view.readable(listing, "gr-plan-00000001")
    assert [(e["priority"], e["queue_position"]) for e in listing["runs"]] == list(
        zip(levels, (1, 2, 3, 4), strict=True))


def test_finished_run_has_priority_but_no_place(tmp_path, capsys):
    # covers: BO-4600f-2
    # angle: boundary
    medium = ranks.ids("UXP-700a", 6)
    at = "2026-12-22T07:15:00Z"
    finished = {
        DONE: _run(DONE, at, medium, RunStatus.COMPLETED),
        "gr-plan-00000002": _run("gr-plan-00000002", at, medium, RunStatus.CANCELLED),
        "gr-plan-00000003": _run("gr-plan-00000003", at, medium, RunStatus.FAILED,
                                 failure=view.failure(restartable=False)),
        "gr-plan-00000004": _run("gr-plan-00000004", at, medium, RunStatus.FAILED),
    }
    again = _run("gr-plan-00000005", "2026-12-22T09:00:00Z", medium, RunStatus.FAILED,
                 failure=view.failure(restartable=True))
    listing, *_ = _listed(tmp_path, capsys, dict.fromkeys(medium, "medium"),
                          runs=[*finished.values(), again])

    for run_id in finished:
        entry = view.readable(listing, run_id)
        assert (entry["priority"], entry["queue_position"], entry["list_section"]) == (
            "medium", None, "finished"), run_id
    assert ranks.places(listing) == [("gr-plan-00000005", 1)]


def test_reading_priority_changes_no_criteria_or_run_file(tmp_path, capsys, monkeypatch):
    # covers: BO-4600f-2
    # angle: criterion
    wanted = ranks.ids("UXP-500a", 2)
    install, log_root = make_install(tmp_path)
    project = ranks.make_repo(install.parent, dict.fromkeys(wanted, "medium"),
                              {ranks.RESUME_BRANCH: {wanted[0]: "high"}})
    ranks.write_ranked(log_root, RESUME, "2026-12-22T07:20:00Z", wanted,
                       branch=ranks.RESUME_BRANCH)

    def state() -> tuple:
        criteria = snapshot(project / "docs")
        return (criteria, snapshot(log_root), ranks.git(project, "rev-parse", "HEAD"),
                ranks.git(project, "status", "--porcelain"),
                ranks.git(project, "for-each-ref"))

    before = state()
    trace = tmp_path / "git-trace.log"
    monkeypatch.setenv("GIT_TRACE", str(trace))
    listing = ok(["list"], install, capsys)
    monkeypatch.delenv("GIT_TRACE")

    assert state() == before
    commands = trace.read_text(encoding="utf-8", errors="replace") if trace.is_file() else ""
    assert "fetch" not in commands, commands
    assert view.readable(listing, RESUME)["priority"] == "high"


def test_empty_criteria_list_reads_none_and_missing_field_reads_unknown(tmp_path, capsys):
    # covers: BO-4600f-2
    # angle: boundary
    at = "2026-12-22T07:00:00Z"
    listing, *_ = _listed(tmp_path, capsys, {}, runs=[
        _run("gr-plan-00000001", at, []), _run("gr-plan-00000002", at, None)])

    empty = view.readable(listing, "gr-plan-00000001")
    missing = view.readable(listing, "gr-plan-00000002")
    assert (empty["priority"], empty["priority_status"]) == (None, "none")
    assert (missing["priority"], missing["priority_status"]) == (None, "unknown")
    assert missing["priority_reason"], "unknown carries a reason"
