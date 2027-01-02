"""
MODULE: kernel.standalone_agent.families.profiles
GOAL: The one data table of roles this build can run: which contract each role speaks and
    which path rules bound its proposals; and the one closed list of build producers.
BUSINESS CONTEXT: DK-700a-5 / DK-700a-5-xi / BO-3500e-1 / BO-3500e-2 / BO-3500e-3. One shared contract governs every role. A
    further role of an existing family is one entry here, never another copy of a runner.
ARCHITECTURE: Data only, no I/O. ``family`` selects the adapter in
    kernel.standalone_agent.runner (admission, validation, publication) and in
    kernel.standalone_agent.providers (the authors). The role's rights are NOT listed here:
    they come from the installed catalog's template declarations
    (kernel.standalone_agent.effective_rights).
"""

# criterion: BO-3500e-1
# criterion: BO-3500e-2
# criterion: BO-3500e-3
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RoleProfile:
    """One runnable role's contract: schemas, capability id and proposal rules."""

    family: str
    capability_id: str
    assignment_schema: str
    input_schema: str
    output_schema: str
    files_key: str = "files"
    """The output payload field naming the proposed files."""
    evidence_key: str = ""
    """The output payload field recording an observed run ('' when the role has none)."""
    writes: str = ""
    """Build family only: 'new-tests' (the designed test folders) or 'targets'."""
    needs_design: bool = False
    needs_supplied_tests: bool = False
    page_folder: str = ""
    """Build family only: the folder of a page author's pages ('' for a role that writes code)."""
    inputs: tuple[str, ...] = ()
    """Planning family only: the assignment fields the role always takes."""
    optional: tuple[str, ...] = ()
    """Planning family only: fields the classification may or may not call for."""
    stage: str = ""
    """Planning family only: the key of its gather / check / stand-in functions."""
    decision_file: str = ""
    """The file the runner writes from the role's answer ('' when the role proposes files)."""
    handoff_from: str = ""
    """The role whose stored result must be handed over ('' when the role takes none)."""
    own_fields: tuple[str, ...] = ()
    """The record fields a handed-over record may gain."""
    incomplete_rules: tuple[str, ...] = ()
    """The schema rules whose breach makes this role's answer incomplete: it is asked once more."""

    @property
    def rights(self) -> frozenset[str]:
        """The rights a run requires: a role that only decides needs no write."""
        return frozenset({"read"} if self.decision_file else {"read", "write"})

    def schema_id(self, name: str) -> str:
        """Return the versioned contract id of one of this profile's schema names.

        A decision role's answer is the repository's own output schema, under its own name.
        """
        own = bool(self.decision_file) and name == self.output_schema
        return f"{name}@1" if own else f"standalone-{name}@1"


def _planning(stage: str, output: str, inputs: tuple[str, ...], **rules: Any) -> RoleProfile:
    """One planning role: it differs from the others only in the data given here."""
    return RoleProfile(
        family="planning", capability_id=f"planning.{stage}",
        assignment_schema="planning-assignment", input_schema="planning-input",
        output_schema=output, stage=stage, inputs=inputs, **rules,
    )


def _page_author(kind: str, folder: str) -> RoleProfile:
    """One author of documentation pages: it writes the one declared page of its folder."""
    return RoleProfile(
        family="build", capability_id=f"build.propose-{kind}",
        assignment_schema="build-assignment", input_schema="build-input",
        output_schema="coder-output", evidence_key="evidence", writes="targets",
        page_folder=folder,
    )


def _review(stage: str, output: str, inputs: tuple[str, ...], **rules: Any) -> RoleProfile:
    """One role that judges finished work; it runs through the planning family's decision path."""
    return RoleProfile(
        family="planning", capability_id=f"review.{stage}",
        assignment_schema="review-assignment", input_schema="review-input",
        output_schema=output, stage=stage, inputs=inputs, decision_file="decision.json", **rules,
    )


_ENRICHED_FIELDS = (
    "assigned_agent", "change_target", "declared_files", "delivers_to", "doc_links",
    "estimated_complexity", "expects_from", "hold_reason", "implements_pattern",
    "it_requirements", "package_surface", "pattern_bindings", "risk_surface", "test_intent",
    "test_rationale", "test_required",
)
_DESIGN_FIELDS = (
    "file_findings", "file_findings_opened_files", "test_design_authorship",
    "test_design_opened_files", "test_spec",
)
_FILES = "planning-output"
_UPSTREAM = ("classification", "request")

