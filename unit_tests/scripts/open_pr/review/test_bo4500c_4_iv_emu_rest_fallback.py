"""
MODULE: unit_tests/scripts/open_pr/review/test_bo4500c_4_iv_emu_rest_fallback.py
GOAL: BO-4500c-4-iv - the step falls back to the REST endpoint exactly once, and only when the command-line
    creation failed with the Enterprise Managed User denial of createPullRequest (both markers in the
    one error); any other creation error is failed + step_create_failed with gh's own output, a failed
    fallback is failed + step_rest_fallback_failed with both outputs, and nothing is retried.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the shared open_pr support modules
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500c_3_support as T  # noqa: E402
import _bo4500c_4_support as F  # noqa: E402
import _bo4500c_support as S  # noqa: E402

NOT_THE_DENIAL = (
    "GraphQL: Head sha can't be blank (createPullRequest)",
    "HTTP 401: Bad credentials",
    "could not resolve to a Repository",
    "Enterprise Managed User accounts cannot do this",
    "createPullRequest failed for another reason",
)


def _emu(tmp_path: Path, name: str = "emu", **state) -> S.World:
    return F.rich_world(tmp_path, name, create_error=F.EMU_TEXT, **state)


def test_emu_error_triggers_exactly_one_rest_attempt_with_the_same_inputs(tmp_path):
    # covers: BO-4500c-4-iv
    # angle: criterion
    # catches: a step that makes no REST attempt, two of them, or one with other head / base / title / body file.
    world = _emu(tmp_path)
    argv = F.argv_for(world, title="Add widget export")
    body = Path(argv[argv.index("--body-file") + 1])
    ans = S.run_answer(world, argv=argv)
    assert ans["status"] == "opened", ans
    cli, posts = T.gh_calls(world, "pr", "create"), F.rest_posts(world)
    assert len(cli) == 1 and len(posts) == 1, (cli, posts)
    rest = F.fields_of(posts[0])
    assert posts[0][:4] == ["api", "-X", "POST", "repos/octo/demo/pulls"], posts[0]
    assert rest["head"] == T.option_value(cli[0], "--head") == S.BRANCH
    assert rest["base"] == T.option_value(cli[0], "--base") == "main"
    assert rest["title"] == T.option_value(cli[0], "--title") == "Add widget export"
    assert Path(T.option_value(cli[0], "--body-file")).resolve() == body.resolve()
    assert rest["body"] == f"@{body.resolve()}"


def test_confirmed_rest_creation_is_answered_opened_with_path_used_rest(tmp_path):
    # covers: BO-4500c-4-iv
    # angle: criterion
    # catches: a step that answers opened from the REST reply alone, or that reports path_used cli for a REST creation.
    world = _emu(tmp_path)
    ans = S.run_answer(world)
    made = F.published(world)
    assert (ans["status"], ans["path_used"]) == ("opened", "rest"), ans
    assert (ans["pr_number"], ans["pr_url"]) == (made["number"], made["url"]), ans
    assert made["via"] == "rest"
    unseen = _emu(tmp_path, "unseen", unlisted=True)
    script = F.fast_script(tmp_path, confirmation_attempts=2)
    other = S.run_answer(unseen, script=script)
    assert other["status"] == "failed" and other["reason_code"] == "step_unconfirmed", other
    assert other["pr_number"] is None, other


@pytest.fixture(scope="module")
def plain_runs(tmp_path_factory) -> list[tuple[str, S.World, dict]]:
    """One real run per creation error that is not the denial: (error text, world, answer)."""
    runs = []
    for i, text in enumerate(NOT_THE_DENIAL):
        world = F.rich_world(tmp_path_factory.mktemp(f"plain{i}"), "w", create_error=text)
        runs.append((text, world, S.run_answer(world)))
    return runs


def test_non_emu_creation_errors_make_no_rest_attempt(plain_runs):
    # covers: BO-4500c-4-iv
    # angle: discrimination
    # catches: a step that falls back to REST on "GraphQL", on either denial word alone, or on any creation error.
    for text, world, _ans in plain_runs:
        assert T.gh_calls(world, "api") == [], (text, T.gh_calls(world, "api"))


def test_non_emu_creation_failure_is_failed_create_failed_with_gh_output(plain_runs):
    # covers: BO-4500c-4-iv
    # angle: criterion
    # catches: a step that hides gh's own error behind a REST failure or a generic reason, or uses another code.
    for text, _world, ans in plain_runs:
        assert (ans["status"], ans["reason_code"]) == ("failed", "step_create_failed"), (text, ans)
        assert text in ans["detail"], (text, ans)


def test_cli_emu_error_then_rest_failure_is_failed_rest_fallback_failed_with_both_outputs(tmp_path):
    # covers: BO-4500c-4-iv
    # angle: criterion
    # catches: a step that reports only one of the two failures, or with no command introducing each output.
    world = _emu(tmp_path, rest_error="HTTP 500: Server Error")
    ans = S.run_answer(world)
    assert (ans["status"], ans["reason_code"]) == ("failed", "step_rest_fallback_failed"), ans
    detail = ans["detail"]
    cli_at, rest_at = detail.index("$ gh pr create"), detail.index("$ gh api")
    assert cli_at < rest_at, detail
    assert "Enterprise Managed User" in detail[cli_at:rest_at], detail
    assert "HTTP 500: Server Error" in detail[rest_at:], detail


def test_rest_failure_is_never_retried(tmp_path):
    # covers: BO-4500c-4-iv
    # angle: criterion
    # catches: a step that retries the REST creation (or the CLI one) after the fallback failed.
    world = _emu(tmp_path, rest_error="HTTP 500: Server Error")
    S.run_answer(world)
    assert len(T.creations(world)) == 2
    assert len(T.gh_calls(world, "pr", "create")) == 1 and len(F.rest_posts(world)) == 1


def test_open_pr_cli_falls_back_to_rest_on_the_emu_error_end_to_end(tmp_path):
    # covers: BO-4500c-4-iv
    # covers: BO-2400f-4
    # angle: reachability
    # catches: a command-line entry that never reaches the REST fallback (the old grep-only test could not tell).
    world = _emu(tmp_path)
    result = world.run()
    ans = S.answer_of(result)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert (ans["status"], ans["path_used"]) == ("opened", "rest"), ans
    assert F.published(world)["via"] == "rest"
