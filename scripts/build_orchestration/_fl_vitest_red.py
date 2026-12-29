"""
MODULE: scripts/build_orchestration/_fl_vitest_red.py
GOAL: The red-baseline reader's reading of TypeScript covering tests: run the
    ``.ts`` / ``.tsx`` covers-tagged test files under vitest and classify each
    file red, green or inconclusive, with the failure kind the declared-test
    refusal rule needs (TQ-500f-3-vii).
BUSINESS CONTEXT: verify_red_baseline handed every covers-tagged file to
    pytest. For a ``.spec.ts(x)`` file pytest exits 4 ("file not found"), every
    tag read inconclusive and the gate reported
    ``no_red_outcome_among_new_tests``, so on /build-feature the coder was never
    dispatched for a frontend ticket. Found in the DIAGraph adopter on
    2026-12-09: an epic of 39 tickets, 32 of them ``framework: vitest``, could
    not get past its first frontend ticket.
ARCHITECTURE: TypeScript tags carry no test-function name (done_proof's
    ``_scan_single_ts_file`` sets ``function`` to ``None``), so their identity
    is the FILE: one entry per (file, AC id), whose ``nodeid`` is the file path
    as scanned. A file is newly added when it is absent at the base ref or
    carries no covers tag for that AC there (``ts_tag_newly_added``).

    The run reuses done_proof's own vitest pieces -- the same binary lookup,
    command, launcher and JSON parser that ``run_vitest_and_parse`` is built
    from -- but reads the JSON items itself instead of calling
    ``run_vitest_and_parse``. That function is fail-closed for the done-proof
    gate (a timeout, unparseable output or a file missing from the report all
    read FAILED), which for a RED gate would be fail-open: a run that never
    judged anything would pass as "red". It also returns no failure kind.
    Here a file is red only when the report says it failed; a file missing
    from the report is inconclusive; and a runner that cannot be launched (no
    ``node_modules``, no vitest binary, an OS launch error, a timeout, no JSON
    report) stops the gate with ``js_test_runner_unavailable`` and a refusal
    text that names the cause, never ``no_red_outcome_among_new_tests``.

    Failure kind mirrors done_proof_kind_support's Python rule ("an import,
    name or attribute lookup error ... before any code under test ran"): a
    file that failed with no failed test (the suite failed to load, the usual
    shape of an import of a module that does not exist yet) is an absence red;
    a file whose every failure message is a missing-name error
    (``_ABSENCE_MARKERS``) is an absence red; any other failure is an
    assertion red; a failed file with no failure text has no kind
    (undetermined). A declared covering test (test_spec ``must_catch`` or
    ``angle: discrimination``) is matched to a TypeScript file when the file's
    text contains the declared name (``js_file_declares``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from collections.abc import Callable

from _fl_common import _LOG
from done_proof import (
    JsRunnerUnavailable,
    _build_abs_path_map,
    _build_vitest_command,
    _discover_project_dir,
    _ensure_vitest_binary,
    _execute_vitest,
    _parse_vitest_stdout,
    _vitest_script,
)
from test_enforcement import COVERS_TAG_RE

REASON_UNAVAILABLE = "js_test_runner_unavailable"
_JS_SUFFIXES = frozenset({".ts", ".tsx"})
# The vitest / Vite / React spellings of "the named thing does not exist":
# the TypeScript counterparts of ImportError, ModuleNotFoundError, NameError
# and AttributeError (done_proof_kind_support._ABSENCE_EXCEPTION_TYPES).
_ABSENCE_MARKERS = (
    "ReferenceError",
    "is not defined",
    "is not a function",
    "is not a constructor",
    "Cannot find module",
    "Failed to resolve import",
    "Failed to load url",
    "does not provide an export named",
    "Element type is invalid",
)
_BUCKETS = {"FAILED": "red", "PASSED": "green"}


@dataclass
class JsReading:
    """What the vitest run said about the TypeScript covering tests.

    ``red`` / ``green`` / ``inconclusive`` / ``preexisting`` hold report
    entries ``{"nodeid", "ac_id", "outcome"}``; ``kinds`` maps a red file's
    nodeid to ``"absence"`` or ``"assertion"``; ``declared`` holds the nodeids
    of files carrying a declared test name; ``refusal`` names why vitest could
    not judge the files (``None`` when it did).
    """

    red: list[dict] = field(default_factory=list)
    green: list[dict] = field(default_factory=list)
    inconclusive: list[dict] = field(default_factory=list)
    preexisting: list[dict] = field(default_factory=list)
    kinds: dict[str, str] = field(default_factory=dict)
    declared: set[str] = field(default_factory=set)
    refusal: str | None = None


def is_js_tag(tag: dict) -> bool:
    """True for a covers tag found in a ``.ts`` / ``.tsx`` file."""
    return Path(tag["file"]).suffix in _JS_SUFFIXES


def split_js_tags(tags: list[dict]) -> tuple[list[dict], list[dict]]:
    """``(python_tags, typescript_tags)``, each in scan order."""
    return [t for t in tags if not is_js_tag(t)], [t for t in tags if is_js_tag(t)]


def ts_tag_newly_added(base_content: str | None, ac_id: str) -> bool:
    """File-level partition: absent at the base, or no covers tag for *ac_id* there."""
    if base_content is None:
        return True
    return all(match.group(1) != ac_id for match in COVERS_TAG_RE.finditer(base_content))


def js_file_declares(tag: dict, declared_names: set[str]) -> bool:
    """True when the tag's file text contains one of *declared_names*."""
    if not declared_names:
        return False
    try:
        text = Path(tag["file"]).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        _LOG.warning("verify_red_baseline: cannot read %s for declared names: %s", tag["file"], exc)
        return False
    return any(name in text for name in declared_names)


