"""
MODULE: done_proof
GOAL: Verify that an AC is eligible to be marked done based on covers-tag linkage.
BUSINESS CONTEXT: Part of the BO-2500 mechanical done-proof gate.  An AC may only
    be marked done when at least one test tagged ``# covers:<id>`` (Python) or
    ``// covers:<id>`` (TypeScript/JavaScript) exists in the test tree AND every
    such test passes in the current pytest / vitest run.  This module implements
    ``verify_done_eligible()``, the authoritative eligibility oracle consumed by
    ``mark_ac_done.py`` and the pre-commit hook (BO-2500b-1).
ARCHITECTURE: Subprocess-invoking utility.  Scans the test tree for covers tags
    (both Python ``# covers:`` and TypeScript ``// covers:`` via the shared
    COVERS_TAG_RE seam from test_enforcement), builds an AC info map (status +
    covered_by) from the AC YAML store, runs pytest on linked .py test files and
    vitest on linked .ts/.tsx test files as subprocesses, parses results, and
    returns a structured eligibility verdict.

    Composite vs leaf (BO-2500a-6): an AC's own ``covered_by`` field decides
    its classification — never a hard-coded AC-id allowlist.  A COMPOSITE
    (``covered_by`` non-empty AND containing at least one id that resolves to
    a real AC record in the store) derives its proof from its children
    instead of requiring a direct ``# covers:`` tag of its own; a LEAF
    (empty/absent ``covered_by``, OR a ``covered_by`` whose entries are all
    unresolvable — e.g. legacy pre-child-id entries that hold test-file
    paths, see BO-2500a-6 remediation M-2) is unchanged and still requires
    one.  The composite path is only taken when the AC has NO direct covers
    tag of its own, so an AC that is both a parent and directly tagged (the
    UXP-607..610 shape) still proves itself through its own tests.

    JS runner seam (BO-2500e-2):
        run_vitest_and_parse(test_files, *, project_dir) -> dict[str, str]
        Returns {<abs-path-str>: "PASSED" | "FAILED"} per file.
        Raises JsRunnerUnavailable when vitest cannot be launched.
        In verify_done_eligible this seam is called ONCE (batched) for all
        linked .ts/.tsx files when ≥1 exists; Python-only ACs never invoke it.

    Directory exclusions (BO-2500e):
        Both .py and .ts/.tsx scanning exclude node_modules, .next, dist,
        coverage, .git, __pycache__, and .venv from recursive traversal so
        that a repo-root test_root does not traverse thousands of JS files.

    All external I/O is wrapped per the Error Handling Policy (Rule 1).
    Pure classification helpers carry no try/except (Rule 4).

    Flow (BP-100n-4: verify_done_eligible's body is orchestration-only —
    each phase below is a dedicated helper so the function's own cyclomatic
    complexity stays low; every helper is a pure extraction with no
    behaviour change from the inline code it replaced):
        verify_done_eligible(ac_id, *, ac_root, test_root) -> dict
            └── _build_ac_status_map(ac_root)
            └── _scan_test_root_for_covers_tags(test_root)
            │       └── _scan_single_test_file(py_file)      [.py]
            │       └── _scan_single_ts_file(ts_file)         [.ts/.tsx]
            └── _collect_dangling_tags(all_tags, ac_status_map)
            └── _collect_linked_tests(ac_id, all_tags)
            └── [no direct test] _handle_no_direct_tests(...)
            │       └── _has_resolvable_child(covered_by, ac_status_map)
            │       └── [composite] _verify_composite_eligible(...)
            │               └── _resolve_all_child_ids(covered_by, ac_status_map)
            │               └── _collect_linked_tests(child_id, all_tags)
            │               └── _split_linked_tests_by_language(child_tests)
            │               └── _run_python_test_phase / _run_ts_test_phase
            └── _split_linked_tests_by_language(linked_tests) → py_linked, ts_linked
            └── _maybe_reachability_verdict(reachability_spec, py_linked, ...)
            │       └── _check_reachability_for_linked_tests(...)
            └── [py path] _run_python_test_phase(ac_id, py_linked)
            │       └── _run_pytest_and_parse(py_files)
            │       │       └── _parse_pytest_verbose_output(stdout)
            │       └── _classify_outcomes(py_linked, pytest_results)
            │               └── _find_nodeid_for_test(func, basename, results)
            └── [ts path] _run_ts_test_phase(ts_linked, proof_run)
            │       └── _discover_project_dir(ts_files) → project_dir
            │       └── run_vitest_and_parse(ts_files, project_dir=…)
            │       └── _classify_ts_outcomes(ts_linked, vitest_results)
            └── [failing] _build_failure_reason(ac_id, py_failing, ts_failing, ...)
            │       └── _describe_non_passing(nodeid, pytest_results)
            └── [success] _apply_reachability_gate(
                    _apply_entry_point_reachability_gate(success_verdict, ...), ...)
                    (BO-2900a-1: mechanical auto-detected-main gate, evaluated
                    BEFORE the a-3 no-entry-point-anywhere gate it wraps)
                    └── _detect_module_entry_point(test_file, project_root,
                    │       test_root) -- AST-only, checks test_file itself
                    │       THEN each module it imports (resolved via
                    │       _local_import_module_names/_resolve_candidate_unit,
                    │       the same resolution the a-3 gate uses) -- never
                    │       filename/docstring/if-__main__-text
                    └── _observe_reachability(...) -- execution-derived,
                            never source-text (consumes the same observer
                            _check_reachability_for_linked_tests already uses)

    run_vitest_and_parse's body is likewise orchestration-only (BP-100n-4):
        run_vitest_and_parse(test_files, *, project_dir) -> dict[str, str]
            └── _build_abs_path_map(test_files)
            └── _ensure_vitest_binary(vitest_bin)
            └── _build_vitest_command(vitest_bin, abs_by_original, test_files)
            └── _execute_vitest(cmd, cwd)
            └── _parse_vitest_stdout(stdout)
            └── _build_raw_results_from_json(data)

    BP-1100g-3 — tag-record collection (separate entry point, feeds NO
    eligibility decision):
        collect_test_tag_records(test_root) -> list[dict]
            └── _scan_test_file_for_all_tags(py_file)   [ONE read+scan per file,
            │       └── _build_lineno_to_function_map(lines)   shared with the
            │                                                  covers-only view
            │                                                  _scan_single_test_file
            │                                                  now derives from]
            └── _build_function_records(py_file, tags, def_linenos)
        find_unrecognised_angle_tags(records) -> list[dict]
            └── _load_permitted_angle_kinds()  [config/ac_store_schema.json,
                                                 the BP-1100g-1 single source]

    Sibling-module split (BP-100n-4-ii): six of the "run_vitest_and_parse's
    body" helpers listed above (_build_abs_path_map, _ensure_vitest_binary,
    _build_vitest_command, _execute_vitest, _parse_vitest_stdout,
    _build_raw_results_from_json) and seven of the "verify_done_eligible's
    body" helpers listed above (_split_linked_tests_by_language,
    _handle_no_direct_tests, _maybe_reachability_verdict,
    _run_python_test_phase, _run_ts_test_phase, _classify_ts_outcomes,
    _build_failure_reason) now live in the sibling module
    _done_proof_phase_helpers.py rather than in this file — moved verbatim,
    with no behaviour change, so this file fits back under the file-size
    ratchet (scripts/commit_guardian/check_file_size.py) after the in-place
    complexity decomposition below pushed it over. They are imported at this
    module's top level (see the import block below) so every call site in
    this file is unchanged. See the DECISION HISTORY entry below and that
    module's own docstring for the full rationale, including why that
    module's OWN dependency back on this one is a local (function-body)
    import rather than a top-level one.

    Second relocation (BP-100n-4-ii-ii, BO-2500a-1-ii): ``is_covers_tag_waived``
    -- the ONE shared predicate deciding whether an AC's ``test_required``/
    ``test_rationale`` pair waives the covers-tag mandate -- and
    ``_build_ac_status_map`` (the AC-store walk that feeds it) are now DEFINED
    in _done_proof_phase_helpers.py (neither needs a symbol back from this
    module, so the move needed no new circular-import seam) and re-exported
    here via the same top-level import block, unchanged for every existing
    consumer -- ``from done_proof import is_covers_tag_waived``
    (check_done_proof.py chief among them) and every in-module call to
    ``_build_ac_status_map`` alike. This second relocation was needed for the
    same reason as the first: an in-place addition of the BO-2500a-1-ii
    conjunction logic pushed this file back over the file-size ratchet a
    second time.

    Third addition (BO-2900a-1): ``_module_defines_main``,
    ``_detect_module_entry_point``, and ``_apply_entry_point_reachability_gate``
    -- the MECHANICAL, auto-detected entry-point gate the 2026-09-07
    ``reachability_spec`` addendum below explicitly scoped out -- are
    DEFINED in a DEDICATED third sibling module, _done_proof_entry_point_gate.py
    (imported at this module's top level, same seam as the block above),
    rather than in _done_proof_phase_helpers.py: placing them there first
    pushed that file's own content length over its 400-line absolute cap
    (its length was under the cap at HEAD, so the growth-while-oversized
    ratchet did not shield it). This file's own length is unchanged (the
    new import line replaces one line removed from the block above).
    ``_detect_module_entry_point`` checks *test_file* itself for a
    module-level ``main`` AND each module *test_file* imports (resolved via
    ``_local_import_module_names``/``_resolve_candidate_unit``, the same
    resolution the sibling BO-2900a-3 gate uses below) -- so a linked test
    that direct-imports a SEPARATE implementation module (e.g.
    ``fast_lane.main``) is covered, not only the single-file fixture case.
    Consumes the same execution-derived observer (``_observe_reachability``,
    defined in THIS file) the a-1-i opt-in gate already uses -- never a new,
    second reachability mechanism, and never a source-text signal.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from _proof_run import ProofRun

# Import the single shared covers-tag seam (BO-2500e-1).
# test_enforcement lazily imports done_proof inside a function body,
# so this top-level import does NOT create a circular dependency.
from test_enforcement import COVERS_TAG_RE, covers_ids_from_match  # noqa: F401  # re-exported
# TQ-100b size-ratchet: the test-file tag scanners and the reachability
# observation moved verbatim into these two siblings; every name is
# re-exported here so done_proof.<name> (and monkeypatching it) is unchanged.
from _done_proof_tag_scan import (  # noqa: F401  # re-exported, moved verbatim
    _ANGLE_TAG_RE,
    _EXCLUDED_SCAN_DIRS,
    _PERMITTED_ANGLES_SCHEMA_PATH,
    _SCHEMA_RELATIVE_PATH,
    _TEST_DEF_RE,
    _build_function_records,
    _build_lineno_to_function_map,
    _is_excluded_path,
    _load_permitted_angle_kinds,
    _resolve_permitted_angles_schema_path,
    _scan_single_test_file,
    _scan_single_ts_file,
    _scan_test_file_for_all_tags,
    _scan_test_root_for_covers_tags,
    _scan_test_root_report,
    collect_test_tag_records,
    find_unrecognised_angle_tags,
)
from _done_proof_reachability_observation import (  # noqa: F401  # re-exported, moved verbatim
    _REACHABILITY_RUNNER_SCRIPT,
    _check_reachability_for_linked_tests,
    _observe_reachability,
)
from project_python import resolve_for_files, with_import_failures  # TQ-500f-3-vi
from pytest_outcome_reader import (  # TQ-500g-4: the ONE shared reading of a pytest run
    _PYTEST_RUN_INCOMPLETE_SENTINEL,
    describe_subcases,
    parse_pytest_outcomes as _parse_pytest_verbose_output,
)

# BP-100n-4-ii: import the sibling module's relocated private helpers at
# top level. This is safe in EITHER load order: _done_proof_phase_helpers
# has no top-level import of this module (its own back-reference to this
# module's symbols is a LOCAL, function-body import — see that module's own
# docstring), so loading it here never re-enters this module while it is
# still mid-definition.
from _done_proof_phase_helpers import (
    VitestOutcomes,
    _build_abs_path_map, _build_ac_status_map,
    _build_failure_reason,
    _build_raw_results_from_json,
    _build_vitest_command,
    _ensure_vitest_binary,
    _execute_vitest,
    _handle_no_direct_tests, _maybe_reachability_verdict,
    _parse_vitest_stdout,
    _manual_opt_in_args, _resolve_pytest_run_cwd,  # BO-2900a-3, ticket 19
    _run_python_test_phase,
    _run_ts_test_phase,
    _split_linked_tests_by_language, _vitest_script, nearest_in_repository,  # noqa: F401  # BO-2500e-7/-8
    is_covers_tag_waived,  # noqa: F401  # BP-100n-4-ii-ii: re-exported, see module docstring
)
# TQ-500f-3-iii: the ONE tag-to-test matcher; legacy names re-exported for direct callers
from covers_tag_identity import (AMBIGUOUS_PREFIX, _find_nodeid_for_test, _find_nodeids_for_test,  # noqa: F401
                                 _nodeid_function_name, judge_tag)
from _done_proof_entry_point_gate import _apply_entry_point_reachability_gate  # BO-2900a-1
from _done_proof_composite import (  # noqa: F401  # re-exported for phase helpers
    _has_resolvable_child,
    _resolve_all_child_ids,
    _retired_verdict,
    _verify_composite_eligible,
)
from _done_proof_reachability_gate import (  # noqa: F401  # BO-2900d-1: re-exported, moved verbatim
    _COMMIT_GUARDIAN_DIR,
    _MAIN_GUARD_RE,
    _apply_reachability_gate,
    _find_no_entry_point_unit,
    _has_entry_point_of_its_own,
    _infer_project_root,
    _is_imported_elsewhere,
    _is_within,
    _local_import_module_names,
    _resolve_candidate_unit,
    _sys_path_insert_dirs,
)

# KI-TQ-20260901-1310: pytest COLLECTION ALONE in this repository measures
# ~30-33s before any test body executes (measured 2026-09-01). A flat
# per-run ceiling charges that fixed cost against every AC's budget and
# then hands whatever is left over to actual test execution — so the
# effective execution budget shrinks the larger the repository's own test
# tree grows, which has nothing to do with the AC under verification.
# BP-900g-8-ii (PR #694) needed ~142s of genuine execution time across the
# 5 subprocess-heavy tests in ONE linked file; the old flat 60s budget could
# not clear collection AND that work, so the cheapest way to pass the gate
# was to delete the very subprocess-level proof the AC's criteria required.
#
# The fix gives collection its own floor (charged once, not per file) and a
# per-file execution allowance on top, so the budget scales with how many
# test files an AC actually links rather than with a single number picked to
# fit the smallest AC that ever existed.
# The per-file allowance carries deliberate CI headroom. The ~142s figure above
# was measured on a developer workstation; a GitHub-hosted runner is materially
# slower for subprocess-heavy work (each `build.py --target-dir` run pays real
# filesystem and process-spawn cost), so a per-file allowance chosen to just
# clear the local measurement would reproduce this very defect on CI while
# looking fixed locally. 300s leaves roughly a 2x margin over the measured
# worst case rather than the ~1.3x that 150s would have given.
_PYTEST_COLLECTION_FLOOR_SECONDS = 30.0
_PYTEST_PER_FILE_BUDGET_SECONDS = 300.0

# Optional operator override, honoured verbatim when it parses as a positive
# float; falls back to the computed default (never crashes, never zeroes)
# otherwise. See _resolve_pytest_timeout_seconds.
_ENV_TIMEOUT_OVERRIDE_VAR = "LEAFCUTTER_DONE_PROOF_PYTEST_TIMEOUT_SECONDS"

# Sentinel key (defined in pytest_outcome_reader) returned whenever the run did
# not finish or contradicts itself; read by the two eligibility-reason call sites.


def _resolve_pytest_timeout_seconds(test_files: list[Path]) -> float:
    """Compute the ``timeout=`` budget for one ``_run_pytest_and_parse`` call.

    Honours ``LEAFCUTTER_DONE_PROOF_PYTEST_TIMEOUT_SECONDS`` when it is set to
    a value ``float()`` can parse and that is strictly positive — used
    verbatim in that case.  Otherwise (absent, empty, non-numeric, zero, or
    negative) falls back to a computed default: a fixed collection floor
    (``_PYTEST_COLLECTION_FLOOR_SECONDS``, paid once) plus a per-file
    execution allowance (``_PYTEST_PER_FILE_BUDGET_SECONDS`` times the number
    of files in *test_files*), so an AC that links more test files receives a
    strictly larger budget rather than the same fixed ceiling every AC
    competes for (KI-TQ-20260901-1310).

    A non-numeric override never crashes and never silently produces a zero
    budget — both the parse failure and a non-positive value are logged to
    stderr and treated as "no override given".

    Args:
        test_files: The test files about to be handed to the pytest
            subprocess.  Only its length is used (per-file allowance).

    Returns:
        The timeout in seconds, always a positive float.
    """
    override = os.environ.get(_ENV_TIMEOUT_OVERRIDE_VAR)
    if override:
        try:
            parsed = float(override)
        except ValueError as exc:
            print(
                f"WARNING: done_proof: {_ENV_TIMEOUT_OVERRIDE_VAR}={override!r} "
                f"is not a valid number, falling back to the computed default "
                f"budget: {exc}",
                file=sys.stderr,
            )
            parsed = None
        if parsed is not None and parsed > 0:
            return parsed
        if parsed is not None:
            print(
                f"WARNING: done_proof: {_ENV_TIMEOUT_OVERRIDE_VAR}={override!r} "
                "must be a positive number of seconds; falling back to the "
                "computed default budget.",
                file=sys.stderr,
            )
    file_count = max(len(test_files), 1)
    return (
        _PYTEST_COLLECTION_FLOOR_SECONDS
        + _PYTEST_PER_FILE_BUDGET_SECONDS * file_count
    )


# Reachability observation (BO-2900a-1-i): _observe_reachability,
# _check_reachability_for_linked_tests and the standalone runner script now
# live in _done_proof_reachability_observation.py (imported and re-exported at
# the top of this file). Moved verbatim, no behaviour change.


# ---------------------------------------------------------------------------
# JS runner seam
# ---------------------------------------------------------------------------


class JsRunnerUnavailable(Exception):
    """Raised by run_vitest_and_parse when vitest cannot be invoked.

    Distinct from a test failure: this exception means the runner itself
    could not start (missing binary, OS error on launch).  A test run that
    starts but reports failures is a normal FAILED result, not this exception.
    """


def _discover_project_dir(ts_files: list[Path]) -> Path:
    """Find the nearest ancestor directory of *ts_files* containing vitest config.

    Walks upward from each file's parent, returning the first directory that
    contains ``vitest.config.ts`` (preferred) or ``package.json`` (fallback).
    If no such ancestor is found, returns the parent of the first file.

    Args:
        ts_files: List of TypeScript test file paths.

    Returns:
        Directory to use as ``cwd`` / ``project_dir`` for the vitest invocation.
    """
    for ts_file in ts_files:
        candidate = ts_file.parent
        while True:
            if (candidate / "vitest.config.ts").exists():
                return candidate
            if (candidate / "package.json").exists():
                return candidate
            parent = candidate.parent
            if parent == candidate:
                break
            candidate = parent
    return ts_files[0].parent if ts_files else Path.cwd()


# BP-100n-4-ii: _build_abs_path_map, _ensure_vitest_binary,
# _build_vitest_command, _execute_vitest, _parse_vitest_stdout, and
# _build_raw_results_from_json — the internals run_vitest_and_parse's body
# below calls — now live in the sibling module _done_proof_phase_helpers.py
# (imported at the top of this file). Moved verbatim, no behaviour change.


def run_vitest_and_parse(
    test_files: list[Path],
    *,
    project_dir: Path,
) -> dict[str, str]:
    """Invoke vitest scoped to *test_files* and parse per-file outcomes.

    Runs ``<project_dir>/node_modules/.bin/vitest run <files> --reporter=json``
    with ``cwd=project_dir``, captures stdout, and parses the JSON output into
    a per-file ``{<absolute-path-str>: "PASSED" | "FAILED"}`` mapping.

    A file is ``"PASSED"`` iff its file-level result in the JSON output is
    ``"passed"`` with no failing assertions.  Any other status — or absence
    from the JSON output — is mapped to ``"FAILED"`` (fail-closed).

    BP-100n-4: the body below is orchestration only — subprocess launch,
    JSON parsing, and outcome-map construction are each extracted into a
    dedicated helper (see the docstrings above) so this function's own
    cyclomatic complexity stays low. Pure refactor: identical control flow,
    messages, and return values to before the extraction.

    Args:
        test_files: Absolute paths of TypeScript test files to run.
        project_dir: Directory that owns ``node_modules/.bin/vitest`` and
            ``vitest.config.ts`` (or ``package.json``).  Used as the subprocess
            ``cwd``.

    Returns:
        Dict mapping absolute file path strings to ``"PASSED"`` or ``"FAILED"``.
        Every path in *test_files* appears exactly once in the returned dict.

    Raises:
        JsRunnerUnavailable: When the vitest binary is missing, the executable
            cannot be found by the OS (``FileNotFoundError``), or the subprocess
            raises ``OSError`` at launch time.  A run that starts but reports
            failures is NOT this exception — that is a normal ``"FAILED"`` result.
    """
    if not test_files:
        return {}

    # Resolve to absolute BEFORE launching. The subprocess runs with
    # cwd=project_dir, so a relative binary path or a relative test-file path
    # would be re-resolved against that new cwd (yielding e.g.
    # "leafcutter-web/leafcutter-web/node_modules/.bin/vitest") and fail. The CI
    # done-proof gate runs from the repository root with relative paths, so this
    # is the normal case there, not an edge case.
    project_dir_abs = project_dir.resolve()

    # Map the caller's path spelling -> its absolute form. The returned dict is
    # keyed by the ORIGINAL spelling so callers can look results up by the same
    # path object they passed in.
    abs_by_original = _build_abs_path_map(test_files)

    vitest_bin = _vitest_script(project_dir_abs)
    _ensure_vitest_binary(vitest_bin)

    cmd = _build_vitest_command(vitest_bin, abs_by_original, test_files)

    proc = _execute_vitest(cmd, project_dir_abs)
    data = None if proc is None else _parse_vitest_stdout(proc.stdout)
    raw_results = {} if data is None else _build_raw_results_from_json(data)

    # Fail-closed: any requested file absent from JSON output → FAILED.
    # Keyed by the caller's original path spelling; matched by absolute path.
    return VitestOutcomes(abs_by_original, raw_results)


# Internal helpers - I/O layer
#
# BP-100n-4-ii-ii: _build_ac_status_map itself now lives in
# _done_proof_phase_helpers.py (re-exported below, same pattern as
# is_covers_tag_waived) — see this module's own docstring "Second relocation"
# paragraph for why.


# TQ-100b size-ratchet: the test-file tag scanners (covers axis and angle axis),
# the scan-exclusion set and the permitted-angle schema lookup now live in
# _done_proof_tag_scan.py (imported and re-exported at the top of this file).
# Moved verbatim, no behaviour change.


def _run_pytest_and_parse(
    test_files: list[Path],
    linked_functions: tuple[str, ...] = (),
    selection: list[str] | None = None,
) -> dict[str, str]:
    """Execute pytest on *test_files* and return ``{nodeid: outcome}``.

    Runs ``python -m pytest -v --tb=no --no-header`` on the given files as a
    subprocess.  The ``-v`` flag is required to produce per-test outcome lines;
    exit code alone cannot distinguish XFAIL/SKIP from PASSED.

    The child runs with ``AC_ENFORCE_STRICT=1`` (ACS-200f).  The repo's
    ``pytest.ini`` loads ``pytest_ac_enforcement`` into every pytest process,
    and that plugin rewrites a failing test's outcome to XFAIL when the AC named
    by its ``# covers:`` tag is not yet ``work_status: done``.  The AC this gate
    is evaluating is, by definition, still not-done at this moment — so without
    the override the gate would read a verdict the plugin downgraded *because
    of* the very status the gate exists to decide, and would report a genuinely
    FAILED test to the operator as an xfail.

    This does not weaken the gate (ACS-200f-1).  ``AC_ENFORCE_STRICT`` disables
    only the enforcement plugin's own not-yet-done downgrade; pytest's native
    ``@pytest.mark.xfail`` / ``@pytest.mark.skip`` handling is untouched, so an
    outcome that is non-passing on its own merits still reports XFAIL or SKIPPED
    and is still rejected by :func:`_classify_outcomes` (BO-2500a-2-i).

    The ``timeout=`` budget is computed by :func:`_resolve_pytest_timeout_seconds`
    rather than hardcoded (KI-TQ-20260901-1310): it grows with the number of
    files in *test_files* so an AC linking more test files gets a strictly
    larger allowance, and can be overridden verbatim via the
    ``LEAFCUTTER_DONE_PROOF_PYTEST_TIMEOUT_SECONDS`` environment variable.

    The child's ``cwd=`` is resolved via :func:`_resolve_pytest_run_cwd`
    (BO-2900a-3) rather than left unset. Left unset, the child inherits this
    process's own cwd, and pytest's own rootdir/config discovery walks
    upward from the common ancestor of that inherited cwd and *test_files*
    — on a deeply nested fixture path (e.g. under the OS temp directory)
    sharing only a distant ancestor (a user's home directory) with this
    process's cwd, that walk can cross unrelated, transiently-changing
    directories and fail collection outright with a spurious
    ``FileNotFoundError`` unrelated to *test_files* themselves.
    :func:`_resolve_pytest_run_cwd` starts from *test_files*' own common
    ancestor directory, which keeps that walk inside the fixture tree, but
    (BO-2900a-3 rework, CI regression PR #925) does not stop there: it then
    walks upward from that common ancestor looking for the nearest directory
    pytest itself would treat as a rootdir (a ``pytest.ini``, or a
    ``pyproject.toml``/``tox.ini``/``setup.cfg`` carrying the section pytest
    reads from that file kind), and anchors the child there instead when one
    is found. Without that walk, a repo whose ``pytest.ini`` lives several
    directories above the linked test files — as this repo's own does, with
    an ``addopts -p <plugin>`` naming a plugin beside the ini file — would
    anchor the child below that plugin, making it unimportable and silently
    losing every test result. The common ancestor remains the fallback when
    no such rootdir ancestor exists at all, so the original OS-temp-dir
    fixture motivation above is unchanged.

    TQ-500f-3-vi (2026-10-22): the child runs under the PROJECT's interpreter
    (``project_python.resolve_for_files``: configured command, else the
    worktree ``.venv``, else ``uv run``, else ``sys.executable``), not under
    whatever launched this process — an adopter whose package lives only in
    its venv otherwise fails every conftest import. An unfinished run's
    sentinel dict also carries the modules it could not import
    (``missing_modules``), so a caller can name an un-importable project
    package instead of reporting "no red". The reachability observation's
    child runs under the same resolved interpreter.

    A genuine timeout still fails closed exactly as before — no test can be
    reported as passing — but the returned dict now carries
    :data:`_PYTEST_RUN_INCOMPLETE_SENTINEL` instead of being silently empty,
    so a caller building the operator-facing reason can name the budget and
    the command instead of the ambiguous bare "not run" phrasing (bullet 2 of
    the KI; see :func:`verify_done_eligible` and
    :func:`_verify_composite_eligible`).

    BO-2500a-7 generalises this beyond the timeout path: a subprocess that
    ends WITHOUT raising ``TimeoutExpired`` — killed outright by the OS
    (OOM, scheduler contention, any signal) — returns a normal
    ``CompletedProcess`` with partial stdout and a returncode that is not one
    of pytest's two "ran every collected test to conclusion" codes (``0`` all
    passed, ``1`` some failed). That case is detected the same way and
    reported with the same sentinel, so a killed run is never mistaken for a
    completed run whose named tests genuinely failed.

    Ticket 19 (KI-ACS-20261013): *linked_functions* names the AC's linked
    test functions; when any is ``_MANUAL``, the sibling
    ``_manual_opt_in_args`` adds ``-m``/``-k`` so exactly those linked tests
    run even where addopts deselects manual tests by default. Empty (the
    default) leaves the selection untouched, for every other caller.

    Args:
        test_files: Absolute paths to Python test files to execute.
        linked_functions: Bare names of the linked test functions.
        selection: Pytest selection argv to use instead of the one derived
            from *linked_functions* (the run-wide proof narrows further).

    Returns:
        Dict mapping pytest nodeid strings to outcome strings.  Returns an
        empty dict when *test_files* is empty or the subprocess cannot be
        started.  Returns ``{_PYTEST_RUN_INCOMPLETE_SENTINEL: <message>}`` —
        never a real nodeid — when the subprocess exceeds its computed
        budget, or ends with a returncode inconsistent with a completed run.
    """
    if not test_files:
        return {}
    cmd = [*resolve_for_files(test_files).argv, "-m", "pytest", "-v", "--tb=no", "--no-header"]
    if selection is None:
        selection = _manual_opt_in_args(linked_functions)
    cmd.extend([*selection, *(str(f) for f in test_files)])
    child_env = {**os.environ, "AC_ENFORCE_STRICT": "1", "PYTHONUTF8": "1"}
    timeout_seconds = _resolve_pytest_timeout_seconds(test_files)
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            timeout=timeout_seconds,
            env=child_env,
            cwd=_resolve_pytest_run_cwd(test_files),
        )
    except subprocess.TimeoutExpired as exc:
        message = (
            f"pytest could not verify {len(test_files)} linked file(s) within "
            f"its {timeout_seconds:.1f}s timeout budget (command: pytest): {exc}"
        )
        print(f"WARNING: done_proof: {message}", file=sys.stderr)
        return {_PYTEST_RUN_INCOMPLETE_SENTINEL: message}
    except OSError as exc:
        print(
            f"WARNING: done_proof: cannot run pytest: {exc}",
            file=sys.stderr,
        )
        return {}
    if proc.returncode not in (0, 1):
        message = f"pytest run unfinished: {len(test_files)} file(s), returncode {proc.returncode}"
        print(f"WARNING: done_proof: {message}", file=sys.stderr)
        return with_import_failures({_PYTEST_RUN_INCOMPLETE_SENTINEL: message}, proc)
    return _parse_pytest_verbose_output(proc.stdout, proc.returncode)


# ---------------------------------------------------------------------------
# Internal helpers — pure classification layer (no I/O, no try/except)
# ---------------------------------------------------------------------------


def _collect_dangling_tags(
    all_tags: list[dict],
    ac_status_map: dict[str, dict],
) -> list[dict]:
    """Return one entry per dangling covers tag (non-active or nonexistent AC id).

    A tag is dangling when its ``ac_id`` is absent from *ac_status_map* (no YAML
    file found for that id) or when the resolved status is not ``"active"``.

    Args:
        all_tags: All covers tag dicts produced by the scanner.
        ac_status_map: Mapping ``{ac_id: {"status": ..., "covered_by": [...]}}``
            from the AC store.

    Returns:
        List of ``{"id": str, "location": str}`` dicts, one per unique dangling id
        (first occurrence's location is used when the same id appears multiple times).
    """
    seen: set[str] = set()
    dangling: list[dict] = []
    for tag in all_tags:
        tag_id = tag["ac_id"]
        if tag_id in seen:
            continue
        info = ac_status_map.get(tag_id)
        status = info.get("status") if info else None
        if status is None or status != "active":
            dangling.append({"id": tag_id, "location": tag["location"]})
            seen.add(tag_id)
    return dangling


def _collect_linked_tests(ac_id: str, all_tags: list[dict]) -> list[dict]:
    """Return the subset of *all_tags* whose ``ac_id`` matches the queried id.

    Args:
        ac_id: The AC identifier to look for.
        all_tags: All covers tag dicts produced by the scanner.

    Returns:
        List of tag dicts where ``tag["ac_id"] == ac_id``.
    """
    return [t for t in all_tags if t["ac_id"] == ac_id]


# _has_resolvable_child and _resolve_all_child_ids (ACS-900d-4-iv) now live in
# _done_proof_composite.py and are re-exported by the import near the top.


def _describe_non_passing(nodeid: str, pytest_results: dict[str, str]) -> str:
    """Return a refusal phrase naming *why* a linked test is not proof of done.

    The three refusal causes call for different operator actions — fix the
    code, un-skip the test, write a test — so collapsing them into a single
    "non-passing" verdict is not actionable (ACS-200f-1).  A nodeid absent from
    *pytest_results* did not produce a result line at all (collection error, or
    the run never reached it) and is reported as ``not run`` rather than being
    guessed at.

    Args:
        nodeid: The pytest nodeid, or ``file::func`` when no nodeid was located.
        pytest_results: ``{nodeid: outcome}`` from :func:`_run_pytest_and_parse`.

    Returns:
        A phrase such as ``"linked test failed: <nodeid>"``.
    """
    if nodeid.startswith(AMBIGUOUS_PREFIX):  # TQ-500f-3-iii: names the tag + every candidate
        return nodeid
    outcome = pytest_results.get(nodeid)
    label = outcome.lower() if outcome else "not run"
    return f"linked test {label}: {nodeid}{describe_subcases(pytest_results, nodeid)}"


def _pytest_incomplete_run_reason(ac_id: str, pytest_results: dict[str, str]) -> str | None:
    """Return a distinguishable "run did not finish" reason, or ``None``.

    KI-TQ-20260901-1310 bullet 2 (generalised by BO-2500a-7 beyond the
    timeout-only case): a run that did not finish — whether via a genuine
    pytest timeout or a subprocess killed outright by the OS — must not read
    like "the tests do not exist" or "these tests failed".
    ``_describe_non_passing``'s bare ``"not run"`` fallback is exactly that
    ambiguous phrase, and an incomplete run empties *pytest_results* of every
    real nodeid, so every linked test would otherwise report it as if it had
    individually failed. Checking for :data:`_PYTEST_RUN_INCOMPLETE_SENTINEL`
    here lets both call sites (:func:`verify_done_eligible`'s leaf path and
    :func:`_verify_composite_eligible`) short-circuit to a reason that names
    the AC and the run failure *before* any per-test classification runs.

    Args:
        ac_id: The AC identifier being evaluated (leaf) or the composite's own
            identifier — folded into the reason for operator context.
        pytest_results: ``{nodeid: outcome}`` from :func:`_run_pytest_and_parse`,
            or the sentinel-only dict it returns when the run did not finish.

    Returns:
        The operator-facing reason string when *pytest_results* is the
        incomplete-run sentinel dict; ``None`` otherwise.
    """
    message = pytest_results.get(_PYTEST_RUN_INCOMPLETE_SENTINEL)
    if message is None:
        return None
    return f"could not verify {ac_id}: the run did not finish -- {message}"


def _classify_outcomes(
    linked_tests: list[dict],
    pytest_results: dict[str, str],
) -> tuple[list[str], list[str]]:
    """Split linked Python tests into passing and non-passing nodeid lists.

    Only ``PASSED`` counts as passing.  ``XFAIL``, ``XPASS``, ``SKIPPED``,
    ``FAILED``, and ``ERROR`` all count as non-passing (fail-closed).  A test
    whose nodeid cannot be located in *pytest_results* is treated as non-passing.

    Args:
        linked_tests: Tag dicts for the queried AC id (from ``_collect_linked_tests``),
            filtered to Python (.py) tests only.
        pytest_results: ``{nodeid: outcome}`` dict from ``_run_pytest_and_parse``.

    Returns:
        ``(passing_nodeids, failing_nodeids)`` tuple of pytest nodeid string lists.
    """
    passing: list[str] = []
    failing: list[str] = []
    for test in linked_tests:
        test_passing, test_failing = judge_tag(test, pytest_results)  # TQ-500f-3-iii
        passing.extend(test_passing)
        failing.extend(test_failing)
    return passing, failing


# ---------------------------------------------------------------------------
# Internal helpers — reachability gate (BO-2900d-1)
#
# A criterion's covers-tagged test can PASS while the code it proves is
# reachable by nothing when the product runs: a module with no runtime way
# in of its own (no `if __name__ == "__main__":`) that no other module in
# the project imports either. This gate only refuses a LEAF AC whose direct
# linked test(s) already pass (see verify_done_eligible's leaf path) — it
# never overrides a test failure that already explains ineligibility, and it
# never applies to the composite path.
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# BO-2900d-1 / BO-2900a-3: _local_import_module_names, _is_within,
# _sys_path_insert_dirs, _resolve_candidate_unit, _has_entry_point_of_its_own,
# _is_imported_elsewhere, _infer_project_root, _find_no_entry_point_unit and
# _apply_reachability_gate now live in the sibling module
# _done_proof_reachability_gate.py (imported at the top of this file).
# Moved verbatim, no behaviour change.
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def verify_done_eligible(
    ac_id: str,
    *,
    ac_root: Path,
    test_root: Path,
    reachability_spec: dict | None = None,
    proof_run: ProofRun | None = None,
) -> dict:
    """Run :func:`_verify_done_eligible` and add the tag-scan report to its verdict.

    TQ-100b-4-i/-ii: the tree is scanned once; every verdict (whatever branch
    produced it) also carries ``malformed_tags`` (``{value, file, function,
    location}`` per shape-invalid covers capture in tag position -- a class
    distinct from ``dangling_tags``; informational, never changes ``eligible``)
    and ``unscannable_files`` (paths of test files that failed to parse).
    """
    if proof_run is None:
        tags, malformed, unscannable = _scan_test_root_report(test_root)
    else:
        proof_run.require(ac_root, test_root)  # ACD-600c-2-i
        tags, malformed, unscannable = proof_run.tag_report()
    verdict = _verify_done_eligible(
        ac_id, ac_root=ac_root, test_root=test_root,
        reachability_spec=reachability_spec, all_tags=tags, proof_run=proof_run,
    )
    return {**verdict, "malformed_tags": malformed, "unscannable_files": unscannable}


def _verify_done_eligible(
    ac_id: str,
    *,
    ac_root: Path,
    test_root: Path,
    reachability_spec: dict | None = None,
    all_tags: list[dict],
    proof_run: ProofRun | None = None,
) -> dict:
    """Check whether *ac_id* is eligible to be marked done via covers-tag linkage.

    An AC is eligible when:

    * At least one test tagged ``# covers: <ac_id>`` (Python) or
      ``// covers: <ac_id>`` (TypeScript/JavaScript) exists anywhere under
      *test_root*, AND
    * Every such test produces a ``PASSED`` outcome in the current pytest / vitest run.

    Python tests are run via ``pytest -v``; TypeScript/TSX tests are run via
    ``run_vitest_and_parse`` (BO-2500e-2).  Both must pass when linked tests of
    both kinds exist.

    When only Python tests are linked, the JS runner is **not invoked at all**
    (BO-2500e-4-i).  When ≥1 .ts/.tsx test is linked, ``run_vitest_and_parse`` is
    called exactly once with all linked TS files batched together.

    ``JsRunnerUnavailable`` (missing vitest binary, OS launch error) causes
    ``eligible=False`` with a reason naming the unavailability — the oracle fails
    CLOSED (BO-2500e-3-i).

    ``XFAIL``, ``XPASS``, ``SKIPPED``, ``FAILED``, and ``ERROR`` pytest outcomes
    count as non-passing, preventing xfail-masking from satisfying the gate.

    Also scans *test_root* for covers tags whose target id is not an active AC in
    *ac_root* (deprecated, superseded, or nonexistent) and reports them as dangling.
    Dangling detection now includes ``.ts``/``.tsx`` covers tags (BO-2500e-1).

    Composite exemption (BO-2500a-6): when *ac_id* has no direct linked test
    but its own ``covered_by`` field (read from *ac_root*) contains at least
    one id that resolves to a real AC record in the store, it is classified
    as a COMPOSITE and its eligibility is derived from its covered children
    instead — see :func:`_verify_composite_eligible`. An AC with an
    empty/absent ``covered_by``, OR a ``covered_by`` whose entries are all
    unresolvable (BO-2500a-6 remediation M-2 — legacy ACs predating the
    child-id convention hold test-file paths there instead of child ids), is
    a LEAF and is unaffected: it still requires its own direct linked test
    exactly as before, with the original ``"no linked test found"`` message.

    Reachability (BO-2900a-1-i, opt-in via *reachability_spec*): when a caller
    supplies ``{"target": "<module>:<callable>", "entry_point":
    "<module>:<callable>"}``, every linked Python test is ALSO required to
    have entered ``target`` while ``entry_point`` was a live ancestor frame
    on the SAME call stack during its own execution — derived by watching a
    fresh, dedicated run of that test (see :func:`_observe_reachability`),
    never by reading the test file's source text and never by recording
    "entry point was called" and "target was called" as two independently
    true facts (that conjunction is satisfiable by one unrelated invocation
    of the entry point plus a separate direct call to the target — the exact
    trap this AC isolates). A linked test that entered the way in but never
    reached the target through it is refused with ``refusal_cause``
    ``"proof_not_through_entry_point"``, distinct in its ``reason`` text from
    BO-2900a-1's own direct-import refusal. When *reachability_spec* is
    ``None`` (the default), this paragraph does not apply and behaviour is
    unchanged from before this ticket.

    Reachability (BO-2900a-1, MECHANICAL — no keyword argument required):
    on top of the opt-in paragraph above, every real caller (this function's
    own default signature, unchanged) also gets this unconditional check
    after the pass/fail gate succeeds. For each linked Python test, its unit
    — the covers-tagged test's own module (this AC family's single-file
    fixture convention), OR a module that test imports (resolved the same
    way the sibling BO-2900a-3 gate resolves candidate units, so a
    ``fast_lane.main``-style implementation living in a SEPARATE file from
    its test is covered too) — is inspected purely by AST for a module-level
    ``main`` function (never by filename, folder, docstring, or an
    ``if __name__`` text match; see :func:`_detect_module_entry_point`). A
    linked test whose unit defines no ``main`` anywhere is not judged by
    this rule at all — the scope fence to BO-2900a-3, which decides the
    no-way-in-anywhere case separately. A linked test whose unit DOES
    define ``main`` must have entered it during its own run — consumed from
    the same execution-derived observation :func:`_observe_reachability`
    already provides, never re-derived from source text — or the criterion
    is refused with ``refusal_cause: "proof_not_through_entry_point"`` and a
    ``reason`` naming "direct import", plus ``unit``, ``entry_point``, and
    ``offending_test`` populated. An observation that could not be made at
    all (subprocess failure, unparseable output), or whose isolated
    re-execution did not pass, fails closed with
    ``refusal_cause: "observation_unavailable"`` rather than being read as
    "did not enter".

    Args:
        ac_id: The AC identifier string to evaluate.
        ac_root: Root directory of the AC YAML store, used for active-status
            resolution (``status: active`` required to count).
        test_root: Root directory to scan recursively for test files containing
            covers tags (both ``*.py`` and ``*.ts``/``*.tsx``).
        reachability_spec: Optional ``{"target": str, "entry_point": str}``
            (each a ``"<module>:<callable>"`` string). When supplied, adds
            the BO-2900a-1-i reachability condition described above on top
            of the existing pass/fail gate.

    Returns:
        A dict with keys:

        ``eligible`` (bool)
            ``True`` iff at least one covers-linked test exists and every such
            test passes (in all languages).

        ``reason`` (str)
            Empty string when ``eligible`` is ``True``; a human-readable
            explanation otherwise, naming the AC id and the specific cause
            (missing test, failing test nodeid, etc.).

        ``passing_tests`` (list[str])
            nodeids / file paths of covers-linked tests that passed.

        ``failing_tests`` (list[str])
            nodeids / file paths of covers-linked tests that were not passing.

        ``not_judged`` (str)
            Only when vitest could not start: why the TypeScript tests have no result.

        ``dangling_tags`` (list[dict])
            ``{"id": str, "location": str}`` entries for covers tags found
            anywhere in *test_root* that point at non-active or nonexistent ACs.

        ``refusal_cause`` (str | None)
            ``"proof_not_through_entry_point"`` when *reachability_spec* was
            supplied and at least one linked test entered the way in without
            reaching the target through it, OR (BO-2900a-1, no keyword
            required) when a linked test's own module defines ``main`` and
            that test's own run never entered it; ``"observation_unavailable"``
            when that observation itself could not be made; ``None``
            otherwise (including every pre-existing refusal reason,
            unaffected by this ticket).

        ``unit`` (str | None)
            BO-2900a-1: the module (stem) that defines the ``main`` never
            entered by its own proof — the linked test's own module, or a
            module it imports; ``None`` unless that refusal fires.

        ``entry_point`` (str | None)
            BO-2900a-1: ``"<module-stem>:main"`` for the un-entered way in;
            ``None`` unless that refusal fires.

        ``offending_test`` (str | None)
            BO-2900a-1: ``"<file>::<function>"`` of the covers-tagged proof
            that reached the code by direct import instead; ``None`` unless
            that refusal fires.
    """
    # BP-100n-4: orchestration only; each phase lives in a helper above
    # (see the DECISION HISTORY entry at the bottom of this module).
    ac_status_map = _build_ac_status_map(ac_root) if proof_run is None else proof_run.status_map()
    dangling_tags = _collect_dangling_tags(all_tags, ac_status_map)
    retired = _retired_verdict(ac_id, ac_status_map, dangling_tags)  # ACS-900d-4
    if retired is not None:
        return retired
    linked_tests = _collect_linked_tests(ac_id, all_tags)

    if not linked_tests:
        return _handle_no_direct_tests(
            ac_id,
            ac_status_map=ac_status_map,
            all_tags=all_tags,
            dangling_tags=dangling_tags,
            proof_run=proof_run,
        )

    # Split linked tests by language: .py → pytest path; .ts/.tsx → vitest path.
    py_linked, ts_linked = _split_linked_tests_by_language(linked_tests)

    # BO-2900a-1-i: reachability is an ADDITIONAL condition layered on top of
    # the pre-existing pass/fail gate below, evaluated first so a proof that
    # never reached the target is refused without depending on whatever the
    # separate pytest subprocess run happens to report.
    reachability_verdict = _maybe_reachability_verdict(
        reachability_spec, py_linked, dangling_tags
    )
    if reachability_verdict is not None:
        return reachability_verdict

    # --- Python path ---
    py_passing, py_failing, pytest_results, incomplete_reason = _run_python_test_phase(
        ac_id, py_linked, proof_run
    )
    if incomplete_reason is not None:
        return {
            "eligible": False,
            "reason": incomplete_reason,
            "passing_tests": [],
            "failing_tests": [],
            "dangling_tags": dangling_tags,
        }

    # --- TypeScript/JavaScript path (BO-2500e-2 / BO-2500e-4-i) ---
    # Only invoked when ≥1 linked .ts/.tsx test exists.
    try:
        ts_passing, ts_failing = _run_ts_test_phase(ts_linked, proof_run)
    except JsRunnerUnavailable as exc:
        return {
            "eligible": False,
            "reason": f"JS runner unavailable for {ac_id}: {exc}",
            "not_judged": f"the TypeScript tests of {ac_id} were not judged: {exc}",
            "passing_tests": py_passing,
            "failing_tests": py_failing,
            "dangling_tags": dangling_tags,
        }

    # --- Combine and classify ---
    passing_tests = py_passing + ts_passing
    failing_tests = py_failing + ts_failing

    if failing_tests:
        # Name the real outcome (failed / skipped / xfail / not run) so the
        # three refusal causes stay distinguishable — ACS-200f-1.
        return {
            "eligible": False,
            "reason": _build_failure_reason(
                ac_id, py_failing, ts_failing, pytest_results
            ),
            "passing_tests": passing_tests,
            "failing_tests": failing_tests,
            "dangling_tags": dangling_tags,
        }

    success_verdict = {
        "eligible": True,
        "reason": "",
        "passing_tests": passing_tests,
        "failing_tests": [],
        "dangling_tags": dangling_tags,
    }
    # BO-2900d-1: an otherwise-eligible leaf can still implement code that
    # nothing reaches when the product runs. Only reached once every linked
    # test already passes — this gate never overrides a genuine test failure.
    return _apply_reachability_gate(
        _apply_entry_point_reachability_gate(
            success_verdict, py_linked=py_linked,
            project_root=_infer_project_root(ac_root, test_root), test_root=test_root,
        ),
        ac_id=ac_id, linked_tests=py_linked, ac_root=ac_root, test_root=test_root,
    )


# DECISION HISTORY
# ================================================================================
# - 2026-08-25 23:40 [python-coder]: Added collect_test_tag_records() and
#   find_unrecognised_angle_tags() -- the second tag axis ("which kind of
#   proof a test was written to give"), collected by the same single-pass
#   scan that already collects "# covers:" (_scan_test_file_for_all_tags
#   extends _scan_single_test_file / _scan_test_root_for_covers_tags in
#   place, per the "ONE SCANNER, TWO AXES" constraint). Fixed a latent bug
#   along the way: a tag placed on the line(s) directly above a def was
#   previously silently dropped by the top-to-bottom scan; both axes now
#   correctly attribute that position via _build_lineno_to_function_map's
#   backward lookahead. The new axis reads its permitted-kind set fresh from
#   config/ac_store_schema.json (BP-1100g-1's single source) and is
#   deliberately wired into nothing that computes eligibility -- it is a
#   planning declaration, not a verdict. (#TICKET-20260825-BP-1100g-3)
# - 2026-09-01 00:00 [python-coder]: Fixed _find_nodeid_for_test (ACS-200f /
#   ACS-200f-1): a parametrized pytest nodeid (e.g. "path::test_widget[case1]")
#   never satisfied the old `endswith(f"::{func_name}")` check, so a genuinely
#   passing/failing/skipped parametrized covering test was reported as "linked
#   test not run" -- a false refusal on 5 real records. Added
#   _nodeid_function_name(), a pure helper that strips a trailing "[params]"
#   suffix FIRST (split on the first "[") and only then takes the final
#   "::"-delimited segment, then compares that segment to func_name by exact
#   equality (never substring/endswith) so a lookup for "test_foo" still
#   cannot match "test_foo_bar" or "test_foo_bar[X]". Bracket-first ordering
#   (rather than "::"-first) is required because this repo parametrizes tests
#   over nodeid strings, so a parameter id can itself legitimately contain
#   "::". scripts/build_orchestration/fast_lane.py:1322 shares this function
#   and inherits the fix with no call-site change. (#TICKET-20260901-CoverageBackfill)
# - 2026-09-07 00:00 [python-coder]: Added the optional reachability_spec=
#   keyword (BO-2900a-1-i): when supplied, verify_done_eligible layers an
#   execution-derived, ancestor-based reachability condition on top of the
#   pre-existing pass/fail gate -- a linked test that entered the way in
#   without reaching the code under proof through it (on the SAME call
#   stack, during that test's own run) is refused with the new
#   refusal_cause "proof_not_through_entry_point", distinguishable in its
#   reason text from BO-2900a-1's own direct-import refusal. The check is
#   deliberately never a conjunction of two independently recorded booleans
#   (entered_entry_point AND target_was_called), since that conjunction is
#   satisfiable by one unrelated entry-point invocation plus a separate
#   direct call to the target -- the exact ritual-invocation trap this AC
#   isolates. Added _observe_reachability() (a dedicated subprocess that
#   calls the covers-tagged test function directly with sys.setprofile
#   installed) and _check_reachability_for_linked_tests(); reachability_spec
#   defaults to None, so behaviour is unchanged for every existing caller.
#   Scope note: this ticket implements only the explicit reachability_spec
#   contract test-writer's fixtures drive -- BO-2900a-1's own auto-detection
#   of a unit's main(argv) entry point from an AC id alone is a separate,
#   not-yet-built parent AC. (#BO-2900a-1-i)
# - 2026-09-14 00:00 [python-coder]: Pure complexity-reduction refactor so
#   check-complexity can register clean on this branch (max threshold 15).
#   verify_done_eligible (was 21) and run_vitest_and_parse (was 17) were
#   both over the limit; both are now orchestration-only bodies (6 and 7
#   respectively) with the same branches extracted into small, independently
#   testable helpers: _split_linked_tests_by_language, _handle_no_direct_tests,
#   _maybe_reachability_verdict, _run_python_test_phase, _run_ts_test_phase,
#   _classify_ts_outcomes, and _build_failure_reason for verify_done_eligible;
#   _build_abs_path_map, _ensure_vitest_binary, _build_vitest_command,
#   _execute_vitest, _parse_vitest_stdout, and _build_raw_results_from_json
#   for run_vitest_and_parse. Behaviour-preserving only -- no verdict, message
#   text, exit code, or error-handling path changed. Verified by diffing
#   verify_done_eligible's verdict for real AC ids (one eligible, one not)
#   computed against a HEAD worktree checkout vs. this branch, and by running
#   the module's own unit test suite. (#BP-100n-4)
#   ADDENDUM 2026-09-14 [python-coder/BP-100n-4-ii]: The above in-place
#   decomposition added ~131 counted lines of new signatures/docstrings to a
#   file that was already over its file-size-ratchet baseline (1347 lines,
#   scripts/commit_guardian/check_file_size.py), which refuses a further
#   grow of an already-oversized file. Rather than undoing the complexity
#   fix, all 13 helpers named above were relocated verbatim (pure move, no
#   logic/message/exit-code change) into a new sibling module,
#   _done_proof_phase_helpers.py, added to build_ac_store's deploy_map in
#   scripts/build_phases.py in the same change (the done_proof.py precedent
#   this file's own module docstring already documents: an ac_store/
#   dependency omitted from that hardcoded deploy_map crashes the deployed
#   check_done_proof hook with ModuleNotFoundError). Both directions of the
#   resulting cross-module call graph are intentional: this file imports the
#   sibling's helpers at top level; the sibling imports this file's
#   remaining symbols LOCALLY inside each function body, so neither load
#   order deadlocks. Re-verified verify_done_eligible's verdict for the same
#   two real AC ids after the move, plus check_file_size.py, check_complexity.py,
#   and a build.py --force-breaking deploy confirming the new module lands in
#   the deployed layout. (#BP-100n-4)
#   ADDENDUM 2026-09-22 [python-coder/BP-100n-4-ii-ii]: is_covers_tag_waived()
#   relocated to _done_proof_phase_helpers.py, ratchet reason as above; see
#   the module docstring's "Second relocation" paragraph. (#BO-2500a-1-ii)
# - 2026-09-25 00:00 [python-coder]: Fixed _find_nodeid_for_test (ACS-200f-2, KI-ACS-20260925-done-proof-parametrised-first-match) -- it returned the FIRST matching nodeid, so a parametrised covering test with one failing case among several passing ones (e.g. test_b[0] PASSED, test_b[1] FAILED) was wrongly judged done-eligible whenever pytest happened to report the passing case first, exactly the first-match trap KI-ACS-008 L72-78 and KI-BO-20260826-1900 L81-87 warn against.
#   Added _find_nodeids_for_test() to collect the FULL match set (same-file matches preferred as a group, as before); _find_nodeid_for_test is now built on top of it and returns the first non-PASSED nodeid among those matches, or the first match when all pass, preserving its single-nodeid contract so _classify_outcomes and the fast lane's _fl_red_baseline_support._resolve_tag_outcome need no call-site change. (#ACS-200f-2)
# - 2026-09-25 17:30 [python-coder]: _is_imported_elsewhere was a text-scan
#   a docstring mention could fool; now reuses _local_import_module_names().
#   Gave _run_pytest_and_parse an explicit cwd= via the sibling module's new
#   _resolve_pytest_run_cwd() (ratchet: added there, see its own entry),
#   fixing a spurious collection FileNotFoundError from the prior unset cwd.
#   (#EPIC-AProofThatReachedTheCodeByDirectImport/02, BO-2900a-3)
# - 2026-09-28 00:31 [python-coder/BO-2900a-3 rework]: CI regression on PR #925 (Linux): "pytest run unfinished: 2 file(s), returncode 4" for BO-2900a-1 and BO-2900a-3. The 2026-09-25 cwd= fix above anchored the child unconditionally to *test_files*' own common ancestor, but this repo's own pytest.ini (addopts -p scripts.ac_store.pytest_ac_enforcement) lives several directories ABOVE unit_tests/ac_store, so that addopts plugin became unimportable from the anchored cwd -- python -m pytest only puts the subprocess's OWN cwd on sys.path, not the ini's directory. Fixed entirely inside the sibling module's _resolve_pytest_run_cwd() (ratchet: fixed there, see its own DECISION HISTORY entry for the full mechanism); this file's only change is this docstring paragraph. No call site or return contract changed. (#EPIC-AProofThatReachedTheCodeByDirectImport/02, BO-2900a-3)
# - 2026-10-05 07:01 UTC [python-coder]: Move composite orchestration to its own
#   sibling and reuse Python/TypeScript phases. Child coverage stays mandatory;
#   TS children no longer enter pytest. Keep the re-export and runner seams.
#   (#TICKETLESS reason=user-authorized-composite-proof-ci-repair)
# - 2026-12-24 16:00 [python-coder]: ACD-600c-2-i: optional proof_run/resolve so one run reads and runs each thing once; the verdict is still worked out here. (#TICKETLESS reason=acd-600c-2-ac-driven-no-ticket-file)
# - 2026-12-24 18:00 [python-coder]: ACD-600c-2 review fix: The leaf path hands proof_run to the TS phase too; run_vitest_and_parse returns VitestOutcomes. (#TICKETLESS reason=acd-600c-2-review-fix)
# - 2026-12-24 20:00 [python-coder]: _run_pytest_and_parse takes an explicit selection for the run-wide proof. (#TICKETLESS reason=acd-600c-2-second-review-fix)
