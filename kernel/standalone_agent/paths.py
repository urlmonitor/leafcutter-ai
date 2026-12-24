"""
MODULE: kernel.standalone_agent.paths
GOAL: Resolve every consumer-relative path the runner touches (read or write) through one
    symlink-aware containment check, so untrusted assignment data can never read or write
    outside its granted roots.
BUSINESS CONTEXT: DK-700f-2 treats the consumer as untrusted: a path must be constrained to
    the workspace and, for reads, to the caller's granted role_policy.read_roots; traversal,
    a symlink escape, or a write outside the output directory must never succeed silently.
ARCHITECTURE: Pure path arithmetic (no I/O beyond the symlink resolution itself); every public
    function raises the caller's chosen StandaloneAgentError subclass by name rather than
    returning a sentinel, so a refusal can never be mistaken for a valid path.
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from kernel.standalone_agent.errors import fail_admission, fail_output_rejected

#: Canonical-store roots a run must never be permitted to target for output.
_FORBIDDEN_OUTPUT_ROOTS = ("docs/acceptance-criteria", "docs/product-truth", ".leafcutter", ".git")


def _resolve_under(root: Path, relative: str) -> Path:
    """Resolve `relative` under `root`, following symlinks, without requiring it to exist."""
    candidate = (root / relative) if not PurePosixPath(relative).is_absolute() else Path(relative)
    try:
        return candidate.resolve(strict=False)
    except (OSError, ValueError, RuntimeError) as exc:
        fail_admission(f"Unusable path {relative!r}: {type(exc).__name__}")


def _is_contained(resolved: Path, container: Path) -> bool:
    """True if `resolved` is `container` itself or strictly inside it."""
    try:
        resolved.relative_to(container)
    except ValueError:
        return False
    return True


def resolve_in_workspace(workspace: Path, relative: str, *, label: str) -> Path:
    """Resolve a consumer-relative path and reject any escape from the workspace.

    Args:
        workspace: The consumer workspace root (already resolved).
        relative: The consumer-relative path to resolve (e.g. a flow or mock_data file).
        label: Human-readable name of the field being resolved, for the refusal message.

    Returns:
        Path: The resolved, symlink-followed absolute path.

    Raises:
        AdmissionError: If the resolved path escapes the workspace.
    """
    resolved = _resolve_under(workspace, relative)
    if not _is_contained(resolved, workspace):
        fail_admission(f"{label} '{relative}' resolves outside the workspace")
    return resolved


def ensure_within_read_roots(
    workspace: Path, resolved: Path, read_roots: list[str], *, label: str
) -> None:
    """Reject a resolved path that is not inside at least one granted read root.

    Args:
        workspace: The consumer workspace root (already resolved).
        resolved: The path previously resolved by `resolve_in_workspace`.
        read_roots: The role_policy.read_roots the caller granted for this run.
        label: Human-readable name of the field being checked, for the refusal message.

    Raises:
        AdmissionError: If no granted read root contains the resolved path.
    """
    for root in read_roots:
        root_resolved = resolve_in_workspace(workspace, root, label="read root")
        if _is_contained(resolved, root_resolved):
            return
    fail_admission(
        f"{label} is outside the permitted read_roots {read_roots}; "
        "widen role_policy.read_roots to grant it"
    )


def resolve_output_target(workspace: Path, output: str) -> Path:
    """Resolve the --output destination and reject any unsafe or forbidden target.

    Args:
        workspace: The consumer workspace root (already resolved).
        output: The consumer-relative output directory supplied on the command line.

    Returns:
        Path: The resolved, symlink-followed output directory (not required to exist yet).

    Raises:
        OutputRejectedError: If the destination escapes the workspace or targets the
            canonical acceptance-criteria store.
    """
    resolved = _resolve_under(workspace, output)
    if not _is_contained(resolved, workspace):
        fail_output_rejected(f"output '{output}' resolves outside the workspace")
    for forbidden in _FORBIDDEN_OUTPUT_ROOTS:
        forbidden_resolved = _resolve_under(workspace, forbidden)
        if _is_contained(resolved, forbidden_resolved):
            fail_output_rejected(
                f"output '{output}' targets the canonical store ({forbidden}); "
                "proposals must land outside it for review"
            )
    return resolved


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 18:00 [python-coder]: A path the system cannot resolve is a refusal, not a
#   traceback. (#DK-700a-5-xi)
# ====================================================================