def _file_level(tags: list[dict]) -> list[dict]:
    """One tag per (resolved file, AC id), first occurrence kept."""
    seen: set[tuple[str, str]] = set()
    out: list[dict] = []
    for tag in tags:
        key = (str(Path(tag["file"]).resolve()), tag["ac_id"])
        if key not in seen:
            seen.add(key)
            out.append(tag)
    return out


def _entry(tag: dict, outcome: str) -> dict:
    """The reader's report entry for a file-level TypeScript tag."""
    return {"nodeid": str(tag["file"]), "ac_id": tag["ac_id"], "outcome": outcome}


def message_kind(messages: list[str]) -> str | None:
    """``"absence"`` when every failure message is a missing-name error, ``"assertion"`` otherwise, ``None`` for none.

    Shared with the wrong-version runs (``_wvr_vitest``), which read one test's messages.
    """
    if not messages:
        return None
    absent = all(any(marker in m for marker in _ABSENCE_MARKERS) for m in messages)
    return "absence" if absent else "assertion"


def _failure_kind(item: dict) -> str | None:
    """``"absence"``, ``"assertion"`` or ``None`` for one failed vitest file item."""
    failed = [a for a in item.get("assertionResults") or [] if isinstance(a, dict) and a.get("status") == "failed"]
    if not failed:
        return "absence" if item.get("message") else None
    return message_kind([str(m) for a in failed for m in a.get("failureMessages") or []])


def _read_item(item: dict | None) -> tuple[str, str | None]:
    """``(outcome, kind)`` for one file's vitest item; a missing item is ERROR."""
    if item is None:
        return "ERROR", None
    status = str(item.get("status", "")).lower()
    if status == "passed":
        return "PASSED", None
    if status != "failed":
        return "SKIPPED", None
    return "FAILED", _failure_kind(item)


def _item_path(item: object) -> str:
    """The file path one vitest JSON item names (same keys done_proof reads)."""
    if not isinstance(item, dict):
        return ""
    return str(item.get("testFilePath") or item.get("file") or item.get("name") or "")


