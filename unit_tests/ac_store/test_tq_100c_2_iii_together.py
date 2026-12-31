"""TQ-100c-2-iii: the covering tests of a reopened AC run together, with the verdict each has alone.

Every suite is written to disk and run with real pytest.  ``_judge`` counts the
pytest processes the check starts.
"""

from __future__ import annotations

import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

from scripts.ac_store import _linkage_downgrade
from unit_tests.ac_store import _tq_100b_1_support as sup
from unit_tests.ac_store import _tq_100c_support as c

_REAL_RUN = subprocess.run


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _records(path: Path, *functions: str) -> list[dict]:
    return [{"file": str(path), "function": name} for name in functions]


def _names(records: list[dict]) -> list[str]:
    return [f"{Path(r['file']).parent.name}/{Path(r['file']).name}::{r['function']}" for r in records]


def _judge(root: Path, records: list[dict], refuse_groups: Exception | None = None) -> tuple[list[str], list[list[str]]]:
    """Return the names judged failing and, per pytest process, the tests it was given."""
    given: list[list[str]] = []

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess:
        nodes = [arg for arg in cmd if "::" in arg]
        given.append(nodes)
        if refuse_groups is not None and len(nodes) > 1:
            raise refuse_groups
        return _REAL_RUN(cmd, **kwargs)

    with mock.patch.object(_linkage_downgrade.subprocess, "run", run):
        failing = _linkage_downgrade.failing_tests(root, records)
    return _names(failing), given


def _judge_without_pytest(
    root: Path, records: list[dict], status: int = 0, times: tuple[float, ...] = (0,)
) -> tuple[list[tuple[int, float]], int]:
    """Judge with runs that only write a report; return (tests, time limit) per run and the most runs at once.

    A run of several tests ends with *status* and reports, for each test, a pass per entry of *times*.
    """
    runs: list[tuple[int, float]] = []
    active: list[int] = []
    most = 0
    lock = threading.Lock()

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess:
        nonlocal most
        nodes = [arg for arg in cmd if "::" in arg]
        with lock:
            runs.append((len(nodes), kwargs["timeout"]))
            active.append(1)
            most = max(most, len(active))
        time.sleep(0.2)
        cases = "".join(
            f'<testcase classname="{Path(node.split("::")[0]).stem}" name="{node.split("::")[1]}[{n}]" time="{spent}"/>'
            for node in nodes for n, spent in enumerate(times)
        )
        for arg in cmd:
            if arg.startswith("--junitxml="):
                _write(Path(arg.partition("=")[2]), f"<testsuites><testsuite>{cases}</testsuite></testsuites>")
        with lock:
            active.pop()
        return subprocess.CompletedProcess(cmd, status if len(nodes) > 1 else 0)

    with mock.patch.object(_linkage_downgrade.subprocess, "run", run):
        assert _linkage_downgrade.failing_tests(root, records) == []
    return runs, most


def _numbered(path: Path, count: int, failing: tuple[int, ...] = ()) -> list[dict]:
    """Write *count* tests to *path*; those numbered in *failing* fail."""
    bodies = [f"def test_{n}():\n    assert {n not in failing}\n" for n in range(count)]
    _write(path, "\n\n".join(bodies))
    return _records(path, *(f"test_{n}" for n in range(count)))


def test_passing_tests_of_one_file_run_in_one_process(tmp_path: Path) -> None:
    # covers: TQ-100c-2-iii
    # angle: criterion
    """Files with six and three passing tests: nothing is reported, one process is started per file."""
    records = _numbered(tmp_path / "a" / "test_one.py", 6) + _numbered(tmp_path / "a" / "test_two.py", 3)
    failing, given = _judge(tmp_path, records)
    assert failing == []
    assert sorted(len(nodes) for nodes in given) == [3, 6]


@pytest.mark.parametrize("broken_fixture", [False, True], ids=["assertion", "fixture"])
def test_one_failing_test_among_many_costs_two_more_processes(tmp_path: Path, broken_fixture: bool) -> None:
    # covers: TQ-100c-2-iii
    # angle: criterion
    """One of twelve fails: exactly it is reported; all together, it alone, the others together."""
    path = tmp_path / "a" / "test_one.py"
    records = _numbered(path, 12, failing=() if broken_fixture else (5,))
    if broken_fixture:
        _write(path, path.read_text(encoding="utf-8").replace("def test_5():", "def test_5(no_such_fixture):"))
    failing, given = _judge(tmp_path, records)
    assert failing == ["a/test_one.py::test_5"]
    assert sorted(len(nodes) for nodes in given) == [1, 11, 12]


