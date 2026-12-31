"""
MODULE: scripts/build_orchestration/_wvr_origin.py
GOAL: Judge which code each test of a wrong-version run read: a test that read the workspace's
    file, or was not shown to read the copy, is ``invalid`` (neither caught nor survived).
BUSINESS CONTEXT: TQ-500g-1-xxvii. The wrong version exists only in the throwaway copy. A test
    that runs the workspace's correct code would be reported as a false survivor.
ARCHITECTURE: ``watching`` prepares the folder, environment and plugin ``_wvr_origin_plugin``
    needs for one run; ``judge`` rewrites the rows; ``suspects`` names the survivors the hook
    cannot vouch for (the run read the workspace or started a process, or they run under vitest);
    the runner repeats the run with the altered files made ``unloadable``; ``not_shown`` reads it.
"""

from __future__ import annotations

import contextlib
import json
import shutil
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import _wvr_origin_plugin as plugin
from _wvr_pytest import PytestRun
from _wvr_scope import ScopedTest
from _wvr_verdict import row

_UNLOADABLE = b"<<<<<<< made unloadable by the wrong-version runs >>>>>>>\x00\n"
READ_WORKSPACE = "invalid run: the test ran the workspace's code and not the altered copy"
NOT_SHOWN = "invalid run: the test was not shown to read the altered copy (it may read the workspace's code)"
_SITE = """import sys

import _wvr_origin_plugin

_wvr_origin_plugin.install()
_own = sys.modules.pop("sitecustomize", None)
_saved = list(sys.path)
sys.path[:] = [p for p in sys.path if p != {folder!r}]
try:
    import sitecustomize  # the one this folder's file stands in front of
except ImportError:
    sys.modules["sitecustomize"] = _own
finally:
    sys.path[:] = _saved
"""


@dataclass
class Watch:
    """One watched run: the folder for the child's import path and the plugin with its environment."""

    folder: Path
    out: Path
    extra: tuple[str, dict[str, str]]
    events: list[dict] | None = None

    def read(self) -> list[dict]:
        """The recorded events (none when nothing was recorded)."""
        try:
            text = self.out.read_text(encoding="utf-8")
        except FileNotFoundError:
            return []
        return [json.loads(line) for line in text.splitlines() if line.strip()]


@contextlib.contextmanager
def watching(workspace: Path, files: list[str]) -> Iterator[Watch]:
    """Watch the workspace's copies of *files* for the length of one run; ``events`` is set on exit."""
    folder = Path(tempfile.mkdtemp(prefix="leafcutter_wvr_origin_")).resolve()
    try:
        shutil.copyfile(plugin.__file__, folder / Path(plugin.__file__).name)
        (folder / "sitecustomize.py").write_text(_SITE.format(folder=str(folder)), encoding="utf-8")
        out = folder / "events.jsonl"
        config = {"files": [str(workspace / rel) for rel in files], "out": str(out)}
        watch = Watch(folder, out, (plugin.__name__, {plugin.CONFIG_ENV: json.dumps(config)}))
        yield watch
        watch.events = watch.read()
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _concerns(event: dict, identity: str) -> bool:
    """True when *event* counts for the test *identity* (its own, its module's or nobody's)."""
    who = event["test"]
    return who in ("", identity, identity.split("::")[0]) or who.split("[")[0] == identity


def judge(rows: list[dict], tests: list[ScopedTest], events: list[dict]) -> list[dict]:
    """Make the rows of every test that read a workspace file ``invalid``."""
    reads = [e for e in events if e["kind"] == "read"]
    bad = {t.label for t in tests if any(_concerns(e, t.node.identity) for e in reads)}
    return _invalidated(rows, bad, READ_WORKSPACE)


def _invalidated(rows: list[dict], bad: set[str], detail: str) -> list[dict]:
    """One ``invalid`` row per test in *bad*; a group row "no test failed" cannot stand beside it."""
    if not bad:
        return rows
    out = [row(r["test"], r["wrong_version"], "invalid", detail) if r["test"] in bad and r["result"] != "not_run" else r
           for r in rows]
    unnamed = sorted(bad - {r["test"] for r in rows})  # covered by the group row only
    out += [row(test, rows[0]["wrong_version"], "invalid", detail) for test in unnamed]
    return [r for r in out if not (r["test"] == "" and r["result"] == "survived")]


def suspects(rows: list[dict], tests: list[ScopedTest], outcome: dict[str, str], events: list[dict]) -> list[ScopedTest]:
    """The passing tests the hook cannot vouch for.

    Any read or process start of the run can reach a later test (a cached module, a shared fixture), so
    then every passing test a row speaks for is one, and every vitest test always. The group row
    speaks for all.
    """
    claimed = {r["test"] for r in rows}
    invalid = {r["test"] for r in rows if r["result"] == "invalid"}
    return [t for t in tests if outcome.get(t.node.identity) == "PASSED" and t.label not in invalid
            and ("" in claimed or t.label in claimed) and (events or t.node.runner == "vitest")]


def unloadable(files: dict[str, bytes]) -> dict[str, bytes]:
    """The altered files replaced by content that cannot load (SQL is judged by the database catalogue)."""
    return {rel: _UNLOADABLE for rel in files if not rel.endswith(".sql")}


def not_shown(rows: list[dict], checked: list[ScopedTest], again: PytestRun) -> list[dict]:
    """Make ``invalid`` every checked survivor that did not fail with the altered files unloadable."""
    if again.status != "ran":
        detail = f"{NOT_SHOWN}: the extra run was cut short ({again.status})"
        return _invalidated(rows, {t.label for t in checked}, detail)
    passed = {t.label for t in checked if again.outcome.get(t.node.identity) == "PASSED"}
    detail = f"{NOT_SHOWN}: it still passed with the altered file made unloadable in the copy"
    return _invalidated(rows, passed, detail)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [python-coder/TQ-500g-1-xxvii]: Created: workspace reads and unproven survivors are invalid.
# - 2026-12-25 [python-coder]: Review findings: every bad test gets an invalid row; after any read or process start every
#   passing claimed test is checked. (#fast-lane/TQ-500g-1-xxvii)
# - 2026-12-25 [python-coder]: A survivor of the extra run is told it was not shown to read the copy. (#fast-lane/TQ-500g-1-xxvii)
# ====================================================================