def _launch(project: Path, group: list[Path], name_pattern: str | None = None,
            limit: float | None = None, start: Callable | None = None) -> tuple[dict | None, str | None]:
    """Run vitest on *group* in *project*; ``(parsed_report, None)`` or ``(None, refusal)``.

    *name_pattern* (the wrong-version runs, TQ-500g-1-xix) is passed as ``--testNamePattern`` so
    only the tests whose full name matches it run; ``None`` runs every test in the files.
    *limit* and *start* (TQ-500g-1-xxiv) replace the launcher's time limit and process start.
    """
    names = ", ".join(str(f) for f in group)
    vitest_bin = _vitest_script(project)
    if not vitest_bin.exists() and not (project / "node_modules").is_dir():
        return None, (
            f"vitest cannot judge {names}: {project / 'node_modules'} is missing. Install the "
            "project's JavaScript dependencies there (for example `pnpm install`), then re-run. "
            "The tests were not judged, so this says nothing about whether they are red."
        )
    abs_by_original = _build_abs_path_map(group)
    try:
        _ensure_vitest_binary(vitest_bin)
        cmd = _build_vitest_command(vitest_bin, abs_by_original, group)
        chosen = {k: v for k, v in (("timeout", limit), ("start", start)) if v is not None}
        proc = _execute_vitest(cmd if name_pattern is None else [*cmd, "--testNamePattern", name_pattern], project, **chosen)
    except JsRunnerUnavailable as exc:
        _LOG.warning("verify_red_baseline: vitest unavailable in %s: %s", project, exc)
        return None, f"vitest could not be launched for {names}: {exc}. The tests were not judged."
    if proc is None:
        budget = "" if limit is None else f" of {limit:.1f} s"
        return None, f"vitest did not finish within its time budget{budget} for {names}. The tests were not judged."
    data = _parse_vitest_stdout(proc.stdout)
    if not isinstance(data, dict):
        tail = (proc.stderr or "").strip()[-400:]
        return None, f"vitest printed no JSON report for {names} (exit {proc.returncode}): {tail}"
    return data, None


def run_vitest_for_red(files: list[Path]) -> tuple[dict[str, str], dict[str, str], str | None]:
    """Run vitest once per project directory over *files*.

    Returns:
        ``(outcome_by_file, kind_by_file, refusal)`` -- outcomes are
        ``PASSED`` / ``FAILED`` / ``SKIPPED`` / ``ERROR`` keyed by ``str(file)``;
        *refusal* is set (and the maps empty) when any group could not be judged.
    """
    groups: dict[Path, list[Path]] = {}
    for test_file in files:
        groups.setdefault(_discover_project_dir([test_file]).resolve(), []).append(test_file)
    outcomes: dict[str, str] = {}
    kinds: dict[str, str] = {}
    for project, group in groups.items():
        data, refusal = _launch(project, group)
        if data is None:  # _launch returns a report or a refusal, never both and never neither
            return {}, {}, refusal or f"vitest returned no report for {project}. The tests were not judged."
        items = {str(Path(_item_path(i)).resolve()): i for i in data.get("testResults") or [] if _item_path(i)}
        for test_file in group:
            outcome, kind = _read_item(items.get(str(test_file.resolve())))
            outcomes[str(test_file)] = outcome
            if kind is not None:
                kinds[str(test_file)] = kind
    return outcomes, kinds, None


def read_js_tags(newly_added: list[dict], preexisting: list[dict], declared_names: set[str]) -> JsReading:
    """Judge the TypeScript covering tags; vitest runs only when one is newly added.

    Args:
        newly_added: TypeScript covers tags classified newly added.
        preexisting: TypeScript covers tags classified pre-existing.
        declared_names: Declared test_spec names (``must_catch`` / discrimination).

    Returns:
        The :class:`JsReading`; its ``refusal`` is set when vitest could not judge.
    """
    new, pre = _file_level(newly_added), _file_level(preexisting)
    reading = JsReading()
    if not new:
        reading.preexisting = [_entry(t, "NOT_RUN") for t in pre]
        return reading
    files = list(dict.fromkeys(Path(t["file"]) for t in new + pre))
    outcomes, kinds, refusal = run_vitest_for_red(files)
    if refusal is not None:
        reading.refusal = refusal
        return reading
    for tag in new:
        entry = _entry(tag, outcomes.get(str(tag["file"]), "ERROR"))
        bucket = _BUCKETS.get(entry["outcome"], "inconclusive")
        getattr(reading, bucket).append(entry)
    reading.preexisting = [_entry(t, outcomes.get(str(t["file"]), "ERROR")) for t in pre]
    reading.kinds = kinds
    reading.declared = {str(t["file"]) for t in new if js_file_declares(t, declared_names)}
    return reading


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-09 [python-coder/TQ-500f-3-vii]: New module. The red-baseline
#   reader routes .ts/.tsx covers tags here instead of to pytest, judged at
#   file level with vitest; an unlaunchable runner is its own refusal.
# - 2026-12-09 [python-coder/TQ-500g-1-xix]: _launch takes an optional
#   name pattern (--testNamePattern) and the missing-name rule is exposed
#   as message_kind, both for the wrong-version runs' vitest path
#   (_wvr_vitest). The red-baseline reading is unchanged.
# - 2026-12-25 23:44 [python-coder]: _launch takes a time limit and a process starter. (#fast-lane/TQ-500g-1-xxiv)
# ====================================================================
