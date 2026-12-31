"""
MODULE: scripts/build_orchestration/wrong_version_runner.py
GOAL: The ONE shared wrong-version runner every build route calls: once the code
    passes, each wrong version the guarding tests name is applied, run and undone,
    and a wrong version that survives (or is never validly run) stops the work.
BUSINESS CONTEXT: TQ-500g-1-i / -ii / -iii. A test that passes on the finished
    code but would also pass on a wrong version proves nothing. The verdict comes
    from real pytest runs alone: scope is declared in the AC ``test_spec`` (never
    inferred), each test answers for the wrong versions its OWN entry names,
    "the fix undone" is prepared from git against the base ref, and the code is put
    back byte for byte after every run, even a run that is cut short. Every
    alteration is applied and run only in a throwaway copy outside the workspace
    (TQ-500g-1-xxvii, ``_wvr_copy``).
ARCHITECTURE: Public module (no leading underscore: scripts/evals imports it) with
    its own CLI, siblings ``_wvr_scope`` (scope, manifest, fix undone),
    ``_wvr_pytest`` (one run, read through the shared parser and kind rule),
    ``_wvr_verdict`` (rows and the verdict) and ``_wvr_gate`` (copies, journal,
    recovery under ``<git-dir>/leafcutter/wrong-version-runs/<run-id>/``).
    ``run`` prints exactly one JSON object on stdout (logging goes to stderr) and
    exits 0 when ``gate_passed`` else 1; an internal error still prints that shape
    with ``gate_passed`` false. ``recover`` prints ``{restored, ok, copy_dir}``.
    Every ``run`` begins with the same recovery. Never uses git stash.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import logging
import os
import signal
import sys
import time
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path

import _wvg_limits as limits
import _wvg_progress as progress
import _wvr_copy as copy_mod
import _wvr_db as db_mod
import _wvr_gate as gate_mod
import _wvr_origin as origin
import gate_verdict_records as gvr
from done_proof import _discover_project_dir
from _wvr_effect import changed_lines
from _wvr_args import build_parser
from _wvr_changes import DiffCache, copy_changes, pinned_commit
from _wvr_extras import demote, extra_rows
from _wvr_pytest import PytestRun, run_selected
from _wvr_scope import (
    UNDONE_NAME,
    ChangesError,
    OwedName,
    Scope,
    ScopedTest,
    build_alterations,
    changed_non_test_files,
    load_manifest,
    owed_names,
    prepare_fix_undone,
    resolve_scope,
    wrong_version_key,
)
from _wvr_trace import Traced, apply_reach, run_traced
from _wvr_verdict import CUT_SHORT, NO_SOURCE_OUTCOME, NOT_APPLIED, NOT_PREPARED, assemble, classify_run, decided, identity, label_rows, row, timed_out_verdict
from project_python import resolve_project_python

_LOG = logging.getLogger("wrong_version_runner")
NO_TESTS_OUTCOME = "wrong-version runs not applicable: no covering test declares a wrong version or the discrimination angle"
_SCOPE_PREFIX = "not prepared"
_NOT_IN_SCOPE = "not in scope for the runs: its test_spec entry names no wrong version and does not declare the discrimination angle"


@dataclass
class WrongVersion:
    """One wrong version to run and the tests whose own entry names it."""

    key: str
    name: str
    holders: list[ScopedTest] = field(default_factory=list)
    extra_labels: set[str] = field(default_factory=set)  # holders that run it as a to-run-later extra (non-blocking)

    @property
    def is_undone(self) -> bool:
        """True for "the fix undone"."""
        return self.key == wrong_version_key(UNDONE_NAME)


class PutBackFailed(Exception):
    """The code could not be put back; the work stops."""


def _wrong_versions(tests: list[ScopedTest]) -> list[WrongVersion]:
    """List the wrong versions to run: named ones in order, then the extras, then the fix undone."""
    ordered: dict[str, WrongVersion] = {}
    for test in tests:
        for key, name in test.versions.items():
            ordered.setdefault(key, WrongVersion(key, name)).holders.append(test)
    for test in tests:  # the writer's extras (TQ-500g-2-ii) after every named version, so a named spelling wins
        for key, name in test.extras.items():
            wv = ordered.setdefault(key, WrongVersion(key, name))
            if test not in wv.holders:
                wv.holders.append(test)
                wv.extra_labels.add(test.label)
    undone = ordered.pop(wrong_version_key(UNDONE_NAME), WrongVersion(wrong_version_key(UNDONE_NAME), UNDONE_NAME))
    return [*ordered.values(), undone]


def _interrupted(_signum: int, _frame: object) -> None:
    """Turn a termination signal into a KeyboardInterrupt so the put-back runs."""
    raise KeyboardInterrupt


@dataclass
class Context:
    """Everything one run needs; ``root`` is the throwaway copy."""

    root: Path
    test_root_rel: str | None
    ac_root_rel: str | None
    base_ref: str
    manifest: dict[str, dict]
    manifest_problem: str
    gate: gate_mod.RunGate
    diff: DiffCache  # what the copy holds against the base commit, read before any test ran in it
    tests: list[ScopedTest] = field(default_factory=list)
    owed: dict[str, OwedName] | None = None
    scope_error: str = ""
    undone: tuple[dict[str, bytes], str, str] | None = None
    interrupted: bool = False
    db_names: set[str] = field(default_factory=set)  # TQ-500g-2-i: the requires_db test names
    db_seen: tuple[db_mod.Session, dict] | None = None  # the last run's database session and findings
    traced: Traced = field(default_factory=Traced)  # TQ-500g-1-xiv: what each test ran on the code as written
    changes: dict[str, dict[str, set[int]]] = field(default_factory=dict)  # wrong version key -> {file: changed lines}
    workspace: Path | None = None  # never altered (TQ-500g-1-xxvii)
    run_tests: partial = field(default_factory=lambda: partial(run_selected))  # the workspace's interpreter, the copy's code
    read: list[dict] = field(default_factory=list)  # what the last wrong-version run read and started

    def scope_of(self, key: str) -> OwedName | None:
        """The in-scope files of one wrong version, from the one function the writer uses."""
        if self.owed is None:
            def derive() -> list[str]:
                try:
                    return changed_non_test_files(self.root, self.diff, self.test_root_rel, self.ac_root_rel)
                except ChangesError as exc:
                    self.scope_error = str(exc)
                    return []
            self.owed = {wrong_version_key(o.name): o for o in owed_names(self.tests, self.test_root_rel, derive)}
        return self.owed.get(key)


def _out_of_scope(entry_files: dict[str, bytes], wv_key: str, ctx: Context) -> str:
    """Return why a prepared entry alters a file outside its name's scope, or ``""``."""
    item = ctx.scope_of(wv_key)
    if item is None:
        return ""
    if item.scope == "derived" and ctx.scope_error:
        return f"{_SCOPE_PREFIX}: {ctx.scope_error}"
    for rel in entry_files:
        if rel not in item.files:
            return f'{_SCOPE_PREFIX}: {rel} is not in scope for "{item.name}"'
    return ""


