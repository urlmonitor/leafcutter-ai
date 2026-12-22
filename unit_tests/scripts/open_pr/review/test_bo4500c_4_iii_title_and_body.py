"""
MODULE: unit_tests/scripts/open_pr/review/test_bo4500c_4_iii_title_and_body.py
GOAL: BO-4500c-4-iii - the caller's title and body reach the repository exactly as given on both
    creation paths (command line and REST), by file and never through a shell; an input that is
    missing, unreadable or empty is a policy refusal that sends nothing; the step adds, removes and
    rewords nothing. The REAL step runs as a subprocess; the stateful fake gh stores what it received.
"""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the shared open_pr support modules
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500c_3_support as T  # noqa: E402
import _bo4500c_4_support as F  # noqa: E402
import _bo4500c_support as S  # noqa: E402


def _both(tmp_path: Path, tag: str) -> dict[str, S.World]:
    """Two repositories: one whose CLI creation works, one whose CLI creation fails with the EMU error."""
    return {"cli": F.rich_world(tmp_path, f"{tag}-cli"),
            "rest": F.rich_world(tmp_path, f"{tag}-rest", create_error=F.EMU_TEXT)}


def _publish(world: S.World, *, title: str = F.AWKWARD_TITLE, body: str = F.AWKWARD_BODY,
             title_file: str | None = None, env: dict | None = None) -> dict:
    """Run the step with *body* in a file; the title as an argument, or in a file when *title_file* is its text."""
    body_path = F.write(world.root / "awkward-body.md", body)
    if title_file is None:
        argv = F.argv_for(world, title=title, body=body_path)
    else:
        argv = F.argv_for(world, title=None, title_file=F.write(world.root / "title.txt", title_file), body=body_path)
    return S.run_answer(world, argv=argv, env=env)


def _refusal_worlds(tmp_path: Path) -> dict[str, tuple[S.World, list[str]]]:
    """Every input fault with the world and command line that carries it."""
    out: dict[str, tuple[S.World, list[str]]] = {}

    def world(name: str) -> S.World:
        return F.rich_world(tmp_path, name)

    w = world("nobody")
    out["policy_body_file_missing"] = (w, F.argv_for(w, body=None))
    w = world("notfound")
    out["policy_body_file_not_found"] = (w, F.argv_for(w, body=w.root / "no-such-body.md"))
    w = world("locked")
    locked = F.write(w.root / "locked.md", "text\n")
    locked.chmod(0)
    assert not os.access(locked, os.R_OK), "the unreadable-file fixture needs a user that is not root"
    out["policy_body_file_unreadable"] = (w, F.argv_for(w, body=locked))
    w = world("empty")
    out["policy_body_file_empty"] = (w, F.argv_for(w, body=F.write(w.root / "empty.md", "")))
    w = world("notitle")
    out["policy_title_missing"] = (w, F.argv_for(w, title=None))
    return out


def test_description_read_back_equals_the_body_file_on_cli_and_rest_paths(tmp_path):
    # covers: BO-4500c-4-iii
    # angle: discrimination
    # catches: a step that passes the body through a shell, a heredoc or an inline value and so changes it.
    for path, world in _both(tmp_path, "body").items():
        ans = _publish(world)
        assert (ans["status"], ans["path_used"]) == ("opened", path), ans
        assert F.published(world)["body"] == F.AWKWARD_BODY, path


def test_title_read_back_equals_the_given_title_exactly(tmp_path):
    # covers: BO-4500c-4-iii
    # angle: discrimination
    # catches: a step that escapes, strips or re-quotes the title on either path, as an argument or from a file.
    for path, world in _both(tmp_path, "title").items():
        for given, kwargs in (("argument", {}), ("file", {"title_file": F.AWKWARD_TITLE + "\n"})):
            assert _publish(F.forget_reviews(world), **kwargs)["status"] == "opened"
            assert F.published(world)["title"] == F.AWKWARD_TITLE, (given, path)


def test_no_command_named_in_description_or_title_is_run(tmp_path):
    # covers: BO-4500c-4-iii
    # angle: discrimination
    # catches: a step that runs text through a shell, so $(...) or backticks in a title or body execute.
    for path, world in _both(tmp_path, "sentinel").items():
        mark = world.root / "sentinel-ran"
        script = world.bin / "sentinel_cmd"
        script.write_text(f"#!{sys.executable}\nopen({str(mark)!r}, 'w').write('ran')\n")
        script.chmod(script.stat().st_mode | stat.S_IEXEC)
        body = "Run $(sentinel_cmd) and `sentinel_cmd` now\n"
        ans = _publish(world, title="Title with $(sentinel_cmd) and `sentinel_cmd`", body=body)
        assert ans["status"] == "opened", ans
        assert not mark.exists(), f"{path}: a command named in the title or body was run"
        assert F.published(world)["body"] == body


