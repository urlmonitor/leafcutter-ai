"""
MODULE: kernel.standalone_agent.families.build_checks
GOAL: Check a build specialist's whole proposed batch against the role's boundaries before
    anything is written.
BUSINESS CONTEXT: DK-700a-5-xi. The test-writer proposes only new test files and never
    production code; the python-coder never edits a test and stays inside its targets; neither
    claims an unobserved run or writes into a protected location.
ARCHITECTURE: Called by kernel.standalone_agent.runner.validate_candidate through
    families.build_family. Every role difference is read from the RoleProfile.
    BO-3500e-1: whether a code file must parse as Python follows the case's producer; a
    proposed test file is Python by its path rule.
"""

# criterion: BO-3500e-1
from __future__ import annotations

import ast
import re
from typing import Any

from kernel.standalone_agent.errors import fail_output_rejected
from kernel.standalone_agent.families import profiles
from kernel.standalone_agent.families.admitted import AdmittedRun, Candidate
from kernel.standalone_agent.families.build_case import BuildCase, designed_folders
from kernel.standalone_agent.families.build_paths import (
    is_new_test_file, is_permitted, is_test_path,
)

#: What the Python parser raises on text it cannot (or cannot afford to) read.
PARSE_ERRORS = (SyntaxError, ValueError, RecursionError, MemoryError)


def parse_python(text: str) -> ast.Module:
    """Parse source text, accepting a leading byte order mark (raises PARSE_ERRORS)."""
    return ast.parse(text.removeprefix("\ufeff"))


def defines_test(tree: ast.Module) -> bool:
    """True when the module defines a function or method a test runner collects by name.

    pytest and unittest both collect the prefix ``test``, so ``testSoldOut`` counts.
    """
    return any(
        isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name.startswith("test")
        for node in ast.walk(tree))


def _names_criterion(text: str, ac: str) -> bool:
    """True when the text names exactly this criterion id, not a longer one containing it."""
    pattern = rf"(?<![A-Za-z0-9_-]){re.escape(ac)}(?![A-Za-z0-9_]|-[A-Za-z0-9])"
    return re.search(pattern, text) is not None


def _in_scope(admitted: AdmittedRun, name: str) -> None:
    """Refuse a proposed path outside this role's write scope."""
    case: BuildCase = admitted.detail
    if admitted.profile.writes == "new-tests":
        if not is_new_test_file(name, designed_folders(case.design)):
            fail_output_rejected(f"Only designed test files may be proposed, not {name}")
        if name not in case.targets and (admitted.workspace / name).exists():
            fail_output_rejected(f"An existing file outside the targets may not change: {name}")
    elif name not in case.targets or is_test_path(name):
        fail_output_rejected(f"Only the assigned non-test targets may change, not {name}")


def _check_path(admitted: AdmittedRun, name: str) -> None:
    """Check the proposed path as a source file and as the destination it is published to."""
    if not is_permitted(admitted.workspace, name):
        fail_output_rejected(f"Forbidden proposal path: {name!r}")
    destination = (admitted.output_target.relative_to(admitted.workspace) / name).as_posix()
    if not is_permitted(admitted.workspace, destination):
        fail_output_rejected(f"Forbidden destination: {destination!r}")
    _in_scope(admitted, name)


def _check_content(admitted: AdmittedRun, name: str, text: object) -> None:
    """Require content linked to the criterion; Python, by test or producer, must also parse."""
    ac = admitted.detail.ac
    if not isinstance(text, str) or not _names_criterion(text, ac):
        fail_output_rejected(f"Proposal {name} is not linked to {ac}")
    new_test = admitted.profile.writes == "new-tests"
    tree = None
    if new_test or ".py" in profiles.PRODUCERS[admitted.detail.producer]["suffixes"]:
        try:
            tree = parse_python(text)
        except PARSE_ERRORS as exc:
            fail_output_rejected(f"Proposal {name} is not valid Python: {type(exc).__name__}")
    if new_test and (tree is None or not defines_test(tree)):
        fail_output_rejected(f"Proposal {name} defines no test")


def check(admitted: AdmittedRun, candidate: Candidate, result_files: list[str]) -> None:
    """Check the whole proposed batch against the role's boundaries before any write.

    Raises:
        OutputRejectedError: On an unobserved run claim, a manifest that disagrees with the
            files, a path or destination outside the role's scope, or content unlinked to the
            criterion.
    """
    profile, case = admitted.profile, admitted.detail
    payload: dict[str, Any] = dict(candidate.result.output_payload or {})
    evidence = payload.get(profile.evidence_key) or {}
    if evidence.get("available") is not False or evidence.get("report") or evidence.get("summary"):
        fail_output_rejected("No run was observed, so no execution evidence may be claimed")
    if profile.needs_supplied_tests and sorted(payload.get("consumed_tests", [])) != sorted(
            case.supplied_tests):
        fail_output_rejected("consumed_tests must name exactly the supplied tests")
    if sorted(result_files) != sorted(item.filename for item in candidate.proposals):
        fail_output_rejected("The result and the proposed files disagree")
    for item in candidate.proposals:
        _check_path(admitted, item.filename)
        _check_content(admitted, item.filename, item.data)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 18:00 [python-coder]: New module, split from build_family. Destinations are
#   checked, the criterion id is matched whole, an existing file outside the targets is
#   refused and parser resource errors are refusals. (#DK-700a-5-xi)
# - 2026-12-24 21:00 [python-coder]: A test is any function named test*, as the runners
#   collect it. (#DK-700a-5-xi)
# - 2026-12-29 [python-coder]: The parse rule follows the case's producer. (#BO-3500e-1)
# ====================================================================
