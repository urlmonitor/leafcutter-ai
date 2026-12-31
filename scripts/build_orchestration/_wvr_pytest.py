"""
MODULE: scripts/build_orchestration/_wvr_pytest.py
GOAL: One pytest run over a set of in-scope tests, read the way the rest of the
    repository reads a run: TQ-500g-4's shared parser for the outcomes and
    TQ-500f-3-i's kind rule for what kind of failure each one was.
BUSINESS CONTEXT: TQ-500g-1-i / -ii. The wrong-version runner must not carry a
    reading rule of its own. A test failed only when the shared parser says so
    (a failed sub-case is a failure), and a failure counts as having reached
    the code only when the kind rule (done_proof_kind_support, fed by
    ``_kind_plugin``) calls it an assertion. Both come from the SAME single
    pytest run.
ARCHITECTURE: Imports the parser from ``pytest_outcome_reader`` (through
    done_proof), the timeout budget from done_proof
    (``_resolve_pytest_timeout_seconds``, env override
    ``LEAFCUTTER_DONE_PROOF_PYTEST_TIMEOUT_SECONDS``) and the kind helpers from
    ``done_proof_kind_support``. It only launches the process itself, because the
    shared launcher takes whole files and hides a timeout from a crash, and the
    runner needs node-id selection and that distinction. A timeout, a crash
    (return code other than 0 or 1, or an OSError) and an unreadable run come
    back as a status other than ``ran``; the caller reports those ``not_run``.
    A node with ``runner="vitest"`` (TQ-500g-1-xix) is handed to ``_wvr_vitest`` instead
    and its reading is folded into the same :class:`PytestRun`, keyed the same way.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import _fl_common  # noqa: F401  (puts scripts/ac_store on sys.path)
import _wvg_limits as limits
import _wvg_progress as progress
import _wvg_tree as tree
import done_proof_kind_support as kind_support
from done_proof import _PYTEST_RUN_INCOMPLETE_SENTINEL, _resolve_pytest_timeout_seconds
from pytest_outcome_reader import parse_pytest_outcomes
from project_python import ProjectPython, resolve_for_files  # TQ-500f-3-vi: the project's interpreter
from _wvr_vitest import VitestReading, run_vitest_selected

_LOG = logging.getLogger("wrong_version_runner")
_PYTEST_FLAGS = ("-v", "--tb=no", "--no-header", "-p", "no:cacheprovider", "--continue-on-collection-errors", "-rs")
_SKIP_LINE = re.compile(r"^SKIPPED \[\d+\] (?P<file>.+?):\d+: ", re.MULTILINE)


@dataclass(frozen=True)
class NodeSpec:
    """One test to select by node id."""

    file: Path
    chain: tuple[str, ...]
    cwd: Path | None = None  # the child's working directory; relative files resolve against it, None inherits
    runner: str = "pytest"  # "vitest" (TQ-500g-1-xix): chain is (title,) and the test runs under vitest

    @property
    def arg(self) -> str:
        """The pytest command-line selector."""
        return "::".join([str(self.file), *self.chain])

    @property
    def identity(self) -> str:
        """Absolute POSIX file path plus the ``::`` chain (the kind rule's identity)."""
        return "::".join([Path(self.file).resolve().as_posix(), *self.chain])


@dataclass
class PytestRun:
    """The reading of one pytest run.

    Attributes:
        status: ``ran``, ``timeout``, ``crash`` or ``unreadable``.
        detail: A one-line explanation when *status* is not ``ran``.
        outcome: ``{identity: PASSED|FAILED|...}`` for each test that reported.
        kind: ``{identity: absence|assertion}`` for each failed test whose kind is known.
        collection_failed: Module identities that failed to collect (absence).
        module_skipped: Files skipped as a whole at collection time (``pytest.skip(allow_module_level=True)``,
            ``pytest.importorskip``): a ``SKIPPED`` summary line (``-rs``) for a file that yielded no test.
        returncode: Pytest's exit status when it finished with one that is neither 0 nor 1 (5: nothing collected).
        by_nodeid: ``{nodeid: outcome}`` exactly as the run printed it, parametrised ids unfolded
            (TQ-500g-3-ii compares cases one by one).
    """

    status: str
    detail: str = ""
    outcome: dict[str, str] = field(default_factory=dict)
    kind: dict[str, str] = field(default_factory=dict)
    collection_failed: set[str] = field(default_factory=set)
    by_nodeid: dict[str, str] = field(default_factory=dict)
    returncode: int | None = None
    module_skipped: set[str] = field(default_factory=set)


def _merge_outcomes(per_nodeid: dict[str, str]) -> dict[str, str]:
    """Fold parametrised nodeids into one outcome per identity (worst wins)."""
    merged: dict[str, list[str]] = {}
    for nodeid, outcome in per_nodeid.items():
        merged.setdefault(kind_support._normalize_outcome_identity(nodeid), []).append(outcome)
    folded: dict[str, str] = {}
    for identity, outcomes in merged.items():
        if all(o == "PASSED" for o in outcomes):
            folded[identity] = "PASSED"
        elif any(o in ("FAILED", "ERROR") for o in outcomes):
            folded[identity] = "FAILED"
        else:
            folded[identity] = sorted(set(outcomes))[0]
    return folded


def _read_kinds(kind_path: str, outcomes: dict[str, str]) -> tuple[dict[str, str], set[str]]:
    """Read the kind plugin's output into per-identity kinds and collection failures."""
    try:
        with open(kind_path, encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        return {}, set()
    _per_test, per_module = kind_support._index_kind_plugin_output(raw)
    by_nodeid = kind_support._load_kind_map(kind_path, outcomes)
    kinds: dict[str, str] = {}
    for nodeid, kind in by_nodeid.items():
        identity = kind_support._normalize_outcome_identity(nodeid)
        if kinds.get(identity) != "assertion":
            kinds[identity] = kind
    return kinds, set(per_module)


def _module_skipped(stdout: str, by_nodeid: dict[str, str], root: Path | None = None) -> set[str]:
    """Files the ``-rs`` summary reports skipped although none of their tests reported (a collect-time skip).

    Spelled the way *by_nodeid* is: against *root* when the outcomes were rooted, as printed otherwise.
    """
    reported = {n.split("::", 1)[0].replace("\\", "/") for n in by_nodeid}
    named = {_file_against(m.group("file"), root).replace("\\", "/") for m in _SKIP_LINE.finditer(stdout)}
    return named - reported


Extra = tuple[str, dict[str, str]]  # (plugin module, its environment)


def _as_extras(extra: Extra | list[Extra] | None) -> list[Extra]:
    """Normalise the ``extra`` argument: ``None``, one ``(module, env)`` pair (the old form) or a list of them."""
    if extra is None:
        return []
    return [extra] if isinstance(extra, tuple) else list(extra)


def _plugin_flags(extras: list[Extra], watched: progress.Watched | None) -> list[str]:
    """The -p options of the extra plugins, the progress plugin last when the run is watched."""
    modules = [module for module, _env in extras] + ([progress.PLUGIN] if watched else [])
    return [arg for module in modules for arg in ("-p", module)]


def _child_env(kind_path: str, extra: Extra | list[Extra] | None = None,
               import_roots: tuple[Path, ...] = (), watched: progress.Watched | None = None) -> dict[str, str]:
    """Environment of the pytest child: strict AC mode, the kind plugin, no bytecode.

    *extra* (TQ-500g-2-i, TQ-500g-1-xiv) is one or several ``(plugin module, its environment)``; this
    directory joins the import path for them.
    *import_roots* go first on the import path, ahead of anything the interpreter's site-packages adds.
    *watched* (TQ-500g-1-xxv) adds only its own folder, which holds the progress plugin and no other module.
    """
    extras = _as_extras(extra)
    inherited = {k: v for k, v in os.environ.items() if k not in (progress.PROGRESS_ENV, *limits.GATE_ENV)}  # nested runs stay out
    plugin_dir = os.pathsep.join([*(str(p) for p in import_roots), str(Path(kind_support.__file__).resolve().parent)])
    if any(module != "_wvr_origin_plugin" for module, _env in extras):
        plugin_dir += os.pathsep + str(Path(__file__).resolve().parent)
    if watched:
        plugin_dir += os.pathsep + watched.folder
    existing = os.environ.get("PYTHONPATH", "")
    return {
        **inherited,
        **{k: v for _module, env in extras for k, v in env.items()},
        **({progress.EVENTS_ENV: watched.events} if watched else {}),
        "AC_ENFORCE_STRICT": "1",
        kind_support._KIND_OUTPUT_ENV_VAR: kind_path,
        "PYTHONPATH": plugin_dir + os.pathsep + existing if existing else plugin_dir,
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUTF8": "1",
    }


def run_selected(nodes: list[NodeSpec], extra: Extra | list[Extra] | None = None,
                 judge: ProjectPython | None = None, import_roots: tuple[Path, ...] = ()) -> PytestRun:
    """Run pytest once over *nodes* (selected by node id) and read it.

    The child runs in the nodes' ``cwd`` (the repo root, so tests that resolve the test database
    setting from ``Path.cwd()`` see the one the gate checked); the process's own when it is ``None``.
    All nodes of one run share one ``cwd``; the first node's is used. A relative file resolves against
    that ``cwd`` and its outcome ids stay relative; a run given absolute files gets absolute ids back.

    Args:
        nodes: The in-scope tests to run; nothing else is selected.
        extra: ``(plugin module, environment)`` of one more plugin, or a list of them (the database and the
            trace plugin), all loaded into this same single run; ``None`` for none.
        judge: The interpreter to run with; ``None`` resolves it from the files (a ``cwd`` without ``.git``,
            such as a ``git archive`` export, resolves to nothing, so such a caller passes it in).
        import_roots: Folders put first on the child's import path (the export's own code, ahead of an
            editable install of the working tree's package in the judge's site-packages).

    Returns:
        The :class:`PytestRun`. Never raises for a timeout, a crash or an OSError.
    """
    if not nodes:
        return PytestRun("ran")
    vitest = [n for n in nodes if n.runner == "vitest"]
    if vitest:  # TQ-500g-1-xix: the pytest nodes run first, then the vitest ones; a cut-short run is the answer
        first = run_selected([n for n in nodes if n.runner != "vitest"], extra, judge, import_roots)
        return first if first.status != "ran" else _with_vitest(first, run_vitest_selected(vitest))
    fd, kind_path = tempfile.mkstemp(suffix=".json", prefix="leafcutter_wvr_kind_")
    os.close(fd)
    try:
        return _run_and_read(nodes, kind_path, nodes[0].cwd, extra, judge, import_roots)
    finally:
        try:
            os.unlink(kind_path)
        except OSError:
            pass


def _with_vitest(first: PytestRun, reading: VitestReading) -> PytestRun:
    """Fold the vitest reading into the pytest run's reading; a vitest run that could not judge is the answer."""
    if reading.status != "ran":
        return PytestRun(reading.status, reading.detail)
    first.outcome.update(reading.outcome)
    first.by_nodeid.update(reading.outcome)
    first.kind.update(reading.kind)
    first.collection_failed |= reading.collection_failed
    return first


def _file_against(nodeid: str, base: Path | None) -> str:
    """Return *nodeid* with its file part spelled absolute against *base* (unchanged for ``None``)."""
    file_part, sep, rest = nodeid.partition("::")
    if base is None or not (sep or file_part.endswith(".py")):
        return nodeid
    return str(base / file_part) + sep + rest


def _rooted(outcomes: dict, cwd: Path | None) -> dict:
    """Spell each nodeid's file against *cwd* (the child's directory), not this process's."""
    return {_file_against(k, cwd): v for k, v in outcomes.items()}


def _shown(file: Path, cwd: Path | None) -> str:
    """*file* as a progress line names it: relative to the child's directory when it lies inside."""
    path = Path(file)
    if cwd and path.is_absolute() and path.is_relative_to(cwd):
        path = path.relative_to(cwd)
    return path.as_posix()


def _require_time(budget: float, names: list[str]) -> None:
    """Do not start a run for which the gate has no time left.

    Raises:
        subprocess.TimeoutExpired: When *budget* is used up; a single test file is recorded first.
    """
    if budget > 0:
        return
    if len(names) == 1:
        limits.note(test_file=names[0])
    raise subprocess.TimeoutExpired("pytest", 0)


def _run_and_read(nodes: list[NodeSpec], kind_path: str, cwd: Path | None = None,
                  extra: Extra | list[Extra] | None = None, judge: ProjectPython | None = None,
                  import_roots: tuple[Path, ...] = ()) -> PytestRun:
    """Launch pytest, classify how it ended, and read a finished run."""
    files = sorted({n.file for n in nodes})
    budget = limits.run_budget(_resolve_pytest_timeout_seconds(files))
    if judge is None:  # TQ-500f-3-vi: the project's interpreter
        judge = resolve_for_files([Path(cwd, f) if cwd else f for f in files])
    cmd = [*judge.argv, "-m", "pytest", *_PYTEST_FLAGS, "-p", kind_support._KIND_PLUGIN_MODULE_NAME]
    # Absolute callers (the wrong-version runner) get absolute outcome ids back; relative callers keep relative ones.
    root = cwd if any(Path(n.file).is_absolute() for n in nodes) else None
    names = [_shown(f, cwd) for f in files]
    try:
        _require_time(budget, names)
        with progress.watching(names, budget) as watched:
            extras = _as_extras(extra)
            cmd.extend(_plugin_flags(extras, watched))
            cmd.extend(n.arg for n in nodes)  # a relative file is relative to the child's cwd, never to this process's
            proc = tree.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=budget,
                            env=_child_env(kind_path, extras, import_roots, watched), cwd=cwd)
    except subprocess.TimeoutExpired:
        limits.note_cut()
        return PytestRun("timeout", f"pytest exceeded its {budget:.1f}s timeout budget")
    except OSError as exc:
        return PytestRun("crash", f"pytest could not be started: {exc}")
    if proc.returncode not in (0, 1):
        # A module that fails to collect leaves pytest with "no collectors" (4) or
        # an interrupted collection (2); the kind plugin names that module.
        _kinds, collected = _read_kinds(kind_path, {})
        skipped = _module_skipped(proc.stdout, {}, root)
        if proc.returncode in (2, 4) and collected:
            return PytestRun("ran", "", {}, {}, collected, module_skipped=skipped)
        return PytestRun("crash", f"pytest crashed: returncode {proc.returncode}", returncode=proc.returncode,
                         module_skipped=skipped)
    outcomes = _rooted(parse_pytest_outcomes(proc.stdout, proc.returncode), root)
    kinds_path_outcomes = dict(outcomes)
    if _PYTEST_RUN_INCOMPLETE_SENTINEL in outcomes:
        _kinds, collected = _read_kinds(kind_path, {})
        if not collected:
            return PytestRun("unreadable", str(outcomes[_PYTEST_RUN_INCOMPLETE_SENTINEL]))
        kinds_path_outcomes = _rooted(dict(parse_pytest_outcomes(proc.stdout, None)), root)
    kinds, collected = _read_kinds(kind_path, kinds_path_outcomes)
    by_nodeid = dict(kinds_path_outcomes)
    return PytestRun("ran", "", _merge_outcomes(kinds_path_outcomes), kinds, collected, by_nodeid,
                     module_skipped=_module_skipped(proc.stdout, by_nodeid, root))


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-11-23 [python-coder/TQ-500g-3-ii]: run_selected takes an optional
#   judge and import_roots. The sweep's base side runs in a git archive
#   export, which has no .git, so resolving the interpreter from its files
#   fell back to sys.executable and every base run crashed on the adopter's
#   conftest import (inconclusive forever). The caller now passes the
#   interpreter it resolved from the live repo, plus the export's import
#   roots so a venv editable install cannot shadow the base code.
# - 2026-12-09 [python-coder/TQ-500g-1-xix]: NodeSpec carries a runner;
#   run_selected sends vitest nodes to _wvr_vitest (name-filtered vitest
#   run) and folds that reading into the same PytestRun, so the runner's
#   baseline, wrong-version runs and verdict rules apply to vitest tests
#   unchanged. Python-only runs take the old path untouched.
# - 2026-10-25 20:30 [python-coder]: run_selected takes one extra plugin or a list, so the database and trace
#   plugins share one run. (#EPIC-OnceANamedWrongVersionIsPreparedAnd/04)
# - 2026-12-24 07:00 [python-coder]: Each run is watched for progress lines; the progress file is kept from the test child. (#fast-lane/TQ-500g-1-xxv)
# - 2026-12-24 [python-coder]: The progress plugin no longer puts this folder on the test child's import path. (#fast-lane/TQ-500g-1-xxv)
# ====================================================================
# - 2026-12-24 [python-coder]: The origin plugin alone does not put this folder on the test child's import path. (#fast-lane/TQ-500g-1-xxvii)
# - 2026-12-25 23:44 [python-coder]: A run's limit fits inside the gate's deadline and its whole process tree is stopped. (#fast-lane/TQ-500g-1-xxiv)
