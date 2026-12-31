"""
MODULE: kernel.persistence.relay
GOAL: What the ledger keeps about an answer an agent session passed on for the person.
BUSINESS CONTEXT: DK-900f-1-v / ADR-085 Amendment 3. A passed-on answer must never read as one
    the person typed. This is a record, not a proof: a dishonest agent could invent the words.
ARCHITECTURE: Data only. kernel.persistence.base puts it into the ledger entry and refuses the
    channel `relayed` without it, and it under any other channel.
"""

from __future__ import annotations

from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

#: The channel of an answer an agent session passed on (never a person channel).
RELAYED = "relayed"
MAX_WORDS = 4000

SessionKind = Literal["claude_code", "codex"]


class BlankWords(ValueError):
    """The person's words say nothing."""

    def __init__(self) -> None:
        """Name the problem."""
        super().__init__("the person's words are blank")


class MixedUpEntry(ValueError):
    """A ledger entry whose channel and relay block contradict each other."""

    def __init__(self) -> None:
        """Name the rule."""
        super().__init__("the channel 'relayed' and a relay block belong together, without a "
                         "verified answerer")


class Relay(BaseModel):
    """Who passed an answer on, and the person's words it rests on, character for character."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    passed_on_by: SessionKind
    words: str = Field(max_length=MAX_WORDS)
    said_at: AwareDatetime

    @field_validator("words")
    @classmethod
    def _say_something(cls, words: str) -> str:
        """Refuse blank words; never change them."""
        if not words.strip():
            raise BlankWords
        return words


def require_matching(channel: str | None, relay: Relay | None, *, verified: bool) -> None:
    """Refuse an entry that could be taken for another kind of answer.

    Args:
        channel: The channel the entry names.
        relay: Its relay block, if any.
        verified: Whether it names an answerer whose own channel was verified.

    Raises:
        MixedUpEntry: If they contradict each other.
    """
    if (channel == RELAYED) is not (relay is not None) or (relay is not None and verified):
        raise MixedUpEntry


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [python-coder]: The relay block of a passed-on answer. (#DK-900f-1-v)
# ====================================================================
