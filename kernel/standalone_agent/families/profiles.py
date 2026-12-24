"""
MODULE: kernel.standalone_agent.families.profiles
GOAL: The one data table of roles this build can run: which contract each role speaks and
    which path rules bound its proposals.
BUSINESS CONTEXT: DK-700a-5 / DK-700a-5-xi. One shared contract governs every role. A further
    role of an existing family is one entry here, never another copy of a runner.
ARCHITECTURE: Data only, no I/O. ``family`` selects the adapter in
    kernel.standalone_agent.runner (admission, validation, publication) and in
    kernel.standalone_agent.providers (the authors). The role's rights are NOT listed here:
    they come from the installed catalog's template declarations
    (kernel.standalone_agent.effective_rights).
"""

from __future__ import annotations

from dataclasses import dataclass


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

    def schema_id(self, name: str) -> str:
        """Return the versioned contract id of one of this profile's schema names."""
        return f"standalone-{name}@1"


PROFILES: dict[str, RoleProfile] = {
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
}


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
# ====================================================================
