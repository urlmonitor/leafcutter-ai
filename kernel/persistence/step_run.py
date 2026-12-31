"""
MODULE: kernel.persistence.step_run
GOAL: The record of one step a route graph ran, with who served its model call.
BUSINESS CONTEXT: DK-900b-1 records every step; DK-900c-1 adds to it what its usage record needs
    and the provider's Usage does not say. The counts are stored once, in `usage`.
ARCHITECTURE: Re-exported by kernel.persistence.base, where the run-store port is declared. Every
    later field is optional and left out when unset, so older result.json files still load.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
)

from kernel.contracts.capability import RequestedModel, Usage


CALL_STARTED = "call_started"
"""Outcome of a record written before a model call is launched: the call's result replaces the
record, so one that stays says the call never stored a result. It is not a finished step."""


class StepServed(BaseModel):
    """Who served a step's model call and what kind of usage it reported."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    agent: str
    provider: str | None
    """Who served the model ('claude', 'scripted'); not Usage.provider. None is not recorded."""
    usage_kind: Literal["live", "offline-scripted"]
    source: Literal["provider-response", "scripted-fixture"]
    unknown_reason: str | None = None
    """Why the counts are unknown; None when they are known."""
    requested: RequestedModel | None = None
    """The model asked for, beside `usage`'s model that answered; None when none was."""

    @model_serializer(mode="wrap")
    def _omit_unrequested(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """Leave an unset request out, so older records stay as they were."""
        data = handler(self)
        if data.get("requested") is None:
            data.pop("requested", None)
        return data


class StepRun(BaseModel):
    """One step a route graph ran (DK-900b-1): contents of <node>/attempt-<n>/result.json."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    node_id: str
    node_kind: Literal["model", "code", "gate"]
    model_called: bool
    context_tokens: int = Field(ge=0)
    state_keys_read: list[str]
    outcome: str
    attempt: int = 1
    """Which run of this node it is; the store assigns it."""
    seq: int = 0
    """Position in the run's step order; the store assigns it."""
    usage: list[Usage] = Field(default_factory=list)
    served: StepServed | None = None
    """Set together with a non-empty usage; None on code steps and older records."""
    output: Any = None
    """A model step's typed answer, so a repeated node reads it instead of calling again; a
    code step's parsed script answer."""
    requested_attempt: int | None = Field(default=None, ge=1)
    """The attempt the route asked for. Unlike `attempt`, a failed run does not shift it."""

    @model_serializer(mode="wrap")
    def _omit_unset(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """Leave an unset serving record, output and attempt request out of the record."""
        data = handler(self)
        for name in ("served", "output", "requested_attempt"):
            if data.get(name) is None:
                data.pop(name, None)
        return data


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-28 [python-coder]: StepServed.requested. (#DK-900b-2-ii) (#DK-900b-2-iii)
# - 2026-12-26 [python-coder]: StepRun moved here from persistence.base, which is over the file
#   limit; it gained `served`. (#DK-900c-1)
# ====================================================================
