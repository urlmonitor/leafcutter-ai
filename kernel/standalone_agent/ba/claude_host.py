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
    that substitutes a recording for the process declares it with recorded_transport(), so the
    run is never labelled live evidence (DK-700d-3-ii).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic
from typing import Any

from kernel.contracts.capability import Usage
from kernel.standalone_agent.errors import (
    fail_admission, fail_output_rejected, fail_provider_unavailable,
)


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


def _tokens(raw: dict[str, Any], key: str, *, optional: bool = False) -> int:
    """Narrow one reported token count, or block the provider naming the missing field."""
    count = raw.get(key, 0 if optional else None)
    if type(count) is not int or count < 0:
        fail_provider_unavailable(f"Claude did not report valid {key}")
    return count


def _usage(reply: dict[str, Any], limit: int, elapsed: int) -> Usage:
    """Build the measured Usage record and reject a result that exceeds the token budget."""
    raw = reply.get("usage")
    if not isinstance(raw, dict):
        fail_provider_unavailable("Claude did not report token usage")
    cache_read = _tokens(raw, "cache_read_input_tokens", optional=True)
    cache_write = _tokens(raw, "cache_creation_input_tokens", optional=True)
    inputs = _tokens(raw, "input_tokens") + cache_read + cache_write
    outputs = _tokens(raw, "output_tokens")
    if inputs + outputs > limit:
        fail_output_rejected("Claude exceeded the assignment token budget")
    cost = reply.get("total_cost_usd")
    if cost is not None and (type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0):
        fail_provider_unavailable("Claude returned invalid cost data")
    models = reply.get("modelUsage")
    model = next(iter(models)) if isinstance(models, dict) and len(models) == 1 else None
    return Usage(
        provider="host", model_id=model, calls=1, input_tokens=inputs, output_tokens=outputs,
        duration_ms=elapsed, cost_usd=cost, cost_provenance="reported" if cost is not None else "unavailable",
        cache_write_tokens=cache_write, cache_read_tokens=cache_read,
    )


def _result(stdout: str) -> dict[str, Any]:
    """Parse and self-check Claude's one JSON CLI envelope before its payload is trusted."""
    try:
        payload = json.loads(stdout)
    except (ValueError, RecursionError):
        fail_provider_unavailable("Claude returned an unreadable CLI response")
    if (not isinstance(payload, dict) or payload.get("type") != "result"
            or payload.get("is_error") is not False or payload.get("subtype") != "success"):
        fail_provider_unavailable("Claude did not complete successfully. Check CLI authentication and availability.")
    turns = payload.get("num_turns")
    if payload.get("permission_denials") or type(turns) is not int or turns != 1:
        fail_provider_unavailable("Claude requested tools or exceeded one turn")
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
) -> tuple[str, Usage]:
    """Run one turn under an installed role prompt, wrapped in the caller's protocol frame.

    Args:
        frame: The caller's protocol, repeated before and after the role instructions.
        role_text: The installed role's raw text; its frontmatter is stripped here.
        evidence: The admitted JSON evidence.
        seconds: The remaining time budget.
        tokens: The token budget.

    Returns:
        tuple[str, Usage]: The response text and measured usage.

    Raises:
        AdmissionError: If the installed instructions are empty.
    """
    return run_claude(
        compose_instructions(frame, role_text), evidence, seconds=seconds, tokens=tokens)


def run_claude(instructions: str, evidence: str, *, seconds: float, tokens: int) -> tuple[str, Usage]:
    """Run exactly one tool-free Claude Code turn. Only an explicit live selection reaches here.

    Args:
        instructions: The installed role's own instructions (frontmatter already stripped).
        evidence: The admitted, curated JSON evidence to send over stdin — never the scripted
            acceptance scenarios or an answer key.
        seconds: The remaining assignment time budget for this one call.
        tokens: The assignment's token budget, used both as a pre-flight size check and to
            reject an over-budget reported usage.

    Returns:
        tuple[str, Usage]: Claude's raw BA response text and the measured usage.

    Raises:
        ProviderUnavailableError: If the CLI is missing, fails to start, times out, exits
            non-zero, requests a tool, or returns an unreadable or unsuccessful response.
        OutputRejectedError: If the budget is insufficient before the call, or the reported
            usage exceeds the assignment's token budget.
    """
    exe = find_claude()
    if seconds <= 0 or len(instructions.encode()) + len(evidence.encode()) > 4 * tokens:
        fail_output_rejected("Insufficient assignment budget for the Claude request")
    start = monotonic()
    try:
        with TemporaryDirectory(prefix="leafcutter-role-") as cwd:
            prompt = Path(cwd) / "role.md"
            prompt.write_text(instructions, encoding="utf-8")
            cmd = [
                exe, "-p", "--output-format", "json", "--system-prompt-file", str(prompt),
                "--tools", "", "--strict-mcp-config", "--disable-slash-commands",
                "--permission-mode", "dontAsk", "--no-session-persistence", "--max-turns", "1",
                "--setting-sources", "", "--settings", '{"disableAllHooks":true}',
            ]
            ran = subprocess.run(
                cmd, input=evidence, capture_output=True, encoding="utf-8",
                cwd=cwd, timeout=seconds, check=False,
            )
    except subprocess.TimeoutExpired:
        fail_provider_unavailable("Claude exceeded the assignment time limit")
    except (OSError, UnicodeError) as exc:
        fail_provider_unavailable(f"Could not run Claude Code ({type(exc).__name__})")
    if ran.returncode:
        fail_provider_unavailable(f"Claude exited with code {ran.returncode}. Check CLI setup and authentication.")
    reply = _result(ran.stdout)
    usage = _usage(reply, tokens, round((monotonic() - start) * 1000))
    return reply["result"], usage


# ====================================================================
# DECISION HISTORY
# ====================================================================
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