PROFILES: dict[str, RoleProfile] = {
    "ac-triage": _planning("triage", "ac-triage-output", ("request", "component"),
                           decision_file="decision.json"),
    "pt-classifier": _planning("classify", "pt-classifier-output", ("request",),
                               decision_file="decision.json"),
    "mock-data-author": _planning("dataset", _FILES, _UPSTREAM),
    "mockup-author": _planning("mockup", _FILES, _UPSTREAM, optional=("mock_data",)),
    "flow-author": _planning("flow", _FILES, _UPSTREAM, optional=("mock_data", "mockups")),
    "product-owner": _planning("features", _FILES, ("request", "component")),
    "it-po": _planning("enrich", _FILES, ("handoff",), handoff_from="business-analyst",
                       own_fields=_ENRICHED_FIELDS),
    "test-designer": _planning("design", _FILES, ("handoff", "pre_pass_report"),
                               handoff_from="it-po", own_fields=_DESIGN_FIELDS),
    "pr-reviewer": _review("review", "review-verdict", ("ac", "base"),
                           incomplete_rules=("required",)),
    "test-breaker": _review(
        "break", "wrong-version-reply", ("work_key", "requirement_ids", "wrong_versions")),
    "business-analyst": RoleProfile(
        family="ba", capability_id="ba.decompose-l1", assignment_schema="cli-assignment",
        input_schema="ba-input", output_schema="ba-output",
    ),
    "test-writer": RoleProfile(
        family="build", capability_id="build.propose-tests",
        assignment_schema="build-assignment", input_schema="build-input",
        output_schema="testwriter-output", files_key="tests", evidence_key="red_evidence",
        writes="new-tests", needs_design=True,
    ),
    "python-coder": RoleProfile(
        family="build", capability_id="build.propose-code",
        assignment_schema="build-assignment", input_schema="build-input",
        output_schema="coder-output", evidence_key="evidence", writes="targets",
        needs_supplied_tests=True,
    ),
    "frontend-coder": RoleProfile(
        family="build", capability_id="build.propose-web-code",
        assignment_schema="build-assignment", input_schema="build-input",
        output_schema="coder-output", evidence_key="evidence", writes="targets",
        needs_supplied_tests=True,
    ),
    "how-to-author": _page_author("how-to", "docs/how-to/"),
    "reference-author": _page_author("reference", "docs/reference/"),
}

#: The one closed list of build producers: the author role (a page's author follows its
#: folder instead, see page_author), whether it is switched on, the file suffixes it may write and the proof it owes ('tests' or 'page').
PRODUCERS: dict[str, dict[str, Any]] = {
    "python-coder": {"role": "python-coder", "enabled": True,
                     "suffixes": (".py",), "proof": "tests"},
    "frontend-coder": {"role": "frontend-coder", "enabled": True,
                       "suffixes": (".ts", ".tsx", ".css"), "proof": "tests"},
    "how-to-author": {"role": "how-to-author", "enabled": True,
                      "suffixes": (".md",), "proof": "page"},
    "reference-author": {"role": "reference-author", "enabled": True,
                         "suffixes": (".md",), "proof": "page"},
    "documentation-expert": {"role": None, "enabled": True,
                             "suffixes": (".md",), "proof": "page"},
}


def producer_of(agent: object) -> dict[str, Any] | None:
    """Return the producer entry of an assigned agent, or None when it is not on the list."""
    return PRODUCERS.get(agent) if isinstance(agent, str) else None


def producer_refusal(agent: object) -> str:
    """Why no producer builds this agent's work, or '' when one does."""
    entry = producer_of(agent)
    if entry is None:
        return (f"assigned to {agent!r}, which is not a producer on the list "
                f"({', '.join(PRODUCERS)}); nothing is built")
    if entry["enabled"] is not True:
        return f"assigned to {agent}, a producer that is not switched on"
    return ""


def is_page(requirement: Mapping[str, Any]) -> bool:
    """Whether the requirement's producer owes a checked page instead of tests."""
    entry = producer_of(requirement.get("assigned_agent"))
    return entry is not None and entry["proof"] == "page"


def page_author(path: str) -> str | None:
    """Return the author role of the folder a page lies in, or None outside those folders."""
    return next((role for role, profile in PROFILES.items()
                 if profile.page_folder and path.startswith(profile.page_folder)), None)


def by_capability(capability_id: str) -> RoleProfile:
    """Return the profile that owns ``capability_id``.

    Raises:
        KeyError: If no profile declares it (an invocation this build never made).
    """
    for profile in PROFILES.values():
        if profile.capability_id == capability_id:
            return profile
    raise KeyError(capability_id)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 12:04 [python-coder]: New module. Roles are data: business-analyst, test-writer and
#   python-coder. The planning roles (DK-700a-5-x) are deliberately not listed. (#DK-700a-5-xi)
# - 2026-12-24 21:00 [python-coder]: Added the eight further planning roles as data; a role that only
#   decides requires read alone. (#DK-700a-5-x)
# - 2026-12-24 23:00 [python-coder]: mock_data and mockups follow the classification; it-po also
#   writes test_rationale. (#DK-700a-5-x)
# - 2026-12-25 [python-coder]: Added pr-reviewer and test-breaker. (#DK-700a-5)
# - 2026-12-29 [python-coder]: PRODUCERS: the closed list of build producers. (#BO-3500e-1)
# - 2026-12-30 [python-coder]: frontend-coder is a build role and switched on. (#BO-3500e-2)
# - 2026-12-30 [python-coder]: The two page authors; the page producers are switched on and the
#   folder of the page names the author. (#BO-3500e-3)
# - 2027-01-02 [python-coder]: A verdict without its checklist is incomplete. (#DK-900b-1-xix)
# ====================================================================