def _prepare(wv: WrongVersion, ctx: Context) -> tuple[dict[str, bytes], str, str]:
    """Prepare the alteration of *wv*; return ``(files, state, detail)`` (state ``ready`` when usable)."""
    if wv.is_undone:
        if ctx.undone is None:
            ctx.undone = prepare_fix_undone(ctx.root, ctx.base_ref, ctx.test_root_rel, ctx.ac_root_rel, ctx.diff)
        return ctx.undone
    entry = ctx.manifest.get(wv.key)
    if entry is None:
        extra = f" ({ctx.manifest_problem})" if ctx.manifest_problem else ""
        return {}, "invalid", f"no entry in the alterations manifest{extra}"
    files, problem = build_alterations(entry, ctx.root, ctx.test_root_rel)
    problem = problem or _out_of_scope(files, wv.key, ctx)
    return ({}, "invalid", problem) if problem else (files, "ready", "")


def _files_for(wv: WrongVersion, ctx: Context) -> tuple[dict[str, bytes], list[dict]]:
    """Return ``(files to apply, rows)``; rows are set when *wv* cannot be run."""
    files, state, detail = _prepare(wv, ctx)

    def rows(result: str, text: str) -> list[dict]:
        return [row(t.label, wv.name, result, text) for t in wv.holders] or [row("", wv.name, result, text)]

    if state == "not_applicable":
        return {}, [row("", wv.name, "not_applicable", detail)]
    if state != "ready":
        return {}, rows("invalid", detail if detail.startswith((NOT_PREPARED, _SCOPE_PREFIX)) else f"{NOT_PREPARED}: {detail}")
    try:
        changed = {rel: data for rel, data in files.items() if _as_written(ctx.root, rel) != data}
    except OSError as exc:
        return {}, rows("invalid", f"{NOT_PREPARED}: a file to alter cannot be read ({exc}); nothing was altered")
    return (changed, []) if changed else ({}, rows("not_applied", NOT_APPLIED))


