"""
MODULE: test_enforcement
GOAL: Session-scoped AC linkage enforcement utilities for the pytest plugin.
BUSINESS CONTEXT: Tests that cover a not-yet-done AC should never block the
    CI run — they are reported informationally so the team can see them without
    treating an in-progress feature's tests as failures.
ARCHITECTURE: This module is the pure-logic layer called by conftest.py.
    It reads AC YAML files from the AC store, builds an in-memory work_status
    cache keyed on AC id, and classifies a given AC id as "informational" or
    "enforced". The conftest hook controls the pytest outcome; this module only
    classifies.

    Flow:
        conftest.py (session hook)
            └── build_ac_work_status_cache(ac_store_root) → cache dict
            └── classify_by_work_status(ac_id, cache) → "informational" | "enforced"
            └── extract_covers_tag(source_lines) → AC-ID | None

    Session-caching contract (TQ-100b-1-iii):
        This module is **stateless and pure**. It does NOT cache anything between
        calls. Session-level caching — reading each needed record, and at most once the
        whole store, per pytest process (``_work_status_lookup``) — is exclusively the
        responsibility of the plugin layer (``scripts.ac_store.pytest_ac_enforcement``).
        That plugin uses module-level ``_ac_cache`` / ``_cache_built`` globals guarded
        by ``_get_ac_cache()`` to ensure ``build_ac_work_status_cache`` is called at
        most once per process.  Because *this* module is stateless, the enforced/
        informational partition produced by repeated calls to ``build_ac_work_status_cache``
        on the same unchanged store is guaranteed to be identical across runs —
        determinism is a property of the pure functions here, not of any cache state.

    Shared covers-tag seam (BO-2500e-1):
        ``COVERS_TAG_RE`` is the single canonical regex for both Python
        (``# covers: <id>``) and JavaScript/TypeScript (``// covers: <id>``)
        covers-tag comment syntax.  It is imported by ``done_proof.py`` and
        ``check_done_proof.py`` so that all three modules use one seam — not
        a duplicated parser.  ``extract_covers_id(line)`` is a thin helper
        over this regex for single-line callers.
"""

from __future__ import annotations

import ast
import inspect
import io
import re
import sys
import tokenize
import types
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

import yaml

if TYPE_CHECKING:
    from _proof_run import ProofRun

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Shared covers-tag regex: matches BOTH Python "# covers: AC-ID" and
# JavaScript/TypeScript "// covers: AC-ID" anywhere in a line, capturing the
# AC ID.  This is the single canonical seam (BO-2500e-1) — do NOT define a
# second parser in done_proof.py or check_done_proof.py.
# TQ-100b-4: only a capture shaped like an AC id (2-6 letter prefix, optional
# second letter group, number, optional hierarchy suffix) and delimited by
# whitespace/EOL is a tag; quotes, <placeholders>, {fields} and prose words
# after the marker are not.  TQ-100b-5: this grammar is mirrored in
# check_done_proof (fallback), check_test_ac_tags and check_ac_coverage;
# check_coverage_tag_parity.py blocks if the four ever disagree.
# A tag line may name several ids separated by commas (and may end in a comma):
# the id must be followed by whitespace, a comma or end of line.
COVERS_TAG_RE = re.compile(
    r"(?:#|//)\s*covers:\s*([A-Z]{2,6}(?:-[A-Z]{2,6})?-\d+[a-z\d-]*)(?![^\s,])"
)
# Each further id of a comma-separated tag line, anchored at the previous id's end.
_COVERS_FOLLOWING_RE = re.compile(
    r"[ \t]*,[ \t]*([A-Z]{2,6}(?:-[A-Z]{2,6})?-\d+[a-z\d-]*)(?![^\s,])"
)


def covers_ids_from_match(text: str, match: "re.Match[str]") -> list[str]:
    """Return every id of the tag line *match* belongs to, first id first.

    Args:
        text: The text *match* was found in.
        match: A match of :data:`COVERS_TAG_RE` in *text*.

    Returns:
        The id captured by *match*, followed by each id of a comma-separated
        continuation (``# covers: AA-1, AA-2``) in order of appearance.
    """
    ids = [match.group(1)]
    pos = match.end()
    following = _COVERS_FOLLOWING_RE.match(text, pos)
    while following:
        ids.append(following.group(1))
        following = _COVERS_FOLLOWING_RE.match(text, following.end())
    return ids