def test_description_reaches_gh_by_file_never_inline(tmp_path):
    # covers: BO-4500c-4-iii
    # angle: discrimination
    # catches: a step that hands the body to gh as an option value, a REST field given inline, stdin or the environment.
    for path, world in _both(tmp_path, "byfile").items():
        body_path = F.write(world.root / "awkward-body.md", F.AWKWARD_BODY)
        ans = S.run_answer(world, argv=F.argv_for(world, body=body_path))
        assert ans["status"] == "opened", ans
        call = (T.gh_calls(world, "pr", "create") if path == "cli" else F.rest_posts(world))[-1]
        if path == "cli":
            assert Path(T.option_value(call, "--body-file")).resolve() == body_path.resolve(), call
        else:
            assert F.fields_of(call)["body"] == f"@{body_path.resolve()}", call
        assert not [a for a in call if a in ("--body", "-b")], call
        inline = [a for a in call if F.MARKER in a or 'say "hello" twice' in a
                  or (a.startswith("body=") and not a.startswith("body=@"))]
        assert not inline, call
        for row in world.calls():
            if row["tool"] == "gh":
                assert row["marked_env"] == [] and row["stdin_len"] == 0, row


def test_each_body_file_fault_has_its_own_policy_code(tmp_path):
    # covers: BO-4500c-4-iii
    # angle: discrimination
    # catches: one shared code for all body faults, a code outside the contract, or a body judged by its text not its bytes.
    for code, (world, argv) in _refusal_worlds(tmp_path).items():
        if code == "policy_title_missing":
            continue
        ans = S.run_answer(world, argv=argv)
        assert (ans["status"], ans["reason_code"]) == ("refused", code), ans
    spaces = F.rich_world(tmp_path, "spaces")
    ans = S.run_answer(spaces, argv=F.argv_for(spaces, body=F.write(spaces.root / "spaces.md", " \n")))
    assert ans["status"] == "opened", ans  # empty is judged on bytes: a file holding only a newline is not empty


def test_input_refusals_send_nothing_and_open_no_review(tmp_path):
    # covers: BO-4500c-4-iii
    # angle: discrimination
    # catches: a step that pushes the branch or looks a review up before it has checked its inputs.
    for code, (world, argv) in _refusal_worlds(tmp_path).items():
        refs = world.origin_refs()
        ans = S.run_answer(world, argv=argv)
        assert ans["status"] == "refused", (code, ans)
        T.assert_nothing_sent_no_review(world, refs)
        assert T.gh_calls(world) == [], (code, T.gh_calls(world))


def test_missing_or_blank_title_is_refused_policy_title_missing(tmp_path):
    # covers: BO-4500c-4-iii
    # angle: discrimination
    # catches: a step that publishes a blank title, or invents a code (policy_title_not_found) for a title file it cannot read.
    blank = F.rich_world(tmp_path, "blank")
    spaces_file = F.write(blank.root / "blank-title.txt", "  \n")
    faults = {
        "no title": (F.argv_for(blank, title=None), "--title"),
        "spaces": (F.argv_for(blank, title="   "), "--title"),
        "blank file": (F.argv_for(blank, title=None, title_file=spaces_file), "--title-file"),
        "no such file": (F.argv_for(blank, title=None, title_file=blank.root / "gone.txt"), "--title-file"),
    }
    for name, (argv, source) in faults.items():
        refs = blank.origin_refs()
        ans = S.run_answer(blank, argv=argv)
        assert (ans["status"], ans["reason_code"]) == ("refused", "policy_title_missing"), (name, ans)
        assert source in ans["reason"], (name, ans)
        T.assert_nothing_sent_no_review(blank, refs)


def test_step_adds_removes_and_rewords_nothing_in_title_or_description(tmp_path):
    # covers: BO-4500c-4-iii
    # angle: criterion
    # catches: a footer, prefix or trailer, a stripped trailing newline or blank lines, or a padded title that is trimmed.
    body = "\n\nfirst line  \n\n  indented\n\n\n"
    padded = "  padded title  "
    for path, world in _both(tmp_path, "exact").items():
        assert _publish(world, title=padded, body=body)["status"] == "opened"
        made = F.published(world)
        assert (made["title"], made["body"]) == (padded, body), (path, made)
    world = F.rich_world(tmp_path, "title-files")  # only ONE trailing newline of a title file is removed
    assert _publish(world, title_file="T\n\n")["status"] == "opened"
    assert F.published(world)["title"] == "T\n"


def test_open_pr_cli_publishes_the_awkward_body_end_to_end(tmp_path):
    # covers: BO-4500c-4-iii
    # angle: reachability
    # catches: a command-line entry whose published description differs from the body file it was given.
    world = F.rich_world(tmp_path)
    body_path = F.write(world.root / "awkward-body.md", F.AWKWARD_BODY)
    result = world.run(argv=F.argv_for(world, title=F.AWKWARD_TITLE, body=body_path))
    ans = S.answer_of(result)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert ans["status"] == "opened", ans
    assert F.published(world)["body"] == body_path.read_bytes().decode("utf-8")