def _as_written(root: Path, rel: str) -> bytes | None:
    """Return the working file's bytes; ``None`` only when it does not exist (other errors raise)."""
    try:
        return (root / rel).read_bytes()
    except FileNotFoundError:
        return None


def _run(ctx: Context, files: dict[str, bytes], tests: list[ScopedTest], db: db_mod.Session) -> PytestRun:
    """One watched pytest run over *tests*, with the database plugin only when *db* carries it."""
    with origin.watching(ctx.workspace, list(files)) as watch:
        extras = [extra for extra in (db.child, watch.extra) if extra]
        roots = (watch.folder, *ctx.run_tests.keywords["import_roots"])
        run = ctx.run_tests([t.node for t in tests], extras, import_roots=roots)
    ctx.read = watch.events or []
    return run


def _apply_run_restore(ctx: Context, wv: WrongVersion, files: dict[str, bytes], tests: list[ScopedTest]) -> PytestRun:
    """Apply *wv*, run *tests* once, and ALWAYS put the code back before returning.

    Raises:
        PutBackFailed: When the byte comparison still fails after the put-back.
    """
    run = PytestRun("crash", "the run did not start")
    db = db_mod.Session()
    try:
        db = db_mod.begin(ctx.root, files, tests, ctx.db_names)
        ctx.gate.apply(wv.name, files)
        with limits.database_run(db.child, db_mod.PUT_BACK_SECONDS):
            run = _run(ctx, files, tests, db)
    except gate_mod.GateError as exc:
        run = PytestRun("crash", str(exc))
    except OSError as exc:
        run = PytestRun("crash", f"the alteration could not be written: {exc}")
    except KeyboardInterrupt:
        ctx.interrupted = True
        run = PytestRun("interrupted", "the drive was interrupted")
    finally:
        back = ctx.gate.restore()
        failures = [] if back.ok else list(back.failures)
        with db:
            failures += _db_put_back(ctx, db)
        if failures:
            raise PutBackFailed("; ".join(failures))  # chained over any in-flight exception
    return run


def _db_put_back(ctx: Context, db: db_mod.Session) -> list[str]:
    """Put the test database back too (TQ-500g-2-i); the failure (if any) that must stop the drive."""
    try:
        ctx.db_seen = (db, db_mod.finish(db))
    except db_mod.DbPutBackError as exc:
        return [str(exc)]
    limits.note(database=False)
    return []


def _db_findings(ctx: Context) -> tuple[db_mod.Session, dict]:
    """The database session and findings the last put-back recorded (``_apply_run_restore`` sets them or raises).

    Raises:
        PutBackFailed: When none were recorded, so the run cannot be judged and the work stops.
    """
    if ctx.db_seen is None:
        message = "the database put-back recorded no session or findings; the run cannot be judged"
        raise PutBackFailed(message)
    return ctx.db_seen


def _baseline_session(ctx: Context, versions: list[WrongVersion], tests: list[ScopedTest]) -> db_mod.Session:
    """The database session of the baseline: the as-written SQL of every file a wrong version alters is installed."""
    rels = sorted({rel for wv in versions if ctx.db_names for rel in _prepare(wv, ctx)[0]})
    return db_mod.begin_baseline(ctx.root, rels, tests, ctx.db_names)


