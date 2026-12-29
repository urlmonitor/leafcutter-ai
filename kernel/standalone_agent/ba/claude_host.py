"""
MODULE: kernel.standalone_agent.ba.claude_host
GOAL: Run one tool-free Claude Code turn with explicit evidence and return measured usage,
    keeping live execution evidence separate from the offline scripted suite.
BUSINESS CONTEXT: DK-700a-2-ii completes the specialist under the same versioned contract,
    input, tool-request and artifact boundaries as the offline run. Each provider is checked
    independently — a missing or failing Claude Code CLI names 'claude' and the reason, and
    never silently falls back to the scripted provider.
ARCHITECTURE: Launch the native 'claude' executable without a shell, in an empty temporary
    directory with only the role instructions on disk, and send the assignment evidence over
    stdin. No tool is offered ('--tools ''); one turn only; never retried on failure. A caller
    that hands over the shape of its answer gets it through Claude's StructuredOutput tool
    within three turns; claude_model holds what differs then (DK-900b-2-vi). A caller
    that substitutes a recording for the process declares it with recorded_transport(), so the
    run is never labelled live evidence (DK-700d-3-ii).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import errno
import json
import logging
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic
from typing import Any

from kernel.contracts.capability import RequestedModel, Usage
from kernel.standalone_agent.ba import claude_model, claude_usage
from kernel.standalone_agent.errors import (
    fail_admission, fail_output_rejected, fail_provider_unavailable,
)

logger = logging.getLogger(__name__)

_RECORDED: ContextVar[bool] = ContextVar("claude_recorded_transport", default=False)


@contextmanager
def recorded_transport() -> Iterator[None]:
    """Declare that the process boundary is a recording for the duration of the block.

    Yields:
        None: Runs made inside the block are recorded-boundary evidence.
    """
    token = _RECORDED.set(True)
    try:
        yield
    finally:
        _RECORDED.reset(token)


@dataclass
class CallTrace:
    """What the process call inside a traced block did."""

    on_launch: Callable[[], None] | None = None
    """Run right before the process is launched; an error there stops the launch."""
    on_never_started: Callable[[], None] | None = None
    """Run when the launch turns out to have failed before there was a process."""
    started: bool = False
    """The claude process was launched, so the request may have gone out."""
    usage: Usage | None = None
    """What the answer reported, kept when a check refuses the answer."""
    unreported: str | None = None
    """Which usage figures the answer left out; None when it left out none."""
    answer: str | None = None
    """The answer text exactly as it came, kept before any check can refuse it."""
    others: tuple[dict[str, str], ...] = ()
    """The further answers of a call that was given the shape of its answer."""
    largest: claude_usage.InputTokens | None = None
    """The input of the largest request of a call that made several."""

    def launching(self) -> None:
        """Say that the process is about to be launched."""
        if self.on_launch is not None:
            self.on_launch()
        self.started = True

    def never_started(self) -> None:
        """Take the launch back: the operating system never ran the process."""
        self.started = False
        if self.on_never_started is not None:
            self.on_never_started()


_TRACE: ContextVar[CallTrace | None] = ContextVar("claude_call_trace", default=None)


@contextmanager
def traced_call(
    on_launch: Callable[[], None] | None = None,
    on_never_started: Callable[[], None] | None = None,
) -> Iterator[CallTrace]:
    """Watch the call made inside the block, and accept unreported usage as unknown counts.

    A route's model step does this and records what it cannot know as unknown; a direct run
    does not and keeps its provider_unavailable outcome for a missing or invalid usage.

    Args:
        on_launch: Run right before the process is launched.
        on_never_started: Run when the process was never started after all.

    Yields:
        CallTrace: Filled in while the call runs.
    """
    trace = CallTrace(on_launch, on_never_started)
    token = _TRACE.set(trace)
    try:
        yield trace
    finally:
        _TRACE.reset(token)


def evidence_label() -> str:
    """Name the kind of evidence a Claude run made now would be.

    Returns:
        str: The recorded-boundary label inside recorded_transport(), else the live label.
    """
    return "recorded-boundary evidence" if _RECORDED.get() else "live Claude Code"


def find_claude() -> str:
    """Resolve the native Claude Code CLI, including npm's Windows install, without cmd.exe.

    Returns:
        str: The resolved executable path.

    Raises:
        ProviderUnavailableError: If no 'claude' executable is found on PATH, naming
            'claude' and the reason — codex and scripted selections never reach this check.
    """
    for entry in os.get_exec_path():
        directory = Path(entry)
        if not directory.is_absolute() or directory.resolve() == Path.cwd().resolve():
            continue
        if os.name == "nt":
            for exe in (
                directory / "claude.exe",
                directory / "node_modules/@anthropic-ai/claude-code/bin/claude.exe",
            ):
                if exe.is_file():
                    return str(exe)
        else:
            exe_path = shutil.which("claude", path=entry)
            if exe_path:
                return exe_path
    fail_provider_unavailable("Claude Code executable is unavailable on PATH")


def _measure(stdout: str, elapsed: int, exit_code: int) -> claude_usage.Reading | None:
    """Read the usage of whatever the process printed; None when it is no JSON object."""
    try:
        reply = json.loads(stdout)
    except (ValueError, RecursionError) as exc:
        logger.warning("Claude's output holds no usage to read: %s", type(exc).__name__)
        return None
    if not isinstance(reply, dict):
        return None
    traced = _TRACE.get() is not None
    return claude_usage.read(
        reply, elapsed, absent_cache=None if traced else 0, exit_code=exit_code)


def _answer_of(stdout: str) -> str | None:
    """The "result" text of the CLI's reply; None when the reply has none."""
    try:
        reply = json.loads(stdout)
    except (ValueError, RecursionError):
        return None
    text = reply.get("result") if isinstance(reply, dict) else None
    return text if isinstance(text, str) else None


