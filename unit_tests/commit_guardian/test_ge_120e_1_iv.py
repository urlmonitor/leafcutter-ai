"""GE-120e-1-iv: the contract-shrinking check reads non-ASCII staged diffs in full.

Real git repositories; the check runs as a subprocess with a locale encoding
that is not UTF-8 and no encoding override.
"""

from __future__ import annotations

import sys
from pathlib import Path

from unit_tests.build_orchestration._workspace_maker_fixtures import link_checkout
from unit_tests.commit_guardian import _ge_120e_1_git_support as support


def _assert_blocked_on(result, expected: list[str]) -> None:
    output = result.stdout + result.stderr
    assert result.returncode == 1, output
    assert "[contract-shrinking guard] BLOCKED" in result.stdout, output
    assert support.weakened_files(result.stdout) == expected, output
    assert "Traceback" not in output, output


def _assert_read_as_utf8(result) -> None:
    """A wrong decoding would garble or cut the deleted test's name."""
    assert r"test function deleted: 'test_\u0142'" in result.stdout, result.stdout


def _assert_checked(result) -> None:
    output = result.stdout + result.stderr
    assert "could not" not in output.lower(), output
    assert "RESULT: could_not_check" not in output, output


def test_ordinary_commit_with_non_ascii_diff_still_blocks_added_skip(tmp_path: Path):
    # covers: GE-120e-1-iv
    # angle: discrimination
    root = support.make_base_repo(tmp_path / "repo")
    support.commit_non_ascii_test(root)
    support.stage_change(root, weaken=True, non_ascii=True)

    result = support.run_check(root)

    _assert_blocked_on(result, [support.TEST_REL])
    assert "pytest.skip added" in result.stdout, result.stdout
    _assert_read_as_utf8(result)
    _assert_checked(result)


def test_non_ascii_diff_check_reachable_from_real_entry_point(tmp_path: Path):
    # covers: GE-120e-1-iv
    # angle: reachability
    root = support.make_base_repo(tmp_path / "repo")
    support.stage_change(root, weaken=True, non_ascii=True)

    for cwd in (root, root / "src"):
        result = support.run_check(cwd)
        _assert_blocked_on(result, [support.TEST_REL])


def test_blocked_report_names_a_deleted_test_the_console_cannot_encode(tmp_path: Path):
    # covers: GE-120e-1-iv
    # angle: boundary
    root = support.make_base_repo(tmp_path / "repo")
    support.commit_non_ascii_test(root)
    support.stage_change(root, weaken=False)

    result = support.run_check(root)

    output = result.stdout + result.stderr
    assert "Traceback" not in output, output
    assert result.returncode == 1, output
    _assert_read_as_utf8(result)


def test_ordinary_commit_with_non_ascii_diff_and_no_weakening_passes_cleanly(tmp_path: Path):
    # covers: GE-120e-1-iv
    # angle: discrimination
    root = support.make_base_repo(tmp_path / "repo")
    support.stage_change(root, weaken=False, non_ascii=True)

    result = support.run_check(root)

    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "Traceback" not in output, output
    _assert_checked(result)


def test_merge_with_non_ascii_authored_change_blocks_added_skip(tmp_path: Path):
    # covers: GE-120e-1-iv
    # angle: discrimination
    root = support.make_base_repo(tmp_path / "repo")
    support.commit_non_ascii_test(root)
    support.start_merge(root, {"incoming.txt": "carried in\n"})
    support.stage_change(root, weaken=True, non_ascii=True)

    result = support.run_check(root)

    _assert_blocked_on(result, [support.TEST_REL])
    assert "pytest.skip added" in result.stdout, result.stdout
    _assert_read_as_utf8(result)
    _assert_checked(result)
    assert "could not derive" not in result.stderr, result.stderr


def test_merge_in_linked_worktree_with_non_ascii_path_keeps_author_scoping(tmp_path: Path):
    # covers: GE-120e-1-iv
    # angle: discrimination
    main = support.make_base_repo(tmp_path / "repo")
    linked = tmp_path / "wt_\u2190_linked"
    link_checkout(main, ["-q", "-b", "author", str(linked)], env=support.child_env())
    support.start_merge(
        linked,
        {support.INCOMING_TEST_REL: 'def test_incoming():\n    pytest.skip("theirs")\n'},
    )
    git_dir = support.git(linked, "rev-parse", "--git-dir")
    assert "\u2190".encode("utf-8") in git_dir, git_dir
    support.stage_change(linked, weaken=True)
    # An ASCII filesystem encoding cannot hold the folder name, so POSIX gets a UTF-8 one.
    posix_locale = None if sys.platform == "win32" else {"LC_ALL": "C.UTF-8"}

    result = support.run_check(linked, posix_locale)

    _assert_blocked_on(result, [support.TEST_REL])
    _assert_checked(result)