def test_every_kind_of_outcome_is_judged_as_when_run_alone(tmp_path: Path) -> None:
    # covers: TQ-100c-2-iii
    # angle: discrimination
    """Pass, fail, skip, xfail, strict xpass, one failing parameter, fixture error, missing test, broken file."""
    kinds = _write(
        tmp_path / "a" / "test_kinds.py",
        "import pytest\n\n\n"
        "def test_passes():\n    pass\n\n\n"
        "def test_fails():\n    assert False\n\n\n"
        "def test_skips():\n    pytest.skip('not here')\n\n\n"
        "@pytest.mark.xfail\ndef test_expected_failure():\n    assert False\n\n\n"
        "@pytest.mark.xfail(strict=True)\ndef test_passes_against_strict_xfail():\n    pass\n\n\n"
        "@pytest.mark.parametrize('n', [1, 2])\ndef test_one_parameter_fails(n):\n    assert n == 1\n\n\n"
        "@pytest.fixture\ndef broken():\n    raise RuntimeError\n\n\n"
        "def test_fixture_fails(broken):\n    pass\n",
    )
    names = [
        "test_passes", "test_fails", "test_skips", "test_expected_failure",
        "test_passes_against_strict_xfail", "test_one_parameter_fails", "test_fixture_fails",
    ]
    unreadable = _write(tmp_path / "a" / "test_unreadable.py", "import no_such_module\n\n\ndef test_x():\n    pass\n")
    readable = _records(kinds, *names)
    for records in (readable, [*readable, *_records(kinds, "test_missing"), *_records(unreadable, "test_x")]):
        alone = [name for rec in records for name in _judge(tmp_path, [rec])[0]]
        assert _judge(tmp_path, records)[0] == alone
        assert "a/test_kinds.py::test_fails" in alone
        assert "a/test_kinds.py::test_passes" not in alone


@pytest.mark.parametrize(
    "together",
    ["pytest.skip('not with others')", "pytest.xfail('not with others')", "os._exit(0)"],
    ids=["skips", "xfails", "ends the process with status 0"],
)
def test_only_a_pass_in_the_joint_run_counts(tmp_path: Path, together: str) -> None:
    # covers: TQ-100c-2-iii
    # angle: discrimination
    """One parameter fails alone but skips, xfails or ends the process cleanly among other tests: reported."""
    path = _write(
        tmp_path / "a" / "test_one.py",
        "import os\n\nimport pytest\n\n\ndef test_first():\n    pass\n\n\n"
        "@pytest.mark.parametrize('n', [1, 2])\ndef test_fails(request, n):\n"
        f"    if n == 2 and request.session.testscollected > 2:\n        {together}\n    assert n == 1\n\n\n"
        "def test_last():\n    pass\n",
    )
    failing, _ = _judge(tmp_path, _records(path, "test_first", "test_fails", "test_last"))
    assert failing == ["a/test_one.py::test_fails"]


def test_a_test_left_out_of_the_joint_run_is_judged_alone(tmp_path: Path) -> None:
    # covers: TQ-100c-2-iii
    # angle: boundary
    """A conftest drops the failing test from any run of several; the run ends with status 0."""
    _write(
        tmp_path / "a" / "conftest.py",
        "def pytest_collection_modifyitems(items):\n"
        "    if len(items) > 1:\n        items[:] = [i for i in items if i.name != 'test_1']\n",
    )
    failing, _ = _judge(tmp_path, _numbered(tmp_path / "a" / "test_one.py", 3, failing=(1,)))
    assert failing == ["a/test_one.py::test_1"]


def test_an_error_after_the_last_test_counts_for_every_test_it_would_hit_alone(tmp_path: Path) -> None:
    # covers: TQ-100c-2-iii
    # angle: failure
    """A failing module teardown is reported at the last test only, yet fails each test run alone."""
    path = _write(
        tmp_path / "a" / "test_one.py",
        "def teardown_module():\n    raise RuntimeError\n\n\n"
        "def test_a():\n    pass\n\n\ndef test_b():\n    pass\n\n\ndef test_c():\n    pass\n",
    )
    other = _numbered(tmp_path / "a" / "test_other.py", 2)
    failing, _ = _judge(tmp_path, [*_records(path, "test_a", "test_b", "test_c"), *other])
    assert failing == [f"a/test_one.py::test_{x}" for x in "abc"]