def _keep(trace: CallTrace, reading: claude_usage.Reading | None) -> None:
    """Keep the reported usage on the trace before any check can refuse the answer."""
    if reading is None:
        return
    usage = reading.usage
    if all(count is None for count in (
            usage.input_tokens, usage.output_tokens, usage.cache_write_tokens,
            usage.cache_read_tokens)):
        return
    trace.usage = usage
    if reading.missing:
        trace.unreported = ("provider response usage is missing or invalid: "
                            + ", ".join(reading.missing))


def _checked(reading: claude_usage.Reading, limit: int, traced: bool) -> Usage:
    """Refuse what a run must not accept and return the usage of an answer that passed."""
    if not traced:
        if not reading.block:
            fail_provider_unavailable("Claude did not report token usage")
        if reading.missing:
            fail_provider_unavailable(f"Claude did not report valid {reading.missing[0]}")
    if reading.main_tokens > limit:
        fail_output_rejected("Claude exceeded the assignment token budget")
    if reading.bad_cost:
        fail_provider_unavailable("Claude returned invalid cost data")
    return reading.usage


def _result(stdout: str, last_turn: int = 1) -> dict[str, Any]:
    """Parse and self-check Claude's one JSON CLI envelope before its payload is trusted."""
    try:
        payload = json.loads(stdout)
    except (ValueError, RecursionError):
        fail_provider_unavailable("Claude returned an unreadable CLI response")
    if (not isinstance(payload, dict) or payload.get("type") != "result"
            or payload.get("is_error") is not False or payload.get("subtype") != "success"):
        fail_provider_unavailable("Claude did not complete successfully. Check CLI authentication and availability.")
    turns = payload.get("num_turns")
    if payload.get("permission_denials") or type(turns) is not int or not 1 <= turns <= last_turn:
        fail_provider_unavailable("Claude requested tools or exceeded its turn limit")
    if not isinstance(payload.get("result"), str):
        fail_output_rejected("Claude returned no response text")
    return payload


