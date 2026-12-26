"""BO-4600f-2 / -ii: a recorded ready workspace is read, and a criterion that cannot be read
makes only its own run unknown."""

from __future__ import annotations

import stat

from tests.kernel import run_priority_support as ranks
from tests.kernel import run_view_support as view
from tests.kernel.run_list_support import make_install, ok, set_maker_answer, write_run

_STARTED = "2026-12-22T07:00:00Z"


def test_recorded_ready_workspace_is_read_for_a_branch_the_main_checkout_lacks(
    tmp_path, capsys,
):
    # covers: BO-4600f-2
    # angle: boundary
    install, log_root = make_install(tmp_path)
    project = ranks.make_repo(install.parent, {"UXP-1-1": "low"})
    workspace = tmp_path / "workspace"
    ranks.git(project, "clone", "-q", "-c", "core.autocrlf=false", str(project), str(workspace))
    for key, value in (("user.email", "w@example.invalid"), ("user.name", "W")):
        ranks.git(workspace, "config", key, value)
    ranks.git(workspace, "checkout", "-q", "-b", "ac/only-here")
    ranks.put_criteria(workspace, {"UXP-1-1": "critical"})
    ranks.commit(workspace, "raise the priority")
    recorded = {"kind": "feature", "slug": "only-here", "branch": "ac/only-here",
                "path": str(workspace)}
    set_maker_answer(install / "scripts", [{**recorded, "state": "ready"}])
    ranks.write_ranked(log_root, "gr-plan-00000001", _STARTED, ["UXP-1-1"],
                       branch="ac/only-here", workspaces=[recorded])

    entry = view.readable(ok(["list"], install, capsys), "gr-plan-00000001")

    assert (entry["priority"], entry["priority_status"]) == ("critical", "set"), entry
    assert entry["priority_basis"]["read_from"] == "ac/only-here"


def test_missing_git_object_makes_only_its_own_run_unknown(tmp_path, capsys):
    # covers: BO-4600f-2-ii
    # angle: failure
    install, log_root = make_install(tmp_path)
    project = ranks.make_repo(install.parent, {"UXP-1-1": "low", "UXP-1-2": "medium"})
    ranks.write_ranked(log_root, "gr-plan-00000001", _STARTED, ["UXP-1-1"])
    ranks.write_ranked(log_root, "gr-plan-00000002", _STARTED, ["UXP-1-2"])
    write_run(log_root, "gr-plan-00000003")
    oid = ranks.git(project, "rev-parse",
                    "main:docs/acceptance-criteria/ui_experience/UXP-1-1.yaml").strip()
    blob = project / ".git" / "objects" / oid[:2] / oid[2:]
    blob.chmod(stat.S_IWRITE | stat.S_IREAD)  # git writes objects read-only
    blob.unlink()

    listing = ok(["list"], install, capsys)

    by_id = view.entries(listing)
    assert sorted(by_id) == ["gr-plan-00000001", "gr-plan-00000002", "gr-plan-00000003"]
    broken = by_id["gr-plan-00000001"]
    assert (broken["priority"], broken["priority_status"]) == (None, "unknown"), broken
    assert broken["priority_reason"]["code"] and broken["priority_reason"]["text"]
    assert by_id["gr-plan-00000002"]["priority"] == "medium"