def _trace_scope(ctx: Context, versions: list[WrongVersion]) -> list[str]:
    """Record the changed lines of every named wrong version; return the files to trace (the fix undone excluded)."""
    files: list[str] = []
    for wv in versions:
        if wv.is_undone:
            continue
        altered, state, _detail = _prepare(wv, ctx)
        try:
            ctx.changes[wv.key] = {rel: changed_lines(_as_written(ctx.root, rel) or b"", data) for rel, data in altered.items()}
        except OSError as exc:
            _LOG.warning("changed lines of %r could not be read (%s); its run-or-not-run is not traced", wv.name, exc)
            continue
        files += [rel for rel in altered if state == "ready" and rel not in files]
    return files


def _baseline(ctx: Context, versions: list[WrongVersion], tests: list[ScopedTest], db: db_mod.Session) -> tuple[list[dict], bool]:
    """Run every in-scope test once on the code as written (with the as-written SQL installed); return ``(rows, ok)``.

    The one run also carries the trace plugin (TQ-500g-1-xiv), beside the database plugin when there is one.
    """
    with db, limits.baseline():
        run, ctx.traced = run_traced([t.node for t in tests], _trace_scope(ctx, versions), ctx.root,
                                     None if db.child is None else [db.child], ctx.run_tests)
        unfinished = db_mod.baseline_rows(tests, db, ctx.db_names)
    if run.status != "ran":
        return [row(t.label, "", "not_run", f"the run on the code as written {CUT_SHORT} ({run.status}): {run.detail}") for t in tests], False
    bad = [t for t in tests if run.outcome.get(t.node.identity) != "PASSED"]
    rows = [row(t.label, "", "not_run", f"failing on the code as written (outcome {run.outcome.get(t.node.identity, 'none')})") for t in bad]
    rows += [] if bad else unfinished
    return rows, not rows


def _undone_files(ctx: Context) -> dict[str, bytes] | None:
    """The base content "the fix undone" puts back, or ``None`` when it was not prepared."""
    return ctx.undone[0] if ctx.undone is not None and ctx.undone[1] == "ready" else None


def _judge(ctx: Context, wv: WrongVersion, ran: list[ScopedTest], run: PytestRun, session: db_mod.Session,
           findings: dict) -> list[dict]:
    """The rows of one run of one wrong version."""
    judged = db_mod.judge(classify_run(ran, wv.holders, run, wv.name, wv.is_undone), session, findings, ran,
                          ctx.db_names, wv.name)
    if not wv.is_undone and run.status == "ran" and ctx.changes.get(wv.key):
        judged = apply_reach(judged, {t.label: t.node.identity for t in wv.holders}, ctx.changes[wv.key], ctx.traced)
    return origin.judge(judged, ran, ctx.read)


def _confirm_read(ctx: Context, wv: WrongVersion, files: dict[str, bytes], ran: list[ScopedTest],
                  run: PytestRun, judged: list[dict]) -> list[dict]:
    """Repeat the run with the altered files unloadable when a survivor is not yet shown to read the copy.

    The same tests run again, so a later one meets the same cached modules and fixtures.
    """
    doubtful = origin.suspects(judged, ran, run.outcome, ctx.read)
    dead = origin.unloadable(files)
    if not doubtful or not dead or ctx.interrupted:
        return judged
    return origin.not_shown(judged, doubtful, _apply_run_restore(ctx, wv, dead, ran))


def _drive(ctx: Context, versions: list[WrongVersion], runnable: list[ScopedTest], rows: list[dict]) -> dict:
    """Run each wrong version in turn and return the verdict; a failed put-back stops the drive."""
    for wv in progress.each_version(versions):
        if limits.note_cut():
            break
        files, early = _files_for(wv, ctx)
        ran = runnable if wv.is_undone else wv.holders
        ident = identity(None if wv.is_undone else ctx.manifest.get(wv.key), _undone_files(ctx) if wv.is_undone else None)
        if early:
            rows += label_rows(early, wv.name, ident)
            limits.note(rows=rows)
            continue
        try:
            run = _apply_run_restore(ctx, wv, files, ran)
            session, findings = _db_findings(ctx)
            judged = _judge(ctx, wv, ran, run, session, findings)
            judged = _confirm_read(ctx, wv, files, ran, run, judged)
        except PutBackFailed as exc:
            rows += label_rows([row(t.label, wv.name, "not_run", str(exc)) for t in wv.holders]
                               or [row("", wv.name, "not_run", str(exc))], wv.name, ident)
            return _stopped(str(exc), rows)
        late = limits.note_cut()
        rows += label_rows(decided(demote(judged, wv.extra_labels), late), wv.name, ident)
        limits.note(rows=rows)
        if late or ctx.interrupted:
            break
    cut = limits.note_cut()
    return timed_out_verdict(rows, cut) if cut else assemble(rows)