# TQ-100b-4-i/-ii: a marker counts only in a REAL comment or a docstring LED by it;
# inside a string literal or embedded docstring text it is fixture text.
_ANY_COVERS_MARKER_RE = re.compile(r"(?:#|//)\s*covers:")
_ID_FULL_RE = re.compile(r"[A-Z]{2,6}(?:-[A-Z]{2,6})?-\d+[a-z\d-]*")
_LEADING_MARKER_RE = re.compile(r"\s*(?:#|//)\s*(?:covers|angle):")


class TagLines(NamedTuple):
    """Where tag markers count in one Python file.

    ``lines``: line number -> text of each real comment / marker-led docstring row.
    ``malformed``: ``(lineno, function, value)`` of each covers marker in tag
    position whose capture is not an AC id (reported, never dropped).
    """

    lines: dict[int, str]
    malformed: list[tuple[int, str, str]]


def _docstring_marker_rows(node: ast.AST) -> dict[int, str]:
    """Return ``{lineno: row}`` of *node*'s docstring rows led by a marker (blank rows aside)."""
    scopes = (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    first = node.body[0] if isinstance(node, scopes) and node.body else None
    if not (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)):
        return {}
    raw = first.value.value
    if not isinstance(raw, str):
        return {}
    rows: dict[int, str] = {}
    for offset, row in enumerate(raw.split("\n")):
        if _LEADING_MARKER_RE.match(row):
            rows[first.lineno + offset] = row.strip()
        elif row.strip() or rows:
            break
    return rows


def _malformed_in_function(
    func: ast.FunctionDef | ast.AsyncFunctionDef,
    comments: dict[int, str],
    docrows: dict[int, str],
    source_rows: list[str],
) -> list[tuple[int, str, str]]:
    """Return malformed covers captures at *func*'s tag positions (as check_test_ac_tags)."""
    above = []
    idx = func.lineno - 2
    while idx >= 0 and source_rows[idx].lstrip().startswith("#"):
        above.append(idx + 1)
        idx -= 1
    first_stmt = func.body[0].lineno if func.body else func.lineno
    positions = {n: comments[n] for n in [*above, *range(func.lineno + 1, first_stmt + 1)] if n in comments}
    positions.update(docrows)
    found: list[tuple[int, str, str]] = []
    for lineno, text in sorted(positions.items()):
        found.extend((lineno, func.name, value) for value in _malformed_values(text))
    return found


def _malformed_values(text: str) -> list[str]:
    """Return every value on a covers line that is not an id: a typo after valid ids
    (``AA-1, TODO``) and an empty capture (bare ``# covers:``) included."""
    marker = _ANY_COVERS_MARKER_RE.search(text)
    if not marker:
        return []
    tokens = [t.strip() for t in text[marker.end():].split(",")]
    tokens = [t.split()[0] if t else t for t in tokens]
    return [t or "<empty>" for t in tokens if not _ID_FULL_RE.fullmatch(t)]


