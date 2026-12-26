"""
MODULE: scripts/ac_store/_proof_run.py
GOAL: Hold what one done-proof run has read -- the AC records, the covers tags and
    the raw test results -- so a run reads and executes each only once (ACD-600c-2-i).
BUSINESS CONTEXT: Closing several parents one writer call at a time would rescan
    the store and the test tree, and rerun the same tests, for every parent.
ARCHITECTURE: ProofRun is built from the AC root and the test root only and reads
    both itself. It takes no verdict, result, status or covered id from a caller;
    mark_ac_done and verify_done_eligible still work out every verdict and refuse
    an object built for other roots. It lives for one run in one process.

DOC_LINKS:
  - docs/how-to/done-proof-enforcement.md
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import yaml

import ac_parent_id
from _done_proof_composite import _composite_child_ids, covered_ids_in_text
from _done_proof_phase_helpers import (
    _resolve_pytest_run_cwd,
    _selection_args,
    _status_entry,
)
from _done_proof_tag_scan import _scan_test_root_report
from pytest_outcome_reader import _PYTEST_RUN_INCOMPLETE_SENTINEL, PytestOutcomes


def _same_dir(first: Path, second: Path) -> bool:
    """Say whether two paths name the same directory.

    Args:
        first: One path.
        second: The other path.

    Returns:
        ``True`` when both resolve to the same location.
    """
    return os.path.normcase(first.resolve()) == os.path.normcase(second.resolve())


def _qualified(results: list[tuple[str, dict]]) -> PytestOutcomes:
    """Merge per-file outcomes without letting one file's node id hide another's.

    Args:
        results: ``(test file, outcomes)`` pairs.

    Returns:
        The merged outcomes; a node id reported by two files names its file in full.
    """
    seen = [nodeid for _file, outcomes in results for nodeid in outcomes]
    merged = PytestOutcomes()
    for test_file, outcomes in results:
        subfailed = getattr(outcomes, "subfailed", {})
        for nodeid, outcome in outcomes.items():
            name = nodeid
            if seen.count(nodeid) > 1:
                name = f"{Path(test_file).as_posix()}::{nodeid.split('::', 1)[-1]}"
            merged[name] = outcome
            if nodeid in subfailed:
                merged.subfailed[name] = subfailed[nodeid]
    return merged


def _file_of_nodeid(nodeid: str, files: list[Path], cwd: str | None) -> Path | None:
    """Say which of *files* a node id of one pytest run belongs to.

    The file part is relative to the run's directory or to pytest's rootdir.

    Args:
        nodeid: A node id the run reported.
        files: The files the run was given.
        cwd: The directory the run was started in.

    Returns:
        The file, or ``None`` when no file or more than one fits.
    """
    part = nodeid.split("::", 1)[0]
    exact = [f for f in files if _same_dir(f, Path(cwd or ".") / part)]
    tail = "/" + "/".join(p for p in Path(part).parts if p not in ("..", "."))
    found = exact or [f for f in files if f.resolve().as_posix().endswith(tail)]
    return found[0] if len(found) == 1 else None


def _lf(text: str) -> str:
    """Return *text* with ``\\r\\n`` and ``\\r`` as ``\\n``, as text mode reads them."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _functions_in(outcomes: dict[str, str]) -> set[str]:
    """Return the function names the node ids of *outcomes* report."""
    return {nodeid.split("::")[-1].split("[", 1)[0] for nodeid in outcomes}


def _split_by_file(
    outcomes: dict[str, str], files: list[Path], cwd: str | None
) -> dict[Path, PytestOutcomes] | None:
    """Divide the outcomes of one run among its files.

    Args:
        outcomes: ``{nodeid: outcome}`` of the run.
        files: The files the run was given.
        cwd: The directory the run was started in.

    Returns:
        ``{file: its outcomes}``, or ``None`` when a node id cannot be placed.
    """
    split = {f: PytestOutcomes() for f in files}
    subfailed = getattr(outcomes, "subfailed", {})
    for nodeid, outcome in outcomes.items():
        owner = _file_of_nodeid(nodeid, files, cwd)
        if owner is None:
            return None
        split[owner][nodeid] = outcome
        if nodeid in subfailed:
            split[owner].subfailed[nodeid] = subfailed[nodeid]
    return split


