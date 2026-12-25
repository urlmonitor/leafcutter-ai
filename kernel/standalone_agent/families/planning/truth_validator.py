"""
MODULE: kernel.standalone_agent.families.planning.truth_validator
GOAL: Run one of the repository's product-truth checks over documents read from standard input
    and print its findings as JSON.
BUSINESS CONTEXT: DK-700a-5-x. The checks are the flat modules of docs/product-truth/scripts,
    shipped into the install; this script only calls them.
ARCHITECTURE: Run as its own process by validators.truth_errors with two arguments, the
    validator folder and the check name. It writes nothing. A crash is a non-zero exit, which
    the caller turns into a refusal.
"""

from __future__ import annotations

import json
import sys
from typing import Any


def classification(payload: dict[str, Any]) -> list[str]:
    """The outcome must be the one the three needs derive (OUTCOME_BY_COMBO)."""
    import product_truth_checks as checks  # noqa: PLC0415  (found through sys.path)

    wanted = payload["expected"]
    combo = (wanted["needs_flow"], wanted["needs_mock_data"], wanted["needs_mockup"])
    derived = checks.OUTCOME_BY_COMBO.get(combo)
    if derived == payload["outcome"]:
        return []
    return [f"outcome '{payload['outcome']}' does not follow from the needs (derived {derived})"]


def datasets(payload: dict[str, Any]) -> list[str]:
    """Each proposed dataset's invariants, and one canonical dataset per entity."""
    import product_truth_checks as checks  # noqa: PLC0415  (found through sys.path)

    errors: list[str] = []
    for name in payload["proposed"]:
        checks._check_mock_invariants(payload["datasets"][name], errors, [])
    duplicates: list[str] = []
    checks._check_canonical_datasets(payload["datasets"], duplicates)
    # A duplicate already in the store is not the proposal's to answer for.
    return errors + [item for item in duplicates
                     if any(f"'{name}'" in item for name in payload["proposed"])]


def flows(payload: dict[str, Any]) -> list[str]:
    """Journey structure, dataset reference, screens and JSON handoffs of proposed flows."""
    import product_truth_checks as checks  # noqa: PLC0415  (found through sys.path)
    import product_truth_contracts as contracts  # noqa: PLC0415

    proposed = payload["flows"]
    errors: list[str] = []
    for flow in proposed.values():
        checks._check_flow(flow, set(payload["ac_ids"]), errors, [])
    checks.check_mock_data_ref(proposed, payload["datasets"], errors)
    # A draft flow's unknown screen is only a warning in the store check; a proposal is held
    # to the stricter reading.
    screens: list[str] = []
    checks._check_screens(proposed, payload["mockups"], screens, screens)
    errors += screens
    # The generated consumes/produces labels are the generator's to write, not the author's.
    # Only the proposed flows: a whole-store rule (a flow that must exist) is not theirs.
    report = contracts.check_contracts(
        proposed, payload["root"], check_presentation=False, only_flow_ids=list(proposed))
    return errors + report["errors"]


CHECKS = {"classification": classification, "datasets": datasets, "flows": flows}


def main(argv: list[str]) -> int:
    """Print ``{"errors": [...]}`` for the named check."""
    folder, name = argv
    sys.path.insert(0, folder)
    errors = CHECKS[name](json.load(sys.stdin))
    sys.stdout.write(json.dumps({"errors": errors}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 21:00 [python-coder]: New module. (#DK-700a-5-x)
# - 2026-12-24 23:00 [python-coder]: Contracts are checked for the proposed flows only.
#   (#DK-700a-5-x)
# ====================================================================
