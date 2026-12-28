"""
MODULE: unit_tests.suite_performance.test_whole_module_split
GOAL: Prove that the CI shard split (scripts/ci/whole_module_split.py) loses no
    test: the shards together run every test exactly once.
BUSINESS CONTEXT: A test that lands in no shard stops running and every check
    stays green.
ARCHITECTURE: Each test builds a small project holding a copy of the plugin and
    runs the pytest command of ci.yml's ``test-shard`` job on it, one subprocess
    per shard. The project's conftest writes down every test that really ran.
    Only pytest-split is loaded of the installed plugins, because loading all of
    them for every shard makes the file several times slower.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]

CONFTEST = """\
import os

def pytest_runtest_logstart(nodeid, location):
    with open(os.environ["RAN_LOG"], "a", encoding="utf-8") as log:
        log.write(nodeid + "\\n")
"""


def shard_job() -> dict:
    """Return the ``test-shard`` job of the real ci.yml."""
    workflow = yaml.safe_load((REPO / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    return workflow["jobs"]["test-shard"]


def ci_command() -> str:
    """Return the shell command with which ci.yml runs one shard."""
    commands = [step["run"] for step in shard_job()["steps"] if "--splits" in step.get("run", "")]
    assert len(commands) == 1, commands
    return commands[0]


def module_text(count: int) -> str:
    return "".join(f"def test_{n}():\n    pass\n\n" for n in range(count))


def make_project(root: Path, modules: dict[str, str], durations: dict[str, float] | None) -> Path:
    """Write the modules, the plugin and, unless None, the durations file."""
    files = {"pytest.ini": "[pytest]\n", "conftest.py": CONFTEST, **modules}
    if durations is not None:
        files[".github/test_durations.json"] = json.dumps(durations)
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    for name in ("tests", "unit_tests", "scripts/ci"):
        (root / name).mkdir(parents=True, exist_ok=True)
    for name in ("__init__.py", "whole_module_split.py"):
        shutil.copy(REPO / "scripts/ci" / name, root / "scripts/ci" / name)
    return root


def run_pytest(
    root: Path, splits: int | None, group: int = 1, seed: int = 0, *, expand_env: bool = False
):
    """Run the CI command; return (exit code, tests that ran, output).

    ``splits=None`` leaves out ``--splits`` and ``--group``.
    """
    command = ci_command()
    command = command.replace("${{ strategy.job-total }}", str(splits))
    args = shlex.split(command.replace("${{ matrix.group }}", str(group)))
    assert args[:3] == ["python", "-m", "pytest"], args
    if splits is None:
        for option in ("--splits", "--group"):
            at = args.index(option)
            del args[at : at + 2]
    if expand_env:  # what the runner's shell does with $RUNNER_TEMP
        args = [os.path.expandvars(arg) for arg in args]
    log = root / f"ran-{splits}-{group}-{seed}.log"
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTEST_ADDOPTS")}
    env.update(RAN_LOG=str(log), PYTHONHASHSEED=str(seed), PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    done = subprocess.run(
        [sys.executable, *args[1:], "-p", "pytest_split.plugin"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    ran = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return done.returncode, ran, done.stdout + done.stderr


def run_shards(root: Path, splits: int, seeds: list[int] | None = None) -> list[list[str]]:
    """Run every shard, as the separate CI machines do, and return what each ran."""
    seeds = seeds or [0] * splits
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(
            pool.map(lambda g: run_pytest(root, splits, g, seeds[g - 1]), range(1, splits + 1))
        )
    for code, ran, output in results:
        # 5 is pytest's "no tests collected": a shard that was given no module.
        assert code == (0 if ran else 5), output
    return [ran for _, ran, _ in results]


def modules_of(shard: list[str]) -> set[str]:
    return {node_id.split("::")[0] for node_id in shard}


def numbered(modules: dict[str, int]) -> list[str]:
    """Return the node ids of modules written by ``module_text``."""
    return [f"{module}::test_{n}" for module, count in modules.items() for n in range(count)]


def texts(modules: dict[str, int]) -> dict[str, str]:
    return {module: module_text(count) for module, count in modules.items()}


def assert_exact_partition(shards: list[list[str]], expected: list[str]) -> None:
    ran = Counter(node_id for shard in shards for node_id in shard)
    assert ran == Counter(expected), (
        f"never ran: {sorted(set(expected) - set(ran))}; "
        f"ran twice: {sorted(k for k, n in ran.items() if n > 1)}"
    )


def test_ci_loads_the_plugin_and_starts_every_shard_number():
    # covers: UNKNOWN
    # angle: criterion
    groups = shard_job()["strategy"]["matrix"]["group"]
    assert groups == list(range(1, len(groups) + 1))
    assert "-p scripts.ci.whole_module_split " in ci_command()


def test_ci_shards_run_every_test_once_with_modules_whole_and_in_order(tmp_path):
    # covers: UNKNOWN
    # angle: reachability
    mixed = (
        "import pytest\n\n"
        "def test_z_first():\n    pass\n\n"
        "@pytest.mark.parametrize('value', ['a', 'b::c', 'd', 'e', 'f'])\n"
        "def test_param(value):\n    pass\n\n"
        "class TestGroup:\n"
        "    def test_y(self):\n        pass\n\n"
        "    def test_b(self):\n        pass\n\n"
        "def test_a_last():\n    pass\n"
    )
    modules = {"tests/test_mixed.py": mixed, "unit_tests/deep/test_big.py": module_text(30)}
    modules.update({f"tests/test_small_{n}.py": module_text(2) for n in range(9)})
    # Partly measured; the last entry is stale and names a test that is gone.
    durations = {"tests/test_mixed.py::test_param[b::c]": 4.0, "tests/test_gone.py::test_x": 99.0}
    durations.update({f"tests/test_small_{n}.py::test_0": float(n) for n in range(4)})
    root = make_project(tmp_path, modules, durations)
    splits = len(shard_job()["strategy"]["matrix"]["group"])
    code, expected, output = run_pytest(root, None)
    assert code == 0, output
    assert len(expected) == 9 + 30 + 9 * 2

    shards = run_shards(root, splits)

    assert_exact_partition(shards, expected)
    for module in modules_of(expected):
        in_order = [node_id for node_id in expected if node_id.startswith(module + "::")]
        holders = [shard for shard in shards if module in modules_of(shard)]
        assert len(holders) == 1, f"{module} is split over {len(holders)} shards"
        assert [n for n in holders[0] if n.startswith(module + "::")] == in_order


def test_without_a_durations_file_shards_are_balanced_by_test_count(tmp_path):
    # covers: UNKNOWN
    # angle: boundary
    sizes = [6, 5, 4, 3, 2, 1]
    modules = {f"tests/test_m{n}.py": size for n, size in enumerate(sizes)}
    root = make_project(tmp_path, texts(modules), None)

    shards = run_shards(root, 3)

    assert_exact_partition(shards, numbered(modules))
    assert [len(shard) for shard in shards] == [7, 7, 7]


def test_more_shards_than_modules_still_runs_every_test_once(tmp_path):
    # covers: UNKNOWN
    # angle: boundary
    modules = {"tests/test_one.py": 3, "unit_tests/test_two.py": 1}
    root = make_project(tmp_path, texts(modules), {})

    shards = run_shards(root, 4)

    assert_exact_partition(shards, numbered(modules))
    assert sorted(len(shard) for shard in shards) == [0, 0, 1, 3]


def test_the_heaviest_modules_go_to_different_shards(tmp_path):
    # covers: UNKNOWN
    # angle: criterion
    # Seconds per module. The three heavy ones are neighbours by name, and only
    # "heaviest first, to the lightest shard" ends with 11 seconds in each.
    seconds = {"a": 1, "b": 10, "c": 9, "d": 8, "e": 2, "f": 3}
    modules = {f"tests/test_{name}.py": 2 for name in seconds}
    durations = {
        f"tests/test_{name}.py::test_{n}": total / 2
        for name, total in seconds.items()
        for n in range(2)
    }
    root = make_project(tmp_path, texts(modules), durations)

    shards = run_shards(root, 3)

    assert_exact_partition(shards, numbered(modules))
    heavy = [{m for m in modules_of(s) if m[11] in "bcd"} for s in shards]
    assert [len(found) for found in heavy] == [1, 1, 1], heavy
    loads = [sum(seconds[m[11]] for m in modules_of(shard)) for shard in shards]
    assert loads == [11, 11, 11]


def test_unmeasured_modules_count_as_average_and_do_not_pile_up(tmp_path):
    # covers: UNKNOWN
    # angle: boundary
    names = ["old_0", "old_1", "old_2", "new_0", "new_1", "new_2"]
    modules = {f"tests/test_{name}.py": 1 for name in names}
    durations = {f"tests/test_old_{n}.py::test_0": 5.0 for n in range(3)}
    root = make_project(tmp_path, texts(modules), durations)

    shards = run_shards(root, 3)

    assert_exact_partition(shards, numbered(modules))
    new_per_shard = [sum("test_new_" in node_id for node_id in shard) for shard in shards]
    assert new_per_shard == [1, 1, 1]


def test_machines_with_different_hash_seeds_compute_the_same_shards(tmp_path):
    # covers: UNKNOWN
    # angle: failure
    # All modules weigh the same, so only the tie-break decides where they go.
    modules = {f"tests/test_tie_{n:02}.py": 1 for n in range(12)}
    root = make_project(tmp_path, texts(modules), {})

    first = run_shards(root, 3, seeds=[1, 2, 3])
    second = run_shards(root, 3, seeds=[4, 5, 6])

    assert_exact_partition(first, numbered(modules))
    assert first == second


def test_without_splits_the_loaded_plugin_deselects_nothing(tmp_path):
    # covers: UNKNOWN
    # angle: criterion
    modules = {"tests/test_one.py": module_text(3), "unit_tests/test_two.py": module_text(2)}
    root = make_project(tmp_path, modules, {})

    code, ran, output = run_pytest(root, None)

    assert code == 0, output
    assert sorted(ran) == sorted(
        [f"tests/test_one.py::test_{n}" for n in range(3)]
        + [f"unit_tests/test_two.py::test_{n}" for n in range(2)]
    )
    assert "deselected" not in output


# DECISION HISTORY
# ================================================================================
# - 2026-12-27 [test-writer]: Tests run ci.yml's own command, so a plugin that is
#   no longer loaded turns them red. No acceptance record covers this change.
#   (#TICKETLESS reason=direct-user-request)