def _execute(ac_ids: list[str], test_root: Path, ac_root: Path, base_ref: str, alterations: str | None) -> dict:
    """Do the whole run and return the verdict dict."""
    limits.reset()
    if not ac_ids:
        return assemble([], applicable=False, outcome=NO_SOURCE_OUTCOME)
    gate_dir = gate_mod.gate_root(test_root)
    copy_mod.sweep(gate_dir)
    recovered = gate_mod.recover_all(gate_dir)
    if not recovered.ok:
        return _stopped("; ".join(recovered.failures))
    scope = resolve_scope(ac_ids, test_root, ac_root)
    if scope.problem:
        return assemble([row("", "", "invalid", scope.problem)], reason_override=scope.problem)
    out_rows = [row(label, "", "not_in_scope", _NOT_IN_SCOPE) for label in scope.out_of_scope]
    out_rows += [row(name, "", "invalid", f"declared test not found: {name} is declared in test_spec but no covers-tagged test of that name exists") for name in scope.missing]
    if not scope.tests and not scope.missing:
        return assemble(out_rows, applicable=False, outcome=NO_TESTS_OUTCOME)
    out_rows += extra_rows(scope.extras_read.notes)
    return _verdict_for(scope, out_rows, test_root, ac_root, base_ref, alterations, gate_dir)


def _stopped(message: str, rows: list[dict] | None = None) -> dict:
    """The verdict of a run that must stop because the code may still be altered."""
    return assemble(rows or [row("", "", "not_run", message)], reason_override=message, outcome=message)


def _rel_to(root: Path, path: Path) -> str | None:
    """Return *path* relative to *root* (POSIX), or ``None`` when it lies outside."""
    rel = os.path.relpath(os.path.realpath(path), os.path.realpath(root)).replace("\\", "/")
    return None if rel.startswith("..") or os.path.isabs(rel) else rel


def _verdict_for(scope: Scope, out_rows: list[dict], test_root: Path, ac_root: Path, base_ref: str,
                 alterations: str | None, gate_dir: Path) -> dict:
    """Run the baseline and each wrong version; return the verdict."""
    tests = scope.tests
    root = Path(gate_mod.git_text(test_root, "rev-parse", "--show-toplevel"))
    for t in tests:  # rows name a test by its repo-relative path (the form a to-run-later file uses)
        rel = _rel_to(root, Path(t.label.partition("::")[0]))
        t.label = t.label if rel is None else rel + "::" + t.label.partition("::")[2]
    unresolved = [t for t in tests if t.node is None]
    rows = [row(t.label, "", "invalid", t.issue) for t in unresolved] + out_rows
    runnable, blocked = db_mod.gate([t for t in tests if t.node is not None], scope.db_names, root)
    rows += blocked
    limits.note(rows=rows)
    if not runnable:
        return assemble(rows)
    projects = {_rel_to(root, _discover_project_dir([Path(t.node.file).resolve()])) for t in runnable
                if t.node.runner == "vitest"}
    base_ref = pinned_commit(root, base_ref)  # before the copy: a commit made meanwhile must not move the base
    try:
        with copy_mod.throwaway(root, gate_dir, {"" if p == "." else p for p in projects if p}) as made:
            verdict = _in_copy(_context(scope, root, made.tree, test_root, ac_root, base_ref, alterations, gate_dir),
                               runnable, rows, made.left_out)
    except copy_mod.CopyError as exc:
        _LOG.warning("no wrong version is run: %s", exc)
        return assemble([*rows, row("", "", "not_run", str(exc))], reason_override=str(exc), outcome=str(exc))
    return verdict