@pytest.mark.parametrize(
    "refusal",
    [subprocess.TimeoutExpired("pytest", 1), OSError(206, "The filename or extension is too long")],
    ids=["times out", "cannot start"],
)
def test_a_joint_run_without_an_outcome_proves_nothing(tmp_path: Path, refusal: Exception) -> None:
    # covers: TQ-100c-2-iii
    # angle: failure
    """The joint run times out or its command line is too long: every test is judged alone."""
    records = _numbered(tmp_path / "a" / "test_one.py", 5, failing=(3,))
    failing, given = _judge(tmp_path, records, refuse_groups=refusal)
    assert failing == ["a/test_one.py::test_3"]
    assert sorted(nodes[0] for nodes in given if len(nodes) == 1) == [
        f"{rec['file']}::{rec['function']}" for rec in records
    ]


def test_a_test_slower_than_the_limit_of_a_single_run_is_judged_alone(tmp_path: Path) -> None:
    # covers: TQ-100c-2-iii
    # angle: boundary
    """A test over the time limit of a single run is reported although the joint run may take longer."""
    path = _write(
        tmp_path / "a" / "test_one.py",
        "import time\n\n\ndef test_quick():\n    pass\n\n\ndef test_slow():\n    time.sleep(12)\n",
    )
    with mock.patch.object(_linkage_downgrade, "_TEST_TIMEOUT", 10):
        failing, _ = _judge(tmp_path, _records(path, "test_quick", "test_slow"))
    assert failing == ["a/test_one.py::test_slow"]


@pytest.mark.parametrize("delay", ["time.sleep(6)", "atexit.register(time.sleep, 6)"], ids=["import", "exit"])
def test_time_outside_the_tests_counts_for_each_of_them(tmp_path: Path, delay: str) -> None:
    # covers: TQ-100c-2-iii
    # angle: boundary
    """A file slow to import or to end takes every test over the limit when it runs alone."""
    path = _write(
        tmp_path / "a" / "test_one.py",
        f"import atexit\nimport time\n\n{delay}\n\n\ndef test_a():\n    pass\n\n\ndef test_b():\n    pass\n\n\ndef test_c():\n    pass\n",
    )
    with mock.patch.object(_linkage_downgrade, "_TEST_TIMEOUT", 5):
        failing, _ = _judge(tmp_path, _records(path, "test_a", "test_b", "test_c"))
    assert failing == [f"a/test_one.py::test_{x}" for x in "abc"]


def test_time_of_shared_fixtures_counts_for_each_test(tmp_path: Path) -> None:
    # covers: TQ-100c-2-iii
    # angle: boundary
    """Set-up and teardown of a module take 4 s each: shared by three tests they fit in 6 s, for one test they do not."""
    path = _write(
        tmp_path / "a" / "test_one.py",
        "import time\n\nimport pytest\n\n\n@pytest.fixture(scope='module', autouse=True)\ndef slow():\n"
        "    time.sleep(4)\n    yield\n    time.sleep(4)\n\n\n"
        "def test_a():\n    pass\n\n\ndef test_b():\n    pass\n\n\ndef test_c():\n    pass\n",
    )
    with mock.patch.object(_linkage_downgrade, "_TEST_TIMEOUT", 6):
        failing, _ = _judge(tmp_path, _records(path, "test_a", "test_b", "test_c"))
    assert failing == [f"a/test_one.py::test_{x}" for x in "abc"]


@pytest.mark.parametrize(
    ("times", "alone"), [((75,), 0), ((90,), 2), ((45, 45), 2)], ids=["well inside", "close", "close with parameters"]
)
def test_a_pass_close_to_the_limit_is_not_believed(tmp_path: Path, times: tuple[float, ...], alone: int) -> None:
    # covers: TQ-100c-2-iii
    # angle: boundary
    """Of the 110 s of a single run a test may use three quarters, all its parameters together."""
    runs, _ = _judge_without_pytest(tmp_path, _numbered(tmp_path / "test_one.py", 2), times=times)
    assert [tests for tests, _ in runs] == [2] + [1] * alone


