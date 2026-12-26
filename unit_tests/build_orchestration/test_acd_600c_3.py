"""
MODULE: unit_tests/build_orchestration/test_acd_600c_3.py
GOAL: ACD-600c-3 -- the fast lane closes finished parents after its built set and
    before its commit, and reports which parents closed and which stay open.
ARCHITECTURE: Scratch git repository; real claim and mark_done subprocesses; the
    real fast-lane-ship.js template under the engine harness.
"""

from __future__ import annotations

import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _acd_600c_3_helpers as h  # noqa: E402

for _sub in ("ac_store", "commit_guardian"):
    _dir = str(h.REPO_ROOT / "scripts" / _sub)
    if _dir not in sys.path:
        sys.path.append(_dir)


@pytest.fixture
def base() -> Iterator[Path]:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        yield Path(tmp).resolve()


def _claimed_repo(base: Path, **kwargs: object) -> h.Repo:
    repo = h.Repo(base, **kwargs)
    repo.claim(h.LAST)
    return repo


def test_lane_commit_command_closes_the_finished_parent_before_the_commit(base: Path) -> None:
    # covers: ACD-600c-3
    # angle: reachability
    repo = _claimed_repo(base)
    head_before = repo.head()

    prompt = h.prompt_of(h.run_lane(repo), "fastlane-commit")
    command = h.command_in(prompt, "mark_done")
    proc, answer = repo.lane(*command)

    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert repo.work_status(h.PARENT) == "done", f"the lane's mark_done left the parent open: {answer}"
    assert repo.head() == head_before, "the parent must be closed before the commit is made"
    mark_at = prompt.index("mark_done --ac-ids")
    assert mark_at < prompt.index("Stage every change") < prompt.index("Commit it"), prompt


def test_one_commit_holds_the_last_child_and_its_parent(base: Path) -> None:
    # covers: ACD-600c-3
    # angle: real_artifact
    repo = _claimed_repo(base)
    proc, answer = repo.mark_done()
    assert proc.returncode == 0, (proc.stdout, proc.stderr)

    repo.commit_all("fast-lane build")

    committed = set(repo.git("show", "--name-only", "--pretty=format:", "HEAD").split())
    assert {repo.rel(h.LAST), repo.rel(h.PARENT)} <= committed, (committed, answer)
    for ac_id in (h.LAST, h.PARENT):
        text = repo.git("show", f"HEAD:{repo.rel(ac_id)}")
        assert yaml.safe_load(text)["work_status"] == "done", ac_id
    assert repo.rel(h.SIBLING) not in committed
    assert repo.rel(h.GOAL) not in committed


def test_commit_hook_and_pull_request_check_both_accept_the_closed_parent(base: Path) -> None:
    # covers: ACD-600c-3
    # angle: criterion
    repo = _claimed_repo(base)
    proc, answer = repo.mark_done()
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert repo.work_status(h.PARENT) == "done", f"the parent was not closed: {answer}"

    from check_done_proof import check_changed_done_acs, check_staged_done_proofs

    changed = [repo.path(h.LAST), repo.path(h.PARENT)]
    assert check_staged_done_proofs(changed, test_root=repo.root) == []
    assert check_changed_done_acs(changed, ac_root=repo.ac_root, test_root=repo.root) == []


def test_lane_result_names_closed_and_open_parents_from_the_real_mark_done_answer(base: Path) -> None:
    # covers: ACD-600c-3
    # angle: reachability
    repo = _claimed_repo(base)
    _, answer = repo.mark_done()
    assert "parents" in answer, f"mark_done reports no parents: {answer}"

    reported = h.run_lane(
        repo, {"status": "ok", "message": "committed", "parents": answer["parents"]}
    )
    silent = h.run_lane(repo, {"status": "ok", "message": "committed"})

    payload = reported.result
    assert [e["id"] for e in payload.get("closed_parents") or []] == [h.PARENT], payload
    still_open = {e["id"]: e for e in payload.get("open_parents") or []}
    assert h.GOAL in still_open, payload
    assert h.SIBLING in [c["id"] for c in still_open[h.GOAL]["children"]], still_open
    for key in ("closed_parents", "open_parents"):
        assert key in silent.result, f"{key} missing when the commit reply carried no parents"
        assert silent.result[key] is None, f"{key}: not reported must not look like none"
    prompt = h.prompt_of(reported, "fastlane-commit")
    asking = [ln for ln in prompt.splitlines() if "parents" in ln]
    assert any("unchanged" in ln or "verbatim" in ln for ln in asking), prompt


