"""Shared fixture workspaces for the TQ-700a-1 and TQ-700a-1-i tests of the shared test-run step.

The answer contract these tests pin (TQ-700a-1 ``delivers_to``):

    scope = {"kind": "ac_ids" | "paths" | "full", "requested": [...],
             "files": [... rootdir-relative ...], "nodeids": [... rootdir-relative, as collected ...]}
    collected: int, whole_suite: bool

and per-test results stay in ``answer["tests"]`` as entries with a ``nodeid`` and an ``outcome``.
The command line is the one documented in ``_tq700g1_support`` (``--test-root``, ``--ac-root``,
``--ac-ids``, ``--paths``); a request with neither ``--ac-ids`` nor ``--paths`` is the full suite.

Every AC record is written with ``yaml.safe_dump`` and every test file is a real pytest file whose
``covers`` tags are the ones the step's linking rule must read.
"""

from __future__ import annotations

import shutil
import textwrap
from pathlib import Path

import yaml

import _tq700g1_support as S

AC_ID = "FX-100a-1"
FX_FILE = "tests/test_fx.py"
ONE, TWO, THREE = (f"{FX_FILE}::test_{n}" for n in ("one", "two", "three"))
OTHER_FILE = "tests/test_other.py"
FOUR, FIVE = (f"{OTHER_FILE}::test_{n}" for n in ("four", "five"))
ALL_FIVE = {ONE, TWO, THREE, FOUR, FIVE}

_FX_SOURCE = textwrap.dedent(f'''\
    def test_one():
        # covers: {AC_ID}
        assert 1 == 1


    def test_two():
        # covers: {AC_ID}
        assert 2 == 2


    def test_three():
        assert 3 == 3
    ''')
_OTHER_SOURCE = textwrap.dedent('''\
    def test_four():
        assert 4 == 4


    def test_five():
        assert 5 == 5
    ''')

_PLUGIN = S.REPO_ROOT / "scripts" / "suite_performance" / "pytest_manual_deselect.py"
_MANUAL_INI = textwrap.dedent('''\
    [pytest]
    strict_markers = true
    addopts = -m "not manual" -p scripts.suite_performance.pytest_manual_deselect
    markers =
        manual: auto-applied to every test whose name ends in _MANUAL
    pythonpath = .
    ''')


def write_ac_store(root: Path, ac_id: str = AC_ID) -> Path:
    """One AC record written with the real serializer; returns the store directory."""
    store = root / "acs"
    store.mkdir(parents=True, exist_ok=True)
    record = {"id": ac_id, "status": "active", "work_status": "todo", "covered_by": []}
    (store / f"{ac_id}.yaml").write_text(yaml.safe_dump(record), encoding="utf-8")
    return store


def scope_workspace(tmp_path: Path) -> tuple[Path, Path]:
    """The 5-test workspace of TQ-700a-1: two linked tests, one unlinked sibling, a second file."""
    root = S.make_project(tmp_path / "proj", {"test_fx.py": _FX_SOURCE, "test_other.py": _OTHER_SOURCE})
    return root, write_ac_store(tmp_path)


def manual_workspace(tmp_path: Path) -> tuple[Path, Path, Path]:
    """The TQ-700a-1-i workspace; returns ``(root, ac_store, sentinel_dir)``.

    The suite deselects ``*_MANUAL`` tests by default. test_manual_probe_MANUAL and test_one carry
    the covers tag; test_other_manual_MANUAL carries none. Each manual test writes a sentinel file
    only when it really runs.
    """
    root = tmp_path / "proj"
    sentinels = tmp_path / "sentinels"
    sentinels.mkdir(parents=True, exist_ok=True)
    source = textwrap.dedent(f'''\
        from pathlib import Path

        SENTINELS = Path({str(sentinels)!r})


        def test_one():
            # covers: {AC_ID}
            assert 1 == 1


        def test_manual_probe_MANUAL():
            # covers: {AC_ID}
            (SENTINELS / "probe_ran").write_text("ran", encoding="utf-8")
            assert True


        def test_other_manual_MANUAL():
            (SENTINELS / "other_ran").write_text("ran", encoding="utf-8")
            assert True
        ''')
    S.make_project(root, {"test_fx.py": source}, ini=_MANUAL_INI)
    plugin_dir = root / "scripts" / "suite_performance"
    plugin_dir.mkdir(parents=True)
    (root / "scripts" / "__init__.py").write_text("", encoding="utf-8")
    (plugin_dir / "__init__.py").write_text("", encoding="utf-8")
    shutil.copy(_PLUGIN, plugin_dir / _PLUGIN.name)
    return root, write_ac_store(tmp_path), sentinels


def ac_request(root: Path, store: Path) -> list[str]:
    return ["--test-root", str(root), "--ac-root", str(store), "--ac-ids", AC_ID]


def full_request(root: Path, store: Path) -> list[str]:
    return ["--test-root", str(root), "--ac-root", str(store)]


def answer_of(layout: Path, args: list[str]) -> dict:
    return S.one_object(S.run_step(layout, args))


def result_ids(answer: dict) -> set[str]:
    """The node ids that hold a per-test result in the answer."""
    return {t["nodeid"] for t in answer["tests"]}
