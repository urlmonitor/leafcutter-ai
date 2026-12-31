"""
MODULE: kernel.persistence
GOAL: Persistence ports, record models and in-memory implementations.
BUSINESS CONTEXT: The scheduler depends on ports only, so durable file stores (P2) and memory
    doubles are interchangeable.
ARCHITECTURE: Re-exports from base and memory; file-backed stores live in sibling modules
    added by P2. Each name is loaded only when used, so importing the run store never loads
    the checkpointer (LangGraph).
"""

from types import ModuleType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from kernel.persistence.artifacts import FileArtifactStore
    from kernel.persistence.base import (
        ArtifactRef,
        ArtifactStorePort,
        CancelInfo,
        GapStorePort,
        RunAlreadyExists,
        RunNotFound,
        RunRecord,
        RunStorePort,
        SubmissionRecord,
        aggregate_gaps,
    )
    from kernel.persistence.checkpointer import open_checkpointer
    from kernel.persistence.gap_store import FileGapStore
    from kernel.persistence.memory import (
        ARTIFACT_NAME_RE,
        InvalidArtifactName,
        MemoryArtifactStore,
        MemoryGapStore,
        MemoryRunStore,
    )
    from kernel.persistence.run_store import FileRunStore

_HOMES = {
    "base": ("ArtifactRef", "ArtifactStorePort", "CancelInfo", "GapStorePort",
             "RunAlreadyExists", "RunNotFound", "RunRecord", "RunStorePort",
             "SubmissionRecord", "aggregate_gaps"),
    "artifacts": ("FileArtifactStore",),
    "checkpointer": ("open_checkpointer",),
    "gap_store": ("FileGapStore",),
    "memory": ("ARTIFACT_NAME_RE", "InvalidArtifactName", "MemoryArtifactStore",
               "MemoryGapStore", "MemoryRunStore"),
    "run_store": ("FileRunStore",),
}

__all__ = [
    "ARTIFACT_NAME_RE", "ArtifactRef", "ArtifactStorePort", "CancelInfo", "FileArtifactStore",
    "FileGapStore", "FileRunStore", "GapStorePort",
    "InvalidArtifactName", "MemoryArtifactStore", "MemoryGapStore", "MemoryRunStore",
    "RunAlreadyExists", "RunNotFound", "RunRecord", "RunStorePort", "SubmissionRecord",
    "aggregate_gaps", "open_checkpointer",
]


class _UnknownExport(AttributeError):
    """A name this package does not export."""

    def __init__(self, name: str) -> None:
        super().__init__(f"module {__name__!r} has no attribute {name!r}")


def _load(home: str) -> ModuleType:
    """Import one module of this package; never by a computed name."""
    module: ModuleType
    if home == "base":
        from kernel.persistence import base as module
    elif home == "artifacts":
        from kernel.persistence import artifacts as module
    elif home == "checkpointer":
        from kernel.persistence import checkpointer as module
    elif home == "gap_store":
        from kernel.persistence import gap_store as module
    elif home == "memory":
        from kernel.persistence import memory as module
    else:
        from kernel.persistence import run_store as module
    return module


def __getattr__(name: str) -> Any:
    """Load a public name from its module on first use (PEP 562)."""
    for module, names in _HOMES.items():
        if name in names:
            value = getattr(_load(module), name)
            globals()[name] = value
            return value
    raise _UnknownExport(name)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [python-coder]: Names load on first use so list and status need no LangGraph.
#   (#DK-900e-2)
# - 2026-09-30 23:59 [python-coder]: Re-exported the P2 file stores and open_checkpointer.
#   (#KernelBootstrapV0/INT)
# - 2026-09-30 22:00 [python-coder]: Initial export surface for P2-P9. (#KernelBootstrapV0/P1)
# ====================================================================
