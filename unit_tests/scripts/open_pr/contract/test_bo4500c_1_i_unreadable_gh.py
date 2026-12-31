"""
MODULE: unit_tests/scripts/open_pr/contract/test_bo4500c_1_i_unreadable_gh.py
GOAL: BO-4500c-1-i - a gh result the step cannot read ends the call failed, never opened or reused:
    JSON that is cut short or is not the shape asked for is step_gh_output_unreadable with the raw
    output in detail, and a workspace with no gh is step_gh_unavailable before anything is sent.
    The review look-up (gh pr list) is the documented exception: BO-4500c-4-i answers it
    step_probe_failed. The REAL step runs as a subprocess against a bare origin and a wrapped fake gh.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the shared open_pr support modules
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "review"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500c_1_support as C  # noqa: E402
import _bo4500c_3_support as T  # noqa: E402
import _bo4500c_support as S  # noqa: E402

REVIEW_42 = T.review(42)
TRUNCATED = 18  # characters of the real repo view document that are printed: '{"defaultBranchRef'


def _truncated_world(tmp_path: Path, name: str = "w") -> S.World:
    """A repository holding open review 42 for the branch, whose repo view prints a cut-short document."""
    world = C.rich(tmp_path, name, existing_prs=[REVIEW_42])
    return C.wrap_gh(world, repo_view={"truncate_to": TRUNCATED})


def test_truncated_json_document_is_failed_unreadable_with_the_output_in_detail(tmp_path):
    # covers: BO-4500c-1-i
    # angle: discrimination
    # catches: a reader that tolerates partial JSON, or a failure answered with another code / without the raw output.
    ans = S.run_answer(_truncated_world(tmp_path))
    assert (ans["status"], ans["reason_code"]) == ("failed", "step_gh_output_unreadable"), ans
    assert '{"defaultBranchRef' in ans["detail"] and ans["detail"].startswith("$ gh repo view"), ans
    assert ans["pr_number"] is None and ans["pr_url"] is None and ans["path_used"] is None, ans


def test_document_of_the_wrong_shape_is_failed_unreadable(tmp_path):
    # covers: BO-4500c-1-i
    # angle: discrimination
    # catches: a reader that takes any complete JSON as the answer it asked for (a list where an object is due).
    world = C.wrap_gh(C.rich(tmp_path, "shape"), repo_view={"truncate_to": 0})  # prints nothing at all
    empty = S.run_answer(world)
    assert (empty["status"], empty["reason_code"]) == ("failed", "step_gh_output_unreadable"), empty
    for i, printed in enumerate(("[]", '{"defaultBranchRef": null}', '{"defaultBranchRef": {"name": ""}}')):
        other = C.wrap_gh(C.rich(tmp_path, f"shape{i}"), repo_view={"print": printed})
        ans = S.run_answer(other)
        assert (ans["status"], ans["reason_code"]) == ("failed", "step_gh_output_unreadable"), (printed, ans)


def test_truncated_document_neither_opens_nor_reuses_on_the_readable_part(tmp_path):
    # covers: BO-4500c-1-i
    # angle: criterion
    # catches: acting on the readable prefix: reusing review 42 (it names the branch) or creating a review.
    world = _truncated_world(tmp_path)
    refs_before = world.origin_refs()
    ans = S.run_answer(world)
    assert ans["status"] == "failed" and ans["status"] not in ("opened", "reused"), ans
    assert T.gh_calls(world, "pr", "create") == [] and T.creations(world) == []
    assert world.state()["created"] == []
    assert world.origin_refs() == refs_before


def test_review_lookup_keeps_step_probe_failed_not_gh_output_unreadable(tmp_path):
    # covers: BO-4500c-1-i
    # angle: discrimination
    # catches: the documented exception being lost: BO-4500c-4-i (done) answers an unreadable look-up step_probe_failed.
    world = C.wrap_gh(C.rich(tmp_path, "lookup", existing_prs=[REVIEW_42]), pr_list={"truncate_to": 60})
    ans = S.run_answer(world)
    assert (ans["status"], ans["reason_code"]) == ("failed", "step_probe_failed"), ans
    assert T.gh_calls(world, "pr", "create") == []


def test_missing_gh_is_failed_gh_unavailable_without_a_traceback(tmp_path):
    # covers: BO-4500c-1-i
    # angle: criterion
    # catches: an uncaught OSError (a traceback and an empty stdout) or another code for a missing executable.
    world = C.rich(tmp_path, "nogh")
    done = world.run(env=C.env_without_gh(world))
    ans = S.answer_of(done)
    assert (ans["status"], ans["reason_code"]) == ("failed", "step_gh_unavailable"), ans
    assert done.returncode == 1
    assert "Traceback" not in done.stderr, done.stderr


def test_missing_gh_sends_nothing_to_the_remote(tmp_path):
    # covers: BO-4500c-1-i
    # angle: discrimination
    # catches: the push happening before gh is known to be there (a branch left on the remote without a review).
    world = C.rich(tmp_path, "nogh-push")
    refs_before = world.origin_refs()
    ans = S.answer_of(world.run(env=C.env_without_gh(world)))
    assert ans["reason_code"] == "step_gh_unavailable", ans
    assert world.origin_refs() == refs_before
    assert S.BRANCH not in world.origin_refs()
    assert "push" not in world.kinds(), world.kinds()


def test_open_pr_cli_run_without_gh_is_reachable_and_fails_closed(tmp_path):
    # covers: BO-4500c-1-i
    # angle: reachability
    # catches: a code path that only exists in-process: the real command line, real argv, no gh on PATH.
    world = C.rich(tmp_path, "cli-nogh")
    done = subprocess.run(world.argv(), cwd=world.workspace, env=C.env_without_gh(world), capture_output=True,
                          text=True, check=False, timeout=60, stdin=subprocess.DEVNULL)
    ans = json.loads(done.stdout)
    assert ans["status"] == "failed" and ans["reason_code"] == "step_gh_unavailable", ans
    assert done.returncode == 1