@pytest.mark.parametrize("status", [2, 3, 4, 5])
def test_passes_of_a_run_that_broke_off_are_not_used(tmp_path: Path, status: int) -> None:
    # covers: TQ-100c-2-iii
    # angle: failure
    """The report shows passes, but the run did not end normally: each test alone, no second joint run."""
    runs, _ = _judge_without_pytest(tmp_path, _numbered(tmp_path / "test_one.py", 3), status=status)
    assert [tests for tests, _ in runs] == [3, 1, 1, 1]


def test_joint_runs_are_limited_in_time_and_number(tmp_path: Path) -> None:
    # covers: TQ-100c-2-iii
    # angle: boundary
    """110 s per test up to 450 s; at most four runs at once and never more than processors."""
    records = [rec for n, count in enumerate([1, 3, 20, 1, 1, 1, 1, 1]) for rec in _numbered(tmp_path / f"test_{n}.py", count)]
    runs, most = _judge_without_pytest(tmp_path, records)
    assert sorted(runs) == [(1, 110)] * 6 + [(3, 330), (20, 450)]
    assert most <= min(4, os.cpu_count() or 1)


def test_tests_of_different_files_never_share_a_process(tmp_path: Path) -> None:
    # covers: TQ-100c-2-iii
    # angle: boundary
    """Same file name twice, and a conftest that turns every failure of its process into an expected one."""
    hides = "import pytest\n\n\ndef pytest_collection_modifyitems(items):\n    for i in items:\n        i.add_marker(pytest.mark.xfail)\n"
    _write(tmp_path / "a" / "conftest.py", hides)
    records = _numbered(tmp_path / "a" / "test_same.py", 2) + _numbered(tmp_path / "b" / "test_same.py", 3, failing=(0,))
    failing, given = _judge(tmp_path, records)
    assert failing == ["b/test_same.py::test_0"]
    assert all(len({node.split("::")[0] for node in nodes}) == 1 for nodes in given)


def test_files_run_side_by_side(tmp_path: Path) -> None:
    # covers: TQ-100c-2-iii
    # angle: criterion
    """Two files whose tests wait for each other both pass, which one after the other they could not."""
    records = []
    for own, other in (("one", "two"), ("two", "one")):
        path = _write(
            tmp_path / f"test_{own}.py",
            "import pathlib, time\n\n\ndef test_meets_the_other():\n"
            f"    here = pathlib.Path(__file__).parent\n    (here / '{own}').touch()\n"
            f"    end = time.monotonic() + 20\n    while not (here / '{other}').exists():\n"
            "        assert time.monotonic() < end\n        time.sleep(0.05)\n",
        )
        records += _records(path, "test_meets_the_other")
    with mock.patch.object(_linkage_downgrade, "_FILES_AT_ONCE", 2):
        failing, given = _judge(tmp_path, records)
    assert (failing, len(given)) == ([], 2)


def test_the_check_reports_the_one_failing_test_of_a_reopened_requirement(tmp_path: Path) -> None:
    # covers: TQ-100c-2-iii
    # angle: reachability
    """Through the entry point: four covering tests of a file note their process; one breaks and only it is named."""
    ac = "ZZ-108-ac"
    repo, suite, pids = tmp_path / "repo", tmp_path / "suite", tmp_path / "pids"
    c.init_repo(repo)
    sup.make_store(repo / "store", {ac: "done"})
    c.commit_all(repo, "done")
    store = sup.make_store(repo / "store", {ac: "todo"})
    note = f"import os; open({str(pids)!r}, 'a').write(f'{{os.getpid()}} ')"
    names = ("one", "two", "three", "four")

    def suite_with(bodies: dict[str, str]) -> None:
        tests = [f"def test_{n}():\n    {c.TAG}{ac}\n    {bodies.get(n, note)}\n" for n in names]
        _write(suite / "test_covering.py", "\n\n".join(tests))

    suite_with({})
    clean = c.run_check(suite, store)
    assert clean.returncode == 0, c.combined(clean)
    seen = pids.read_text(encoding="utf-8").split()
    assert (len(seen), len(set(seen))) == (4, 1)
    suite_with({"two": c.FAIL_BODY})
    broken = c.run_check(suite, store)
    assert broken.returncode == 1, c.combined(broken)
    named = c.lines_naming(broken, "downgrade-while-failing")
    assert len(named) == 1 and ac in named[0] and "test_two" in named[0], c.combined(broken)