def read_tag_lines(source: str) -> TagLines:
    """Parse *source* once; return its :class:`TagLines`.

    Raises:
        SyntaxError: *source* is not valid Python.
        tokenize.TokenError: *source* cannot be tokenized.
    """
    tree = ast.parse(source)
    if "covers:" not in source and "angle:" not in source:
        return TagLines({}, [])
    comments = {
        tok.start[0]: tok.string
        for tok in tokenize.generate_tokens(io.StringIO(source).readline)
        if tok.type == tokenize.COMMENT
    }
    source_rows = source.split("\n")
    lines = dict(comments)
    malformed: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        docrows = _docstring_marker_rows(node)
        lines.update(docrows)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            malformed.extend(_malformed_in_function(node, comments, docrows, source_rows))
    return TagLines(lines, sorted(malformed))


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def build_ac_work_status_cache(ac_store_root: str | Path) -> dict[str, str]:
    """Walk *ac_store_root* and return a mapping of AC id → work_status.

    Every YAML file that can be parsed and has an ``id`` is included, so the
    keys are the ACs that exist. An AC without a ``work_status`` maps to
    ``""``, which :func:`classify_by_work_status` enforces.  Files that cannot be read or parsed
    are logged to stderr and skipped (no KeyError, no crash).

    Args:
        ac_store_root: Path to the root directory of the AC YAML store.

    Returns:
        Dict mapping AC id strings to their work_status strings.  An empty
        dict is returned when *ac_store_root* does not exist or contains no
        parseable YAML files.
    """
    root = Path(ac_store_root)
    cache: dict[str, str] = {}

    if not root.exists():
        print(
            f"WARNING: test_enforcement: AC store root does not exist: {root}",
            file=sys.stderr,
        )
        return cache

    for yaml_path in sorted(root.rglob("*.yaml")):
        try:
            # Reverted to the pure-Python loader (loader-audit, TQ-600a-11
            # fix-pass, 2026-10-07): this cache's work_status classification
            # feeds the pytest_ac_enforcement plugin's enforced-vs-
            # informational decision, i.e. whether a failing test BLOCKS the
            # CI run or is merely reported -- a guardrail decision point
            # (criterion 4), regardless of which direction any one parser
            # divergence happens to point. Session-scoped (built once per
            # pytest process, whole-store rglob) so there IS a real,
            # measured speed case at this volume (same ~10-19x ratio as the
            # other whole-store sweeps in this audit); kept reverted anyway
            # because criterion 4 disqualifies it outright.
            with open(yaml_path, encoding="utf-8") as fh:
                data = yaml.load(fh, Loader=yaml.SafeLoader)
        except yaml.YAMLError as exc:
            print(
                f"WARNING: test_enforcement: YAML parse error in {yaml_path}: {exc}",
                file=sys.stderr,
            )
            continue
        except OSError as exc:
            print(
                f"WARNING: test_enforcement: cannot read {yaml_path}: {exc}",
                file=sys.stderr,
            )
            continue

        if not isinstance(data, dict):
            continue

        ac_id = data.get("id")
        if ac_id:
            work_status = data.get("work_status")
            cache[str(ac_id)] = "" if work_status is None else str(work_status)

    return cache


def classify_by_work_status(ac_id: str, cache: dict[str, str]) -> str:
    """Return ``"informational"`` or ``"enforced"`` for *ac_id*.

    Classification rules:

    * ``"informational"`` — the AC exists in *cache* and its work_status is
      anything other than ``"done"`` (e.g. ``"todo"``, ``"in_progress"``).
    * ``"enforced"`` — the AC's work_status is ``"done"``, OR the AC is
      absent from *cache* or has no work_status (fail-safe: unknown ACs are treated as enforced so
      regressions are never silently swallowed).

    Args:
        ac_id: The AC id string to classify (e.g. ``"TQ-100b-1"``).
        cache: Mapping of AC id → work_status built by
            :func:`build_ac_work_status_cache`.

    Returns:
        ``"informational"`` when the AC is not done; ``"enforced"`` otherwise.
    """
    work_status = cache.get(ac_id)
    if not work_status:
        # AC not in store, or in it without a work_status — enforced (fail-safe)
        return "enforced"
    if work_status == "done":
        return "enforced"
    return "informational"


def collect_unresolved_tags(ac_ids: list[str], cache: dict[str, str]) -> list[str]:
    """Return any AC IDs in *ac_ids* that are NOT present in *cache*.

    These are "dangling references" — test tags that point at AC IDs
    absent from the store.  The list returned by this function is what
    TQ-100c (linkage-integrity check) will use to surface dangling references.

    Classification rules:

    * An AC id is **unresolved** when it is NOT a key in *cache* (i.e. the
      AC does not exist in the store at all).
    * An AC id that IS in the cache (regardless of work_status) is NOT
      unresolved — it is a known AC that may be done, in-progress, or todo.

    Args:
        ac_ids: A list of AC id strings extracted from test ``# covers:`` tags.
        cache: Mapping of AC id → work_status built by
            :func:`build_ac_work_status_cache`.  An empty dict means the store
            is empty and every id in *ac_ids* is unresolved.

    Returns:
        A list of AC id strings from *ac_ids* that are absent from *cache*,
        preserving input order and removing duplicates while keeping first
        occurrence order.  Returns an empty list when all ids are present.
    """
    seen: set[str] = set()
    unresolved: list[str] = []
    for ac_id in ac_ids:
        if ac_id not in cache and ac_id not in seen:
            unresolved.append(ac_id)
            seen.add(ac_id)
    return unresolved


