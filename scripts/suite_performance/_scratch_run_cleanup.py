"""
MODULE: _scratch_run_cleanup
GOAL: When a pytest run is over, leave nothing of it behind except the folders
    of its failed tests, and let such a red run replace the finished earlier
    red runs of the same project path.
BUSINESS CONTEXT: BO-4400f-2. Leftovers of test runs filled the disk. In doubt
    a folder stays: another project, machine, route, a living owner or an
    unreadable label is never touched.
ARCHITECTURE: ``pytest_scratch_basetemp.py`` registers one ``RunCleanup`` per
    pytest config, in the process that starts the run and never in an xdist
    worker. ``scratch_facts()`` runs where the test runs and travels on the
    test report, so the starting process knows each test's folders under xdist
    as well. The scratch item is handled after every other plugin's
    ``pytest_unconfigure``, because ``pytest_sessionfinish`` is not reached by
    ``--markers``, ``--help`` or a usage error.
    The shared reference layout is removed by the process that chose its run
    key: under xdist after the workers have ended, otherwise at process exit,
    since that key lives as long as the process. An inherited key belongs to
    the parent run, one given with ``--testrunuid`` to the caller.
"""

from __future__ import annotations

import atexit
import json
import os
import socket
import sys
from collections.abc import Callable, Generator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from scripts.suite_performance._scratch_removal import (
    LABEL_NAME,
    Errors,
    is_link,
    prune,
    remove_all,
    remove_item,
    remove_path,
)
from scripts.suite_performance._shared_layout_coordination import (
    RUN_KEY_ENV_VAR,
    layout_dir_for,
    run_base_dir,
)

ROUTE = "pytest"
# Report attribute; xdist sends extra report attributes on to the controller.
FACTS_ATTR = "leafcutter_scratch_folders"
_SHOWN_ERRORS = 3


def warn(message: str) -> None:
    """Print a warning to stderr.

    Not through logging: at this point a handler left behind by a test may
    still write to a closed capture stream, and the warning would be lost.
    Never raises: a plugin may have closed or replaced ``sys.stderr``.
    """
    for stream in (sys.stderr, sys.__stderr__):
        if stream is None:
            continue
        try:
            print(f"WARNING: scratch clean-up: {message}", file=stream, flush=True)
        except Exception:  # noqa: BLE001, S112 - any stream object; try the next one
            continue
        return


def _guarded(step: Callable[..., object], *args: object) -> None:
    """Run one clean-up step; a failure is a warning, never the run's result."""
    try:
        step(*args)
    except Exception as exc:  # noqa: BLE001 - clean-up must not change the exit code
        warn(f"{step.__name__} failed: {type(exc).__name__}: {exc}")


def _warn_leftover(folder: Path, errors: Errors) -> None:
    if not errors:
        return
    shown = "; ".join(f"{path}: {exc}" for path, exc in list(errors.items())[:_SHOWN_ERRORS])
    warn(f"could not remove everything in {folder} ({len(errors)} left): {shown}")


# ---------------------------------------------------------------------------
# Where a test kept its files (runs in the process that runs the test)
# ---------------------------------------------------------------------------


def _active_fixtures(item: pytest.Item) -> dict[str, Any]:
    """Return the fixtures in use, ``request.getfixturevalue()`` ones included."""
    return dict(getattr(getattr(item, "_request", None), "_fixture_defs", None) or {})


def _may_use_factory_folders(item: pytest.Item) -> bool:
    """True when the test may have files in a folder of ``tmp_path_factory``.

    That is when it or one of its fixtures takes the factory, or takes
    ``request``, through which a fixture can be fetched without a trace here.
    pytest's own fixtures are known not to do the latter, and the folder of
    its ``tmp_path`` is known exactly.
    """
    info = getattr(item, "_fixtureinfo", None)
    if info is None:
        return False
    takers = set(info.argnames)
    definitions = [one for several in info.name2fixturedefs.values() for one in several]
    for definition in [*definitions, *_active_fixtures(item).values()]:
        module = getattr(definition.func, "__module__", None) or ""
        if module == "_pytest.tmpdir":
            continue
        arguments = set(definition.argnames)
        takers |= arguments - {"request"} if module.startswith("_pytest.") else arguments
    return not takers.isdisjoint({"tmp_path_factory", "tmpdir_factory", "request"})


