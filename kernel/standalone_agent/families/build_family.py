"""
MODULE: kernel.standalone_agent.families.build_family
GOAL: Admit and publish (checks in build_checks) one build specialist's proposal (test-writer, python-coder).
BUSINESS CONTEXT: DK-700a-5-xi. The test-writer refuses without a test design, never proposes
    production code and never claims an unobserved red run; the python-coder refuses without a
    supplied test, never edits a test and stays inside its targets. A standalone proposal
    executes nothing and confers no authority.
ARCHITECTURE: Called only by kernel.standalone_agent.runner. Every role difference is read
    from the RoleProfile. All sources are read once at admission, inside the caller's read
    area and against its read budget; kernel.standalone_agent.families.build_authors sees only those.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from kernel.contracts.base import canonical_json, sha256_hex
from kernel.standalone_agent import output, schemas
from kernel.standalone_agent.families.admitted import AdmittedRun, Assignment, Candidate
from kernel.standalone_agent.errors import fail_admission
from kernel.standalone_agent.families.build_case import BuildCase
from kernel.standalone_agent.families.build_checks import (
    PARSE_ERRORS, check, defines_test, parse_python,
)
from kernel.standalone_agent.families.build_paths import is_permitted, is_test_path
from kernel.standalone_agent.invocation import new_invocation
from kernel.standalone_agent.paths import ensure_within_read_roots, resolve_in_workspace
from kernel.standalone_agent.families.profiles import RoleProfile
from kernel.standalone_agent.read_budget import ReadLedger

__all__ = ["EXTRA_SCHEMAS", "admit", "check", "provider_inputs", "publish"]

#: Installed schemas this family needs beyond its output and the receipt.
EXTRA_SCHEMAS: tuple[str, ...] = ()
_AC_ROOT = "docs/acceptance-criteria"
_INPUT_FIELDS = ("ac", "component", "criteria", "targets", "supplied_tests")


class _Sources:
    """Reads consumer files inside the granted read area, charging the read budget."""

    def __init__(self, workspace: Path, read_roots: list[str], ledger: ReadLedger) -> None:
        """Hold the resolved workspace, the granted read roots and the read budget."""
        self.workspace, self.read_roots, self.ledger = workspace, read_roots, ledger

    def read(self, relative: str, label: str) -> str:
        """Return one permitted file's text with its line endings, or refuse admission."""
        path = resolve_in_workspace(self.workspace, relative, label=label)
        ensure_within_read_roots(self.workspace, path, self.read_roots, label=label)
        if not path.is_file():
            fail_admission(f"Missing {label} '{relative}'. No provider started.")
        self.ledger.charge(relative)
        try:
            with path.open(encoding="utf-8", newline="") as handle:
                return handle.read()
        except (OSError, UnicodeError) as exc:
            fail_admission(f"Cannot read {label} '{relative}': {exc}")


def _record(sources: _Sources, ac_id: str) -> tuple[str, dict[str, Any]]:
    """Load the one stored criterion record named ``<ac_id>.yaml``: its text and content."""
    matches = sorted((sources.workspace / _AC_ROOT).rglob(f"{ac_id}.yaml"))
    if len(matches) != 1:
        fail_admission(f"Expected exactly one criterion record for {ac_id}, found {len(matches)}")
    text = sources.read(matches[0].relative_to(sources.workspace).as_posix(), "criterion record")
    try:
        record = yaml.safe_load(text)
    except (yaml.YAMLError, ValueError, RecursionError, MemoryError) as exc:
        fail_admission(f"Unreadable criterion record for {ac_id}: {exc}")
    if not isinstance(record, dict) or record.get("id") != ac_id:
        fail_admission(f"The criterion record does not describe {ac_id}")
    return text, record


def _design(record: dict[str, Any], ac_id: str) -> list[dict[str, Any]]:
    """Return the record's test design, refusing a record without one."""
    spec = record.get("test_spec")
    if not isinstance(spec, list) or not spec or not all(
            isinstance(item, dict) and isinstance(item.get("name"), str) for item in spec):
        fail_admission(f"Missing test design (test_spec) for {ac_id}. No provider started.")
    return spec


def _check_record(record: dict[str, Any], payload: dict[str, Any]) -> None:
    """The assignment must restate the stored record, not replace it."""
    if record.get("component") != payload["component"]:
        fail_admission(f"The assignment's component does not match {payload['ac']}")
    stored = record.get("criteria")
    if not isinstance(stored, str) or stored.split() != payload["criteria"].split():
        fail_admission(f"The assignment's criteria do not match the record of {payload['ac']}")