def compose_instructions(frame: str, role_text: str) -> str:
    """Write the system prompt: the installed role between the caller's protocol frame.

    Args:
        frame: The caller's protocol, repeated before and after the role instructions.
        role_text: The installed role's raw text; its frontmatter is stripped here.

    Returns:
        str: The instructions exactly as run_claude receives them.

    Raises:
        AdmissionError: If the installed instructions are empty.
    """
    instructions = role_text.split("\n---\n", 1)[-1].strip()
    if not instructions:
        fail_admission("Installed role instructions are empty")
    return frame + "\nInstalled role instructions:\n" + instructions + "\n" + frame


def run_installed_role(
    frame: str, role_text: str, evidence: str, *, seconds: float, tokens: int,
    model: RequestedModel | None = None, answer_schema: dict[str, Any] | None = None,
) -> tuple[str, Usage]:
    """Run one call under an installed role prompt, wrapped in the caller's protocol frame.

    Args:
        frame: The caller's protocol, repeated before and after the role instructions.
        role_text: The installed role's raw text; its frontmatter is stripped here.
        evidence: The admitted JSON evidence.
        seconds: The remaining time budget.
        tokens: The token budget.
        model: The model to ask for; None leaves the choice to the CLI.
        answer_schema: The shape of the answer; None asks for text.

    Returns:
        tuple[str, Usage]: The response text and measured usage.

    Raises:
        AdmissionError: If the installed instructions are empty.
    """
    return run_claude(
        compose_instructions(frame, role_text), evidence, seconds=seconds, tokens=tokens,
        model=model, answer_schema=answer_schema)


def _never_launched(exc: OSError) -> bool:
    """Say whether the error proves the process was never started."""
    return isinstance(exc, (FileNotFoundError, PermissionError)) or exc.errno == errno.ENOEXEC


