"""
MODULE: unit_tests/reference/test_bo4500c_4_vii_review_step_sequence_diagram.py
GOAL: BO-4500c-4-vii - every refused or failed exit drawn in the shared review step's sequence
    diagram carries the reason-code family that config/open_pr_step.json assigns to its status,
    and every code it names exists in that contract.
BUSINESS CONTEXT: The contract file changes independently of the drawing; a renamed code or a
    code moved between families must make this test name the stale exit.
ARCHITECTURE: Pure checker over the diagram text and the contract JSON; damaged copies prove it
    discriminates.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
COMPONENT_PAGE = _REPO_ROOT / "docs" / "architecture" / "components" / "build-orchestration.md"
CONTRACT_PATH = _REPO_ROOT / "config" / "open_pr_step.json"
_LINK_RE = re.compile(r"\]\(\.\./diagrams/(c3-\d+-shared-review-step-[^)]*\.md)\)")
_MERMAID_RE = re.compile(r"```mermaid\n(.*?)```", re.DOTALL)
_EXIT_RE = re.compile(r"--x\w+:\s*EXIT\s+(\w+)\s+\[(\w+)_\]\s+([^\n]*)")
_CODE_RE = re.compile(r"\b[a-z]+_[a-z_]+\b")


def diagram_path() -> Path:
    """Return the sequence diagram the build-orchestration component page links."""
    match = _LINK_RE.search(COMPONENT_PAGE.read_text(encoding="utf-8"))
    assert match, "build-orchestration.md links no shared-review-step diagram"
    return _REPO_ROOT / "docs" / "architecture" / "diagrams" / match.group(1)


def exits(text: str) -> list[tuple[str, str, list[str]]]:
    """Return (status, family label, codes) for each EXIT arrow inside the mermaid blocks."""
    found = []
    for block in _MERMAID_RE.findall(text):
        for status, family, rest in _EXIT_RE.findall(block):
            codes_part = rest.split(" - ", 1)[0]
            found.append((status, family, _CODE_RE.findall(codes_part)))
    return found


def check_exits(text: str, contract: dict) -> list[str]:
    """Return every exit whose family label or codes disagree with the contract."""
    families = contract["status_families"]
    codes = contract["reason_codes"]
    problems = []
    for status, family, named in exits(text):
        allowed = families.get(status)
        if status not in ("refused", "failed") or not allowed:
            problems.append(f"EXIT {status}: not a refused or failed status in status_families")
            continue
        if family not in allowed:
            problems.append(f"EXIT {status} [{family}_]: status_families gives {allowed}")
        if not named:
            problems.append(f"EXIT {status} [{family}_]: names no reason code")
        for code in named:
            if code not in codes.get(family, []):
                problems.append(f"EXIT {status} [{family}_] {code}: not a {family} code in the contract")
    return problems


def test_every_refused_or_failed_exit_in_the_diagram_carries_its_family_label():
    # covers: BO-4500c-4-vii
    # angle: criterion
    """Wrong versions caught: a refused exit labelled step_ (or a failed one labelled policy_);
    an exit naming a code the contract does not hold; a checker that passes because it parsed
    no exits at all."""
    text = diagram_path().read_text(encoding="utf-8")
    contract = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    assert check_exits(text, contract) == []
    parsed = exits(text)
    assert len(parsed) >= 20  # the real exits were parsed
    assert {s for s, _, _ in parsed} == {"refused", "failed"}

    swapped = text.replace(
        "EXIT refused [policy_] policy_protected_branch", "EXIT refused [step_] policy_protected_branch", 1
    )
    assert any("[step_]" in p and "refused" in p for p in check_exits(swapped, contract))

    unknown = text.replace("step_push_rejected", "step_push_bounced", 1)
    assert any("step_push_bounced" in p for p in check_exits(unknown, contract))

    moved = json.loads(json.dumps(contract))
    moved["reason_codes"]["policy"].remove("policy_base_is_head")
    moved["reason_codes"]["step"].append("policy_base_is_head")
    assert any("policy_base_is_head" in p for p in check_exits(text, moved))