def test_parent_with_an_open_child_is_not_part_of_the_commit(base: Path) -> None:
    # covers: ACD-600c-3
    # angle: criterion
    repo = _claimed_repo(base, open_leaf=h.EARLIER)
    parent_before = repo.bytes_of(h.PARENT)

    proc, answer = repo.mark_done()
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    repo.commit_all("fast-lane build")

    assert "parents" in answer, f"mark_done never judged the parent: {answer}"
    assert [e["id"] for e in answer["parents"]["not_closed"]] == [h.PARENT], answer
    assert repo.bytes_of(h.PARENT) == parent_before
    committed = set(repo.git("show", "--name-only", "--pretty=format:", "HEAD").split())
    assert repo.rel(h.LAST) in committed, committed
    assert repo.rel(h.PARENT) not in committed, committed


def test_stale_guard_failure_runs_no_parent_rollup(base: Path) -> None:
    # covers: ACD-600c-3
    # angle: discrimination
    answers = {}
    for name, covered in (("stale", False), ("control", True)):
        (base / name).mkdir()
        repo = h.Repo(base / name)
        repo.record(h.UNRELATED, level="L2", work_status="todo")
        if covered:
            repo.cover("test_unrelated.py", [h.UNRELATED])
        repo.claim(h.LAST, h.UNRELATED)
        before = repo.bytes_of(h.PARENT)
        proc, answer = repo.mark_done(h.LAST, h.UNRELATED)
        answers[name] = (repo, before, proc, answer)

    repo, before, proc, answer = answers["stale"]
    assert proc.returncode == 1 and answer["stale"] == [h.UNRELATED], answer
    assert repo.work_status(h.LAST) == "done", "the built leaf makes the parent closable"
    assert repo.bytes_of(h.PARENT) == before, "no roll-up may run when the guard failed"
    repo, _, proc, answer = answers["control"]
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert repo.work_status(h.PARENT) == "done", f"control: the parent must close: {answer}"


def test_open_sibling_leaves_the_run_successful_and_is_named_in_the_result(base: Path) -> None:
    # covers: ACD-600c-3
    # angle: reachability
    repo = _claimed_repo(base, open_leaf=h.EARLIER)
    proc, answer = repo.mark_done()

    assert proc.returncode == 0 and answer["all_done"] is True, (answer, proc.stderr)
    assert "parents" in answer, f"mark_done reports no parents: {answer}"
    entry = {e["id"]: e for e in answer["parents"]["not_closed"]}[h.PARENT]
    assert [c["id"] for c in entry["children"]] == [h.EARLIER], entry

    result = h.run_lane(repo, {"status": "ok", "message": "committed", "parents": answer["parents"]})

    assert result.result["status"] == "ok", result.result
    assert result.result.get("open_parents") == answer["parents"]["not_closed"], result.result


def test_lane_result_names_the_error_when_closing_parents_failed(base: Path) -> None:
    # covers: ACD-600c-3-ii
    # angle: reachability
    repo = h.Repo(base)
    error = "closing parents failed: record is locked"
    parents: dict[str, list[dict]] = {"closed": [], "not_closed": []}
    replies: dict[str, dict] = {
        "failed": {"parents": {**parents, "error": error}},
        "no_error": {"parents": {**parents, "error": None}},
        "no_parents": {},
    }

    results = {
        name: h.run_lane(repo, {"status": "ok", "message": "committed", **extra}).result
        for name, extra in replies.items()
    }

    assert results["failed"].get("parents_error") == error, results["failed"]
    for name in ("no_error", "no_parents"):
        assert "parents_error" in results[name], f"{name}: {results[name]}"
        assert results[name]["parents_error"] is None, f"{name}: {results[name]}"
    for name, payload in results.items():
        assert payload["status"] == "ok", f"{name}: {payload}"
