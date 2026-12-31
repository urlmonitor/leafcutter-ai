"""
MODULE: kernel.standalone_agent.families.build_family
GOAL: Admit and publish (checks in build_checks) one build specialist's proposal (test-writer, a coder).
BUSINESS CONTEXT: DK-700a-5-xi. The test-writer refuses without a test design, never proposes
    production code and never claims an unobserved red run; the python-coder refuses without a
    supplied test, never edits a test and stays inside its targets. A standalone proposal
    executes nothing and confers no authority.
ARCHITECTURE: Called only by kernel.standalone_agent.runner. Every role difference is read
    from the RoleProfile. All sources are read once at admission, inside the caller's read
    area and against its read budget; kernel.standalone_agent.families.build_authors sees only those.
    BO-3500e-1: the case carries the record's producer; a record naming none belongs to the
    Python build pair. An agent off the list or switched off is refused by name.
    BO-3500e-2: supplied tests are of the producer's language.
    BO-3500e-3: a page requirement takes only the author of its page's folder, and only that
    author takes one; build_pages holds the rules.
"""

# criterion: BO-3500e-1
# criterion: BO-3500e-2
# criterion: BO-3500e-3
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
    PARSE_ERRORS, check, defines_test, parse_python, web_test_calls, writes_python,
)
from kernel.standalone_agent.families.build_paths import is_permitted, is_test_path
from kernel.standalone_agent.invocation import new_invocation
from kernel.standalone_agent.paths import ensure_within_read_roots
from kernel.standalone_agent.families import build_pages, profiles
from kernel.standalone_agent.families.planning.case import Gathering
from kernel.standalone_agent.families.profiles import RoleProfile
from kernel.standalone_agent.families.sources import Sources
from kernel.standalone_agent.read_budget import ReadLedger

__all__ = ["EXTRA_SCHEMAS", "INCOMPLETE_RULES", "admit", "check", "provider_inputs", "publish"]

#: Installed schemas this family needs beyond its output and the receipt.
EXTRA_SCHEMAS: tuple[str, ...] = ()
#: The output schema rules whose breach means that something is missing from the answer.
INCOMPLETE_RULES: tuple[str, ...] = ("required", "minItems")
_AC_ROOT = "docs/acceptance-criteria"
_INPUT_FIELDS = ("ac", "component", "criteria", "targets", "supplied_tests")
#: The producer of a record that names no agent: the build pair of DK-700a-5-xi is Python.
_PAIR_PRODUCER = "python-coder"


def _record(sources: Sources, ac_id: str) -> tuple[str, dict[str, Any]]:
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


def _producer(record: dict[str, Any]) -> str:
    """The producer the record names, refused by name unless listed and switched on."""
    agent = record.get("assigned_agent")
    if agent is None:
        return _PAIR_PRODUCER
    why = profiles.producer_refusal(agent)
    if why:
        fail_admission(f"{record['id']} is {why}. No provider started.")
    return agent


def _check_page(workspace: Path, role: str, record: dict[str, Any], targets: list[str]) -> None:
    """A page is written by the author of its folder, as the one target; code by no page author."""
    if not profiles.is_page(record):
        if profiles.PROFILES[role].page_folder:
            fail_admission(f"{role} writes pages, and {record['id']} is assigned to "
                           f"{record.get('assigned_agent') or _PAIR_PRODUCER}")
        return
    refused = build_pages.refusal(workspace, record)
    if refused:
        fail_admission(f"{record['id']} ({record['assigned_agent']}): {refused[1]}. "
                       "No provider started.")
    declared = build_pages.declared_paths(record)
    if profiles.page_author(declared[0]) != role:
        fail_admission(f"{record['id']} ({record['assigned_agent']}) is built by "
                       f"{profiles.page_author(declared[0])}, not {role}: {declared[0]}")
    if targets != declared:
        fail_admission(f"Only the declared page {declared[0]} may be the target, "
                       f"not {', '.join(targets)}")


