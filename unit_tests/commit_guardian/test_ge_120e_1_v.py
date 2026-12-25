"""GE-120e-1-v: a staged diff that cannot be read is reported as could-not-check.

A small driver wraps subprocess.run so that only the chosen 'git diff --cached'
patch read fails, then runs the real check with runpy as __main__. Every other
git call reaches real git.
"""

from __future__ import annotations

import re
from pathlib import Path

from unit_tests.commit_guardian import _ge_120e_1_git_support as support

_RESULT_COULD_NOT_CHECK = "RESULT: could_not_check"
_CASES = ("oserror", "nonzero", "timeout", "no_text", "decode")
_CAUSES = {
    "oserror": r"ge120-cause-oserror",
    "nonzero": r"ge120-cause-stderr|\b128\b",
    "timeout": r"timed out|timeout",
    "no_text": r"\bno\b.{0,20}\b(text|output|stdout|diff)\b|\bnone\b"
    r"|without.{0,20}(text|output|stdout)|empty (output|stdout)",
    "decode": r"ge120-cause-decode|decod",
}
_COMMAND = r"git diff(?: --?[\w=-]+)* --cached"

_DRIVER = '''
import runpy
import subprocess
import sys

check, case, target, hits = sys.argv[1:5]
real_run = subprocess.run


def fake_run(args, *pargs, **kwargs):
    words = [str(a) for a in args]
    patch_read = (
        "diff" in words and "--cached" in words
        and "--name-only" not in words and "--name-status" not in words
    )
    if target == "git_dir":
        chosen = "--git-dir" in words
    else:
        chosen = patch_read and ("MERGE_HEAD" in words) == (target == "merge")
    if not chosen:
        return real_run(args, *pargs, **kwargs)
    with open(hits, "a", encoding="utf-8") as handle:
        handle.write("hit\\n")
    if case == "oserror":
        raise OSError(2, "ge120-cause-oserror")
    if case == "timeout":
        raise subprocess.TimeoutExpired(args, 30)
    if case == "decode":
        raise UnicodeDecodeError("utf-8", b"\\x97", 0, 1, "ge120-cause-decode")
    if case == "no_text":
        return subprocess.CompletedProcess(args, 0, stdout=None, stderr="")
    if kwargs.get("check"):
        raise subprocess.CalledProcessError(128, args, "", "fatal: ge120-cause-stderr")
    return subprocess.CompletedProcess(args, 128, stdout="", stderr="fatal: ge120-cause-stderr")


subprocess.run = fake_run
sys.path.insert(0, check.rsplit("/", 1)[0])
sys.argv = [check]
runpy.run_path(check, run_name="__main__")
'''


def _ordinary_repo(tmp_path: Path) -> Path:
    root = support.make_base_repo(tmp_path / "ordinary")
    support.stage_change(root, weaken=True)
    return root


def _merge_repo(tmp_path: Path) -> Path:
    root = support.make_base_repo(tmp_path / "merge")
    support.start_merge(root, {"incoming.txt": "carried in\n"})
    support.stage_change(root, weaken=True)
    return root


def _run_failing(tmp_path: Path, root: Path, case: str, target: str):
    """Run the check with the *target* patch read failing as *case*."""
    driver = tmp_path / "driver.py"
    driver.write_text(_DRIVER, encoding="utf-8")
    hits = tmp_path / f"hits_{root.name}_{case}_{target}.txt"
    result = support.run_python(
        [str(driver), support.CHECK.as_posix(), case, target, str(hits)], root,
    )
    assert hits.exists(), f"{case}/{target}: no patch read was failed\n{result.stderr}"
    return result


def _has_outcome(result) -> bool:
    return _RESULT_COULD_NOT_CHECK in result.stdout.splitlines()


def _messages(result) -> list[str]:
    """Every non-empty output line other than the RESULT line."""
    lines = (result.stdout + "\n" + result.stderr).splitlines()
    return [line for line in lines if line.strip() and not line.startswith("RESULT: ")]


def test_failed_full_diff_read_reports_could_not_check(tmp_path: Path):
    # covers: GE-120e-1-v
    # angle: discrimination
    scenarios = ((_ordinary_repo(tmp_path), "full"), (_merge_repo(tmp_path), "merge"))
    failures = []
    for root, target in scenarios:
        for case in _CASES:
            result = _run_failing(tmp_path, root, case, target)
            if not _has_outcome(result):
                failures.append(
                    f"{case}/{target}: rc={result.returncode} {result.stdout!r} {result.stderr!r}"
                )
    assert not failures, "\n".join(failures)


