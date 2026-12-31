"""
MODULE: unit_tests/build_orchestration/test_bo_2400a_4_v.py
GOAL: Tests for criterion BO-2400a-4-v: the red and green checks of the fast
      lane say what each failing Python test failed with.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_MODULE_DIR = _REPO_ROOT / "scripts" / "build_orchestration"
sys.path.insert(0, str(_MODULE_DIR))

from fast_lane import verify_green_and_coverage, verify_red_baseline  # noqa: E402
from unit_tests.build_orchestration._fast_lane_test_support import (  # noqa: E402
    _make_git_worktree,
    _tag_names,
    _write,
    _write_approved_ac,
)

AC = "BO-93041a-1"

BOOM_TESTS = (
    "import pytest\n"
    "from boom_helper import boom\n"
    "\n\n"
    "def test_plain(tmp_path):\n"
    f"    # covers: {AC}\n"
    "    boom(tmp_path / 'x.json')\n"
    "\n\n"
    "@pytest.mark.parametrize('n', [1, 2])\n"
    "def test_param(tmp_path, n):\n"
    f"    # covers: {AC}\n"
    "    boom(tmp_path / 'x.json')\n"
    "\n\n"
    "def test_long():\n"
    f"    # covers: {AC}\n"
    "    raise AssertionError('L' * 2000)\n"
)

BOOM_HELPER = (
    "def boom(path):\n"
    "    raise FileNotFoundError(f'try 3 found nothing at {path}')\n"
)


def _tree(tmp_path: Path, name: str, files: dict[str, str]) -> Path:
    """Fresh git worktree under tmp_path/name; returns the uncommitted test_root."""
    work = _make_git_worktree(tmp_path / name)
    test_root = work / "tests"
    for fname, text in files.items():
        _write(test_root / fname, text)
    if not (tmp_path / "ac").exists():
        _write_approved_ac(tmp_path / "ac", AC)
    return test_root


def _green(tmp_path: Path, test_root: Path) -> dict:
    return verify_green_and_coverage(
        ac_ids=[AC], test_root=test_root, ac_root=tmp_path / "ac"
    )


def _red(tmp_path: Path, test_root: Path) -> dict:
    return verify_red_baseline(
        ac_ids=[AC], test_root=test_root, ac_root=tmp_path / "ac"
    )


def _line_of_calls(text: str) -> list[int]:
    return [i + 1 for i, ln in enumerate(text.splitlines()) if "boom(tmp_path" in ln]


def _check_entries(errors, names, call_lines):
    assert errors is not None, "answer has no errors key"
    assert sorted(e.get("nodeid") for e in errors) == sorted(names)
    for e in errors:
        nodeid = e["nodeid"]
        assert set(e) >= {"nodeid", "error", "test_line", "raised_at", "signature"}
        assert len(e["error"]) <= 600
        if "::test_long" in nodeid:
            assert len(e["error"]) >= 500
            continue
        assert "try 3 found nothing" in e["error"]
        line = call_lines[0] if "::test_plain" in nodeid else call_lines[1]
        assert f"test_boom.py:{line}" in e["test_line"]
        assert "boom_helper.py:2" in e["raised_at"]


def test_each_failing_test_comes_with_its_error_and_both_lines(tmp_path):
    # covers: BO-2400a-4-v
    # angle: criterion
    files = {"boom_helper.py": BOOM_HELPER, "test_boom.py": BOOM_TESTS}
    calls = _line_of_calls(BOOM_TESTS)
    green = _green(tmp_path, _tree(tmp_path, "g", files))
    # One name per test: a parametrised test is named by one failing case (record, notes).
    assert len(green.get("failing_tests", [])) == 3
    _check_entries(green.get("errors"), green["failing_tests"], calls)
    red = _red(tmp_path, _tree(tmp_path, "r", files))
    red_ids = [e["nodeid"] for e in red.get("red", [])]
    assert len(red_ids) == 3
    _check_entries(red.get("errors"), red_ids, calls)


def _sig(tmp_path: Path, name: str, raise_line: str) -> dict:
    tests = (
        "from boom_helper import boom\n\n\n"
        "def test_boom(tmp_path):\n"
        f"    # covers: {AC}\n"
        "    boom(tmp_path / 'x.py')\n"
    )
    helper = f"def boom(path):\n    {raise_line}\n"
    answer = _green(
        tmp_path, _tree(tmp_path, name, {"boom_helper.py": helper, "test_boom.py": tests})
    )
    errors = answer.get("errors")
    assert errors and len(errors) == 1, answer
    return errors[0]


def test_the_same_failure_in_another_folder_has_the_same_signature(tmp_path):
    # covers: BO-2400a-4-v
    # angle: boundary
    one = _sig(tmp_path, "one", "raise AssertionError(f'Proposal {path} defines no test')")
    two = _sig(tmp_path, "two", "raise AssertionError(f'Proposal {path} defines no test')")
    three = _sig(tmp_path, "three", "raise AssertionError(f'Proposal {path} names no requirement')")
    four = _sig(tmp_path, "four", "raise AssertionError(f'try 4 failed: Proposal {path} defines no test')")
    five = _sig(tmp_path, "five", "raise AssertionError(f'try 3 failed: Proposal {path} defines no test')")
    assert one["test_line"] == two["test_line"] == three["test_line"]
    assert one["error"] != two["error"]
    assert one["signature"] == two["signature"]
    assert str(tmp_path) not in one["signature"]
    assert three["signature"] != one["signature"]
    assert "names no requirement" in three["signature"]
    assert four["signature"] != five["signature"]
    assert "4" in four["signature"] and "3" in five["signature"]


def _counting(counter: Path, name: str, fail: bool) -> str:
    return (
        f"def {name}():\n"
        f"    # covers: {AC}\n"
        f"    with open({str(counter)!r}, 'a') as f:\n"
        "        f.write('x\\n')\n"
        + ("    assert False, 'nope'\n" if fail else "    assert True\n")
    )


def _count(counter: Path) -> int:
    return len(counter.read_text().splitlines()) if counter.exists() else 0


def test_the_texts_change_no_verdict_and_cost_no_second_run(tmp_path):
    # covers: BO-2400a-4-v
    # angle: discrimination
    def build(tag: str):
        counters = {n: tmp_path / f"{tag}_{n}.count" for n in ("a", "b", "ok")}
        text = (
            _counting(counters["a"], "test_fail_a", True)
            + "\n\n"
            + _counting(counters["b"], "test_fail_b", True)
            + "\n\n"
            + _counting(counters["ok"], "test_ok", False)
        )
        return _tree(tmp_path, tag, {"test_counted.py": text}), counters

    root, counters = build("green")
    green = _green(tmp_path, root)
    assert green["green"] is False
    assert green["coverage_ok"] is True
    assert green["uncovered_ac_ids"] == []
    assert _tag_names([{"nodeid": n} for n in green["failing_tests"]]) == {"test_fail_a", "test_fail_b"}
    assert set(green) == {"green", "coverage_ok", "uncovered_ac_ids", "failing_tests", "errors"}
    assert {k: _count(v) for k, v in counters.items()} == {"a": 1, "b": 1, "ok": 1}

    root, counters = build("red")
    red = _red(tmp_path, root)
    assert red["gate_passed"] is True
    assert red["reason"] is None
    assert _tag_names(red["red"]) == {"test_fail_a", "test_fail_b"}
    assert _tag_names(red["green_at_baseline"]) == {"test_ok"}
    assert "errors" in red
    assert {k: _count(v) for k, v in counters.items()} == {"a": 1, "b": 1, "ok": 1}


def test_a_test_that_starts_pytest_itself_sees_its_environment_unchanged(tmp_path, monkeypatch):
    # covers: BO-2400a-4-v
    # angle: failure
    monkeypatch.setenv("PYTEST_ADDOPTS", "-p no:cacheprovider")
    parts = [str(tmp_path / "extra"), os.environ.get("PYTHONPATH", "")]
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(p for p in parts if p))
    before = {k: os.environ.get(k) for k in ("PYTEST_ADDOPTS", "PYTHONPATH")}
    outside = tmp_path / "outside" / "test_outside_pass.py"
    _write(outside, "def test_x():\n    assert True\n")
    dump = tmp_path / "env.json"
    text = (
        "import json, os, subprocess, sys\n\n\n"
        "def test_env():\n"
        f"    # covers: {AC}\n"
        "    json.dump({'a': os.environ.get('PYTEST_ADDOPTS'), 'p': os.environ.get('PYTHONPATH')},\n"
        f"              open({str(dump)!r}, 'w'))\n"
        f"    r = subprocess.run([sys.executable, '-m', 'pytest', '-q', {str(outside)!r}])\n"
        "    assert r.returncode == 0\n\n\n"
        "def test_fail():\n"
        f"    # covers: {AC}\n"
        "    assert False, 'nope'\n"
    )
    answer = _green(tmp_path, _tree(tmp_path, "env", {"test_env.py": text}))
    seen = json.loads(dump.read_text())
    assert seen == {"a": before["PYTEST_ADDOPTS"], "p": before["PYTHONPATH"]}
    assert len(answer["failing_tests"]) == 1 and answer["failing_tests"][0].endswith("::test_fail")
    errors = answer.get("errors")
    assert errors and errors[0]["nodeid"] == answer["failing_tests"][0]
    assert {k: os.environ.get(k) for k in before} == before


def test_an_answer_without_a_failing_test_has_no_errors_key(tmp_path):
    # covers: BO-2400a-4-v
    # angle: boundary
    text = (
        f"def test_one():\n    # covers: {AC}\n    assert True\n\n\n"
        f"def test_two():\n    # covers: {AC}\n    assert True\n"
    )
    green = _green(tmp_path, _tree(tmp_path, "g", {"test_pass.py": text}))
    assert set(green) == {"green", "coverage_ok", "uncovered_ac_ids", "failing_tests"}
    assert green["green"] is True
    red = _red(tmp_path, _tree(tmp_path, "r", {"test_pass.py": text}))
    assert red["reason"] == "all_new_tests_green_at_baseline"
    assert "errors" not in red


@pytest.mark.parametrize("verb", ["verify_red_baseline", "verify_green_and_coverage"])
def test_both_checks_report_the_errors_from_their_command_line(tmp_path, verb):
    # covers: BO-2400a-4-v
    # angle: reachability
    files = {"boom_helper.py": BOOM_HELPER, "test_boom.py": BOOM_TESTS}
    test_root = _tree(tmp_path, verb, files)
    proc = subprocess.run(
        [
            sys.executable,
            str(_MODULE_DIR / "fast_lane.py"),
            verb,
            "--ac-ids", AC,
            "--test-root", str(test_root),
            "--ac-root", str(tmp_path / "ac"),
        ],
        capture_output=True,
        text=True,
    )
    payload = json.loads(proc.stdout)
    errors = payload.get("errors")
    assert errors, proc.stdout + proc.stderr
    assert any("::test_plain" in e["nodeid"] for e in errors)
    assert any("try 3 found nothing" in e["error"] for e in errors)


def test_a_red_check_hands_the_tests_the_same_search_path_as_without_the_texts(
        tmp_path, monkeypatch):
    # covers: BO-2400a-4-v
    # angle: failure
    # With ac_root the red check runs pytest with a search path of its own; only ours may go.
    monkeypatch.setenv("PYTHONPATH", str(tmp_path / "extra"))
    dump = tmp_path / "env.json"
    text = (
        "import json, os\n\n\n"
        "def test_env():\n"
        f"    # covers: {AC}\n"
        "    json.dump([os.environ.get('PYTEST_ADDOPTS'), os.environ.get('PYTHONPATH')],\n"
        f"              open({str(dump)!r}, 'w'))\n"
        "    assert False, 'nope'\n"
    )
    seen = []
    for name, check in (("with", verify_red_baseline), ("without", verify_red_baseline.__wrapped__)):
        answer = check(ac_ids=[AC], test_root=_tree(tmp_path, name, {"test_env.py": text}),
                       ac_root=tmp_path / "ac")
        assert answer["gate_passed"] is True, answer
        seen.append(json.loads(dump.read_text()))
    assert seen[0] == seen[1]


def test_two_test_files_of_the_same_name_each_keep_their_own_error(tmp_path):
    # covers: BO-2400a-4-v
    # angle: discrimination
    files = {
        f"{folder}/test_same.py": (
            f"def test_same_{folder}():\n    # covers: {AC}\n    raise ValueError('in {folder}')\n")
        for folder in ("one", "two")
    }
    # without the two __init__.py the run cannot import both files and ends unfinished
    files.update({"one/__init__.py": "", "two/__init__.py": ""})
    answer = _green(tmp_path, _tree(tmp_path, "g", files))
    errors = {e["nodeid"]: e["error"] for e in answer.get("errors", [])}
    assert len(errors) == 2, answer
    for name, error in errors.items():
        assert error == f"ValueError: in {name.split('test_same_')[-1]}"


def test_an_error_that_cannot_be_read_leaves_the_verdict_alone(tmp_path):
    # covers: BO-2400a-4-v
    # angle: failure
    text = (
        "class Broken(Exception):\n"
        "    def __str__(self):\n"
        "        raise RuntimeError('no text')\n\n\n"
        f"def test_broken():\n    # covers: {AC}\n    raise Broken()\n\n\n"
        f"def test_plain():\n    # covers: {AC}\n    raise ValueError('readable')\n"
    )
    answer = _green(tmp_path, _tree(tmp_path, "g", {"test_odd.py": text}))
    assert _tag_names([{"nodeid": n} for n in answer["failing_tests"]]) == {"test_broken", "test_plain"}
    assert answer["coverage_ok"] is True
    assert any(e["error"] == "ValueError: readable" for e in answer.get("errors", []))


def test_a_quoted_path_with_a_space_does_not_change_the_signature(tmp_path):
    # covers: BO-2400a-4-v
    # angle: boundary
    line = ("p = path.parent / 'a b' / path.parent.relative_to(path.anchor); "
            "raise OSError(f'cannot open {str(p)!r} now')")
    one = _sig(tmp_path, "one", line)
    two = _sig(tmp_path, "two", line)
    assert one["signature"] == two["signature"]
    assert one["signature"].endswith("cannot open <path> now")


def test_both_checks_give_one_failure_one_signature_without_pytest_settings(tmp_path, monkeypatch):
    # covers: BO-2400a-4-v
    # angle: seam
    """The green check starts pytest in the folder of the tests, the red one in the caller's."""
    body = ("def test_boom():\n"
            f"    # covers: {AC}\n"
            "    raise OSError(f'cannot read {__file__}.d/x.txt now')\n")
    root = _tree(tmp_path, "a", {"part/test_boom.py": body})
    monkeypatch.chdir(root.parent)
    answers = [check(ac_ids=[AC], test_root=root.parent, ac_root=tmp_path / "ac")
               for check in (verify_red_baseline, verify_green_and_coverage)]
    assert all(len(answer.get("errors", [])) == 1 for answer in answers), answers
    red, green = (answer["errors"][0] for answer in answers)
    assert red["nodeid"] != green["nodeid"], "the two checks now agree; drop this set-up"
    assert red["test_line"] == green["test_line"] == "tests/part/test_boom.py:3"
    assert red["signature"] == green["signature"]