def _target_texts(sources: Sources, targets: list[str], producer: str) -> dict[str, str]:
    """Check every target, then read those that exist; a new target is empty."""
    suffixes = profiles.PRODUCERS[producer]["suffixes"]
    for target in targets:
        if not target.endswith(suffixes) or not is_permitted(sources.workspace, target):
            fail_admission(f"Target {target!r} is not a path the producer {producer} may write "
                           f"({'/'.join(suffixes)} files outside protected folders)")
        ensure_within_read_roots(
            sources.workspace, sources.workspace / target, sources.read_roots, label="target")
    return {
        target: sources.read(target, "target") if (sources.workspace / target).exists() else ""
        for target in targets
    }


def _check_has_test(texts: dict[str, str], producer: str) -> None:
    """Every supplied file must be of the producer's language; one at least must define a test.

    The others are support files (helpers, conftest.py) the tests need.
    """
    if not writes_python(producer):
        suffixes = profiles.PRODUCERS[producer]["suffixes"]
        for name in texts:
            if not name.endswith(suffixes):
                fail_admission(f"Supplied test '{name}' is not a {'/'.join(suffixes)} file")
        if not any(web_test_calls(text) for text in texts.values()):
            fail_admission("No supplied test file defines a vitest test. No provider started.")
        return
    found = False
    for name, text in texts.items():
        try:
            tree = parse_python(text)
        except PARSE_ERRORS as exc:
            fail_admission(f"Supplied test '{name}' is not valid Python: {type(exc).__name__}")
        found = found or defines_test(tree)
    if not found:
        fail_admission("No supplied test file defines a test. No provider started.")


def _supplied(
    sources: Sources, profile: RoleProfile, supplied: list[str], producer: str,
) -> dict[str, str]:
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
    _check_has_test(texts, producer)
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
    sources = Sources(workspace, list(request["role_policy"]["read_roots"]), ledger)

    ac_id = payload["ac"]
    record_text, record = _record(sources, ac_id)
    _check_record(record, payload)
    producer = _producer(record)
    _check_page(workspace, data["role"], record, payload["targets"])
    spec = _design(record, ac_id) if profile.needs_design else []
    supplied = _supplied(sources, profile, list(payload.get("supplied_tests", [])), producer)
    targets = _target_texts(sources, payload["targets"], producer)
    given = {"record": record_text, "targets": targets, "supplied_tests": supplied}
    linked: dict[str, str] = {}
    left_out: dict[str, str] = {}
    facts: dict[str, Any] = {}
    if profile.page_folder:
        linked, left_out = build_pages.linked_files(
            Gathering(data["role"], payload, sources, install_root), record, *targets)
        given["linked_files"] = linked
        facts = build_pages.page_facts(workspace)
    case = BuildCase(
        ac=ac_id, criteria=payload["criteria"], design=spec, targets=targets,
        supplied_tests=supplied, producer=producer, linked_files=linked, left_out_files=left_out,
        page_facts=facts,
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
# - 2026-12-24 21:00 [python-coder]: The source reader moved to families.sources. (#DK-700a-5-x)
# - 2026-12-24 18:00 [python-coder]: Targets and supplied tests are checked as the files they
#   name and inside the read area; criteria must match the record; sources are hashed.
#   Checks moved to build_checks. (#DK-700a-5-xi)
# - 2026-12-24 21:00 [python-coder]: Support files may be supplied beside a test.
#   (#DK-700a-5-xi)
# - 2026-12-24 12:04 [python-coder]: New module. The second role family: proposal-only test and code
#   patches, with every role difference read from its profile. (#DK-700a-5-xi)
# - 2026-12-29 [python-coder]: The record's producer rules the target suffixes and rides in the
#   case; an unlisted or switched-off agent is refused by name. (#BO-3500e-1)
# - 2026-12-30 [python-coder]: frontend-coder is supplied vitest tests. (#BO-3500e-2)
# - 2026-12-30 [python-coder]: A page author, its one page and the linked files. (#BO-3500e-3)
# - 2026-12-31 [python-coder]: INCOMPLETE_RULES. (#DK-900b-2-ix)
# ====================================================================
