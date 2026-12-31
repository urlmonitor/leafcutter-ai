"""
MODULE: unit_tests.suite_performance.test_shard_fingerprints
GOAL: Prove that a pull request goes red when the CI shards did not split the
    same collected test list.
BUSINESS CONTEXT: Each shard collects the suite on its own machine and keeps its
    part. If two machines collect different lists, a test can run nowhere or
    twice while every shard is green.
ARCHITECTURE: The comparison (scripts/ci/compare_shard_fingerprints.py) is
    tested on hand-written records; the record itself is written by the split
    plugin and tested with the commands ci.yml really runs, on a small project.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from scripts.ci import compare_shard_fingerprints as compare
from scripts.ci import whole_module_split as split
from unit_tests.suite_performance.test_whole_module_split import (
    REPO,
    make_project,
    module_text,
    run_pytest,
)

SPECIAL = [
    "tests/test_a.py::test_x[a b]",
    "tests/test_a.py::test_x[b::c]",
    "tests/test_a.py::test_x[\u00fc-\u2014]",
    "tests/test_a.py::test_x[line\nbreak]",
    "tests/test_a.py::test_x[\udcff]",
]


def write_records(directory: Path, shards: dict[int, list[str]], splits: int = 4) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    for group, node_ids in shards.items():
        record = split.shard_record(node_ids, group, splits)
        (directory / f"shard-{group}.json").write_text(json.dumps(record), encoding="utf-8")
    return directory


def judge(directory: Path, capsys) -> tuple[int, str]:
    code = compare.main([str(directory)])
    return code, capsys.readouterr().out


def test_the_same_list_in_another_order_has_the_same_fingerprint():
    assert split.shard_record(SPECIAL, 1, 8) == split.shard_record(SPECIAL[::-1], 1, 8)


@pytest.mark.parametrize(
    "other",
    [
        SPECIAL[:-1],
        SPECIAL + [SPECIAL[0]],
        SPECIAL[:-1] + ["tests/test_a.py::test_x[\udcfe]"],
    ],
    ids=["one-missing", "one-twice", "one-character"],
)
def test_a_differing_list_has_another_fingerprint(other):
    assert split.fingerprint(other) != split.fingerprint(SPECIAL)


def test_ids_that_join_to_the_same_text_have_other_fingerprints():
    assert split.fingerprint(["ab", "c"]) != split.fingerprint(["a", "bc"])


def test_the_split_does_not_depend_on_the_order_of_the_list():
    # 0.1 + 0.2 + 0.3 and 0.3 + 0.2 + 0.1 differ in the last bit, which is
    # enough to send two equally heavy modules to other shards.
    node_ids = [f"tests/test_{m}.py::test_{n}" for m in "ab" for n in range(3)]
    durations = dict(zip(node_ids, [0.3, 0.2, 0.1, 0.1, 0.2, 0.3], strict=True))

    forward = split.plan_shards(node_ids, durations, 2)

    assert split.plan_shards(node_ids[::-1], durations, 2) == forward
    assert forward == {"tests/test_a.py": 0, "tests/test_b.py": 1}


def test_equal_lists_on_every_shard_pass(tmp_path, capsys):
    records = write_records(
        tmp_path, {g: SPECIAL[g % 2 :: 1] + SPECIAL[: g % 2] for g in range(1, 5)}
    )

    code, out = judge(records, capsys)

    assert code == 0, out


def test_a_shard_with_another_list_is_named(tmp_path, capsys):
    records = write_records(tmp_path, {1: SPECIAL, 2: SPECIAL, 3: SPECIAL[:-1], 4: SPECIAL})

    code, out = judge(records, capsys)

    assert code == 1
    assert "shard(s) 3: 4 tests" in out
    assert "shard(s) 1, 2, 4: 5 tests" in out
    assert "re-run ALL jobs" in out


@pytest.mark.parametrize("present", [{1, 2, 4}, {1}, set()], ids=["one", "three", "all"])
def test_a_missing_fingerprint_is_red(tmp_path, capsys, present):
    records = write_records(tmp_path / "records", {group: SPECIAL for group in present})

    code, out = judge(records, capsys)

    assert code == 1
    missing = ", ".join(str(g) for g in range(1, 5) if g not in present)
    assert (
        f"no fingerprint from shard(s) {missing}" if present else "no fingerprint at all"
    ) in out
    assert "Re-run the failed jobs" in out
    assert "ALL jobs" not in out


def test_a_missing_shard_beside_differing_lists_needs_all_jobs(tmp_path, capsys):
    records = write_records(tmp_path, {1: SPECIAL, 2: SPECIAL[:-1]})

    code, out = judge(records, capsys)

    assert code == 1
    assert "no fingerprint from shard(s) 3, 4" in out
    assert "re-run ALL jobs" in out
    assert "Re-run the failed jobs" not in out


def test_a_download_that_made_no_folder_is_red(tmp_path, capsys):
    code, out = judge(tmp_path / "never-created", capsys)

    assert code == 1
    assert "no fingerprint at all" in out


@pytest.mark.parametrize(
    "text",
    [
        "",
        "not json",
        "[]",
        '{"group": 4}',
        '{"group": "4", "splits": 4, "tests": 5, "sha256": "x"}',
    ],
    ids=["empty", "text", "list", "keys-missing", "wrong-type"],
)
def test_an_unreadable_record_is_red_and_named(tmp_path, capsys, text):
    records = write_records(tmp_path, {g: SPECIAL for g in (1, 2, 3, 4)})
    # All four shards are there, so only the broken file can turn this red.
    (records / "stray.json").write_text(text, encoding="utf-8")

    code, out = judge(records, capsys)

    assert code == 1
    assert "stray.json" in out
    assert "re-run ALL jobs" in out


def test_shards_that_disagree_about_their_number_are_red(tmp_path, capsys):
    records = write_records(tmp_path, {1: SPECIAL, 2: SPECIAL}, splits=2)
    write_records(records, {3: SPECIAL}, splits=3)

    code, out = judge(records, capsys)

    assert code == 1
    assert "number of shards" in out


def workflow_jobs() -> dict:
    text = (REPO / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    return yaml.safe_load(text)["jobs"]


def step_using(job: str, action: str) -> dict:
    steps = [s for s in workflow_jobs()[job]["steps"] if s.get("uses", "").startswith(action)]
    assert len(steps) == 1, steps
    return steps[0]


def compare_step() -> dict:
    steps = [
        s
        for s in workflow_jobs()["test"]["steps"]
        if "compare_shard_fingerprints" in s.get("run", "")
    ]
    assert len(steps) == 1, steps
    return steps[0]


def ci_compare(runner_temp: Path) -> subprocess.CompletedProcess:
    """Run the aggregate job's comparison command as written in ci.yml."""
    args = shlex.split(compare_step()["run"])
    assert args[0] == "python3", args
    env = {**os.environ, "RUNNER_TEMP": str(runner_temp)}
    args = [a.replace("$RUNNER_TEMP", str(runner_temp)) for a in args[1:]]
    return subprocess.run(
        [sys.executable, "-I", *args],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_ci_commands_turn_a_diverging_machine_red(tmp_path, monkeypatch):
    runner_temp = tmp_path / "runner-temp"
    modules = {f"tests/test_{n}.py": module_text(2) for n in range(5)}
    root = make_project(tmp_path / "project", modules, {})
    monkeypatch.setenv("RUNNER_TEMP", str(runner_temp))
    splits = len(workflow_jobs()["test-shard"]["strategy"]["matrix"]["group"])
    downloaded = runner_temp / "shard-fingerprints"
    downloaded.mkdir(parents=True)

    def run_shard(group: int) -> None:
        code, _, output = run_pytest(root, splits, group, expand_env=True)
        assert code in (0, 5), output
        name = f"shard-{group}.json"
        (runner_temp / "shard-fingerprint" / name).replace(downloaded / name)

    for group in range(1, splits + 1):
        run_shard(group)
    same = ci_compare(runner_temp)
    assert same.returncode == 0, same.stdout + same.stderr

    (root / "tests/test_extra.py").write_text(module_text(1), encoding="utf-8")
    run_shard(3)
    differing = ci_compare(runner_temp)

    assert differing.returncode == 1, differing.stdout + differing.stderr
    assert "shard(s) 3: 11 tests" in differing.stdout


def test_ci_keeps_one_artifact_per_shard_and_compares_all_of_them():
    upload = step_using("test-shard", "actions/upload-artifact@")
    download = step_using("test", "actions/download-artifact@")

    assert upload["if"] == "always()"
    assert upload["with"]["name"] == "shard-fingerprint-${{ matrix.group }}"
    # A re-run of one shard uploads the name of its first attempt again.
    assert upload["with"]["overwrite"] is True
    assert download["with"]["pattern"] == "shard-fingerprint-*"
    assert download["with"]["merge-multiple"] is True
    for step in (download, compare_step()):
        assert step["if"] == "always() && needs.changes.outputs.code == 'true'"
    assert workflow_jobs()["test"]["name"] == "Test suite (pytest)"


# DECISION HISTORY
# ================================================================================
# - 2026-12-28 [python-coder]: Tests for the comparison of the shards' collected
#   lists. No acceptance record covers this change.
#   (#TICKETLESS reason=direct-user-request)
