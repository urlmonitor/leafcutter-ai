"""
MODULE: unit_tests/build_orchestration/test_bo_2400a_4_vi.py
GOAL: Tests for criterion BO-2400a-4-vi: a long error text of a failing test keeps
      its end, and a random temp folder name does not change the signature.
"""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT / "scripts" / "build_orchestration"))

from fast_lane import verify_green_and_coverage, verify_red_baseline  # noqa: E402
from unit_tests.build_orchestration._fast_lane_test_support import (  # noqa: E402
    _make_git_worktree,
    _write,
    _write_approved_ac,
)

AC = "BO-93042a-1"
REASON = "Add it to GRAPH_RUN_FILES"


def _answer(tmp_path: Path, name: str, text: str, check=verify_green_and_coverage) -> dict:
    """The answer of *check* on a fresh work tree holding one uncommitted test file."""
    test_root = _make_git_worktree(tmp_path / name) / "tests"
    _write(test_root / "test_boom.py", text)
    if not (tmp_path / "ac").exists():
        _write_approved_ac(tmp_path / "ac", AC)
    return check(ac_ids=[AC], test_root=test_root, ac_root=tmp_path / "ac")


def _failing(name: str, message: str) -> str:
    """One covering test that fails with the expression *message*."""
    return f"def {name}():\n    # covers: {AC}\n    raise AssertionError({message})\n\n\n"


LONG = repr("build failed:\n" + "[INFO] deployed one more file\n" * 100 + REASON)


@pytest.mark.parametrize("check", [verify_green_and_coverage, verify_red_baseline])
def test_a_long_error_keeps_its_start_and_its_end(tmp_path, check):
    # covers: BO-2400a-4-vi
    # angle: criterion
    errors = _answer(tmp_path, "w", _failing("test_boom", LONG), check).get("errors")
    assert errors, "answer has no errors"
    error = errors[0]["error"]
    assert error.startswith("AssertionError: build failed:\n")
    assert error.endswith(REASON)
    mark = re.search(r"(\d+) characters left out", error)
    assert mark, "no mark says how much was left out"
    whole = "AssertionError: " + ast.literal_eval(LONG)
    # What was kept and what was left out add up to the whole text, apart from the mark itself.
    assert 0 <= len(error) + int(mark[1]) - len(whole) <= 40
    assert len(error) <= 600


def test_many_long_errors_keep_their_ends_within_the_size_limit(tmp_path):
    # covers: BO-2400a-4-vi
    # angle: boundary
    text = "".join(_failing(f"test_boom_{n}", LONG) for n in range(40))
    errors = _answer(tmp_path, "w", text).get("errors")
    assert errors and len(errors) == 40
    assert len(json.dumps(errors)) < 20_000
    for entry in errors:
        assert 150 <= len(entry["error"]) < 600
        assert entry["error"].startswith("AssertionError: build failed")
        assert entry["error"].endswith(REASON)
        assert entry["error"].count("characters left out") == 1


def test_a_short_error_is_given_as_it_is(tmp_path):
    # covers: BO-2400a-4-vi
    # angle: boundary
    errors = _answer(tmp_path, "w", _failing("test_boom", repr("x" * 500))).get("errors")
    assert errors and errors[0]["error"] == "AssertionError: " + "x" * 500


def _signature(tmp_path: Path, tree: str, folder: str, tail: str = "layout") -> str:
    """The signature of a failure that names *folder* directly in the temp folder.

    *tail* follows the folder: a sub folder, or "." for a path that ends a sentence.
    """
    end = tail if tail == "." else "/" + tail
    text = "import os\nimport tempfile\n\n\n" + _failing(
        "test_boom", f"'build failed in ' + os.path.join(tempfile.gettempdir(), {folder!r}) + {end!r}")
    errors = _answer(tmp_path, tree, text).get("errors")
    assert errors, "answer has no errors"
    return errors[0]["signature"]


def test_a_random_folder_name_without_a_digit_does_not_change_the_signature(tmp_path):
    # covers: BO-2400a-4-vi
    # angle: boundary
    """The three names of gr-build-81779219: two of one failure got other signatures."""
    names = ("ywunkw5s", "pld_uiro", "dvwltxlp")
    signatures = {_signature(tmp_path, name, f"leafcutter-unshared-layout-{name}")
                  for name in names}
    assert len(signatures) == 1, signatures


def test_a_random_folder_name_that_ends_a_sentence_does_not_change_the_signature(tmp_path):
    # covers: BO-2400a-4-vi
    # angle: boundary
    signatures = {_signature(tmp_path, name, f"leafcutter-unshared-layout-{name}", ".")
                  for name in ("pld_uiro", "dvwltxlp")}
    assert len(signatures) == 1, signatures


@pytest.mark.parametrize(("one", "other"), [
    ("settings", "defaults"),
    ("pytest-settings.json", "pytest-defaults.json"),
])
def test_an_ordinary_name_in_the_temp_folder_still_tells_failures_apart(tmp_path, one, other):
    # covers: BO-2400a-4-vi
    # angle: discrimination
    assert _signature(tmp_path, "one", one) != _signature(tmp_path, "two", other)
