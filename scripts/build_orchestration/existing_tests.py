# criterion: DK-900b-1-xi
"""
MODULE: scripts/build_orchestration/existing_tests.py
GOAL: One command that runs existing test files against an uncommitted change and names the tests
    the change breaks.
BUSINESS CONTEXT: DK-900b-1-xi. A change must not break what worked at the last commit. A test that
    was already red is told apart, what could not run is named, and a run without a result says so.
ARCHITECTURE: ``--test-root <project> --limit-seconds N``, a JSON list of test files on standard input.
    The tests run in a throwaway copy (_wvr_copy), once as written; when some failed the copy is put
    back to HEAD and the files with a failure run again. A test failing in both is ``failed_before``.
    The time limit is a pytest plugin (_existing_tests_plugin) that skips tests started after it.
    Standard output is one JSON object; exit 2 with only ``error`` when no result can be read.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import tempfile
import time
from pathlib import Path

import _fl_failure_text
import _wvg_limits as limits
import _wvr_copy
import _wvr_gate
import _wvr_pytest
from project_python import resolve_for_files

_LOG = logging.getLogger("existing_tests")
LIMIT_SECONDS = 600
HANG_SECONDS = 300  # a test that hangs is ended this long after the limit
PLUGIN = "_existing_tests_plugin"
_DEADLINE_ENV = "EXISTING_TESTS_DEADLINE"  # as in the plugin, which must not be imported here
_LEFT_OUT_ENV = "EXISTING_TESTS_LEFT_OUT"
_BAD = ("FAILED", "ERROR")
_GateError = getattr(_wvr_gate, "GateError", RuntimeError)


class NotRun(Exception):
    """A test run that gave no result."""


def _slash(text: str) -> str:
    """*text* with forward slashes."""
    return str(text).replace("\\", "/")


def _file_of(name: str) -> str:
    """The file part of a test name."""
    return name.split("::", 1)[0]


def _rel(identity: str, tree: Path) -> str:
    """A file identity as a path relative to the copy."""
    path = Path(_file_of(identity))
    if path.is_absolute():
        try:
            path = path.resolve().relative_to(tree.resolve())
        except ValueError:
            pass
    return path.as_posix()


def _run(tree: Path, files: list[str], limit: float, judge, left_path: Path):
    """One pytest run of *files* in the copy; return the reading and the files the limit left out."""
    deadline = time.time() + limit
    saved = os.environ.get(limits.DEADLINE_ENV)
    os.environ[limits.DEADLINE_ENV] = str(deadline + HANG_SECONDS)
    nodes = [_wvr_pytest.NodeSpec(Path(n), (), tree) for n in files]
    plugin = (PLUGIN, {_DEADLINE_ENV: str(deadline), _LEFT_OUT_ENV: str(left_path)})
    try:
        with limits.whole_of_what_is_left():
            run = _wvr_pytest.run_selected(nodes, plugin, judge)
    finally:
        if saved is None:
            os.environ.pop(limits.DEADLINE_ENV, None)
        else:
            os.environ[limits.DEADLINE_ENV] = saved
    if run.status != "ran":
        msg = f"{run.status}: {run.detail}"
        raise NotRun(msg)
    left = set(left_path.read_text(encoding="utf-8").split()) if left_path.exists() else set()
    return run, left


def _failed(run, tree: Path) -> list[str]:
    """The failed tests of a run, a file that did not load standing for its tests."""
    names = [_slash(n) for n, o in run.by_nodeid.items() if o in _BAD]
    names += [_rel(i, tree) for i in sorted(run.collection_failed)]
    return list(dict.fromkeys(names))


def _decided(run, tree: Path) -> set[str]:
    """Tests of a run that really ran (a skip, also one by the limit, decides nothing)."""
    ran = {_slash(n) for n, o in run.by_nodeid.items() if o != "SKIPPED"}
    return ran | {_rel(i, tree) for i in run.collection_failed}


def _seen(run, tree: Path) -> set[str]:
    """Files a run reported anything about."""
    files = {_file_of(_slash(n)) for n in run.by_nodeid}
    return files | {_rel(i, tree) for i in run.collection_failed} | {_slash(f) for f in run.module_skipped}


def _skipped(run, asked: list[str], left: set[str]) -> set[str]:
    """Asked files skipped as a whole, or whose tests are all skipped, not counting what the limit left out."""
    by_file: dict[str, list[str]] = {}
    for name, outcome in run.by_nodeid.items():
        by_file.setdefault(_file_of(_slash(name)), []).append(outcome)
    whole = {f for f, outcomes in by_file.items() if all(o == "SKIPPED" for o in outcomes)}
    whole |= {_slash(f) for f in run.module_skipped}
    return (whole & set(asked)) - left


def _put_back(tree: Path) -> None:
    """Put the copy back to the last commit; only ever the copy."""
    _wvr_gate.git_text(tree, "checkout", "--force", "HEAD", "--", ".")
    _wvr_gate.git_text(tree, "clean", "-fdq")


def _second(tree: Path, first_failed: list[str], py: list[str], limit: float, judge, scratch: Path):
    """Run the files with a failure at the last commit; return (failed, decided, left out, files rerun)."""
    _put_back(tree)
    order = {f: i for i, f in enumerate(py)}
    again = sorted({_file_of(n) for n in first_failed}, key=lambda f: order.get(f, len(py)))
    again = [f for f in again if (tree / f).is_file()]
    if not again:
        return [], set(), set(), []
    run, left = _run(tree, again, limit, judge, scratch / "left2.txt")
    return _failed(run, tree), _decided(run, tree), left, again


def _sort(items, py: list[str]) -> list[str]:
    """*items* in the order of the asked files."""
    order = {f: i for i, f in enumerate(py)}
    return sorted(items, key=lambda n: (order.get(_file_of(n), len(py)), n))


def _judge(copy, py: list[str], limit: float, judge, scratch: Path) -> dict:
    """Run twice and sort the failures into broken, failed before and not run."""
    tree = copy.tree
    first, left1 = _run(tree, py, limit, judge, scratch / "left1.txt")
    f1 = _failed(first, tree)
    unseen = set(py) - _seen(first, tree) - left1
    skipped = _skipped(first, py, left1)
    failing, before, undecided = [], [], set()
    if f1:
        f2, decided2, left2, again = _second(tree, f1, py, limit, judge, scratch)
        for name in f1:
            file = _file_of(name)
            if name in f2 or _file_of(name) in f2 and "::" in name:
                before.append(name)
            elif file in again and file in left2 and name not in decided2:
                undecided.add(file)
            else:
                failing.append(name)
    return {"failing": failing, "before": before, "skipped": skipped,
            "not_run": left1 | undecided | unseen}


def run_existing(*, test_root, names: list[str], limit_seconds: float) -> dict:
    """Run *names* against the uncommitted change in *test_root* and name what it breaks.

    Raises:
        NotRun: When no result can be read.
    """
    started = time.monotonic()
    root = Path(test_root).resolve()
    asked = [_slash(n) for n in names]
    py = [n for n in asked if n.endswith(".py")]
    found = {"failing": [], "before": [], "skipped": set(), "not_run": set()}
    if py:
        judge = resolve_for_files([root / n for n in py])
        with tempfile.TemporaryDirectory(prefix="existing_tests_") as scratch:
            with _wvr_copy.throwaway(root, _wvr_gate.gate_root(root)) as copy:
                found = _judge(copy, py, float(limit_seconds), judge, Path(scratch))
    not_run = found["not_run"] | {n for n in asked if not n.endswith(".py")}
    # unlike a failing test, a failing file stays named when it is also left out: it ran in part
    return {
        "files": len(asked),
        "failing_tests": _sort(found["failing"], asked),
        "failed_before": _sort(found["before"], asked),
        "skipped": _sort(found["skipped"], asked),
        "not_run": _sort(not_run, asked),
        "seconds": round(time.monotonic() - started, 1),
    }


run_existing = _fl_failure_text.with_failure_text(run_existing)


def _read_names() -> list[str]:
    """The JSON list of test files on standard input.

    Raises:
        ValueError: When it is not a list of strings.
    """
    listed = json.loads(sys.stdin.read())
    if not isinstance(listed, list) or not all(isinstance(n, str) for n in listed):
        msg = "standard input must be a JSON list of file names"
        raise ValueError(msg)
    return listed


def main(argv: list[str] | None = None) -> int:
    """Run the command; 0 with the answer, 2 with only ``error`` when no result can be read."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-root", required=True)
    parser.add_argument("--limit-seconds", type=float, default=LIMIT_SECONDS)
    args = parser.parse_args(argv)
    try:
        answer = run_existing(test_root=args.test_root, names=_read_names(), limit_seconds=args.limit_seconds)
    except (NotRun, _wvr_copy.CopyError, _GateError, OSError, ValueError) as exc:
        _LOG.warning("no result: %s", exc)
        print(json.dumps({"error": f"no result: {exc}"}))
        return 2
    print(json.dumps(answer))
    return 0


if __name__ == "__main__":
    logging.basicConfig(stream=sys.stderr, level=logging.INFO)
    sys.exit(main())


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-31 [python-coder]: New. Existing tests run in a throwaway copy, as written and at HEAD; the limit is a plugin. (#DK-900b-1-xi)
# ====================================================================