def _target_texts(sources: _Sources, targets: list[str]) -> dict[str, str]:
    """Check every target, then read those that exist; a new target is empty."""
    for target in targets:
        if not target.endswith(".py") or not is_permitted(sources.workspace, target):
            fail_admission(f"Target {target!r} is not a permitted Python source path")
        ensure_within_read_roots(
            sources.workspace, sources.workspace / target, sources.read_roots, label="target")
    return {
        target: sources.read(target, "target") if (sources.workspace / target).exists() else ""
        for target in targets
    }


def _check_has_test(texts: dict[str, str]) -> None:
    """Every supplied file must be Python; at least one of them must define a test.

    The others are support files (helpers, conftest.py) the tests need.
    """
    found = False
    for name, text in texts.items():
        try:
            tree = parse_python(text)
        except PARSE_ERRORS as exc:
            fail_admission(f"Supplied test '{name}' is not valid Python: {type(exc).__name__}")
        found = found or defines_test(tree)
    if not found:
        fail_admission("No supplied test file defines a test. No provider started.")


def _supplied(sources: _Sources, profile: RoleProfile, supplied: list[str]) -> dict[str, str]:
    """Check the role's prerequisite on supplied tests and read them."""
    if not profile.needs_supplied_tests:
        if supplied:
            fail_admission("This role takes no supplied_tests")
        return {}
    if not supplied:
        fail_admission("A supplied failing test is required. No provider started.")
    for name in supplied:
        if not is_permitted(sources.workspace, name) or not is_test_path(name):
            fail_admission(f"Supplied test {name!r} is not a test file path")
    texts = {name: sources.read(name, "supplied test") for name in supplied}
    _check_has_test(texts)
    return texts


def admit(
    request: Assignment, profile: RoleProfile, *, workspace: Path, install_root: Path,
    output_target: Path,
) -> tuple[BuildCase, Any, dict[str, Any]]:
    """Resolve the criterion record, targets and supplied tests of one build assignment.

    Args:
        request: The schema-validated outer assignment.
        profile: The build role's profile.
        workspace: The resolved consumer workspace.
        install_root: The resolved install root.
        output_target: The resolved output directory.

    Returns:
        tuple: The case the author sees, the one invocation and no catalog document.

    Raises:
        AdmissionError: If a prerequisite is missing, a path is not permitted or the reads
            exceed the budget.
    """
    data: dict[str, Any] = dict(request)
    payload = {key: data[key] for key in _INPUT_FIELDS if key in data}
    schemas.validate_against(install_root, profile.input_schema, payload)
    if output_target == workspace:
        fail_admission("The output directory must not be the workspace root")
    ledger = ReadLedger(limit=int(request["limits"]["reads"]))
    sources = _Sources(workspace, list(request["role_policy"]["read_roots"]), ledger)

    ac_id = payload["ac"]
    record_text, record = _record(sources, ac_id)
    _check_record(record, payload)
    spec = _design(record, ac_id) if profile.needs_design else []
    supplied = _supplied(sources, profile, list(payload.get("supplied_tests", [])))
    targets = _target_texts(sources, payload["targets"])
    given = {"record": record_text, "targets": targets, "supplied_tests": supplied}
    case = BuildCase(
        ac=ac_id, criteria=payload["criteria"], design=spec, targets=targets,
        supplied_tests=supplied,
        source_hash="sha256:" + sha256_hex(canonical_json(given)),
    )
    invocation = new_invocation(
        profile.capability_id, profile.schema_id(profile.input_schema), payload)
    return case, invocation, {}


def provider_inputs(admitted: AdmittedRun) -> tuple[Any, ...]:
    """Return the build family's arguments of run_provider."""
    return (admitted.detail, admitted.live_context, admitted.schemas[admitted.profile.output_schema])


def publish(admitted: AdmittedRun, candidate: Candidate, result_files: list[str]) -> None:
    """Publish the validated files under the output directory, all or nothing."""
    texts = {item.filename: item.data for item in candidate.proposals}
    output.write_tree(admitted.output_target, {name: texts[name] for name in result_files})


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 18:00 [python-coder]: Targets and supplied tests are checked as the files they
#   name and inside the read area; criteria must match the record; sources are hashed.
#   Checks moved to build_checks. (#DK-700a-5-xi)
# - 2026-12-24 21:00 [python-coder]: Support files may be supplied beside a test.
#   (#DK-700a-5-xi)
# - 2026-12-24 12:04 [python-coder]: New module. The second role family: proposal-only test and code
#   patches, with every role difference read from its profile. (#DK-700a-5-xi)
# ====================================================================
