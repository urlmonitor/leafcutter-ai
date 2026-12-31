"""
MODULE: kernel.interaction
GOAL: Public surface of the interaction protocol: packets handed to a client, submissions coming
    back, the stable rejection codes and the ledgered `submit_interaction` entry point.
BUSINESS CONTEXT: Host work and human questions are how a run asks outside parties for help; the
    service, CLI and skill (P7) and the host operations (P8) all speak exactly this protocol.
ARCHITECTURE: No scheduler imports here, so the scheduler package can import this one. The
    names are re-exported lazily, so importing `kernel.interaction.core` (route graphs) loads
    neither adapter nor the capabilities behind them. The `nodes_interaction` graph nodes call
    `packets`, `submissions` and `results`; kernel clients call `ledger.submit_interaction`.
"""

from __future__ import annotations

from types import ModuleType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from kernel.interaction.core import RejectionCode, Verdict, submission_hash
    from kernel.interaction.ledger import (
        SubmissionRejected,
        SubmitResult,
        SubmitStatus,
        submit_interaction,
    )
    from kernel.interaction.packets import FORBIDDEN_HOST_OPERATIONS, redact_packet
    from kernel.interaction.submissions import check_submission, pending_packet

#: Exported name -> the module of this package that defines it.
_HOMES = {
    "FORBIDDEN_HOST_OPERATIONS": "packets", "RejectionCode": "core",
    "SubmissionRejected": "ledger", "SubmitResult": "ledger", "SubmitStatus": "ledger",
    "Verdict": "core", "check_submission": "submissions", "pending_packet": "submissions",
    "redact_packet": "packets", "submission_hash": "core", "submit_interaction": "ledger",
}

__all__ = ["FORBIDDEN_HOST_OPERATIONS", "RejectionCode", "SubmissionRejected", "SubmitResult",
           "SubmitStatus", "Verdict", "check_submission", "pending_packet", "redact_packet",
           "submission_hash", "submit_interaction"]


def _load(home: str) -> ModuleType:
    """Import one module of this package; never by a computed name."""
    module: ModuleType
    if home == "core":
        from kernel.interaction import core as module
    elif home == "ledger":
        from kernel.interaction import ledger as module
    elif home == "packets":
        from kernel.interaction import packets as module
    else:
        from kernel.interaction import submissions as module
    return module


def __getattr__(name: str) -> Any:
    """Import the defining module on first use of an exported name (PEP 562)."""
    home = _HOMES.get(name)
    if home is None:
        message = f"module {__name__!r} has no attribute {name!r}"
        raise AttributeError(message)
    value = getattr(_load(home), name)
    globals()[name] = value
    return value


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 17:10 [python-coder]: Plain imports instead of importlib; no kernel module may import
#   by a computed name. (#DK-900f-5/core)
# - 2026-12-24 12:15 [python-coder]: Lazy re-exports: `core` loads no adapter. (#DK-900f-5/core)
# - 2026-09-30 23:59 [python-coder]: Split into packets, submissions, results and ledger so every
#   file stays well under the size cap and only `ledger` touches the graph and the run store.
#   (#KernelBootstrapV0/P6)
# ====================================================================
