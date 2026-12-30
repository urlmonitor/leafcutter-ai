"""
MODULE: _done_proof_phase_helpers
GOAL: Sibling extraction of done_proof.py's already-decomposed private
    orchestration helpers, so done_proof.py itself fits back under the
    repository's file-size ratchet.
BUSINESS CONTEXT: BP-100n-4-ii. A previous pass (see done_proof.py's own
    DECISION HISTORY, 2026-09-14) reduced verify_done_eligible() and
    run_vitest_and_parse() to low-complexity orchestration bodies by
    extracting their branches into small, independently testable private
    helpers -- but decomposing IN PLACE added ~131 counted lines of new
    signatures and docstrings to a file that was already over its 1347-line
    ratchet baseline (scripts/commit_guardian/check_file_size.py), which
    refuses any further growth of an already-oversized file. This module
    moves those already-extracted helpers to a sibling file rather than
    undoing the complexity fix: a PURE relocation, not a rewrite. Every
    verdict, message string, and exit code is unchanged from the inline code
    these helpers replaced before BP-100n-4's first pass.
ARCHITECTURE: Two independent helper groups, moved verbatim from
    done_proof.py:

    JS runner seam internals (used by ``done_proof.run_vitest_and_parse``,
    which stays in done_proof.py as public API):
        _build_abs_path_map, _ensure_vitest_binary, _build_vitest_command,
        _execute_vitest, _parse_vitest_stdout, _build_raw_results_from_json

    ``verify_done_eligible`` orchestration layer (used by
    ``done_proof.verify_done_eligible``, which stays in done_proof.py as
    public API):
        _split_linked_tests_by_language, _handle_no_direct_tests,
        _maybe_reachability_verdict, _run_python_test_phase,
        _run_ts_test_phase, _classify_ts_outcomes, _build_failure_reason

    CIRCULAR-IMPORT NOTE: done_proof.py imports this module's helpers at
    TOP LEVEL (its two call sites -- run_vitest_and_parse and
    verify_done_eligible -- need them). This module's own helpers call BACK
    into done_proof.py for the classification/IO primitives that stayed
    behind (JsRunnerUnavailable, run_vitest_and_parse, _discover_project_dir,
    _run_pytest_and_parse, _pytest_incomplete_run_reason, _classify_outcomes,
    _has_resolvable_child, _verify_composite_eligible,
    _check_reachability_for_linked_tests, _describe_non_passing). A
    top-level ``from done_proof import ...`` on THIS side would deadlock the
    import: done_proof imports this module before it finishes its own
    definitions, so this module would then be importing a done_proof that
    has not finished loading yet. Each function below instead does its
    ``from done_proof import ...`` LOCALLY, inside its own body -- the same
    lazy-import seam done_proof.py's own module docstring already documents
    for test_enforcement.py's reverse dependency on done_proof. By the time
    any of these functions actually RUNS, done_proof has finished loading
    (both modules are only ever driven through done_proof.verify_done_eligible
    / done_proof.run_vitest_and_parse, never through a bare call into this
    module at import time), so the local import always succeeds regardless
    of which of the two modules a caller happens to import first.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

import yaml

if TYPE_CHECKING:
    from _proof_run import ProofRun

# ---------------------------------------------------------------------------
# AC-store status map + shared BO-2500a-1-ii predicate (BP-100n-4-ii-ii
# relocation from done_proof.py -- pure move, no behaviour change; see
# done_proof.py's own module docstring, "Second relocation" paragraph, for
# why a SECOND relocation out of that file was needed). Neither function
# needs a symbol back from done_proof.py, so -- unlike the helper groups
# below -- both are plain top-level definitions here with no local
# function-body import required.
# ---------------------------------------------------------------------------


def _build_ac_status_map(ac_root: Path) -> dict[str, dict]:
    """Walk *ac_root* and return ``{ac_id: {"status": ..., "covered_by": [...]}}``.

    Only YAML files that can be parsed and contain both ``id`` and ``status``
    fields are included.  Unreadable files are logged to stderr and skipped.
    ``covered_by`` is retained (in addition to ``status``) so callers can
    classify an AC as composite (non-empty ``covered_by``) vs leaf (empty or
    absent) without a second store walk — see BO-2500a-6.  A ``covered_by``
    value that is absent, ``null``, or not a list is normalised to ``[]``.
    ``test_required`` and ``test_rationale`` are also retained verbatim
    (BO-2500a-1-ii) so callers can consult :func:`is_covers_tag_waived`
    without a second store walk.

    Args:
        ac_root: Root directory of the AC YAML store.

    Returns:
        Dict mapping AC id strings to a dict with keys ``"id"`` (str),
        ``"status"`` (str), ``"covered_by"`` (list[str]), ``"test_required"``
        (bool | None), ``"test_rationale"`` (str | None), ``"req_status"`` and
        ``"superseded_by"`` (the fields ``ac_retirement.is_retired`` reads, with
        ``id`` and ``status``, ACS-900d-4).  An empty dict is returned when
        *ac_root* does not exist or contains no parseable YAML files.
    """
    status_map: dict[str, dict] = {}
    if not ac_root.exists():
        return status_map
    for yaml_path in sorted(ac_root.rglob("*.yaml")):
        try:
            # Reverted (loader-audit, TQ-600a-11 fix-pass, 2026-10-07): this
            # helper feeds the same done-proof family as
            # check_done_proof.py, which this audit already reverted in
            # full -- see that file's own DECISION HISTORY entry dated
            # 2026-10-07. Keeping this shared helper on the fast loader
            # while its callers are back on yaml.SafeLoader would leave the
            # required Proof-of-done gate partially migrated.
            with open(yaml_path, encoding="utf-8") as fh:
                data = yaml.load(fh, Loader=yaml.SafeLoader)
        except (yaml.YAMLError, OSError) as exc:
            print(
                f"WARNING: done_proof: cannot read {yaml_path}: {exc}",
                file=sys.stderr,
            )
            continue
        entry = _status_entry(data)
        if entry is not None:
            status_map[entry["id"]] = entry
    return status_map


def _status_entry(data: object) -> dict | None:
    """Build one status-map entry from a parsed record.

    Args:
        data: The parsed YAML document.

    Returns:
        The entry, or ``None`` when the record has no ``id`` or no ``status``.
    """
    if not isinstance(data, dict):
        return None
    ac_id = data.get("id")
    status = data.get("status")
    if not ac_id or status is None:
        return None
    covered_by = data.get("covered_by")
    if not isinstance(covered_by, list):
        covered_by = []
    return {
        "id": str(ac_id),  # ACS-900d-4: ac_retirement's self-reference check
        "status": str(status),
        "covered_by": [str(child_id) for child_id in covered_by],
        "test_required": data.get("test_required"),
        "test_rationale": data.get("test_rationale"),
        "req_status": data.get("req_status"),  # KI-ACS-016
        "superseded_by": data.get("superseded_by"),  # KI-ACS-016
    }


def is_reason_present(reason: object) -> bool:
    """Return whether *reason* is a string non-empty after whitespace stripping.

    The ONE reason-present rule (BO-2500a-1-ii, BO-2500a-8-i): the done gate's
    waiver and the commit-time record check both call it, so they cannot drift.
    Absent, ``None``, non-string and whitespace-only values are not a reason.
    """
    return isinstance(reason, str) and bool(reason.strip())


def is_covers_tag_waived(ac_info: dict | None) -> bool:
    """Return whether *ac_info* waives the ``# covers:`` tag mandate (BO-2500a-1-ii).

    The ONE shared predicate every done-proof layer consults (static pre-commit
    scan, oracle, CI sweeps); hand-written copies are how those layers once
    disagreed. The waiver applies iff BOTH: ``test_required`` is exactly
    ``False`` (an absent or ``True`` value is always enforced), AND
    ``test_rationale`` passes :func:`is_reason_present` (the waiver cannot be
    taken by omitting the reason).

    Args:
        ac_info: A mapping carrying ``test_required`` and ``test_rationale``
            keys (a parsed AC mapping or a status-map entry); ``None`` never waives.

    Returns:
        ``True`` iff both halves of the conjunction hold.
    """
    if not ac_info:
        return False
    if ac_info.get("test_required") is not False:
        return False
    return is_reason_present(ac_info.get("test_rationale"))


_PYTEST_ROOTDIR_TOML_MARKERS: tuple[tuple[str, tuple[str, ...]], ...] = (("pyproject.toml", ("[tool.pytest.ini_options]", "[tool.pytest]")), ("tox.ini", ("[pytest]",)), ("setup.cfg", ("[tool:pytest]",)))


def _pytest_ini_section_present(path: Path, sections: tuple[str, ...]) -> bool:
    """Return whether *path* exists and has one of *sections* as a header line.

    Backs :func:`_directory_declares_pytest_rootdir`'s handling of
    ``pyproject.toml``/``tox.ini``/``setup.cfg`` -- pytest only treats those
    three files as its own config source when they carry the specific
    section/table header it reads from that file kind, so an unrelated
    ``pyproject.toml`` with no pytest section must not falsely anchor the
    walk. ``setup.cfg`` in particular is read ONLY via a literal
    ``[tool:pytest]`` header -- pytest's own ``findpaths.py`` explicitly
    rejects a bare ``[pytest]`` section there (issue #3086) -- and
    ``pyproject.toml`` accepts either ``[tool.pytest.ini_options]`` (ini
    mode) or ``[tool.pytest]`` (native-TOML mode, pytest 9+), hence
    *sections* being a tuple of acceptable alternatives rather than one
    fixed string.

    Matching is by WHOLE LINE, not by an arbitrary substring search: a
    header is only recognised when it appears, optionally surrounded by
    horizontal whitespace, as an entire line of its own. This is what
    correctly rejects ``[tool:pytest]``'s text against a caller mistakenly
    asking for a bare ``[pytest]`` -- a naive substring search would also
    reject that particular pair, but would wrongly ACCEPT a header string
    that merely appears inside a comment, a quoted value, or as a longer
    table name's prefix (e.g. ``[tool.pytest]`` is not a line-match against
    a genuine ``[tool.pytest.ini_options]`` table, even though the shorter
    string is a character-prefix of the longer one).

    Args:
        path: Candidate ini/toml file to inspect (need not exist).
        sections: One or more literal section/table header lines pytest
            itself reads from this file kind (e.g.
            ``("[tool.pytest.ini_options]", "[tool.pytest]")``).

    Returns:
        ``True`` iff *path* is a file with at least one of *sections*
        present as a whole, whitespace-trimmed line. A missing file, or one
        that cannot be read, returns ``False`` (a read failure is logged to
        stderr, never raised).
    """
    if not path.is_file():
        return False
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"WARNING: done_proof: cannot read {path}: {exc}", file=sys.stderr)
        return False
    return any(
        re.search(rf"^[ \t]*{re.escape(section)}[ \t]*$", text, re.MULTILINE)
        for section in sections
    )


def _directory_declares_pytest_rootdir(directory: Path) -> bool:
    """Return whether *directory* is one of pytest's own rootdir-ini directories.

    Mirrors (reasonably) pytest's own config-file discovery precedence:
    ``pytest.ini`` always counts on sight -- pytest never inspects its
    contents before treating it as the config source; ``pyproject.toml``,
    ``tox.ini``, and ``setup.cfg`` count only via
    :func:`_pytest_ini_section_present`, per that function's docstring.

    Args:
        directory: Candidate directory to test.

    Returns:
        ``True`` iff *directory* contains one of pytest's rootdir ini files
        with whatever section that file kind requires.
    """
    if (directory / "pytest.ini").is_file():
        return True
    return any(
        _pytest_ini_section_present(directory / name, sections)
        for name, sections in _PYTEST_ROOTDIR_TOML_MARKERS
    )


def _resolve_pytest_run_cwd(test_files: list[Path]) -> str | None:
    """Return the ``cwd=`` for :func:`done_proof._run_pytest_and_parse`'s subprocess.

    Defined here rather than in done_proof.py itself (BO-2900a-3) purely to
    stay under that file's own file-size ratchet -- a plain, standalone move
    like the ``_build_ac_status_map``/``is_covers_tag_waived`` pair above,
    needing no symbol back from done_proof.py.

    Starts from *test_files*' own common ancestor directory instead of
    leaving ``cwd`` unset. Left unset, the child inherits the CALLING
    process's cwd, and pytest's rootdir/config discovery in the child then
    walks upward from the common ancestor of THAT cwd and *test_files* --
    when the two share only a distant ancestor (e.g. a fixture rooted under
    the OS temp directory while the caller runs from a project checkout,
    sharing only a user's home directory), that walk crosses directories
    wholly unrelated to *test_files* and can fail collection outright with a
    spurious ``FileNotFoundError`` sourced from unrelated, transiently
    changing directory content -- never a fault in *test_files* themselves.

    BO-2900a-3 (this rework round, CI regression PR #925): the common
    ancestor alone is not always the right answer either. When this repo's
    own ``pytest.ini`` lives several directories ABOVE the common ancestor
    (e.g. ``pytest.ini`` at the repo root, addopts naming a plugin that
    lives beside it, while the linked test file lives under
    ``unit_tests/ac_store``), anchoring the subprocess's cwd to the common
    ancestor makes that ``-p <plugin>`` addopts entry unimportable --
    ``python -m pytest`` only puts the subprocess's OWN cwd on
    ``sys.path``, not the ini file's directory. So this now walks UPWARD
    from the common ancestor, through every parent directory in turn, and
    returns the first one :func:`_directory_declares_pytest_rootdir` accepts
    -- the same directory pytest's own rootdir search would settle on. Only
    when no ancestor declares itself a pytest rootdir at all does this fall
    back to the plain common ancestor, preserving the original OS-temp-dir
    fixture motivation above verbatim.

    Args:
        test_files: Absolute paths to Python test files about to be handed
            to the pytest subprocess.

    Returns:
        The string form of the nearest ancestor (starting from, and
        including, the common ancestor directory of every *test_files*
        entry's parent) that declares itself a pytest rootdir per
        :func:`_directory_declares_pytest_rootdir`; the plain common
        ancestor itself when no such ancestor is found; or ``None`` when
        *test_files* is empty or the entries share no common filesystem
        ancestor (e.g. different Windows drives) -- ``None`` restores
        ``subprocess.run``'s default of inheriting the caller's own cwd.
    """
    if not test_files:
        return None
    try:
        common_ancestor = Path(
            os.path.commonpath([str(f.resolve().parent) for f in test_files])
        )
    except ValueError:
        return None
    for candidate in (common_ancestor, *common_ancestor.parents):
        if _directory_declares_pytest_rootdir(candidate):
            return str(candidate)
    return str(common_ancestor)


# ---------------------------------------------------------------------------
# JS runner seam internals (BP-100n-4-ii relocation from done_proof.py --
# pure move, no behaviour change; see done_proof.py's own DECISION HISTORY,
# 2026-09-14, for the original extraction that produced these helpers)
# ---------------------------------------------------------------------------


def _build_abs_path_map(test_files: list[Path]) -> dict[str, str]:
    """Map each caller-supplied test file path to its resolved absolute form.

    BP-100n-4 extraction from :func:`done_proof.run_vitest_and_parse` (pure
    refactor — no behaviour change). The returned dict is keyed by the
    ORIGINAL spelling so callers can look results up by the same path object
    they passed in, regardless of the subprocess's ``cwd``.

    Args:
        test_files: Test file paths as supplied by the caller (may be
            relative or absolute).

    Returns:
        Dict mapping ``str(f)`` (original spelling) to ``str(Path(f).resolve())``.
    """
    return {str(f): str(Path(f).resolve()) for f in test_files}


def nearest_in_repository(start: Path, relative: str) -> Path | None:
    """The file *relative* in *start* or its nearest parent folder, never above the repository.

    node finds an installed package this way, so one ``node_modules`` at the root of the
    repository serves every package in it. Without a repository only *start* is looked at.
    """
    folders = [start, *start.parents]
    top = next((i for i, folder in enumerate(folders) if (folder / ".git").exists()), 0)
    return next((f / relative for f in folders[: top + 1] if (f / relative).is_file()), None)


def _vitest_script(project: Path) -> Path:
    """The ``.bin/vitest`` that serves *project*; its own (missing) one when there is none."""
    return nearest_in_repository(project, "node_modules/.bin/vitest") or project / "node_modules/.bin/vitest"


def _ensure_vitest_binary(vitest_bin: Path) -> None:
    """Raise when *vitest_bin* does not exist on disk.

    BP-100n-4 extraction from :func:`done_proof.run_vitest_and_parse` (pure
    refactor — no behaviour change).

    Args:
        vitest_bin: Expected path to the vitest executable under
            ``<project_dir>/node_modules/.bin/vitest``.

    Raises:
        JsRunnerUnavailable: When *vitest_bin* is not a file.
    """
    from done_proof import JsRunnerUnavailable

    if not vitest_bin.exists():
        raise JsRunnerUnavailable(
            f"vitest binary not found: {vitest_bin}; ensure node_modules is installed"
        )


def _build_vitest_command(
    vitest_bin: Path, abs_by_original: dict[str, str], test_files: list[Path]
) -> list[str]:
    """Build the vitest CLI invocation for *test_files*.

    node runs the package's own entry file: Windows cannot start the shell script in ``.bin``,
    and a ``.cmd`` file would change special characters (BO-2500e-7).

    Args:
        vitest_bin: ``node_modules/.bin/vitest``, started itself when there is no entry file.
        abs_by_original: ``{original-spelling: absolute-spelling}`` map from
            :func:`_build_abs_path_map`, used so every file argument is
            absolute regardless of the subprocess's ``cwd``.
        test_files: The caller's test file paths, in their original order
            and spelling.

    Returns:
        The argv list to pass to ``subprocess.run``.
    """
    # yarn keeps the script beside the package and vitest itself at the root of the repository
    entry = nearest_in_repository(vitest_bin.parents[2], "node_modules/vitest/vitest.mjs")
    cmd = [*(["node", str(entry)] if entry else [str(vitest_bin)]), "run", "--reporter=json"]
    cmd.extend(abs_by_original[str(f)] for f in test_files)
    return cmd


def _execute_vitest(
    cmd: list[str], cwd: Path, timeout: float = 120, start: Callable | None = None
) -> subprocess.CompletedProcess | None:
    """Launch the vitest subprocess and return its completed run, read as UTF-8.

    Args:
        cmd: The argv list from :func:`_build_vitest_command`.
        cwd: Directory to run the subprocess in.
        timeout: Time limit of the run in seconds.
        start: Stand-in for ``subprocess.run`` that starts the process.

    Returns:
        The completed subprocess, or ``None`` when the run exceeded its
        timeout (a genuine timeout is reported by the caller as a
        fail-closed result, not raised).

    Raises:
        JsRunnerUnavailable: When node or the vitest binary is missing
            (``FileNotFoundError``) or the subprocess raises ``OSError`` at
            launch time.  A run that starts but reports failures is NOT this
            exception — that is a normal ``"FAILED"`` result.
    """
    from done_proof import JsRunnerUnavailable

    try:
        return (start or subprocess.run)(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            cwd=str(cwd),
        )
    except FileNotFoundError as exc:
        raise JsRunnerUnavailable(f"{cmd[0]} not invokable (FileNotFoundError): {exc}") from exc
    except OSError as exc:
        raise JsRunnerUnavailable(f"vitest OS error on launch: {exc}") from exc
    except subprocess.TimeoutExpired as exc:
        print(
            f"WARNING: done_proof: vitest timed out after {timeout:g} s: {exc}",
            file=sys.stderr,
        )
        return None


def _parse_vitest_stdout(stdout: str) -> dict | None:
    """Parse vitest's JSON reporter stdout.

    BP-100n-4 extraction from :func:`done_proof.run_vitest_and_parse` (pure
    refactor — no behaviour change).

    Args:
        stdout: Raw stdout captured from the vitest subprocess.

    Returns:
        The parsed JSON object, or ``None`` when *stdout* is not valid JSON
        (logged to stderr as a warning; the caller reports this as a
        fail-closed result, not an exception).
    """
    try:
        return json.loads(stdout)
    except json.JSONDecodeError as exc:
        print(
            f"WARNING: done_proof: vitest JSON parse error: {exc}",
            file=sys.stderr,
        )
        return None


def _build_raw_results_from_json(data: dict) -> dict[str, str]:
    """Build an absolute-path → outcome map from vitest's parsed JSON output.

    BP-100n-4 extraction from :func:`done_proof.run_vitest_and_parse` (pure
    refactor). Vitest/Jest JSON reporter uses ``testFilePath`` or ``name`` for the
    file path, ``status`` for the per-suite outcome (``"passed"`` | ``"failed"``)
    and ``assertionResults`` for the status of each test.

    Args:
        data: The JSON object parsed by :func:`_parse_vitest_stdout`.

    Returns:
        Dict mapping resolved absolute file path strings to ``"PASSED"`` or
        ``"FAILED"``.  A file-level status other than ``"passed"`` is mapped
        to ``"FAILED"`` (fail-closed), and so is a file with a test that did not
        run; an entry with no discoverable file path is skipped entirely.
    """
    raw_results: dict[str, str] = {}
    for item in data.get("testResults", []):
        file_path = item.get("testFilePath") or item.get("file") or item.get("name") or ""
        if not file_path:
            continue
        status = str(item.get("status", "failed")).lower()
        # Vitest calls a file passed although tests in it were skipped or are still to do.
        idle = [f"{test.get('fullName') or test.get('title')} ({test['status']})"
                for test in item.get("assertionResults") or []
                if str(test.get("status")).lower() in ("skipped", "pending", "todo", "disabled")]
        if idle:
            print(f"WARNING: done_proof: {file_path} is no proof, tests did not run: "
                  f"{', '.join(idle)}", file=sys.stderr)
        # Vitest reports absolute paths; normalise so lookups match the absolute
        # forms computed above regardless of how the caller spelled them.
        raw_results[str(Path(file_path).resolve())] = (
            "PASSED" if status == "passed" and not idle else "FAILED"
        )
    return raw_results


class VitestOutcomes(dict):
    """A ``{file: PASSED | FAILED}`` dict that also says which files never reported.

    Equality, iteration and ``.get`` behave as for a plain dict.

    Attributes:
        unfinished: Files reading FAILED only because vitest reported nothing for
            them (timeout, crash, unreadable output).
    """

    def __init__(self, abs_by_original: dict[str, str], raw_results: dict[str, str]) -> None:
        """Key *raw_results* by the caller's spelling, failing closed on absence.

        Args:
            abs_by_original: ``{caller's path spelling: absolute path}``.
            raw_results: ``{absolute path: outcome}`` as vitest reported it.
        """
        super().__init__(
            (original, raw_results.get(absolute, "FAILED"))
            for original, absolute in abs_by_original.items()
        )
        self.unfinished = {o for o, a in abs_by_original.items() if a not in raw_results}


# ---------------------------------------------------------------------------
# verify_done_eligible orchestration layer (BP-100n-4-ii relocation from
# done_proof.py -- pure move, no behaviour change)
# ---------------------------------------------------------------------------


def _split_linked_tests_by_language(
    linked_tests: list[dict],
) -> tuple[list[dict], list[dict]]:
    """Split covers-linked test tag dicts into Python and TypeScript/TSX subsets.

    Args:
        linked_tests: Tag dicts for the queried AC id from
            :func:`done_proof._collect_linked_tests`.

    Returns:
        ``(py_linked, ts_linked)`` — the subset with a ``.py`` file suffix,
        and the subset with a ``.ts``/``.tsx`` file suffix, respectively.
    """
    py_linked = [t for t in linked_tests if Path(t["file"]).suffix == ".py"]
    ts_linked = [
        t for t in linked_tests if Path(t["file"]).suffix in (".ts", ".tsx")
    ]
    return py_linked, ts_linked


def _handle_no_direct_tests(
    ac_id: str,
    *,
    ac_status_map: dict[str, dict],
    all_tags: list[dict],
    dangling_tags: list[dict],
    proof_run: ProofRun | None = None,
) -> dict:
    """Return the verdict for an AC with zero direct covers-tagged tests.

    BO-2500a-6: an AC with no direct linked test is classified as a
    COMPOSITE (deriving its proof from its children — see
    :func:`done_proof._verify_composite_eligible`) when its own
    ``covered_by`` field resolves to at least one real AC record.

    Otherwise it is a LEAF. A leaf is exempt from the covers-tag mandate
    (BO-2500a-1-ii) when :func:`done_proof.is_covers_tag_waived` accepts its
    ``test_required``/``test_rationale`` pair — the same shared predicate the
    static pre-commit scan and the CI sweeps consult, so this oracle can
    never disagree with them. A leaf that is not waived is refused with the
    original "no linked test found" message, unchanged.

    Args:
        ac_id: The AC identifier string being evaluated.
        ac_status_map: Mapping ``{ac_id: {"status": ..., "covered_by": [...],
            "test_required": ..., "test_rationale": ...}}`` from the AC store.
        all_tags: All covers tag dicts produced by the scanner.
        dangling_tags: Dangling-tag entries computed once by the caller.

    Returns:
        A verdict dict with the same shape as
        :func:`done_proof.verify_done_eligible`.
    """
    # is_covers_tag_waived is a same-module sibling (BP-100n-4-ii-ii) — no
    # import needed, unlike the two done_proof.py symbols below.
    from done_proof import _has_resolvable_child, _verify_composite_eligible

    ac_info = ac_status_map.get(ac_id)
    covered_by = ac_info.get("covered_by", []) if ac_info else []
    if _has_resolvable_child(covered_by, ac_status_map):
        return _verify_composite_eligible(
            ac_id,
            covered_by,
            ac_status_map=ac_status_map,
            all_tags=all_tags,
            dangling_tags=dangling_tags,
            proof_run=proof_run,
        )
    if is_covers_tag_waived(ac_info):
        return {
            "eligible": True,
            "reason": "",
            "passing_tests": [],
            "failing_tests": [],
            "dangling_tags": dangling_tags,
        }
    return {
        "eligible": False,
        "reason": f"no linked test found for {ac_id}",
        "passing_tests": [],
        "failing_tests": [],
        "dangling_tags": dangling_tags,
    }


def _maybe_reachability_verdict(
    reachability_spec: dict | None,
    py_linked: list[dict],
    dangling_tags: list[dict],
) -> dict | None:
    """Return an early ineligible verdict when the reachability gate refuses.

    BO-2900a-1-i: reachability is an ADDITIONAL condition layered on top of
    the pre-existing pass/fail gate below, evaluated first so a proof that
    never reached the target is refused without depending on whatever the
    separate pytest subprocess run happens to report. A no-op
    *reachability_spec* (``None``), or an AC with no Python linked tests,
    makes this function a no-op.

    Args:
        reachability_spec: Optional ``{"target": str, "entry_point": str}``,
            as accepted by :func:`done_proof.verify_done_eligible`.
        py_linked: The AC's Python covers-tagged linked tests.
        dangling_tags: Dangling-tag entries computed once by the caller,
            attached to the returned verdict when one is produced.

    Returns:
        The ineligible verdict dict when the reachability gate refuses at
        least one linked test; ``None`` when the gate does not apply, or
        every linked test reached the target through the entry point.
    """
    from done_proof import _check_reachability_for_linked_tests

    if reachability_spec is None or not py_linked:
        return None
    reachability_verdict = _check_reachability_for_linked_tests(
        py_linked, reachability_spec
    )
    if reachability_verdict is not None:
        reachability_verdict["dangling_tags"] = dangling_tags
    return reachability_verdict


def _selection_args(names: tuple[str, ...], *, opted_in: bool) -> list[str]:
    """Return the pytest argv that narrows a run to *names*.

    Args:
        names: Function names to select; none means no narrowing.
        opted_in: Admit ``manual`` tests too (a later ``-m`` wins over addopts).

    Returns:
        Extra pytest argv entries, or ``[]`` when *names* is empty.
    """
    if not names:
        return []
    marker = ["-m", "manual or not manual"] if opted_in else []
    return [*marker, "-k", " or ".join(sorted(set(names)))]


def _manual_opt_in_args(linked_functions: tuple[str, ...]) -> list[str]:
    """Return the pytest selection args that opt an AC's linked ``_MANUAL`` tests in.

    KI-ACS-20261013 / ticket 19: a repo's pytest.ini may deselect every
    ``*_MANUAL`` test by default (``-m "not manual"`` in addopts, the
    ``pytest_manual_deselect`` plugin, TQ-600a-13). Run with that default,
    a linked ``_MANUAL`` test never reports and is refused as "not run".
    When any linked function is ``_MANUAL``, this returns a later ``-m``
    (the last ``-m`` wins over addopts) that admits manual tests, plus a
    ``-k`` naming exactly the linked functions, so only the AC's linked
    node ids run -- an unlinked manual sibling in the same file stays out.
    A linked manual test that fails or skips still reports that outcome.
    With no ``_MANUAL`` link the selection is untouched (empty list).

    Args:
        linked_functions: Bare function names of the AC's linked Python tests.

    Returns:
        Extra pytest argv entries, or ``[]`` when no linked test is manual.
    """
    if not any(name.endswith("_MANUAL") for name in linked_functions):
        return []
    return _selection_args(linked_functions, opted_in=True)


def _run_python_test_phase(
    ac_id: str, py_linked: list[dict], proof_run: ProofRun | None = None
) -> tuple[list[str], list[str], dict[str, str], str | None]:
    """Run pytest on the AC's linked Python tests and classify outcomes.

    Args:
        ac_id: The AC identifier being evaluated (folded into the timeout
            reason string, when one occurs).
        py_linked: The AC's Python covers-tagged linked tests. An empty list
            is a legal no-op (the AC may link only TypeScript/TSX tests).

    Returns:
        ``(passing, failing, pytest_results, incomplete_reason)``. When
        *py_linked* is empty, all four are empty/``None``. When the pytest
        subprocess did not run to completion — it exceeded its budget, or
        was killed by the machine, or ended for any other reason before
        every linked test reported — ``passing``/``failing`` are empty and
        ``incomplete_reason`` says the run did not finish, per
        :func:`done_proof._pytest_incomplete_run_reason`. The caller MUST
        check ``incomplete_reason`` before trusting ``passing``/``failing``:
        without it, tests that never reported read as tests that did not
        pass (BO-2500a-7).
    """
    from done_proof import (
        _classify_outcomes,
        _pytest_incomplete_run_reason,
        _run_pytest_and_parse,
    )

    if not py_linked:
        return [], [], {}, None
    py_files = list({t["file"] for t in py_linked})
    run_tests = _run_pytest_and_parse if proof_run is None else proof_run.run_tests
    pytest_results = run_tests(py_files, tuple(t["function"] for t in py_linked))
    incomplete_reason = _pytest_incomplete_run_reason(ac_id, pytest_results)
    if incomplete_reason is not None:
        return [], [], pytest_results, incomplete_reason
    py_passing, py_failing = _classify_outcomes(py_linked, pytest_results)
    return py_passing, py_failing, pytest_results, None


def _classify_ts_outcomes(
    ts_linked: list[dict], vitest_results: dict[str, str]
) -> tuple[list[str], list[str]]:
    """Split TS/TSX linked tests into passing and non-passing file-path lists.

    Args:
        ts_linked: The AC's TypeScript/TSX covers-tagged linked tests.
        vitest_results: ``{<abs-path-str>: "PASSED" | "FAILED"}`` from
            :func:`done_proof.run_vitest_and_parse`.

    Returns:
        ``(ts_passing, ts_failing)`` — file path strings, deduplicated by
        file (a file linked more than once is classified once).
    """
    ts_passing: list[str] = []
    ts_failing: list[str] = []
    seen_ts_files: set[str] = set()
    for t in ts_linked:
        f_str = str(t["file"])
        if f_str in seen_ts_files:
            continue
        seen_ts_files.add(f_str)
        outcome = vitest_results.get(f_str, "FAILED")
        if outcome == "PASSED":
            ts_passing.append(f_str)
        else:
            ts_failing.append(f_str)
    return ts_passing, ts_failing


def _run_ts_test_phase(ts_linked: list[dict], proof_run: ProofRun | None = None) -> tuple[list[str], list[str]]:
    """Run vitest on the AC's linked TS/TSX tests, once per web project, and classify outcomes.

    Only invoked when >= 1 linked ``.ts``/``.tsx`` test exists (BO-2500e-2 /
    BO-2500e-4-i) — an empty *ts_linked* is a no-op that never calls
    :func:`done_proof.run_vitest_and_parse`.

    Args:
        ts_linked: The AC's TypeScript/TSX covers-tagged linked tests.

    Returns:
        ``(ts_passing, ts_failing)`` file path strings.

    Raises:
        JsRunnerUnavailable: Propagated unchanged from
            :func:`done_proof.run_vitest_and_parse` when the vitest binary
            is missing or cannot be launched — the caller decides how to
            report it.
    """
    from done_proof import _discover_project_dir, run_vitest_and_parse

    if not ts_linked:
        return [], []
    by_project: dict[Path, list[Path]] = {}
    for file in dict.fromkeys(t["file"] for t in ts_linked):
        by_project.setdefault(_discover_project_dir([file]), []).append(file)
    run_tests = run_vitest_and_parse if proof_run is None else proof_run.run_vitest
    vitest_results: dict[str, str] = {}
    for project_dir, files in by_project.items():
        vitest_results.update(run_tests(files, project_dir=project_dir))
    return _classify_ts_outcomes(ts_linked, vitest_results)


def _build_failure_reason(
    ac_id: str,
    py_failing: list[str],
    ts_failing: list[str],
    pytest_results: dict[str, str],
) -> str:
    """Build the combined operator-facing reason string for a failing verdict.

    The three refusal causes call for different operator actions — fix the
    code, un-skip the test, write a test — so each Python failing nodeid is
    named individually via :func:`done_proof._describe_non_passing`
    (ACS-200f-1); TS/TSX failures are named together as a single clause.

    Args:
        ac_id: The AC identifier being evaluated (folded into the TS clause).
        py_failing: Non-passing Python nodeids/paths from
            :func:`done_proof._classify_outcomes`.
        ts_failing: Non-passing TypeScript/TSX file paths from
            :func:`_classify_ts_outcomes`.
        pytest_results: ``{nodeid: outcome}`` from
            :func:`done_proof._run_pytest_and_parse`, used to look up each
            Python failure's real outcome.

    Returns:
        A ``"; "``-joined reason string combining the Python and TS/TSX
        failure clauses, in that order.
    """
    from done_proof import _describe_non_passing

    reason_parts: list[str] = []
    if py_failing:
        for nid in py_failing:
            reason_parts.append(_describe_non_passing(nid, pytest_results))
    if ts_failing:
        ts_names = ", ".join(ts_failing)
        reason_parts.append(f"JS test(s) failed for {ac_id}: {ts_names}")
    return "; ".join(reason_parts)


# DECISION HISTORY
# ================================================================================
# - 2026-09-14 [python-coder/BP-100n-4-ii]: Created this sibling module by
#   relocating 13 private helpers straight out of done_proof.py -- no logic,
#   message text, or verdict shape changed. The relocation was needed
#   because decomposing verify_done_eligible() and run_vitest_and_parse()
#   IN PLACE (done_proof.py's own 2026-09-14 DECISION HISTORY entry) added
#   ~131 counted lines of new signatures/docstrings to a file that was
#   already over its 1347-line ratchet baseline
#   (scripts/commit_guardian/check_file_size.py refuses any further growth
#   of an already-oversized file). See done_proof.py's own DECISION HISTORY
#   addendum for the corresponding note. Each helper here that needs a
#   done_proof.py symbol imports it LOCALLY (inside the function body)
#   rather than at this module's top level, because done_proof.py imports
#   THIS module's helpers at its own top level -- a top-level
#   `from done_proof import ...` here would deadlock that import (see this
#   module's own ARCHITECTURE section). Added to build_ac_store's deploy_map
#   in scripts/build_phases.py in the same change, so the deployed
#   check_done_proof hook (which imports done_proof, which imports this
#   module) does not crash with ModuleNotFoundError -- the same class of gap
#   done_proof.py's own module docstring already documents for itself.
#   (#BP-100n-4)
# - 2026-09-25 [python-coder]: Added _resolve_pytest_run_cwd() here (not in
#   done_proof.py) purely to stay under THAT file's own ratchet -- see its
#   DECISION HISTORY addendum for the bug this fixes.
#   (#EPIC-AProofThatReachedTheCodeByDirectImport/02, BO-2900a-3)
# - 2026-09-28 00:31 [python-coder/BO-2900a-3 rework]: CI regression on PR #925 (Linux): "pytest run unfinished: 2 file(s), returncode 4" for BO-2900a-1 and BO-2900a-3. Root cause: the 2026-09-25 fix above anchored the pytest subprocess's cwd to *test_files*' own common ancestor unconditionally, but this repo's own pytest.ini (addopts -p scripts.ac_store.pytest_ac_enforcement, several directories ABOVE unit_tests/ac_store) then becomes unimportable from that cwd -- python -m pytest only puts the subprocess's OWN cwd on sys.path, not the ini's directory. Fixed by adding _directory_declares_pytest_rootdir() and _pytest_ini_section_present(): _resolve_pytest_run_cwd now walks UPWARD from the common ancestor through each parent, returning the first one that declares itself a pytest rootdir (pytest.ini on sight; pyproject.toml/tox.ini/setup.cfg only when they carry the section pytest itself reads from that file kind), falling back to the plain common ancestor -- preserving the original OS-temp-dir fixture motivation -- only when no ancestor qualifies. Single call site confirmed unchanged (done_proof._run_pytest_and_parse); return contract (str | None) unchanged, so no consumer updates needed. (#EPIC-AProofThatReachedTheCodeByDirectImport/02, BO-2900a-3)
# - 2026-09-28 01:05 [python-coder/BO-2900a-3 rework 2]: pr-reviewer (00:57 blocker) verified against pytest 9.1.1's own _pytest/config/findpaths.py::load_config_dict_from_file that _PYTEST_ROOTDIR_TOML_MARKERS paired ("setup.cfg", "[pytest]") -- but real pytest reads setup.cfg ONLY via a "[tool:pytest]" section (a bare "[pytest]" section there is an explicit, rejected error, issue #3086); the wrong pairing silently never recognised a genuine setup.cfg rootdir, reintroducing the exact PR #925 addopts-plugin failure for any consumer repo configured via setup.cfg. Fixed the pairing to ("setup.cfg", ("[tool:pytest]",)); also added the pytest-9-supported "[tool.pytest]" native-TOML table as a second accepted pyproject.toml header alongside the existing "[tool.pytest.ini_options]", per findpaths.py's own toml_config/ini_config branch. Additionally hardened _pytest_ini_section_present from a plain substring search to a whole-line regex match (each candidate header must appear as its own line, optionally whitespace-padded) so a header string can never be satisfied by a comment, quoted value, or another header's character-prefix. test-writer (01:01) added test_setup_cfg_addopts_plugin_is_unimportable_because_the_rootdir_marker_checks_the_wrong_section_name (RED before this fix, GREEN after) plus a pyproject.toml "[tool.pytest.ini_options]" guard test; both, plus every pre-existing test in this file, verified green after this change. Single call site unchanged. (#EPIC-AProofThatReachedTheCodeByDirectImport/02, BO-2900a-3)
# - 2026-10-21 [python-coder/ticket 19]: Added _manual_opt_in_args() (KI-ACS-20261013): done-proof ran an AC's
#   linked tests under the default -m "not manual", so linked _MANUAL tests were refused as "not run". Now
#   -m "manual or not manual" plus -k <linked names> runs only the linked ids. (#EPIC-EveryPieceOfSeparateWorkGetsItsWorkspace/19)
# - 2026-12-25 23:44 [python-coder]: _execute_vitest takes a time limit and a process starter; the defaults are unchanged. (#fast-lane/TQ-500g-1-xxiv)
# - 2026-12-28 22:00 [python-coder]: vitest is started with node on its entry file and read as UTF-8, so it runs on Windows. (#fast-lane/BO-2500e-7)
# - 2026-12-30 [python-coder]: A vitest file with a skipped, pending or todo test is no proof; the output names the test. (#fast-lane/BO-3500e-2)
# - 2026-12-29 02:00 [python-coder]: vitest is also found at the root of the repository, and each web project's tests run in that project. (#fast-lane/BO-2500e-7)
# ================================================================================
# - 2026-12-24 16:00 [python-coder]: ACD-600c-2-i: optional proof_run/resolve so one run reads and runs each thing once; the verdict is still worked out here. (#TICKETLESS reason=acd-600c-2-ac-driven-no-ticket-file)
# - 2026-12-24 18:00 [python-coder]: ACD-600c-2 review fix: Added VitestOutcomes, which tells a finished failure from an unfinished run. (#TICKETLESS reason=acd-600c-2-review-fix)
# - 2026-12-24 20:00 [python-coder]: Added _selection_args, used by _manual_opt_in_args and the run-wide proof. (#TICKETLESS reason=acd-600c-2-second-review-fix)
