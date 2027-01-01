"""
MODULE: kernel.standalone_agent.families.planning.validators
GOAL: Run the repository's own checkers, as shipped in the install, as separate processes with
    fixed arguments: the product-truth checks and the design pre-pass.
BUSINESS CONTEXT: DK-700a-5-x. The rules stay where the repository keeps them; nothing here
    restates one.
ARCHITECTURE: The product-truth modules are flat scripts, so they run through
    truth_validator.py. They are installed at docs/product-truth below the install, so the
    package root they put on sys.path is the install. No shell and no PYTHON* environment; the
    only variable argument is an install or workspace path and schema-checked record ids. A
    checker that cannot run refuses, with the caller's own refusal class and no traceback; that
    refusal is marked as not about the content of any proposed file.
"""

from __future__ import annotations

from collections.abc import Callable
import json
import logging
from pathlib import Path
import subprocess
import sys
from typing import Any, NoReturn

from kernel.standalone_agent.errors import OutputRejectedError, fail_admission

logger = logging.getLogger(__name__)

_TRUTH_SCRIPTS = "docs/product-truth/scripts"
_PRE_PASS = "scripts/ac_store/design_prepass.py"
_SECONDS = 300


Refusal = Callable[[str], NoReturn]


def _incomplete(fail: Refusal, message: str) -> NoReturn:
    """Refuse because the check did not complete; that is no fault of any proposed file."""
    try:
        fail(message)
    except OutputRejectedError as exc:
        exc.content_findings = ""  # not None: nobody may take the message for a finding
        raise


def run_script(
    install_root: Path, script: Path, arguments: list[str], stdin: str = "",
    fail: Refusal = fail_admission,
) -> str:
    """Run one shipped script and return its standard output, or refuse."""
    if not script.is_file():
        _incomplete(fail, f"Missing installed validator '{script.name}'")
    command = [sys.executable, "-E", "-B", "-X", "utf8", str(script), *arguments]
    try:
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, cwd=install_root) as process:
            try:
                out, err = process.communicate(stdin.encode("utf-8"), timeout=_SECONDS)
            except subprocess.TimeoutExpired:
                process.kill()
                _incomplete(fail, f"Validator {script.name} exceeded its time limit")
    except OSError as exc:
        _incomplete(fail, f"Validator {script.name} could not start: {type(exc).__name__}")
    if process.returncode:
        logger.warning("Validator %s failed: %s", script.name,
                       err.decode("utf-8", "replace")[-2000:])
        _incomplete(fail, f"Validator {script.name} failed (exit {process.returncode})")
    return out.decode("utf-8", "replace")


def truth_errors(
    install_root: Path, check: str, payload: dict[str, Any], fail: Refusal = fail_admission,
) -> list[str]:
    """Run one named product-truth check and return its findings.

    Args:
        install_root: The resolved install root.
        check: 'classification', 'datasets' or 'flows' (see truth_validator).
        payload: The documents that check takes.
        fail: How to refuse when the checker cannot complete.

    Returns:
        list[str]: One message per finding; empty when the check passed.

    Raises:
        AdmissionError: If the checker is missing or did not complete.
    """
    script = Path(__file__).with_name("truth_validator.py")
    return script_errors(install_root, script, [str(install_root / _TRUTH_SCRIPTS), check],
                         payload, check, fail)


def script_errors(
    install_root: Path, script: Path, arguments: list[str], payload: dict[str, Any], check: str,
    fail: Refusal = fail_admission,
) -> list[str]:
    """Run one shipped check script over ``payload`` and return the findings it prints."""
    out = run_script(install_root, script, arguments, json.dumps(payload, default=str), fail)
    try:
        errors = json.loads(out)["errors"]
    except (ValueError, KeyError, TypeError, RecursionError):
        _incomplete(fail, f"The {check} check gave no readable answer")
    return [str(error) for error in errors]


def pre_pass(install_root: Path, workspace: Path, ids: list[str]) -> Any:
    """Return the design pre-pass report of ``ids`` over the stored records, as of now."""
    out = run_script(install_root, install_root / _PRE_PASS, [
        "--ids", ",".join(ids), "--repo-root", str(workspace),
        "--store-root", str(workspace / "docs" / "acceptance-criteria")])
    try:
        return json.loads(out)
    except (ValueError, RecursionError):
        fail_admission("The pre_pass script gave no readable report")


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 21:00 [python-coder]: New module. (#DK-700a-5-x)
# - 2026-12-24 23:00 [python-coder]: Scripts moved below docs/ so their package root is the
#   install; a crash after the provider ran is a rejected output. (#DK-700a-5-x)
# - 2026-12-25 [python-coder]: script_errors also runs the review roles' reply check.
#   (#DK-700a-5)
# - 2026-12-30 [python-coder]: A check that did not complete is marked as not about the files'
#   content, so the author is not asked again for it. (#DK-900b-2-vii)
# ====================================================================