def run_claude(
    instructions: str, evidence: str, *, seconds: float, tokens: int,
    model: RequestedModel | None = None, answer_schema: dict[str, Any] | None = None,
) -> tuple[str, Usage]:
    """Run exactly one Claude Code call without tools. Only an explicit live selection reaches here.

    Args:
        instructions: The installed role's own instructions (frontmatter already stripped).
        evidence: The admitted, curated JSON evidence to send over stdin — never the scripted
            acceptance scenarios or an answer key.
        seconds: The remaining assignment time budget for this one call.
        tokens: The assignment's token budget, used both as a pre-flight size check and to
            reject an over-budget reported usage.
        model: The model and effort to ask for, with the CLI's own model switching turned
            off and an answer of another model refused; None asks for nothing.
        answer_schema: The shape of the answer, as plain JSON Schema. With it Claude answers
            through its StructuredOutput tool within three turns; None is one turn of text.

    Returns:
        tuple[str, Usage]: Claude's raw answer, a structured one as JSON text, and the usage.

    Raises:
        ProviderUnavailableError: If the CLI is missing, fails to start, times out, exits
            non-zero, requests a tool, returns an unreadable or unsuccessful response, or
            another model than the requested one answered.
        OutputRejectedError: If the budget is insufficient before the call, the reported
            usage exceeds the assignment's token budget, or no answer of the given shape came
            within the turns.
    """
    exe = find_claude()
    if seconds <= 0 or len(instructions.encode()) + len(evidence.encode()) > 4 * tokens:
        fail_output_rejected("Insufficient assignment budget for the Claude request")
    start = monotonic()
    traced = _TRACE.get() is not None
    trace = _TRACE.get() or CallTrace()
    try:
        with TemporaryDirectory(prefix="leafcutter-role-") as cwd:
            prompt = Path(cwd) / "role.md"
            prompt.write_text(instructions, encoding="utf-8")
            cmd = [
                exe, "-p", "--system-prompt-file", str(prompt),
                "--tools", "", "--strict-mcp-config", "--disable-slash-commands",
                "--permission-mode", "dontAsk", "--no-session-persistence",
                "--setting-sources", "", "--settings", '{"disableAllHooks":true}',
            ]
            cmd += claude_model.answer_options(answer_schema) + claude_model.options(model)
            trace.launching()
            try:
                ran = subprocess.run(
                    cmd, input=evidence, capture_output=True, encoding="utf-8",
                    cwd=cwd, timeout=seconds, check=False, **claude_model.process_settings(model),
                )
            except OSError as exc:
                logger.warning("Could not run Claude Code: %s", exc)
                if _never_launched(exc):
                    trace.never_started()
                raise
    except subprocess.TimeoutExpired:
        fail_provider_unavailable("Claude exceeded the assignment time limit")
    except (OSError, UnicodeError) as exc:
        fail_provider_unavailable(f"Could not run Claude Code ({type(exc).__name__})")
    stdout, shaped = ran.stdout, None
    if answer_schema is not None:
        stdout, shaped = claude_model.read_stream(ran.stdout, answer_schema)
    reading = _measure(stdout, round((monotonic() - start) * 1000), ran.returncode)
    _keep(trace, reading)
    trace.answer = shaped.answer if shaped else _answer_of(stdout)
    if shaped:
        trace.others, trace.largest = shaped.others, shaped.largest
        claude_model.refuse_unanswered(shaped, finished=False)
    claude_model.refuse_reported_error(model, stdout)
    if ran.returncode:
        claude_model.refuse_older_cli(ran.stderr)
        fail_provider_unavailable(f"Claude exited with code {ran.returncode}. Check CLI setup and authentication.")
    reply = _result(stdout, claude_model.LAST_TURN if shaped else 1)
    if reading is None:  # _result has already refused an output that is no JSON object
        fail_provider_unavailable("Claude returned an unreadable CLI response")
    claude_model.refuse_other_model(model, reading.usage.model_id)
    # The budget is sized for one request; the usage adds up every request of the call.
    usage = _checked(reading, tokens * (shaped.requests if shaped else 1), traced)
    if shaped:
        claude_model.refuse_unanswered(shaped, finished=True)
    return reply["result"], usage


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-29 [python-coder]: The trace keeps every answer and the largest request. (#DK-900b-2-vi)
# - 2026-12-28 [python-coder]: A caller may hand over the shape of its answer: up to three turns
#   and a token budget per request. (#DK-900b-2-vi)
# - 2026-12-28 [python-coder]: The trace keeps the answer text before any check can refuse it.
#   (#DK-900b-2-iv)
# - 2026-12-28 [python-coder]: A requested model is asked for and no other is accepted. (#DK-900b-2-ii) (#DK-900b-2-iii)
# - 2026-12-26 [python-coder]: The usage is read before any refusal, per model
#   covering every model (claude_usage), and a traced call is told before the launch. (#DK-900c-1) (#DK-900c-1-i)
# - 2026-12-26 [python-coder]: A route's model step traces its call: whether the process was
#   started, what it reported, and missing or invalid counts as unknown. A direct run still
#   refuses them. (#DK-900c-1-i)
# - 2026-12-21 [python-coder] New module. Isolates the live Claude Code process
#   boundary from the consumer workspace and from the offline scripted suite;
#   the host runs tool-free in a throwaway temp directory and is never retried
#   on failure. (#DK-700a-2-ii)
# - 2026-12-23 11:51 [python-coder]: Added recorded_transport() and evidence_label()
#   so a declared recording is never reported as a live run. (#DK-700d-3-ii)
# - 2026-12-24 23:00 [python-coder]: Usage keeps the cache-write and cache-read parts of the
#   input total. (#DK-900b-2)
# - 2026-12-24 12:04 [python-coder]: Added run_installed_role() so every role family shares the
#   frontmatter strip and framing. (#DK-700a-5-xi)
# - 2026-12-25 [python-coder]: compose_instructions() is the one composition of the system
#   prompt, so it can be measured before the call. (#DK-900b-2-i)
# ====================================================================