def _own_folder(item: pytest.Item) -> str | None:
    """Return the test's ``tmp_path``, however it was requested."""
    folder = (getattr(item, "funcargs", None) or {}).get("tmp_path")
    if folder is None:
        cached = getattr(_active_fixtures(item).get("tmp_path"), "cached_result", None)
        folder = cached[0] if cached else None
    return str(folder) if isinstance(folder, Path) else None


def _factory_base(config: pytest.Config) -> str | None:
    """Return the base folder of ``tmp_path_factory``; None without that plugin.

    pytest keeps the factory in an attribute its ``Config`` class does not
    declare, so its type is checked here.
    """
    factory = getattr(config, "_tmp_path_factory", None)
    if not isinstance(factory, pytest.TempPathFactory):
        return None
    return str(factory.getbasetemp())


def scratch_facts(item: pytest.Item) -> dict[str, str | None]:
    """Return the folders that may hold this test's files.

    ``own`` is its ``tmp_path``. ``base`` is the base folder of all tests, given
    when the test may use folders from ``tmp_path_factory``: those cannot be
    attributed to one test.
    """
    base = _factory_base(item.config) if _may_use_factory_folders(item) else None
    return {"own": _own_folder(item), "base": base}


def retained_folder(facts: dict[str, str | None]) -> str | None:
    """Return the folder to name in a failed test's report, if there is one."""
    if facts["own"]:
        return facts["own"]
    base = facts["base"]
    return base if base and _holds_files(Path(base)) else None


# ---------------------------------------------------------------------------
# After the run (runs in the process that started it)
# ---------------------------------------------------------------------------


def project_id(rootpath: Path) -> str:
    """Return the project path in the one spelling used to compare labels."""
    return os.path.normcase(os.path.realpath(rootpath))


def record_project(item: Path, project: str) -> None:
    """Add the project path to the item's label (replaced in one step)."""
    label_path = item / LABEL_NAME
    draft = item / f"{LABEL_NAME}.new"
    try:
        label = json.loads(label_path.read_text(encoding="utf-8"))
        draft.write_text(json.dumps({**label, "project": project}), encoding="utf-8")
        os.replace(draft, label_path)
    except (OSError, ValueError) as exc:
        warn(f"could not record the project path in {label_path}: {exc}")


def _holds_files(folder: Path) -> bool:
    """True when a base folder holds anything of a test; in doubt yes."""
    unreadable: list[OSError] = []
    found = any(set(files) - {".lock"} for _, _, files in os.walk(folder, onerror=unreadable.append))
    return found or any(not isinstance(exc, FileNotFoundError) for exc in unreadable)


def _remove_layout(layout: Path, owner_pid: int) -> None:
    if os.getpid() == owner_pid:
        _warn_leftover(layout, remove_path(layout))


