"""
MODULE: kernel.standalone_agent.errors
GOAL: The three refusal categories the standalone CLI maps to its fixed exit codes.
BUSINESS CONTEXT: DK-700f-2 fixes cli_exit_code semantics: 2 == invalid input/role/prerequisite
    (rejected at admission before any provider starts), 3 == provider unavailable or failed,
    4 == invalid output or a forbidden write (the whole batch is rejected atomically).
ARCHITECTURE: kernel.standalone_agent.cli.main catches exactly these three types and maps each
    to its exit code and receipt status; any other exception is a genuine bug and propagates.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import Any, NoReturn


class StandaloneAgentError(Exception):
    """Base of every refusal the standalone runner raises on purpose."""


class AdmissionError(StandaloneAgentError):
    """The assignment, role or a required prerequisite was invalid (exit code 2).

    Raised before any provider is started and before any file is written.
    """


class ProviderUnavailableError(StandaloneAgentError):
    """The selected provider could not run or failed mid-run (exit code 3)."""


class OutputRejectedError(StandaloneAgentError):
    """A proposed file or the output destination was invalid (exit code 4).

    Raised before any file is written; the whole batch is rejected atomically. ``usage`` is
    what the call cost when a provider had already answered. ``damaged_json`` says what was
    wrong (the parser's message, the position and the text around it) when the answer held a
    JSON object but could not be read; it is None for every other refusal. ``content_findings``
    holds the reasons when a role's own check refused the proposed files for what they hold, or
    a build step's answer because it is incomplete; it is None for every other refusal, and ""
    where such a check could not be completed. ``unsettled`` holds the checked files and the
    anomalies of an answer that lacks only what a person can supply; it is None for every other
    refusal.
    """

    usage: Sequence[Any] = ()
    damaged_json: str | None = None
    content_findings: str | None = None
    unsettled: dict[str, Any] | None = None


@contextmanager
def usage_kept(usage: Sequence[Any]) -> Iterator[None]:
    """Put the usage of the call that answered on a refusal of its answer."""
    try:
        yield
    except OutputRejectedError as exc:
        exc.usage = list(usage)
        raise


class ContextAllowanceExceeded(StandaloneAgentError):
    """The complete prompt is over the caller's allowance; no provider was called.

    Only a caller that passes an allowance can meet it; the CLI passes none.
    """

    def __init__(self, measured_tokens: int, allowance_tokens: int, provenance: str) -> None:
        """Keep the sizes and name them in the message.

        Args:
            measured_tokens: The size of the complete prompt.
            allowance_tokens: The caller's limit.
            provenance: How the size was counted, 'recorded' or 'estimated'.
        """
        super().__init__(
            f"the prompt measures {measured_tokens} tokens ({provenance}), over the allowance "
            f"of {allowance_tokens}; no provider was called")
        self.measured_tokens = measured_tokens
        self.allowance_tokens = allowance_tokens
        self.provenance = provenance


def fail_admission(message: str) -> NoReturn:
    """Raise AdmissionError (single raise site, so TRY003 stays satisfied at call sites).

    Args:
        message: Human-readable reason the assignment, role or a prerequisite was refused.
    """
    raise AdmissionError(message)


def fail_provider_unavailable(message: str) -> NoReturn:
    """Raise ProviderUnavailableError (single raise site).

    Args:
        message: Human-readable reason the selected provider could not run.
    """
    raise ProviderUnavailableError(message)


def fail_output_rejected(message: str, damaged_json: str | None = None) -> NoReturn:
    """Raise OutputRejectedError (single raise site).

    Args:
        message: Human-readable reason the output or a proposed file was refused.
        damaged_json: What was wrong with an answer that held a JSON object but could not be read.
    """
    error = OutputRejectedError(message)
    error.damaged_json = damaged_json
    raise error


def fail_answer_incomplete(message: str, findings: str | None = None) -> NoReturn:
    """Refuse an answer that lacks something, whose parts do not fit together or, from a coder,
    that names a file it may not give.

    A model step whose answer is refused this way is asked once more and told the findings.

    Args:
        message: Human-readable reason the answer was refused.
        findings: What the model is told; None tells it the message.
    """
    error = OutputRejectedError(message)
    error.content_findings = findings or message
    raise error


def fail_unsettled(message: str, files: Mapping[str, str]) -> NoReturn:
    """Refuse an answer that lacks only what a person can supply, keeping its files.

    Args:
        message: Human-readable reason, with the way out.
        files: The proposed files, checked in every other respect.
    """
    error = OutputRejectedError(message)
    error.unsettled = {"files": dict(files)}
    raise error


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-31 [python-coder]: fail_unsettled() keeps the files of an answer only a person can
#   complete. (#DK-900d-1-viii)
# - 2026-12-31 [python-coder]: fail_answer_incomplete(), the refusal of an incomplete answer of
#   a build step, which is asked for once more. (#DK-900b-2-ix)
# - 2026-12-29 [python-coder]: OutputRejectedError keeps content_findings, the reasons a
#   role's check refused proposed files for what they hold. (#DK-900b-2-vii)
# - 2026-12-28 [python-coder]: OutputRejectedError keeps damaged_json, what was wrong with an
#   unreadable answer, without a subclass. (#DK-900b-2-v)
# - 2026-12-25 18:00 [python-coder]: A refused answer keeps what it cost. (#DK-900b-1)
# ====================================================================