def _context(scope: Scope, workspace: Path, tree: Path, test_root: Path, ac_root: Path, base_ref: str,
             alterations: str | None, gate_dir: Path) -> Context:
    """The run's context: every test node and the run gate are rooted at the copy *tree*."""
    for t in scope.tests:
        if t.node is not None:
            rel = _rel_to(workspace, Path(t.node.file))
            file = t.node.file if rel is None else tree / rel
            t.node = replace(t.node, file=file, cwd=tree)  # the pytest child runs at the copy's root
    manifest, problem = load_manifest(alterations)
    run_id = f"{time.strftime('%Y%m%dT%H%M%S')}-{os.getpid()}"
    ctx = Context(tree, _rel_to(workspace, test_root), _rel_to(workspace, ac_root), base_ref, manifest, problem,
                  gate_mod.RunGate(tree, gate_dir / run_id, disposable=True), copy_changes(tree, base_ref),
                  tests=[t for t in scope.tests if t.node is not None], workspace=workspace)
    ctx.run_tests = partial(run_selected, judge=resolve_project_python(workspace),
                            import_roots=tuple(p for p in (tree / "src", tree) if p.is_dir()))
    ctx.db_names = scope.db_names
    return ctx


def _in_copy(ctx: Context, runnable: list[ScopedTest], rows: list[dict], left_out: list[str]) -> dict:
    """The run on the code as written, then each wrong version, all in the copy."""
    versions = _wrong_versions(runnable)
    with progress.step("run on the code as written"):
        base_rows, ok = _baseline(ctx, versions, runnable, _baseline_session(ctx, versions, runnable))
    cut = limits.note_cut()
    if cut:  # what the run on the code as written did finish deciding is listed too
        return timed_out_verdict(rows + [r for r in base_rows if CUT_SHORT not in r["detail"]], cut)
    if not ok:
        reason = "failing on the code as written" if base_rows and "failing" in base_rows[0]["detail"] else "unfinished"
        if left_out:
            note = f" (ignored folders left out of the copy: {', '.join(left_out)})"
            base_rows = [{**r, "detail": r["detail"] + note} for r in base_rows]
        return assemble(rows + base_rows, reason_override=reason if reason != "unfinished" else None)
    return _drive(ctx, versions, runnable, rows)


def run_runner(ac_ids: list[str], test_root: Path, ac_root: Path, base_ref: str = "HEAD", alterations: str | None = None) -> dict:
    """Public in-process entry: return the verdict dict (never raises for a run failure).

    Args:
        ac_ids: Requirement ids whose covering tests are held to wrong versions.
        test_root: Root directory scanned for covering tests (inside the worktree).
        ac_root: Root of the AC store.
        base_ref: The ref the work began from ("the fix undone" is this content).
        alterations: Path of the TQ-500g-1-iv alterations manifest, or ``None``.

    Returns:
        The verdict dict; an internal error gives ``gate_passed`` false.
    """
    try:
        return _noted(_execute(ac_ids, Path(test_root), Path(ac_root), base_ref or "HEAD", alterations))
    except Exception as exc:  # noqa: BLE001 -- the JSON shape must print whatever went wrong
        return _failure_verdict(exc, Path(test_root))


def _stuck_note() -> str:
    """Name every throwaway copy that could not be removed, else ``""``."""
    return "".join(f"; the throwaway copy could not be removed: {p}" for p in copy_mod.stuck_copies())


def _noted(verdict: dict) -> dict:
    """*verdict* with the copies that stayed named in its outcome; they change no verdict."""
    return {**verdict, "outcome": verdict["outcome"] + _stuck_note()}


def _failure_verdict(exc: BaseException, test_root: Path) -> dict:
    """Build the verdict of an internal error; say so when the code may still be altered."""
    _LOG.warning("wrong-version runner internal error: %r", exc)
    reason = f"internal error: {exc!r}"
    if isinstance(exc, PutBackFailed):
        reason = str(exc)
    else:
        try:
            left = gate_mod.recover_all(gate_mod.gate_root(test_root))
        except (gate_mod.GateError, OSError) as rec_exc:
            reason += f"; the code may still be altered (recovery could not run: {rec_exc})"
        else:
            if not left.ok:
                reason += "; " + "; ".join(left.failures)
    return _noted(assemble([row("", "", "not_run", reason)], reason_override=reason, outcome=reason))