class RunCleanup:
    """Everything one run has to clean up; registered as a pytest plugin."""

    def __init__(self, config: pytest.Config, item: str | None, scratch: ModuleType) -> None:
        self._pid = os.getpid()
        self._scratch = scratch
        self._project = project_id(config.rootpath)
        self._item = Path(item) if item else None
        # Spelled as pytest spells it, so that the tests' folders compare equal.
        self._basetemp = (self._item / "basetemp").resolve() if self._item else None
        self._users: dict[Path, set[str]] = {}  # tmp_path -> node ids of its tests
        self._failed_tests: set[str] = set()
        self._failed_bases: set[Path] = set()  # base folders a failed test used
        self._worker_layouts: set[Path] = set()
        self._inherited_key = os.environ.get(RUN_KEY_ENV_VAR)
        if self._item:
            record_project(self._item, self._project)
        if not self._inherited_key:
            atexit.register(_guarded, _remove_layout, run_base_dir(), self._pid)

    @pytest.hookimpl(optionalhook=True)
    def pytest_configure_node(self, node) -> None:
        """Note the layout of the run key that xdist gives this run's workers."""
        if node.config.getoption("testrunuid", None) is not None:
            return
        key = node.workerinput["testrunuid"]
        if key != self._inherited_key:
            self._worker_layouts.add(layout_dir_for(key))

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        """Note whose folder is whose, and which tests failed.

        By node id, because the phase that failed need not be the one whose
        report names the folder: a test that crashes its worker does so after
        its setup was reported as passed.
        """
        if self._basetemp is None:
            return
        facts = getattr(report, FACTS_ATTR, None)
        if facts is None:
            # E.g. a crashed worker: the report does not say where its test wrote.
            facts = {"own": None, "base": str(self._basetemp)}
        own, base = facts["own"], facts["base"]
        if own and self._basetemp in Path(own).parents:
            self._users.setdefault(Path(own), set()).add(report.nodeid)
        if report.failed:
            self._failed_tests.add(report.nodeid)
            if base:
                self._failed_bases.add(Path(base))

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_unconfigure(self) -> Generator[None, object, object]:
        """Clean up once every other plugin is done."""
        try:
            return (yield)
        finally:
            if os.getpid() == self._pid:
                _guarded(self._finish)

    def _finish(self) -> None:
        for layout in sorted(self._worker_layouts):
            _guarded(_remove_layout, layout, self._pid)
        if self._item is None or self._basetemp is None:
            return
        if self._keep_failed_tests_only(self._basetemp):
            self._remove_earlier_red_runs(self._item)
        else:
            _warn_leftover(self._item, remove_item(self._item))

    def _keep_failed_tests_only(self, basetemp: Path) -> bool:
        """Remove the other tests' folders; return whether anything is worth keeping."""
        failed = {folder for folder, tests in self._users.items() if tests & self._failed_tests}
        own = {folder for folder in failed if folder.is_dir()}
        if not own and not self._failed_bases:
            return False
        # Inside a kept base folder only what is known to be another test's goes.
        errors = remove_all(
            folder for folder in self._users.keys() - failed
            if not any(folder in kept.parents or kept in folder.parents for kept in failed)
        )
        if basetemp not in self._failed_bases:
            errors |= prune(basetemp, own | self._failed_bases)
        _warn_leftover(basetemp, errors)
        return bool(own) or any(_holds_files(base) for base in self._failed_bases)

    def _remove_earlier_red_runs(self, own: Path) -> None:
        try:
            entries = [Path(entry.path) for entry in os.scandir(own.parent)]
        except OSError as exc:
            warn(f"could not list {own.parent}: {exc}")
            return
        for item in entries:
            if item.name != own.name:
                _guarded(self._remove_if_replaced, item)

    def _remove_if_replaced(self, item: Path) -> None:
        if self._is_replaced_by_this_run(item):
            # Its processes ended long ago, and the next red run tries again.
            _warn_leftover(item, remove_item(item, patience_s=0))

    def _is_replaced_by_this_run(self, item: Path) -> bool:
        """True for a finished pytest run of the same project on this machine."""
        if is_link(item) or not (item / LABEL_NAME).is_file():
            return False
        label = self._scratch._read_label(str(item))
        return (
            label is not None
            and label.get("route") == ROUTE
            and label.get("host") == socket.gethostname()
            and label.get("project") == self._project
            and not self._scratch._pid_alive(int(label["pid"]))
        )


# DECISION HISTORY
# ================================================================================
# - 2026-12-25 [python-coder]: Created. The layout of a run without xdist is
#   removed at process exit, not in pytest_unconfigure: its key is cached for
#   the whole process, so a nested or second pytest.main() still uses it.
#   (#BO-4400f-2)
# - 2026-12-25 [python-coder]: Independent review: no exception leaves the
#   clean-up; a folder stays when any of the tests that used it failed, and
#   a tmp_path fetched with request.getfixturevalue() counts too. (#BO-4400f-2)