class ProofRun:
    """Everything one done-proof run has read from the store and the test tree."""

    def __init__(self, *, ac_root: Path, test_root: Path) -> None:
        """Read the AC store and the test tree, once each.

        Args:
            ac_root: The AC store directory.
            test_root: The test tree scanned for covers tags.

        Raises:
            ValueError: A root is missing or the store holds no record.
            OSError: A root cannot be walked.
        """
        for label, root in (("AC root", ac_root), ("test root", test_root)):
            if not Path(root).is_dir():
                raise ValueError(f"{label} not found: {root}")
        self.ac_root = Path(ac_root)
        self.test_root = Path(test_root)
        files = sorted(self.ac_root.rglob("*.yaml"))
        if not files:
            raise ValueError(f"no AC record in the store: {self.ac_root}")
        self.paths: dict[str, Path] = {}
        self._records: dict[Path, tuple[str, dict | None]] = {}
        self._errors: dict[Path, str] = {}  # why a record could not be read
        self._ids: dict[str, Path] = {}
        for path in files:
            self.paths.setdefault(path.stem, path)
            data = self.reread(path)
            if data is not None and data.get("id"):
                self._ids.setdefault(str(data["id"]), path)
        self._covered: set[str] = set()
        self._tag_report = _scan_test_root_report(
            self.test_root, lambda text: self._covered.update(covered_ids_in_text(text))
        )
        # Both keyed by (manual opted in, file): the two kinds of run stay apart.
        self._pytest: dict[tuple[bool, Path], PytestOutcomes] = {}
        self._ran: dict[tuple[bool, Path], set[str]] = {}  # functions asked or reported
        self._vitest: dict[str, str] = {}

    def require(self, ac_root: Path, test_root: Path | None) -> None:
        """Refuse to serve a proof for other roots than the ones read.

        Args:
            ac_root: The AC store the caller is judging.
            test_root: The test tree the caller is judging.

        Raises:
            ValueError: A root differs from the one this run read.
        """
        if not _same_dir(self.ac_root, Path(ac_root)):
            raise ValueError(f"proof run was built for AC root {self.ac_root}, not {ac_root}")
        if test_root is None or not _same_dir(self.test_root, Path(test_root)):
            raise ValueError(f"proof run was built for test root {self.test_root}, not {test_root}")

    def reread(self, path: Path) -> dict | None:
        """Read one record file from disk and hold what it says now.

        A file that cannot be decoded keeps its text, undecodable bytes replaced,
        so the parent it names still finds it. Why a record could not be read is
        held for :meth:`error_of`. A file that cannot be opened keeps
        the text held before, if any.

        Args:
            path: The record file.

        Returns:
            The parsed mapping, or ``None`` (logged) when it cannot be read.
        """
        text, data = self._records.get(path, ("", None))[0], None
        self._errors.pop(path, None)
        error: Exception | str = "not a mapping"
        try:
            raw = path.read_bytes()
            text = _lf(raw.decode("utf-8", errors="replace"))
            data = yaml.safe_load(_lf(raw.decode("utf-8")))
        except UnicodeDecodeError as exc:
            error = exc
            print(f"WARNING: proof_run: cannot decode {path}: {exc}", file=sys.stderr)
        except (OSError, ValueError, yaml.YAMLError) as exc:  # ValueError: impossible date
            error = exc
            print(f"WARNING: proof_run: cannot read {path}: {exc}", file=sys.stderr)
        data = data if isinstance(data, dict) else None
        if data is None:
            self._errors[path] = " ".join(str(error).split())
        self._records[path] = (text, data)
        return data

    def error_of(self, path: Path) -> str | None:
        """Return why a record file could not be read, on one line, else ``None``."""
        return self._errors.get(path)

    def unreadable(self) -> list[Path]:
        """Return the record files that could not be read, sorted."""
        return sorted(self._errors)

    def links(self, path: Path) -> dict:
        """Return what a record says about its family, also when it cannot be read.

        Only for finding parents to judge; an unreadable record proves nothing.

        Args:
            path: The record file.

        Returns:
            The parsed mapping, else what the held text still tells.
        """
        text, data = self._records[path]
        if data is not None:
            return data
        try:
            loose = yaml.safe_load(text)
        except (ValueError, yaml.YAMLError) as exc:
            print(f"WARNING: proof_run: cannot parse {path}: {exc}", file=sys.stderr)
            loose = None
        if isinstance(loose, dict):
            return loose
        named = re.search(r"^parent:[ \t]*[\"']?([\w-]+)", text, re.MULTILINE)
        return {"parent": named.group(1)} if named else {}

    def data(self, path: Path) -> dict | None:
        """Return the held mapping of a record file, ``None`` when unreadable."""
        return self._records[path][1]

    def text(self, path: Path) -> str:
        """Return the held text of a record file."""
        return self._records[path][0]

    def file_of(self, ac_id: str) -> Path | None:
        """Return the record file whose ``id`` is *ac_id*, or ``None``."""
        return self._ids.get(ac_id)

    def child_data(self, ac_id: str) -> dict | None:
        """Return the held mapping of the record file named after *ac_id*, or ``None``."""
        path = self.paths.get(ac_id)
        return None if path is None else self.data(path)

    def parent_field(self, ac_id: str) -> str | None:
        """Return the ``parent:`` value of a record, or ``None``."""
        path = self.paths.get(ac_id)
        value = None if path is None else self.links(path).get("parent")
        return str(value) if value else None

    def refresh_family(self, ac_id: str) -> None:
        """Read a record and its direct children from disk again, ahead of a write.

        Args:
            ac_id: The parent about to be judged for closing.
        """
        path = self.paths.get(ac_id)
        if path is None:
            return
        data = self.reread(path) or {}
        children = set(_composite_child_ids(data.get("covered_by")))
        children.update(
            stem
            for stem in self.paths
            if ac_parent_id.derive_parent_id(stem) == ac_id or self.parent_field(stem) == ac_id
        )
        for child in sorted(children - {ac_id}):
            if child in self.paths:
                self.reread(self.paths[child])

    def status_map(self) -> dict[str, dict]:
        """Return the status map of the held records, as the done proof builds it.

        An unreadable record has no entry, so it proves nothing and does not stop
        the judgement of parents it does not belong to (ACD-600c-5-i).
        """
        entries = (_status_entry(data) for _text, data in self._records.values())
        return {entry["id"]: entry for entry in entries if entry is not None}

    def tag_report(self) -> tuple[list[dict], list[dict], list[str]]:
        """Return ``(covers tags, malformed tags, unscannable files)`` of the one scan."""
        return self._tag_report

    def covered_ids(self) -> set[str]:
        """Return the AC ids with a covers tag anywhere in a test file.

        The rule is the commit hook's, applied to the text the tag scan read.

        Raises:
            UnicodeDecodeError: A test file is not UTF-8, so what it covers is
                unknown; a proof without a run fails on it the same way.
        """
        for name in self._tag_report[2]:
            try:
                Path(name).read_text(encoding="utf-8")
            except UnicodeDecodeError as exc:
                exc.reason = f"{exc.reason} (test file {name})"
                raise
            except OSError as exc:
                print(f"WARNING: proof_run: cannot read {name}: {exc}", file=sys.stderr)
        return set(self._covered)

    def _tagged(self, test_file: Path) -> set[str]:
        """Return the names of the functions in *test_file* that carry a covers tag."""
        return {
            tag["function"]
            for tag in self._tag_report[0]
            if tag["file"] == test_file and tag["function"]
        }

    def _unsettled(self, test_file: Path, linked: set[str], opted_in: bool) -> set[str]:
        """Return the linked functions of *test_file* this request still has to run.

        A default request is settled by default runs only. One that opts manual
        tests in is also settled by what a default run reported, not by what a
        default run deselected.
        """
        done = self._ran.get((opted_in, test_file), set())
        if opted_in:
            done = done | _functions_in(self._pytest.get((False, test_file), {}))
        return (linked & self._tagged(test_file)) - done

    def _usable(self, test_file: Path, opted_in: bool) -> PytestOutcomes | None:
        """Return the held outcomes a request may reuse for *test_file*.

        Args:
            test_file: A linked test file.
            opted_in: Whether the request opts manual tests in.

        Returns:
            Default results, plus opted-in ones for an opted-in request;
            ``None`` when there are none it may reuse.
        """
        runs = (False, True) if opted_in else (False,)
        held = [self._pytest[(run, test_file)] for run in runs if (run, test_file) in self._pytest]
        if not held:
            return None
        merged = PytestOutcomes()
        for outcomes in held:
            merged.update(outcomes)
            merged.subfailed.update(outcomes.subfailed)
        return merged

    def _keep(
        self, split: dict[Path, PytestOutcomes], names: set[str] | None, opted_in: bool
    ) -> None:
        """Hold the finished outcomes of one run, file by file.

        Args:
            split: ``{file: its outcomes}`` of the run.
            names: The functions the run was narrowed to; ``None`` for whole files.
            opted_in: Whether the run admitted manual tests.
        """
        for test_file, outcomes in split.items():
            held = self._pytest.setdefault((opted_in, test_file), PytestOutcomes())
            held.update(outcomes)
            held.subfailed.update(outcomes.subfailed)
            tagged = self._tagged(test_file)
            asked = tagged if names is None else tagged & names
            ran = asked | (tagged & _functions_in(outcomes))
            self._ran.setdefault((opted_in, test_file), set()).update(ran)

    def run_tests(self, test_files: list[Path], linked_functions: tuple[str, ...] = ()) -> dict:
        """Run what has no result yet, in one pytest run, and return all results.

        Results are held per file and function, apart for default runs and runs
        with ``_MANUAL`` tests opted in. A default request reuses default results
        only, as a manual-marked test would otherwise count although the plain
        proof deselects it; an opted-in request reuses both and narrows its run
        to names of its own not yet run. An unfinished run is returned as it is
        and nothing of it is kept.

        Args:
            test_files: The linked test files.
            linked_functions: The linked test function names.

        Returns:
            ``{nodeid: outcome}``, or the unfinished run's own answer.
        """
        from done_proof import _run_pytest_and_parse  # noqa: PLC0415

        linked = set(linked_functions)
        opted_in = any(name.endswith("_MANUAL") for name in linked)
        files = sorted(set(test_files), key=str)
        pending = [
            f
            for f in files
            if self._usable(f, opted_in) is None or self._unsettled(f, linked, opted_in)
        ]
        unplaced: list[tuple[str, dict]] = []
        if pending:
            names = set().union(*(self._unsettled(f, linked, opted_in) for f in pending))
            # A default run is always of whole files, as the plain proof runs them.
            narrowed = opted_in and bool(names)
            selection = _selection_args(tuple(names) if narrowed else (), opted_in=opted_in)
            outcomes = _run_pytest_and_parse(pending, linked_functions, selection)
            if not outcomes or _PYTEST_RUN_INCOMPLETE_SENTINEL in outcomes:
                return outcomes
            split = _split_by_file(outcomes, pending, _resolve_pytest_run_cwd(pending))
            if split is None:
                print("WARNING: proof_run: results not kept, a test's file is unclear", file=sys.stderr)
                unplaced = [(str(pending[0]), outcomes)]
            else:
                self._keep(split, names if narrowed else None, opted_in)
        usable = [(str(f), self._usable(f, opted_in)) for f in files]
        return _qualified([(f, held) for f, held in usable if held is not None] + unplaced)

    def run_vitest(self, test_files: list[Path], *, project_dir: Path) -> dict[str, str]:
        """Run the vitest files that have no finished result yet in this run.

        A file vitest reported nothing for (timeout, crash) is not kept; a missing
        runner raises and keeps nothing.

        Args:
            test_files: The linked TypeScript test files.
            project_dir: The vitest project directory.

        Returns:
            ``{file: PASSED | FAILED}``.
        """
        from done_proof import run_vitest_and_parse  # noqa: PLC0415

        pending = [f for f in test_files if str(f) not in self._vitest]
        results = run_vitest_and_parse(pending, project_dir=project_dir) if pending else {}
        unfinished: set[str] = getattr(results, "unfinished", set())
        self._vitest.update((f, o) for f, o in results.items() if f not in unfinished)
        return {str(f): self._vitest.get(str(f), "FAILED") for f in test_files}


# DECISION HISTORY
# ================================================================================
# - 2026-12-24 16:00 [python-coder]: Created ProofRun; pytest results are kept per file, so a sibling tag in an already run file starts nothing again (ACD-600c-2-i). (#TICKETLESS reason=acd-600c-2-ac-driven-no-ticket-file)
# - 2026-12-24 18:00 [python-coder]: Review fixes: results per file and function from one pytest run per request, covered ids by the commit hook's rule, finished vitest failures kept. (#TICKETLESS reason=acd-600c-2-review-fix)
# - 2026-12-24 20:00 [python-coder]: Undecodable records keep their text and family; runs are narrowed to names of the request only, and kept results claim no more than what ran. (#TICKETLESS reason=acd-600c-2-second-review-fix)
# - 2026-12-24 22:00 [python-coder]: Default and manual-opted-in results are kept apart, and held record text has LF line ends. (#TICKETLESS reason=acd-600c-2-third-review-fix)
# - 2026-12-24 23:00 [python-coder]: Holds why a record was unreadable; an undecodable record no longer makes status_map raise (ACD-600c-5-i). (#TICKETLESS reason=acd-600c-5-ac-driven-no-ticket-file)