def test_empty_authored_diff_is_not_a_failed_read(tmp_path: Path):
    # covers: GE-120e-1-v
    # angle: boundary
    root = support.make_base_repo(tmp_path / "merge")
    support.start_merge(
        root,
        {
            support.PROD_REL: "VALUE = 3\n",
            support.TEST_REL: 'def test_probe():\n    pytest.skip("theirs")\n',
        },
        author_commit=False,
    )

    read_and_empty = support.run_check(root)

    output = read_and_empty.stdout + read_and_empty.stderr
    assert read_and_empty.returncode == 0, output
    assert _RESULT_COULD_NOT_CHECK not in output, output
    assert read_and_empty.stdout.splitlines() == ["RESULT: nothing_to_inspect"], output

    # The other side of the boundary: the same empty scope, but the read failed.
    failed = _run_failing(tmp_path, root, "nonzero", "merge")

    output = failed.stdout + failed.stderr
    assert failed.returncode == 0, output
    assert _has_outcome(failed), output
    assert "RESULT: nothing_to_inspect" not in output, output


def test_git_diff_error_from_real_git_reports_could_not_check(tmp_path: Path):
    # covers: GE-120e-1-v
    # angle: reachability
    root = _ordinary_repo(tmp_path)

    result = support.run_check(root, {"GIT_EXTERNAL_DIFF": "false"})

    output = result.stdout + result.stderr
    assert _has_outcome(result), output
    assert re.search(_COMMAND, output), output
    assert "Traceback" not in output, output


def test_failed_read_prints_one_message_naming_command_and_cause(tmp_path: Path):
    # covers: GE-120e-1-v
    # angle: discrimination
    scenarios = ((_ordinary_repo(tmp_path), "full"), (_merge_repo(tmp_path), "merge"))
    failures = []
    for root, target in scenarios:
        for case in _CASES:
            result = _run_failing(tmp_path, root, case, target)
            messages = _messages(result)
            ok = (
                len(messages) == 1
                and re.search(_COMMAND, messages[0])
                and ("MERGE_HEAD" in messages[0]) == (target == "merge")
                and re.search(_CAUSES[case], messages[0], re.IGNORECASE)
            )
            if not ok:
                failures.append(f"{case}/{target}: {messages!r}")
    assert not failures, "\n".join(failures)


def test_failed_git_dir_read_names_its_command_and_cause(tmp_path: Path):
    # covers: GE-120e-1-v
    # angle: discrimination
    root = _merge_repo(tmp_path)
    failures = []
    for case in _CASES:
        result = _run_failing(tmp_path, root, case, "git_dir")
        messages = _messages(result)
        ok = (
            result.returncode == 0
            and _has_outcome(result)
            and len(messages) == 1
            and "git rev-parse --git-dir" in messages[0]
            and re.search(_CAUSES[case], messages[0], re.IGNORECASE)
        )
        if not ok:
            failures.append(f"{case}: rc={result.returncode} {messages!r}")
    assert not failures, "\n".join(failures)


def test_every_failed_read_shape_prints_no_traceback(tmp_path: Path):
    # covers: GE-120e-1-v
    # angle: discrimination
    root = _merge_repo(tmp_path)
    failures = []
    for target in ("full", "merge"):
        for case in _CASES:
            result = _run_failing(tmp_path, root, case, target)
            if "Traceback" in result.stdout + result.stderr:
                failures.append(f"{case}/{target}: {result.stderr[-300:]!r}")
    assert not failures, "\n".join(failures)


def test_full_and_merge_read_failures_give_same_outcome_and_message_kind(tmp_path: Path):
    # covers: GE-120e-1-v
    # angle: discrimination
    root = _merge_repo(tmp_path)

    def shape(result) -> tuple:
        masked = [
            re.sub(r",? ?'?MERGE_HEAD'?", "", message) for message in _messages(result)
        ]
        outcomes = [ln for ln in result.stdout.splitlines() if ln.startswith("RESULT: ")]
        return result.returncode, outcomes, masked

    failures = []
    for case in _CASES:
        full = shape(_run_failing(tmp_path, root, case, "full"))
        merge = shape(_run_failing(tmp_path, root, case, "merge"))
        expected = (0, [_RESULT_COULD_NOT_CHECK])
        if full != merge or full[:2] != expected:
            failures.append(f"{case}: full={full!r} merge={merge!r}")
    assert not failures, "\n".join(failures)


def test_commit_goes_ahead_when_the_diff_cannot_be_read(tmp_path: Path):
    # covers: GE-120e-1-v
    # angle: discrimination
    scenarios = ((_ordinary_repo(tmp_path), "full"), (_merge_repo(tmp_path), "merge"))
    failures = []
    for root, target in scenarios:
        for case in _CASES:
            result = _run_failing(tmp_path, root, case, target)
            if result.returncode != 0 or not _has_outcome(result):
                failures.append(f"{case}/{target}: rc={result.returncode} {result.stdout!r}")
    assert not failures, "\n".join(failures)
