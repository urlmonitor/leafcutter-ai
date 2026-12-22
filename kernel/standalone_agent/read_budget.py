"""
MODULE: kernel.standalone_agent.read_budget
GOAL: Track workspace reads against the assignment's own limits.reads cap and block before
    any output is published when the granted budget cannot cover the required reads.
BUSINESS CONTEXT: DK-700f-2's assignment carries `limits.reads`; a run whose required source
    reads already exceed that budget must be rejected at admission (exit 2), never left to
    fail partway through or to publish on an under-resourced read.
ARCHITECTURE: Only workspace-content reads (flow, mock_data, parent and its ancestor chain)
    are charged — installed schema and role-definition assets are a packaging concern, not
    part of the caller's granted reading area.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from kernel.standalone_agent.errors import fail_admission


@dataclass
class ReadLedger:
    """Counts workspace-content reads performed for one run against its granted limit."""

    limit: int
    used: int = field(default=0, init=False)

    def charge(self, label: str) -> None:
        """Record one workspace read and block admission if it exceeds the granted budget.

        Args:
            label: What was read, for the refusal message.

        Raises:
            AdmissionError: If this read pushes the count past `limit`.
        """
        self.used += 1
        if self.used > self.limit:
            fail_admission(
                f"read budget exceeded: {self.used} reads needed (limit {self.limit}) "
                f"while reading {label}. No files published."
            )
