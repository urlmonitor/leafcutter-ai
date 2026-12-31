"""
MODULE: kernel.standalone_agent.cli
GOAL: The installed `leafcutter agent run <role> --provider P --input FILE --output DIR`
    surface: one JSON receipt on stdout, diagnostics on stderr, and the fixed exit codes
    0/2/3/4.
BUSINESS CONTEXT: DK-700f-2. stdout carries exactly one JSON object matching
    schemas/standalone-cli-result.schema.json; file names are relative to --output. A blocked
    or failed run writes nothing and reports an empty file list.
ARCHITECTURE: A thin projection over kernel.standalone_agent.runner.run_assignment(); the
    launcher (owned by packaging) resolves install_root and calls main(argv, install_root=...)
    with argv starting at 'agent'. The workspace is always the caller's current directory.
    Every command that does not start with 'agent' is handed to kernel.graphs.cli.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from kernel.standalone_agent.errors import (
    AdmissionError,
    OutputRejectedError,
    ProviderUnavailableError,
    fail_admission,
)
from kernel.standalone_agent.paths import resolve_in_workspace
from kernel.standalone_agent.runner import proposal_files, run_assignment

_EXIT_SUCCESS = 0
_EXIT_ADMISSION = 2
_EXIT_PROVIDER = 3
_EXIT_OUTPUT = 4


def _parse_args(argv: list[str]) -> tuple[str, str, str, str]:
    """Parse 'agent run <role> --provider P --input FILE --output DIR'.

    Returns:
        tuple[str, str, str, str]: (role, provider, input_path, output_dir).

    Raises:
        AdmissionError: If the command shape or a flag is malformed.
    """
    if len(argv) < 3 or argv[0] != "agent" or argv[1] != "run":
        fail_admission("expected 'agent run <role> --provider P --input FILE --output DIR'")
    role = argv[2]
    flags = {"--provider": "scripted", "--input": None, "--output": None}
    rest = argv[3:]
    if len(rest) % 2 != 0:
        fail_admission("malformed flags: every option needs exactly one value")
    seen = set()
    for flag, value in zip(rest[0::2], rest[1::2], strict=True):
        if flag not in flags:
            fail_admission(f"unknown flag '{flag}'")
        if flag in seen or not value.strip() or value.startswith("--"):
            fail_admission(f"duplicate flag or missing value for {flag}")
        seen.add(flag)
        flags[flag] = value
    if flags["--provider"] not in {"claude", "codex", "scripted"}:
        fail_admission(f"unknown provider: {flags['--provider']}")
    if flags["--input"] is None or flags["--output"] is None:
        fail_admission("both --input and --output are required")
    return role, flags["--provider"], flags["--input"], flags["--output"]


def _load_assignment(workspace: Path, input_path: str) -> dict[str, object]:
    """Read and parse the --input assignment file from the workspace."""
    path = resolve_in_workspace(workspace, input_path, label="input")
    if not path.is_file():
        fail_admission(f"input file '{input_path}' does not exist")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        fail_admission(f"input file '{input_path}' is not valid JSON: {exc}")
    if not isinstance(data, dict):
        fail_admission(f"input file '{input_path}' must contain a JSON object")
    return data


def _print_receipt(status: str, provider: str, files: list[str], error: str | None) -> None:
    """Print exactly one compact JSON receipt to stdout."""
    receipt = {"status": status, "provider": provider, "files": files, "error": error}
    sys.stdout.write(json.dumps(receipt) + "\n")


def main(argv: list[str], *, install_root: Path) -> int:
    """Run the installed CLI surface and return its process exit code.

    Args:
        argv: The command's own arguments, starting with 'agent' (the launcher's own program
            name is already stripped).
        install_root: The deployed .leafcutter install root passed by the launcher.

    Returns:
        int: 0 on success, 2/3/4 on the admission/provider/output refusal categories.
    """
    if argv[:1] != ["agent"]:
        from kernel.graphs.cli import main as run_command  # noqa: PLC0415  (lazy by design)

        return run_command(argv, install_root=install_root)
    workspace = Path.cwd()
    provider = "scripted"
    try:
        role, provider, input_path, output_dir = _parse_args(argv)
        assignment = _load_assignment(workspace, input_path)
        if assignment.get("role") != role:
            fail_admission(f"CLI role '{role}' disagrees with assignment role")
        invocation, result = run_assignment(
            assignment, workspace=workspace, install_root=install_root,
            output_dir=workspace / output_dir, provider=provider,
        )
    except AdmissionError as exc:
        sys.stderr.write(f"admission refused: {exc}\n")
        _print_receipt("blocked", provider, [], str(exc))
        return _EXIT_ADMISSION
    except ProviderUnavailableError as exc:
        sys.stderr.write(f"provider unavailable: {exc}\n")
        _print_receipt("failed", provider, [], str(exc))
        return _EXIT_PROVIDER
    except OutputRejectedError as exc:
        sys.stderr.write(f"output rejected: {exc}\n")
        _print_receipt("failed", provider, [], str(exc))
        return _EXIT_OUTPUT

    files = sorted(proposal_files(result, role))
    diagnostic = (
        "no credentials or model calls" if provider == "scripted"
        else result.usage[0].model_dump_json()
    )
    sys.stderr.write(
        f"invocation {invocation.id}: resolved and wrote {len(files)} proposal(s) to "
        f"{output_dir}; provider '{provider}', {diagnostic}\n"
    )
    notes = (result.output_payload or {}).get("anomalies")
    for note in notes if isinstance(notes, list) else []:
        sys.stderr.write(f"anomaly: {note}\n")
    _print_receipt("completed", provider, files, None)
    return _EXIT_SUCCESS


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 [python-coder]: A completed run's anomalies are printed to stderr.
#   (#DK-700a-5-x)
# - 2026-12-24 [python-coder]: Commands other than 'agent' go to the run command.
#   (#DK-900e-2)
# - 2026-12-21 [python-coder]: The stderr diagnostic line now reports the
#   actual measured usage for a live provider instead of always claiming
#   "no credentials or model calls" — that claim stays true only for the
#   scripted provider. (#DK-700a-2-ii)
# ====================================================================