def recover(cwd: Path) -> dict:
    """The recovery step: put back any file with an open journal entry.

    Args:
        cwd: Any directory inside the worktree.

    Returns:
        ``{restored, ok, copy_dir}``.
    """
    try:
        gate_dir = gate_mod.gate_root(cwd)
        copy_mod.sweep(gate_dir)
        result = gate_mod.recover_all(gate_dir)
    except gate_mod.GateError as exc:
        _LOG.warning("recovery could not run: %s", exc)
        return {"restored": [], "ok": False, "copy_dir": None, "detail": str(exc)}
    return {"restored": result.restored, "ok": result.ok, "copy_dir": result.copy_dir,
            "detail": ("; ".join(result.failures) + _stuck_note()).removeprefix("; ")}


def _run_and_record(args: argparse.Namespace) -> dict:
    """Run the ``run`` step and, with ``--record``, leave its verdict as ``wrong_version.json``.

    A key that is not one plain path segment stops before anything runs or is written. A record that
    cannot be written turns the verdict into ``gate_passed`` false naming the record.
    """
    if args.record is not None and not gvr.valid_key(args.record):
        msg = f"record: ticket key {args.record!r} is not one plain path segment"
        return assemble([row("", "", "invalid", msg)], reason_override=msg, outcome=msg)
    ids = [i.strip() for i in args.ac_ids.split(",") if i.strip()]
    try:
        payload = run_runner(ids, Path(args.test_root), Path(args.ac_root), args.base_ref, args.alterations or None)
    except BaseException as exc:  # noqa: BLE001 -- KeyboardInterrupt and friends still print the shape
        payload = _failure_verdict(exc, Path(args.test_root))
    if args.record is None:
        return payload
    error = gvr.write_record(Path(args.test_root), args.record, "wrong_version", ids, payload, args.base_ref)
    return payload if error is None else {**payload, "gate_passed": False, "reason": f"record: {error}"}


def main(argv: list[str] | None = None) -> int:
    """CLI entry: print exactly one JSON object on stdout; exit 0 only when it passes.

    Args:
        argv: Arguments (default ``sys.argv[1:]``).

    Returns:
        The process exit code.
    """
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(message)s")
    args = build_parser().parse_args(argv)
    for name in ("SIGTERM", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), _interrupted)
    with contextlib.redirect_stdout(sys.stderr):
        if args.command == "recover":
            payload = recover(Path(args.test_root) if args.test_root else Path.cwd())
            ok = payload["ok"]
        else:
            payload = _run_and_record(args)
            ok = payload["gate_passed"]
    print(json.dumps(payload))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())


# ================================================================================
# DECISION HISTORY
# ================================================================================
# - 2026-10-25 22:30 [python-coder]: Rows of each wrong version are labelled with the identity keys from its own manifest entry only. (#EPIC-OnceANamedWrongVersionIsPreparedAnd/06)
# - 2026-10-25 20:30 [python-coder]: Baseline run traces the altered files; rows of tests that ran no changed
#   line become not_executed. (#EPIC-OnceANamedWrongVersionIsPreparedAnd/04)
# - 2026-12-24 07:00 [python-coder]: The run on the code as written and each wrong version are announced steps. (#fast-lane/TQ-500g-1-xxv)
# - 2026-12-24 [python-coder]: Wrong versions are applied and run in a throwaway copy; a test that read the
#   workspace's code is invalid. (#fast-lane/TQ-500g-1-xxvii)
# - 2026-12-25 [python-coder]: Review findings: the extra run repeats all tests; a copy that stays is named in every ending. (#fast-lane/TQ-500g-1-xxvii)
# - 2026-12-25 23:44 [python-coder]: Runs take their time from the gate's one deadline; a run cut there ends the drive as timed out. (#fast-lane/TQ-500g-1-xxiv)
# - 2026-12-28 [python-coder]: The base commit is pinned before the copy and the changed files are read at the copy. (#TICKETLESS reason=dk-900b-1-build-run-gate-verdict)