def extract_covers_id(line: str) -> str | None:
    """Extract an AC ID from a single ``# covers:`` or ``// covers:`` comment line.

    Convenience wrapper over :data:`COVERS_TAG_RE` for single-line callers.
    Returns the first match on the line, or ``None`` when absent.

    Args:
        line: A single source-code line (Python or TypeScript/JavaScript).

    Returns:
        The AC ID string (e.g. ``"BO-2500e-1"``), or ``None`` when the line
        contains no ``covers:`` tag.
    """
    match = COVERS_TAG_RE.search(line)
    return match.group(1) if match else None


def extract_covers_tag(item: object) -> str | None:
    """Extract the AC ID from a ``# covers: <AC-ID>`` comment in *item*'s source.

    Accepts either a pytest ``Item`` (with a ``.function`` attribute) or any
    callable.  Falls back to inspecting ``item`` directly when ``.function``
    is unavailable.

    The tag is matched on any line of the function's source that contains the
    pattern ``# covers: <AC-ID>`` or ``// covers: <AC-ID>``.  Only the first
    match is returned.  Uses the shared :data:`COVERS_TAG_RE` seam (BO-2500e-1).

    Args:
        item: A pytest test item or any callable whose source code contains
            a ``covers:`` comment.

    Returns:
        The AC ID string (e.g. ``"TQ-100b-1"``), or ``None`` when no tag
        is found or the source cannot be retrieved.
    """
    func = getattr(item, "function", item)
    # the kinds inspect.getsource reads; anything else has no source to read
    if not (callable(func) or isinstance(func, (types.ModuleType, types.TracebackType, types.FrameType, types.CodeType))):
        return None
    try:
        source = inspect.getsource(func)
    except (OSError, TypeError):
        return None

    for line in source.splitlines():
        match = COVERS_TAG_RE.search(line)
        if match:
            return match.group(1)

    return None


# ---------------------------------------------------------------------------
# Done-proof eligibility gate — implemented in done_proof.py, re-exported here
# so callers can import from test_enforcement without knowing the split.
# The import is lazy (deferred to call time) so that importing test_enforcement
# itself does not require done_proof to be on sys.path — the pytest_ac_enforcement
# plugin imports test_enforcement in subprocess contexts where done_proof is absent.
# ---------------------------------------------------------------------------


def verify_done_eligible(
    ac_id: str,
    *,
    ac_root: Path,
    test_root: Path,
    proof_run: ProofRun | None = None,
) -> dict:
    """Check whether *ac_id* is eligible to be marked done via covers-tag linkage.

    Delegates entirely to :func:`done_proof.verify_done_eligible`.  See that
    module for the full contract and return-value specification.

    Args:
        ac_id: The AC identifier string to evaluate.
        ac_root: Root directory of the AC YAML store.
        test_root: Root directory to scan for ``# covers:`` tags.
        proof_run: Optional ``ProofRun``, handed on unchanged.

    Returns:
        Eligibility verdict dict; see ``done_proof.verify_done_eligible``.
    """
    from done_proof import verify_done_eligible as _impl  # noqa: PLC0415

    return _impl(ac_id, ac_root=ac_root, test_root=test_root, proof_run=proof_run)

# DECISION HISTORY
# ================================================================================
# - 2026-12-24 16:00 [python-coder]: ACD-600c-2-i: the verify_done_eligible wrapper hands proof_run on unchanged. (#TICKETLESS reason=acd-600c-2-ac-driven-no-ticket-file)
