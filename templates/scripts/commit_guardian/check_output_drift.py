"""
MODULE: check_output_drift
GOAL: Pre-commit hook — blocks the commit when a built output file in
    .claude/agents/, .claude/skills/, .claude/commands/, or .agents/rules/
    has been directly edited without editing its source-of-truth template.
BUSINESS CONTEXT: The leafcutter package compiles templates into
    output files. If a developer (or agent) edits a built output directly
    instead of the template, the change will be silently overwritten the next
    time build.py runs. This hook (Direction B detection) catches that class
    of drift at commit time. Direction A (template edited without re-running
    build.py) is handled by check_build_drift.py.

OPERATIONAL NOTE — first-time enablement in an existing codebase:
    Before turning this hook on in a codebase that has been edited freely for
    a while, audit pre-existing drift against a clean branch (e.g. compare
    every output_mappings entry's on-disk hash against the template's expected
    output). If any pre-existing drift exists (template and output diverged
    BEFORE the manifest was captured), resolve it FIRST — either by
    regenerating outputs from templates (`build.py --force`) or by promoting
    the richer output back into the template — BEFORE the first epic commit.
    Otherwise the first commit on the next epic will hit drift errors that
    aren't caused by the in-flight work. This bit EPIC-EmbeddedArchDiagrams-
    Hardening tickets 06+07: `.claude/skills/README.md` had pre-existing
    drift; the supervisor had to promote the output back to template mid-
    flight to clear it.
    See retro: docs/retrospectives/EPIC-EmbeddedArchDiagramsHardening.md.
ARCHITECTURE: Reads the ``output_mappings`` section of the
    ``.build_manifest.json`` written by build.py (build_helpers.
    write_build_manifest) at ``package_root / ".build_manifest.json"`` after
    each successful build run. For each staged output file listed in
    output_mappings, computes the SHA-256 of the current on-disk content and
    compares it against the ``expected_output_hash`` recorded at last build
    time. If a mismatch is found the hook exits 1 and names both the
    offending output file and the template the developer should have edited
    instead. Absent manifest, absent output_mappings section, or unknown
    output files all produce a warning (not a block) to avoid false
    positives on fresh clones or intentional one-off outputs.

    MANIFEST RESOLUTION (GE-118b): package_root's directory name is not
    knowable in advance (this repo's own checkout is "leafcutter-ai"; a
    consumer install may name it anything), so the manifest path is never
    built from a hardcoded package-directory segment. The layout-independent
    search order (git toplevel, then the structurally-derived workspace root,
    then that root's immediate subdirectories) now lives in the shared
    ``_resolve_root`` module (pr-reviewer H-2 follow-up, GE-113c-1-vi):
    ``_resolve_manifest_path`` below is a thin alias onto
    ``_resolve_root.resolve_manifest_path``. check_build_drift.py and
    check_agent_registry.py import the SAME implementation — see that
    module's own docstring for why a third, independently-drifting copy was
    rejected (and why it lives in ``_resolve_root.py`` rather than a new
    sibling module).

    UNCOMPARABLE REPORTING (BP-100k-3): an output file absent from
    output_mappings is reported as a declared exemption (``UNCOMPARABLE:
    EXEMPT <key> ground=<ground>``) or a coverage gap (``UNCOMPARABLE: GAP
    <key> action=run build.py to register it``) — never a silent INFO line.
    Both are counted in the ``RESULT verified=<N> uncomparable=<M>
    drifted=<D> missing=<X>`` line, but only GAPS drive the exit verdict (0
    clean / 1 drift / 2 gap-only — see ``main()``): a declared, grounded
    exemption is reported but never blocks, per BP-100k-3-i.yaml's own
    criterion, which permits any exempt count on a freshly built tree. The
    exemption registry is read from ``drift_gate_exemption_registry`` in
    ``commit_guardian.json`` (colocated with this hook) or
    ``HOOK_TEST_CONFIG`` for testing — the SAME registry check_build_drift.py
    reads (AC-5). An entry with no non-blank ``ground`` is rejected
    (``REJECTED EXEMPTION ENTRY: <key> reason=no ground stated``) and falls
    through to the GAP form.

    MISSING-OUTPUT REPORTING (BP-100n-1): an output_mappings key whose file
    has been deleted from disk is a THIRD, distinct case from the two above
    — the key is neither ungrounded (no exemption question applies) nor
    unregistered (it IS in output_mappings). It is reported as
    ``UNCOMPARABLE: MISSING <key> reason=recorded but not found on disk``,
    counted in its own ``missing=<X>`` RESULT field (never folded into
    ``verified`` or ``uncomparable``), and always drives a non-clean,
    non-zero exit — deletion is the most complete form of drift there is.

    UNREADABLE-OUTPUT REPORTING (adversarial review round 2, B-2): an
    output_mappings key that IS present on disk but cannot be hash-compared
    — a permission error (e.g. ``chmod 000``) or the path resolving to
    something other than a regular file — is a FOURTH, distinct case: not
    deleted (so not MISSING), not unregistered (so not a GAP/EXEMPT
    question), just uncomparable in the purest sense. Reported as
    ``UNCOMPARABLE: UNREADABLE <key> reason=<detail>``, counted in its own
    ``unreadable=<Y>`` RESULT field, and always drives a non-clean, non-zero
    exit with the same severity as MISSING — a check that cannot read an
    artifact must not report a pass for it. The RESULT line is
    ``RESULT verified=<N> uncomparable=<M> exempt=<E> gaps=<G> drifted=<D>
    missing=<X> unreadable=<Y>`` (``unreadable`` appended last so existing
    positional parsers of the earlier fields are unaffected).

    KEPT EDITS (BP-1500g-2-iii): where the installed folders are copies,
    build.py keeps an item the adopter edited and names it, so "re-run
    build.py" cannot clear its drift. The build records what it kept in the
    entry: ``kept_hash`` (the file's content), ``carried_hash`` (the same edit
    copied into the ``.gemini`` mirror) and ``kept_absent`` (a file of a kept
    item it did not install). A file in exactly that state is accepted and one
    ``KEPT <item>`` line is printed. Any change since that build blocks again,
    and an entry without these fields is judged as before. None of them is
    ``expected_output_hash``: a kept edit never becomes the package's version.

    DRIFT-EXEMPT REPORTING: an output_mappings key that IS present, IS
    readable, and WAS hash-compared, but whose hash no longer matches, is
    normally a drift violation. When that same key carries a valid entry in
    ``drift_gate_exemption_registry``, it is reported as ``DIRECT-DRIFT:
    EXEMPT <key> ground=<ground>`` and counted in ``uncomparable`` (and so in
    the derived ``exempt`` field) instead of in ``violations`` — leaving
    ``gaps`` untouched, so it does not block. The label is deliberately NOT
    ``UNCOMPARABLE: EXEMPT``: that form names an UNREGISTERED artifact (a
    registration question), whereas this one names a registered artifact
    whose comparison ran and failed (a content question).

    Two trade-offs this branch knowingly accepts, recorded here because the
    2026-10-05 DECISION HISTORY entry points at this section for them:

    1. It WIDENS what a registry entry can excuse. Before it, an entry could
       only excuse an UNREGISTERED artifact, because Pass 1 and Pass 2 key
       sets are disjoint by construction; the same entry now also excuses
       that key's drift once build.py starts recording it. The
       ``__drift_gate_exemption_registry_doc`` block in commit_guardian.json
       warns the registry "is not a way to silence a finding the gate got
       right" — the per-key scoping and the non-blank-ground requirement are
       what keep this narrow rather than a blanket drift switch.
    2. It counts the exempted artifact in BOTH ``verified`` and
       ``uncomparable``, which ``ScanResult``'s own docstring says never
       happens ("verified ... Never includes uncomparable artifacts (AC-4)";
       "uncomparable: Count of artifacts neither found in the manifest ...
       nor validly declared exempt" — a drift-exempt key IS in the
       manifest). The precedent-following alternative is a separate
       ``drift_exempt`` field on ``ScanResult`` plus its own RESULT column,
       the way ``unreadable`` was added in B-2 for exactly this "belongs in
       no existing bucket" reason. Left as-is pending that decision; the
       ``uncomparable == gaps + exempt`` identity every consumer computes
       off still holds either way.

    An empty ``output_mappings`` section is NOT itself treated as a clean
    run (B-1): the ``verified == 0`` floor in ``check_output_drift()`` fires
    whether the manifest recorded zero mappings outright or recorded some
    that all failed to resolve — see that function's docstring.

    IMPORT FALLBACK: some synthetic test fixtures deploy this hook file alone
    rather than the whole scripts/commit_guardian/ tree (the real build.py
    always deploys the directory verbatim, so the fallback never fires in
    production). Without ``_drift_exemptions`` the hook degrades to "every
    uncomparable artifact is a GAP, never a declared exemption" instead of
    crashing. The fallback ``_ScanResult`` MUST mirror
    ``_drift_exemptions.ScanResult`` field-for-field: it is the path that runs
    precisely when nothing else can catch a mismatch, so a missing field would
    raise TypeError at the one moment the degraded path is needed.

    LAYOUT AND WHY THERE IS NO NEW SIBLING MODULE (2026-10-08 size paydown):
    the file was 630 measured lines against a 400 limit. ``#`` comments are
    measured but docstrings are not, so the prose that used to sit in
    function-body comments now lives in the docstrings of the functions it
    explains (nothing was deleted), and the three oversized functions were
    split along their own seams: ``_scan_output_files`` into Pass 1
    (``_scan_unrecorded``) and Pass 2 (``_reconcile_recorded`` over
    ``_hash_recorded``); ``check_output_drift`` into
    ``_load_mappings_or_verdict`` / ``_print_result_line`` / ``_verdict``;
    ``main`` into ``_manifest_blocker`` / ``_default_floor_dirs``. All of it
    is output-drift-specific, so it was NOT put in the shared
    ``_drift_exemptions`` (also imported by check_build_drift.py) or
    ``_resolve_root``. The file census (BP-100k-3-vii: os.walk pruning of
    nested worktrees and git-ignored paths) is the one exception: it lives in
    the private ``_drift_scan_population`` sibling, imported with an rglob
    fallback for minimal-deploy fixtures. Stderr lines and exit codes unchanged.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import logging

from _resolve_root import resolve_manifest_path as _resolve_manifest_path
from _resolve_root import is_location_keyed as _is_location_keyed
from _resolve_root import report_could_not_read as _report_could_not_read

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")

try:
    from _drift_exemptions import (
        ScanResult as _ScanResult,
        gap_remedy as _gap_remedy,
        package_root_from_manifest as _package_root_from_manifest,
        load_exemption_registry as _load_exemption_registry,
        validate_exemption_registry as _validate_exemption_registry,
    )
except ImportError:
    # Deploy-manifest gap fallback — see IMPORT FALLBACK in the module docstring.
    from typing import NamedTuple

    logger.warning(
        "_drift_exemptions module not found alongside check_output_drift.py; "
        "exemption registry disabled for this run."
    )

    class _ScanResult(NamedTuple):  # type: ignore[no-redef]
        verified: int
        uncomparable: int
        gaps: int
        missing: int
        violations: list
        unreadable: int = 0

    def _load_exemption_registry(_gate_name: str) -> list:  # type: ignore[misc]
        return []

    def _validate_exemption_registry(_entries: list) -> dict[str, str]:  # type: ignore[misc]
        return {}

    def _gap_remedy(_key: str, _package_root: "Path | None") -> str:  # type: ignore[misc]
        return "run build.py to register it"

    def _package_root_from_manifest(_manifest: Path, _root: Path) -> "Path | None":  # type: ignore[misc]
        return None

try:
    from _drift_scan_population import collect_output_files as _collect_output_files
except ImportError:
    # Sibling absent (minimal-deploy fixture): unfiltered census, no pruning.
    def _collect_output_files(output_dirs: list, _repo_root: Path, _mappings: dict) -> list:  # type: ignore[misc]
        """Fallback census: every real file under the dirs, minus ``__pycache__``."""
        seen = {f for d in output_dirs if d.is_dir() for f in d.rglob("*")}
        return sorted(f for f in seen if f.is_file() and "__pycache__" not in f.parts)

_HOOK_FILE = Path(__file__).resolve()
_GATE_NAME = "check-output-drift"


def _err(message: str = "") -> None:
    """Write one line to stderr, the hook's only diagnostic channel.

    Args:
        message: Text to print; an empty string emits a bare blank line.
    """
    print(message, file=sys.stderr)


def _sha256_of_file(path: Path) -> str:
    """Compute the SHA-256 hex digest of a file's content.

    Line endings are normalised to LF before hashing so that the result
    matches the hash stored in the build manifest, which is computed from
    the template compiler's LF-only output.  On Windows, git may write CRLF
    to disk even when the manifest was generated with LF content; normalising
    here avoids spurious drift violations on Windows workstations.

    Args:
        path: Absolute path to the file to hash.

    Returns:
        Lowercase hexadecimal SHA-256 digest string.
    """
    raw = path.read_bytes()
    normalised = raw.replace(b"\r\n", b"\n")
    return hashlib.sha256(normalised).hexdigest()


def _load_manifest(manifest_path: Path) -> dict | None:
    """Load the build manifest JSON file.

    Args:
        manifest_path: Absolute path to .build_manifest.json.

    Returns:
        Parsed manifest dict, or None if the file does not exist or cannot be
        parsed.
    """
    if not manifest_path.exists():
        return None
    try:
        return json.loads(manifest_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        _err(f"check-output-drift: WARNING — cannot read manifest {manifest_path}: {exc}")
        return None


def _derive_scan_dirs(
    repo_root: Path, output_mappings: dict, floor_dirs: list[Path]
) -> list[Path]:
    """Return every directory the gate must scan for deployed outputs.

    The scan set is the union of two sources:

    1. The parent directory of every key the manifest records. This is what
       makes the manifest and the gate structurally unable to disagree about
       WHERE outputs live: if the build records an output, its directory is
       scanned by construction, and any unrecorded sibling sitting in that
       same directory is therefore reported as a gap rather than ignored.
    2. ``floor_dirs`` — the canonical tool directories, retained so that an
       empty or truncated manifest cannot shrink the scan to nothing and
       thereby manufacture a clean run.

    Deriving (1) rather than hardcoding it is the direct fix for BP-100k-2's
    failure mode: ``.agents/rules`` was hardcoded here while the build wrote
    to ``<output_root>/.agents/rules``, so 16 real deployed files were scanned
    by no gate at all and 16 manifest keys were never looked up. Because
    ``_collect_output_files`` skips directories that do not exist, that
    disagreement produced neither a GAP nor an EXEMPT line — it was silent.
    A hardcoded list can drift from the build; a derived one cannot.

    Defensive: a malformed key such as an absolute path or one using ".."
    must not widen the scan outside the tree the manifest describes, so a
    candidate that is not under ``repo_root`` is skipped.

    Args:
        repo_root: Absolute path every manifest key is relative to.
        output_mappings: The manifest's ``output_mappings`` dict.
        floor_dirs: Canonical directories always scanned regardless of
            manifest contents.

    Returns:
        Sorted list of unique absolute directory paths to scan.
    """
    dirs: set[Path] = set(floor_dirs)
    for key in output_mappings:
        candidate = (repo_root / key).parent
        try:
            candidate.relative_to(repo_root)
        except ValueError:
            continue
        dirs.add(candidate)
    return sorted(dirs)


def _make_output_key(output_path: Path, repo_root: Path) -> str:
    """Return the manifest output_mappings key for an output file.

    Keys use forward slashes and are relative to the repo root, matching the
    format written by build.py's _compute_output_mappings().

    Args:
        output_path: Absolute path to the output file.
        repo_root: Absolute path to the repository root.

    Returns:
        Forward-slash relative path string used as the output_mappings key.
    """
    return output_path.relative_to(repo_root).as_posix()


def _scan_unrecorded(
    output_files: list[Path],
    output_mappings: dict,
    repo_root: Path,
    exemptions: dict[str, str],
    package_root: Path | None = None,
) -> tuple[int, int]:
    """Pass 1: name real on-disk files ABSENT from the manifest (gap/exempt).

    This is the ONLY thing the walk-derived ``output_files`` still drives:
    naming a real, deployed file the manifest never recorded. Each such file
    prints ``UNCOMPARABLE: EXEMPT`` (valid registry ground) or
    ``UNCOMPARABLE: GAP``.

    A scanned path outside ``repo_root`` cannot arise from the derived scan
    dirs (always repo_root-relative), but a caller-supplied ``output_dirs``
    could in principle produce one. It was once skipped silently; it is now
    named on an ``UNCOMPARABLE: UNREADABLE`` line (B-2's "never skipped
    silently") — but deliberately NOT added to any returned count, exactly as
    before this refactor.

    Args:
        output_files: Absolute paths to the output files to check.
        output_mappings: The manifest's output_mappings section.
        repo_root: Repository root used to form relative manifest keys.
        exemptions: Valid declared-exemption map (key -> ground text).
        package_root: Package root used to decide whether the build can
            produce an unrecorded file (BP-100k-3-ii); None keeps the build remedy.

    Returns:
        ``(uncomparable, gaps)`` — ``uncomparable`` is gaps plus exempt.
    """
    uncomparable = gaps = 0
    for out_path in output_files:
        try:
            out_key = _make_output_key(out_path, repo_root)
        except ValueError:
            _err(f"UNCOMPARABLE: UNREADABLE {out_path} reason=path is outside repo_root {repo_root}")
            continue
        if out_key in output_mappings:
            continue
        uncomparable += 1
        ground = exemptions.get(out_key)
        if ground:
            _err(f"UNCOMPARABLE: EXEMPT {out_key} ground={ground}")
        else:
            gaps += 1
            _err(f"UNCOMPARABLE: GAP {out_key} action={_gap_remedy(out_key, package_root)}")
    return uncomparable, gaps


def _hash_recorded(out_key: str, out_path: Path) -> tuple[str, str | None]:
    """Resolve one recorded key DIRECTLY against disk and hash it if possible.

    Deliberately independent of ``output_files``/the walk: a manifest key is
    resolved by stat-ing ``repo_root/key`` itself, so a key that is present
    but unreadable, or present as something other than a regular file, cannot
    silently avoid every bucket.

    - Absent from disk: ``missing`` (BP-100n-1) — deletion is the most
      complete form of drift there is.
    - Present but not a regular file (a directory, FIFO, symlink to a
      directory): ``unreadable`` — not deleted (a bare ``.exists()`` is True
      for a directory too) and not a permission error, but just as
      uncomparable: there is no file content to hash.
    - Present but ``OSError`` while reading (e.g. ``chmod 000``): ``unreadable``
      (B-2) — the purest "could not compare" case, which must land in a
      counted, verdict-affecting bucket, never in none.

    Args:
        out_key: The manifest key (printed in diagnostics).
        out_path: ``repo_root / out_key``.

    Returns:
        ``(status, hash)`` where status is ``"missing"``, ``"unreadable"`` or
        ``"verified"``; hash is the digest only for ``"verified"``.
    """
    if not out_path.exists():
        _err(f"UNCOMPARABLE: MISSING {out_key} reason=recorded but not found on disk")
        return "missing", None
    if not out_path.is_file():
        _err(f"UNCOMPARABLE: UNREADABLE {out_key} reason=path exists but is not a regular file")
        return "unreadable", None
    try:
        return "verified", _sha256_of_file(out_path)
    except OSError as exc:
        _err(f"UNCOMPARABLE: UNREADABLE {out_key} reason={exc}")
        return "unreadable", None


def _kept_by_build(entry: object, out_path: Path, current_hash: str | None) -> bool:
    """Whether the file is exactly what the last build kept (see KEPT EDITS).

    Args:
        entry: The key's output_mappings entry.
        out_path: The recorded file.
        current_hash: Its hash, or None to ask about a file that is not there.

    Returns:
        True only for the recorded kept or carried content, or for a file the
        build left uninstalled inside a kept item and that is still absent.
    """
    if not isinstance(entry, dict):
        return False
    if current_hash is None:
        absent = not out_path.exists() and not out_path.is_symlink()
        return entry.get("kept_absent") is True and absent
    return current_hash in (entry.get("kept_hash"), entry.get("carried_hash"))


def _print_kept(accepted: dict[str, dict]) -> None:
    """Print one non-blocking line per item accepted as kept by the build.

    Args:
        accepted: Accepted manifest entries by key; a skill folder is one item, and
            so is its mirror, unless the mirror holds an edit of its own.
    """
    items = set()
    for key, entry in accepted.items():
        parts = key.split("/")
        if len(parts) < 3:
            items.add(key)
            continue
        family = "commands" if parts[:2] == [".gemini", "workflows"] else parts[1]
        name = parts[2] if family == "skills" else "/".join(parts[2:])
        own_edit = parts[0] == ".gemini" and "kept_hash" in entry and "carried_hash" not in entry
        items.add(f".gemini/{parts[1]}/{name}" if own_edit else f"{family}/{name}")
    for item in sorted(items):
        _err(f"{_GATE_NAME}: KEPT {item} - your edited copy, kept by the last build (not blocking)")


def _reconcile_recorded(
    output_mappings: dict, repo_root: Path, exemptions: dict[str, str]
) -> tuple[dict[str, int], int, list[tuple[str, str]]]:
    """Pass 2: reconcile EVERY recorded key against disk (see RECONCILIATION).

    Every key lands in EXACTLY ONE of verified / drifted (a violation) /
    missing / unreadable. A hash mismatch on a key carrying a valid exemption
    is reported as ``DIRECT-DRIFT: EXEMPT <key> ground=<ground>`` and counted
    in the returned drift-exempt total instead of as a violation (see
    DRIFT-EXEMPT REPORTING in the module docstring).

    Args:
        output_mappings: The manifest's output_mappings section.
        repo_root: Repository root every key is relative to.
        exemptions: Valid declared-exemption map (key -> ground text).

    Returns:
        ``(counts, drift_exempt, violations)``: ``counts`` maps
        ``verified``/``unreadable``/``missing`` to totals; ``violations`` is
        a list of ``(output_key, template_key)`` pairs.
    """
    counts = {"verified": 0, "unreadable": 0, "missing": 0}
    drift_exempt = 0
    violations: list[tuple[str, str]] = []
    location_keyed = 0
    accepted: dict[str, dict] = {}
    for out_key, entry in output_mappings.items():
        if _is_location_keyed(out_key) and not (repo_root / out_key).exists():
            # BP-1500d-2: an entry keyed to the place the record was written
            # (absolute, or reaching outside the project) that no longer
            # resolves is an UNREADABLE record, not a deleted artifact.
            counts["unreadable"] += 1
            location_keyed += 1
            continue
        if _kept_by_build(entry, repo_root / out_key, None):
            accepted[out_key] = entry
            continue
        status, current_hash = _hash_recorded(out_key, repo_root / out_key)
        counts[status] += 1
        if status != "verified":
            continue
        fields = entry if isinstance(entry, dict) else {}
        if current_hash == fields.get("expected_output_hash", ""):
            continue
        if _kept_by_build(entry, repo_root / out_key, current_hash):
            accepted[out_key] = entry
            continue
        ground = exemptions.get(out_key)
        if ground:
            drift_exempt += 1
            _err(f"DIRECT-DRIFT: EXEMPT {out_key} ground={ground}")
        else:
            violations.append((out_key, fields.get("template", "<unknown>")))
    _print_kept(accepted)
    if location_keyed:
        _err(
            f"{_GATE_NAME}: UNREADABLE - COULD NOT READ the record {repo_root / '.build_manifest.json'} "
            f"for the project at {repo_root} has {location_keyed} entr(ies) keyed to "
            "the location it was written in (absolute or outside the project), "
            "which do not resolve here. The record did not travel with the "
            "project; re-run build.py in this project to rewrite it."
        )
    return counts, drift_exempt, violations


def _scan_output_files(
    output_files: list[Path],
    output_mappings: dict,
    repo_root: Path,
    exemptions: dict[str, str],
    package_root: Path | None = None,
) -> _ScanResult:
    """Compare output hashes against output_mappings, reporting uncomparables.

    RECONCILIATION INVARIANT (adversarial review round 2, B-2 + the
    reconciliation finding it was unified with): every key in
    ``output_mappings`` must land in EXACTLY ONE of verified / drifted
    (a violation) / missing / unreadable. Pass 2 (``_reconcile_recorded``)
    resolves each manifest key DIRECTLY against disk rather than relying on
    whether ``output_files`` — built from ``rglob()`` over the scan
    directories — happened to enumerate it. Before this fix, "seen by
    rglob() and comparable" was the only path into ``verified``/violations,
    so any manifest key that existed-but-was-unreadable (``chmod 000``),
    or whose path had been replaced by a directory/FIFO/symlink-to-directory,
    fell through EVERY bucket: not verified, not a gap, not exempt, and
    ``.exists()`` still returned True for a directory so it was not "missing"
    either — the run reported clean because nothing OTHER than "verified"
    could describe what happened to it. Pass 1 (``_scan_unrecorded``) keeps
    its original, narrower job: finding real on-disk files ABSENT from the
    manifest (gap/exempt detection) — it has nothing to do with whether a
    RECORDED key is comparable. Pass 1 output is printed before Pass 2's.

    Args:
        output_files: Absolute paths to the output files to check.
        output_mappings: The manifest's output_mappings section.
        repo_root: Repository root used to form relative manifest keys.
        exemptions: Valid declared-exemption map (key -> ground text) from
            ``_validate_exemption_registry``.
        package_root: Package root forwarded to ``_scan_unrecorded`` so the
            GAP remedy reflects whether the build can produce the file.

    Returns:
        The scan outcome (see ``_ScanResult``). Prints one ``UNCOMPARABLE:``
        line per output absent from output_mappings, one
        ``UNCOMPARABLE: MISSING`` line per output_mappings key recorded but
        absent from disk (BP-100n-1), and one ``UNCOMPARABLE: UNREADABLE``
        line per recorded key present on disk but not hash-comparable (B-2).
    """
    uncomparable, gaps = _scan_unrecorded(
        output_files, output_mappings, repo_root, exemptions, package_root
    )
    counts, drift_exempt, violations = _reconcile_recorded(output_mappings, repo_root, exemptions)
    return _ScanResult(
        verified=counts["verified"],
        uncomparable=uncomparable + drift_exempt,
        gaps=gaps,
        missing=counts["missing"],
        violations=violations,
        unreadable=counts["unreadable"],
    )


def _load_output_mappings(manifest_path: Path) -> dict | None:
    """Load the manifest and return its output_mappings section.

    Centralises the two legacy warn-and-skip edge cases (manifest absent;
    output_mappings section absent) so ``check_output_drift()`` and
    ``main()`` share one implementation instead of two copies.

    Args:
        manifest_path: Path to .build_manifest.json written by build.py.

    Returns:
        The output_mappings dict, or None if the manifest or the section is
        absent/malformed (a WARNING is printed to stderr in either case).
    """
    manifest = _load_manifest(manifest_path)
    if manifest is None:
        _err(
            "check-output-drift: WARNING — .build_manifest.json not found. "
            "Run build.py to generate it. Skipping output drift check."
        )
        return None
    output_mappings = manifest.get("output_mappings")
    if not isinstance(output_mappings, dict):
        _err(
            "check-output-drift: WARNING — manifest has no output_mappings section. "
            "Re-run build.py to regenerate the manifest with Direction B support. "
            "Skipping output drift check."
        )
        return None
    return output_mappings


def _print_blocked_block(violations: list[tuple[str, str]]) -> None:
    """Print the BLOCKED diagnostic block for directly-edited outputs.

    Args:
        violations: (output_key, template_key) pairs whose current hash
            differs from the expected hash.
    """
    _err(
        "\n[check-output-drift] BLOCKED — output file(s) were directly edited "
        "instead of their source templates:\n"
    )
    for out_key, tpl_key in violations:
        _err(f"  output:   {out_key}")
        _err(f"  template: {tpl_key}")
        _err()
    _err(
        "Fix: Edit the template at the path shown above, re-run\n"
        "  build.py  (or: python leafcutter/scripts/build.py --force)\n"
        "then stage both the template and the updated output.\n"
    )


def _load_mappings_or_verdict(manifest_path: Path) -> tuple[dict | None, int]:
    """Load ``output_mappings`` or decide the early exit code.

    Edge cases, in order:

    - Manifest genuinely absent from disk (fresh clone, never built): warn,
      verdict 0 — no false-block on first-time setup.
    - Manifest present but unparseable (``_load_manifest`` already printed the
      "cannot read manifest" WARNING with the parse error): INDETERMINATE,
      verdict 2 (H-1) — a broken build artifact, never treated like the
      absent-manifest fresh-clone case.
    - Manifest present with no valid ``output_mappings`` section:
      INDETERMINATE, verdict 2 (H-1).

    Args:
        manifest_path: Path to .build_manifest.json written by build.py.

    Returns:
        ``(output_mappings, 0)`` when the scan should proceed, otherwise
        ``(None, exit_code)``.
    """
    if not manifest_path.exists():
        _err(
            f"{_GATE_NAME}: WARNING — .build_manifest.json not found at "
            f"{manifest_path}. Run build.py to generate it. Skipping output "
            "drift check."
        )
        return None, 0
    manifest = _load_manifest(manifest_path)
    if manifest is None:
        _err(
            f"{_GATE_NAME}: INDETERMINATE - manifest at {manifest_path} "
            "exists but could not be parsed as JSON. This gate cannot "
            "verify anything against a build artifact it cannot read, so "
            "this run is not clean."
        )
        return None, 2
    output_mappings = manifest.get("output_mappings")
    if not isinstance(output_mappings, dict):
        _err(
            f"{_GATE_NAME}: INDETERMINATE - manifest at {manifest_path} "
            "exists but has no valid output_mappings section. Re-run "
            "build.py to regenerate the manifest with Direction B support; "
            "this gate cannot verify anything until it does."
        )
        return None, 2
    return output_mappings, 0


def _print_result_line(result: _ScanResult) -> None:
    """Print the aggregate ``RESULT`` summary line to stderr.

    ``uncomparable`` is retained as the gaps+exempt total so BP-100k-3's
    "states a non-zero count of artifacts it could not compare" clause reads
    off one number, while ``exempt`` and ``gaps`` break that total down.
    Without the breakdown the two counts were indistinguishable, which put
    BP-100k-3 ("a non-zero uncomparable count must not describe the run as
    clean") in apparent contradiction with BP-100k-3-i ("each gate reports the
    run as clean and exits zero" on a freshly built tree that legitimately
    carries grounded exemptions). Reporting them separately lets both hold:
    only GAPS drive the verdict.

    ``drifted`` is the total count of artifacts whose on-disk content no
    longer matches what was recorded — a hash mismatch AND a deletion are both
    instances of that (BP-100n-1: "deletion is the most complete form of
    drift there is"). ``missing`` is then reported as its own field breaking
    that total down, mirroring the ``uncomparable = gaps + exempt`` pattern
    (BP-100k-3) rather than a sixth, independent bucket.

    Args:
        result: The scan outcome to summarise.
    """
    exempt_count = result.uncomparable - result.gaps
    drifted_total = len(result.violations) + result.missing
    _err(
        f"{_GATE_NAME}: RESULT verified={result.verified} "
        f"uncomparable={result.uncomparable} exempt={exempt_count} "
        f"gaps={result.gaps} drifted={drifted_total} "
        f"missing={result.missing} unreadable={result.unreadable}"
    )


def _verdict(result: _ScanResult, output_mappings: dict, manifest_path: Path) -> int:
    """Turn a scan outcome into the hook's exit code (0 / 1 / 2).

    A deleted, still-recorded output (BP-100n-1) and an unreadable,
    still-recorded output (B-2) are both the most complete forms of "could not
    vouch for this content" there is — exit 1, the same BLOCKED severity as a
    hash-mismatch violation, never merely an uncomparable gap (a coverage
    question, not a content question).

    The ``verified == 0`` floor: a run that compared nothing must not exit as
    if it had compared everything (BP-100k-3 it_requirements; sharpened by B-1
    in round 2). Reaching it means either every recorded mapping failed to
    resolve to a file on disk, OR ``output_mappings`` was itself the empty
    dict ``{}`` — the latter is INCLUDED, not exempted: an empty
    ``output_mappings`` is evidence Direction B detection produced nothing to
    compare, exactly as blind as "compared 0 of N". Observed live at
    verified=0 against 275 recorded mappings before this floor existed, and
    again against an EMPTY ``output_mappings`` once build_helpers.py started
    existence-gating every section of ``_compute_output_mappings()`` (B-1).
    The floor is safe for a direct caller scanning a deliberately narrow
    ``output_dirs`` subset: every existing direct caller's fixture manifest
    only records mappings for the files it places under that same subset.

    Args:
        result: The scan outcome.
        output_mappings: The manifest's output_mappings (for the floor text).
        manifest_path: Manifest path, named in the floor diagnostic.

    Returns:
        1 when drifted/missing/unreadable; 2 when only gaps, or when nothing
        was verified; otherwise 0.
    """
    if result.violations or result.missing or result.unreadable:
        return 1
    if result.gaps:
        return 2
    if result.verified == 0:
        if output_mappings:
            detail = f"the build manifest records {len(output_mappings)} output mapping(s)"
        else:
            detail = (
                "the build manifest records ZERO output mappings — "
                "Direction B detection produced nothing to compare this run"
            )
        _err(
            f"{_GATE_NAME}: BLOCKED - compared 0 artifacts while {detail}. "
            f"The gate could not verify anything, so this run is not clean. "
            f"Re-run build.py, or check that the manifest at {manifest_path} "
            f"describes the tree being scanned."
        )
        return 2
    return 0


def check_output_drift(
    output_dirs: list[Path],
    manifest_path: Path,
    repo_root: Path,
) -> int:
    """Compare on-disk output hashes against the build manifest output_mappings.

    THE ONE CONTRACT (BP-100k-3 remediation, 2026-08-25): this function IS the
    scan+report+verdict implementation ``main()`` runs — ``main()`` only
    resolves the manifest path and derives ``output_dirs`` before calling this
    function by keyword, exactly as any other direct caller would. Before this
    fix, ``main()`` duplicated this entire scan inline and never called this
    function at all, so this function's own body still implemented an older,
    permissive contract (return 0 even with undeclared gaps; no RESULT line).
    A caller that imported and invoked ``check_output_drift()`` directly —
    this module's own docstring named ``test_bp100_drift_docs_compile.py`` as
    exactly such a caller — got a silent "clean" verdict on a tree with an
    unrecorded, undeclared output, while running the same hook as a subprocess
    via ``main()`` correctly blocked. Two contracts for the same gate is
    precisely how the next drift-gate regression would hide: whichever code
    path a caller happens to take decides whether drift is caught at all.

    For each output file under ``output_dirs``, looks up its expected hash in
    ``manifest["output_mappings"]``. Reports a drift violation when the current
    on-disk content hash does not match the expected hash. An output absent
    from output_mappings is reported per the BP-100k-3 UNCOMPARABLE contract
    (declared exemption or coverage gap — see module docstring) rather than a
    silent INFO line, and is counted in the same aggregate ``RESULT
    verified=<N> uncomparable=<M> exempt=<E> gaps=<G> drifted=<D> missing=<X>``
    line ``main()`` prints — this function prints it directly so a direct
    caller sees the identical summary a pre-commit run would. A key IN
    output_mappings whose file is absent from disk is reported as its own
    ``UNCOMPARABLE: MISSING`` verdict (BP-100n-1) — deletion is drift too,
    and the most complete form of it: never folded into ``verified`` (it
    plainly was not verified) or into ``uncomparable``/``gaps`` (a declared
    exemption or coverage gap is a registration question; a deleted,
    still-recorded artifact is a content question with a different remedy —
    restore the file or remove the record).

    Edge-case handling:
    - Manifest genuinely absent from disk (fresh clone, never built): warn
      and return 0 — no false-block on first-time setup.
    - Manifest present but unparseable, or present with no valid
      ``output_mappings`` section: INDETERMINATE, return 2 (adversarial
      review round 2, H-1). A present-but-corrupt manifest is a broken build
      artifact, not a fresh-clone absence, and this gate cannot vouch for a
      tree it could not compare against ground truth — mirrors the posture
      ``check_hook_trigger_reachability.py`` already uses for the identical
      condition.
    - Output file in output_mappings but missing on disk: reported as
      ``UNCOMPARABLE: MISSING`` and counted in ``missing`` (BP-100n-1); never
      described as clean, never counted as verified.
    - Output file in output_mappings, present on disk, but unreadable
      (permission error) or not a regular file (directory/FIFO/symlink to a
      directory): reported as ``UNCOMPARABLE: UNREADABLE`` and counted in
      ``unreadable`` (B-2); never described as clean, never counted as
      verified.
    - A run that compared zero artifacts is treated as "could not verify
      anything" (BLOCKED, return 2), not as clean — see the
      ``verified == 0`` floor in ``_verdict``. This fires even when
      ``output_mappings`` itself is the empty dict ``{}`` (B-1): an empty
      output_mappings from a build that had templates to deploy is itself
      the loudest possible signal that Direction B detection is blind this
      run, not evidence the tree is clean.

    Args:
        output_dirs: Directories to scan for output files.
        manifest_path: Path to .build_manifest.json written by build.py.
        repo_root: Repository root used to form relative manifest keys.

    Returns:
        0 when gaps == 0, drifted == 0, missing == 0, and unreadable == 0
        (clean — a declared, grounded exemption does NOT block; see module
        docstring); 1 when drifted > 0, missing > 0, or unreadable > 0
        (BLOCKED — a recorded-but-absent output is drift (BP-100n-1), and a
        recorded-but-uncomparable output is treated with the same severity
        (B-2)); 2 when none of the above and gaps > 0 (an undeclared
        uncomparable artifact — AC-4), or when the scan verified zero
        artifacts (see DECISION HISTORY), or when the manifest exists but is
        corrupt / has no valid output_mappings section (H-1, INDETERMINATE).
    """
    output_mappings, early_exit = _load_mappings_or_verdict(manifest_path)
    if output_mappings is None:
        return early_exit

    output_files = _collect_output_files(output_dirs, repo_root, output_mappings)
    exemptions = _validate_exemption_registry(_load_exemption_registry(_GATE_NAME))
    package_root = _package_root_from_manifest(manifest_path, repo_root)
    result = _scan_output_files(output_files, output_mappings, repo_root, exemptions, package_root)

    if result.violations:
        _print_blocked_block(result.violations)
    _print_result_line(result)
    return _verdict(result, output_mappings, manifest_path)


def _manifest_blocker(manifest: dict) -> str | None:
    """Return the BLOCKED message when build.py recorded a computation failure.

    Two manifest fields are honoured, in this order:

    - ``output_mappings_error``: build.py records the reason output_mappings
      could not be computed rather than leaving an empty dict for the gate to
      misread as "nothing to police". Direction B is unavailable, so the run
      cannot be described as clean no matter what the scan finds.
    - ``output_mappings_skipped_sections``: a PARTIAL failure — one section
      (e.g. agents/commands/workflows/hooks) could not be enumerated while the
      rest completed and returned a normal-looking dict. Nothing else would
      ever notice: every file under the skipped section's directories would
      simply never appear as a key, and an absent directory means
      ``_collect_output_files`` finds nothing there either — silent on both
      ends, exactly the shape BP-100k-3 forbids. BLOCKED, not clean.

    Args:
        manifest: The best-effort-loaded manifest (``{}`` when unreadable).

    Returns:
        The diagnostic text, or None when neither field signals a failure.
    """
    mappings_error = manifest.get("output_mappings_error") or ""
    if mappings_error:
        return (
            f"{_GATE_NAME}: BLOCKED - the build could not compute "
            f"output_mappings, so no deployed artifact can be compared "
            f"against its template. Recorded cause: {mappings_error}. "
            f"Re-run build.py and address the cause; this gate will not "
            f"report a clean run while Direction B detection is unavailable."
        )
    skipped_sections = manifest.get("output_mappings_skipped_sections") or []
    if skipped_sections:
        return (
            f"{_GATE_NAME}: BLOCKED - the build could not enumerate "
            f"output_mappings for {len(skipped_sections)} section(s), so this "
            f"manifest is partial and no deployed artifact in those sections "
            f"can be compared against its template. Recorded cause(s): "
            f"{'; '.join(skipped_sections)}. Re-run build.py and address the "
            f"cause(s); this gate will not report a clean run while any "
            f"section of Direction B detection is incomplete."
        )
    return None


def _default_floor_dirs(repo_root: Path) -> list[Path]:
    """Return the canonical tool directories that are always scanned.

    Floor only — the authoritative scan set is derived from the manifest's own
    keys (see ``_derive_scan_dirs``). Listing a directory here can only ADD
    coverage, never define it, so this list drifting from the build is no
    longer able to open a hole the way the hardcoded ``.agents/rules`` entry
    did (BP-100k-2).

    Args:
        repo_root: Absolute path every manifest key is relative to.

    Returns:
        The agents, skills, commands, hooks and workflows directories.
    """
    names = ("agents", "skills", "commands", "hooks", "workflows")
    return [repo_root / ".claude" / name for name in names]


def _record_unreadable_reason(record: object) -> str | None:
    """Explain why a loaded record cannot be read here, or None when it can.

    Args:
        record: The parsed record, or None when it is not valid JSON.

    Returns:
        A short reason when the record is not valid JSON, else None. Entries
        keyed to another location are counted by the scan (BP-1500d-2).
    """
    if not isinstance(record, dict):
        return "the record file is present but is not valid JSON"
    return None


def main() -> int:
    """Entry point for the pre-commit hook.

    Resolves the manifest via ``_resolve_manifest_path`` (layout-independent
    — see GE-118b docstring note above), checks the three conditions that are
    specific to running as the hook itself (manifest wholly absent; build.py
    recorded an ``output_mappings_error`` instead of computing mappings;
    build.py recorded a non-empty ``output_mappings_skipped_sections`` — see
    ``_manifest_blocker``), then derives the output directories to scan and
    DELEGATES the actual scan+report+verdict to ``check_output_drift()`` — the
    single shared implementation direct callers use too (see that function's
    docstring for why this delegation is the fix, not an optimisation).

    The manifest is loaded twice on purpose (best-effort here, then again via
    ``_load_output_mappings``) and ``output_mappings`` is loaded best-effort
    ONLY to derive the scan set. An absent or malformed manifest must NOT
    short-circuit here: main()'s contract is that it always hands a directory
    list to check_output_drift(), which owns the manifest-absent warning and
    the verdict. Returning early instead meant a resolved-but-unreadable
    manifest made the gate scan nothing while never entering the function that
    reports what it scanned — tests/test_build_artifact_parity.py exists to
    catch exactly that ("main() never reached check_output_drift(); the drift
    gate would scan nothing"), and it caught this.

    ``repo_root == manifest_path.parent`` by construction: the manifest is
    written into target_root (write_build_manifest() falls back to
    package_root only when target_root is absent), and this hook found the
    manifest via _resolve_manifest_path() — wherever it actually is IS the
    base every key in it was computed relative to. No layout detection needed
    (BP-100k-3-i follow-up: the git-based heuristic this replaced failed open
    for any git-unavailable layout — see DECISION HISTORY).

    Returns:
        0 when gaps == 0, drifted == 0, missing == 0, and unreadable == 0
        (clean — a declared, grounded exemption does NOT block; see module
        docstring); 1 when drifted > 0, missing > 0, or unreadable > 0
        (BLOCKED — a recorded-but-absent output is drift (BP-100n-1), and a
        recorded-but-uncomparable output is drift too (B-2)); 2 in every
        other non-clean case — gaps > 0 (an undeclared uncomparable artifact
        — AC-4), the scan verified zero artifacts (B-1), build.py recorded
        an ``output_mappings_error`` or a non-empty
        ``output_mappings_skipped_sections``, or the manifest exists but is
        corrupt / has no valid ``output_mappings`` section (H-1,
        INDETERMINATE — see ``check_output_drift()``'s own docstring).
        ``uncomparable`` in the RESULT line is still exempt + gap, reported
        but not verdict-driving.
    """
    manifest_path, tried = _resolve_manifest_path(_HOOK_FILE)
    if manifest_path is None:
        return _report_could_not_read(_GATE_NAME, tried[0].parent, "the record file is absent")
    record = _load_manifest(manifest_path)
    unreadable = _record_unreadable_reason(record)
    if unreadable:
        return _report_could_not_read(_GATE_NAME, manifest_path.parent, unreadable, present=True)

    blocker = _manifest_blocker(record or {})
    if blocker:
        _err(blocker)
        return 2

    output_mappings = _load_output_mappings(manifest_path) or {}
    repo_root = manifest_path.parent
    output_dirs = _derive_scan_dirs(repo_root, output_mappings, _default_floor_dirs(repo_root))
    return check_output_drift(
        output_dirs=output_dirs,
        manifest_path=manifest_path,
        repo_root=repo_root,
    )


if __name__ == "__main__":
    sys.exit(main())


"""
# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [python-coder/BP-1500g-2-iii]: A kept adopter edit blocked every
#   commit, because the build no longer overwrites it. Entries the build marks
#   kept_hash / carried_hash / kept_absent are accepted and named; see KEPT
#   EDITS. (#TICKETLESS reason=fast-lane-bp-1500g-2-iii)
# - 2026-08-26 [python-coder/EPIC-BuildPipelinePhantomRemediation, adversarial
#   review round 2, B-1/B-2/H-1]: Three fixes to the same defect class.
#   B-1: the ``verified == 0`` floor was gated on ``output_mappings`` being
#   truthy, so an EMPTY output_mappings ({}) — now reachable in practice
#   because build_helpers.py's per-section existence gates all ``continue``
#   rather than raise — skipped the floor entirely and exited 0. Fix: the
#   floor now fires on ``verified == 0`` unconditionally, whether
#   output_mappings is empty or non-empty-but-fully-unresolvable.
#   B-2: ``_scan_output_files`` was rewritten around a reconciliation
#   invariant — every output_mappings key is resolved DIRECTLY against disk
#   (exists / is_file / hash) rather than via membership in whatever
#   walk-driven ``output_files`` happened to enumerate, so a key that is
#   unreadable (chmod 000) or replaced by a directory/FIFO can no longer
#   land in NEITHER bucket (previously: not verified, not a gap, not
#   missing since ``.exists()`` is True for a directory too). A new
#   ``unreadable`` ScanResult field and RESULT column (appended last) counts
#   this and drives the verdict with the same severity as MISSING. This is
#   the identical fix ``check_command_reachability`` already received
#   earlier in this same round; the lesson had not been carried across.
#   H-1: ``check_output_drift()`` used to call ``_load_output_mappings()``,
#   which collapsed "manifest absent" and "manifest present but corrupt /
#   missing its output_mappings section" into the same ``None`` return,
#   both treated as a silent, clean 0. The function now checks
#   ``manifest_path.exists()`` itself first (absent -> warn, 0 — the
#   fresh-clone case) and, only once that is confirmed False, treats a
#   failed parse or a malformed section as INDETERMINATE (2) — mirroring
#   ``check_hook_trigger_reachability.py``'s posture for the identical
#   condition.
# - 2026-08-25 [python-coder/EPIC-BuildPipelinePhantomRemediation, post-merge
#   defect fix]: build_helpers._compute_output_mappings() could silently drop
#   an entire section (e.g. agents/commands/workflows/hooks, when
#   package_root lacks a full scripts/ tree) while still returning a normal-
#   looking, non-empty output_mappings dict — a manifest that never described
#   that section, indistinguishable from a genuinely-clean one. Fixed at the
#   source by recording the reason as manifest DATA
#   (output_mappings_skipped_sections, the per-section analogue of
#   output_mappings_error). main() now reads that field immediately after the
#   existing output_mappings_error check and returns 2 (BLOCKED) when it is
#   non-empty, before deriving output_dirs or calling check_output_drift() —
#   the same "cannot report clean while a required computation is known to be
#   incomplete" posture as the output_mappings_error branch immediately above
#   it.
# - 2026-08-25 [python-coder/EPIC-BuildPipelinePhantomRemediation, adversarial
#   review remediation]: Removed the two-contract split an adversarial review
#   found: main() reimplemented the whole scan inline and NEVER called
#   check_output_drift(), so that function's body still shipped the r1
#   "legacy 0/1 contract preserved for direct callers" compromise noted below
#   — permissive (0 even with undeclared gaps, no RESULT line) — while main()
#   (the pre-commit hook's actual entry point) had already moved on to the
#   tri-state BP-100k-3 contract. A caller that imported and called
#   check_output_drift() directly (test_bp100_drift_docs_compile.py, named in
#   this function's own docstring) got a silent clean verdict on a gap that
#   the real hook would have blocked. Fix: check_output_drift() IS now the
#   scan+report+verdict implementation; main() only resolves the manifest and
#   derives output_dirs, then calls check_output_drift() by keyword. Verified
#   the three real call sites in test_bp100_drift_docs_compile.py (all fixture
#   manifests have output_mappings covering every file in their fixture
#   output_dirs, so the added verified==0 floor and gap detection do not
#   change their expected 0/1 results) before making the change, per the
#   Contract-Shrinkage Guard.
# - 2026-08-19 [python-coder/EPIC-BuildPipelinePhantomRemediation/08, r1-r3]:
#   BP-100k-3 in three rounds. r1: an absent-from-output_mappings file is
#   reported UNCOMPARABLE: EXEMPT <key> ground=<g> or GAP <key>
#   action=run build.py to register it (never a silent INFO+exit-0); exemption
#   registry is DATA in commit_guardian.json's drift_gate_exemption_registry
#   (shared with check_build_drift.py, AC-5, or HOOK_TEST_CONFIG for testing;
#   groundless entries rejected, fall through to GAP); one aggregate RESULT
#   verified=<N> uncomparable=<M> drifted=<D> line; check_output_drift()'s
#   legacy 0/1 contract preserved for direct callers (e.g.
#   test_bp100_drift_docs_compile.py). r2: reverted a git-based
#   resolve_repo_root() heuristic (failed open for any git-unavailable
#   layout) for the real invariant — manifest_path.parent IS the base every
#   key was computed relative to, by construction, no detection needed (see
#   build_helpers.py write_build_manifest() history for the write side). r3:
#   verdict now keys off GAPS, not total uncomparable — a declared, grounded
#   exemption no longer blocks (BP-100k-3-i.yaml permits any exempt count on
#   a fresh tree; only ungrounded gaps must be zero); RESULT's uncomparable
#   count is still exempt+gap, reported but not verdict-driving.
# - 2026-08-13 [python-coder/GE-118b]: Fixed manifest resolution — hardcoded
#   "leafcutter" package-segment paths never matched this repo's real
#   directory name, so the gate silently no-op'd everywhere. Fix:
#   _resolve_manifest_path() searches git toplevel, the structurally-derived
#   workspace root, and its subdirectories — no hardcoded name. Shared with
#   check_build_drift.py.
# - 2026-05-18 [commit/EPIC-GlossaryAutomation]: _sha256_of_file normalises
#   CRLF->LF before hashing (Windows git checkouts wrote CRLF against an
#   LF-based manifest hash, causing spurious drift).
# - 2026-05-15 [retro/EPIC-EmbeddedArchDiagramsHardening]: Added the
#   OPERATIONAL NOTE above on auditing pre-existing drift before first
#   enabling this hook in an unguarded codebase (docs/retrospectives/
#   EPIC-EmbeddedArchDiagramsHardening.md).
# - 2026-05-15 [python-coder/TICKET-20260515]: Created module — Direction B
#   companion to check_build_drift.py's Direction A. Warn-and-skip on every
#   edge case (absent manifest/output_mappings, unknown/unreadable files);
#   exit 1 only on an actual hash mismatch against a registered output.
# - 2026-09-28 07:15 [python-coder/GE-113c-1-vi, pr-reviewer follow-up H-2]:
#   Extracted this file's ``_candidate_manifest_roots`` / ``_resolve_manifest
#   _path`` pair (byte-for-byte identical to check_build_drift.py's own copy)
#   into the shared ``_resolve_root.py`` module (already deployed alongside
#   every hook in this directory — see that module's own DECISION HISTORY
#   for why the extraction landed there rather than in a brand-new sibling
#   module), so check_agent_registry.py's GE-113c-1-vi fix could import the
#   SAME lookup instead of adding a third, independently-drifting copy —
#   the AC's it_requirements explicitly forbid a third copy.
#   ``_resolve_manifest_path`` here is now a one-line alias onto
#   ``_resolve_root.resolve_manifest_path``; ``_candidate_manifest_roots``
#   was dropped entirely (nothing in this file called it directly). No
#   behaviour change: verified by re-running this file's full existing test
#   suite before and after the extraction with identical pass counts.
# - 2026-10-05 [manual patch, no ticket/AC]: Pass 2's hash-mismatch branch now
#   consults the exemption registry before recording a violation — see
#   DRIFT-EXEMPT REPORTING in the module docstring for the contract, the
#   registry-widening it implies, and the open counting question.
# - 2026-10-08 [python-coder/file-size-paydown]: Behaviour-neutral split of
#   the three oversized functions; see LAYOUT in the module docstring.
#   (#TICKETLESS reason=file-size-debt-paydown)
# ====================================================================
"""
