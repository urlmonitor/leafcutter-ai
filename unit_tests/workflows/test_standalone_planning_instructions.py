"""Guard the delivered instructions for ACD-300b-4.

For the behavioral check, give the agents an invoice validator with one supplied
invoice, a required schema and optional online history. Inspect the returned
plan. The local path must keep the schema and exclude history, including via
expects_from. The enhanced path can require history. Inject the history edge
into the local path and require IT PO to identify it and ask BA to fix it
without editing BA fields. Prompt text alone cannot establish that outcome.
"""

import json
from pathlib import Path
import re

import pytest

ROOT = Path(__file__).resolve().parents[2]
# Match concepts within one section. Avoid matching unrelated lines in long roles.
RESPONSIBILITIES = {
    "flow-author": (r"input", r"result|output|outcome", r"fail|error", r"evaluat|test"),
    "product-owner": (r"smallest|minimal|minimum", r"separate|defer|extension", r"deliver|ship|build"),
    "business-analyst": (r"parent", r"optional", r"expects_from", r"depend|prerequisite", r"later|integration"),
    "it-po": (r"edge|depend|prerequisite", r"missing|absent", r"business analyst|\bBA\b", r"feedback|return|upstream"),
}


def _has_responsibility(text: str, role: str) -> bool:
    """Check a local block of compiled guidance, allowing reflow and synonyms."""
    normalized = " ".join(text.split())
    for match in re.finditer(r"standalone|independently|self-contained", normalized, re.I):
        block = normalized[max(0, match.start() - 800) : match.end() + 1000]
        if all(re.search(pattern, block, re.I) for pattern in RESPONSIBILITIES[role]):
            return True
    return False


@pytest.mark.parametrize("role", list(RESPONSIBILITIES))
def test_planning_role_guidance_is_in_the_compiled_prompt(role, monkeypatch):
    # covers: ACD-300b-4
    # angle: criterion
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    from template_compiler import compile_agent_template

    template = ROOT / "templates" / "agents" / f"{role}.md"
    prompt = compile_agent_template(template, {"output_root": ".leafcutter"})
    assert _has_responsibility(prompt, role), role


def test_build_delivers_standalone_guidance_to_all_four_roles(tmp_path, monkeypatch):
    # covers: ACD-300b-4
    # angle: reachability
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    from build_phases import build_agents

    assert build_agents(tmp_path, {"output_root": ".leafcutter"}, dry_run=False, force=True) > 0
    missing = [
        role
        for role in RESPONSIBILITIES
        if not _has_responsibility((tmp_path / "agents" / f"{role}.md").read_text("utf8"), role)
    ]
    assert not missing, f"Missing standalone planning guidance in {missing}"


def _edges(child):
    return {*child["depends_on"], child["expects_from.ac_id"]}


def test_recorded_plan_keeps_only_the_needed_producers():
    # covers: ACD-300b-4
    # angle: criterion
    audit = json.loads((ROOT / "eval/standalone-planning/invoice.json").read_text("utf8"))
    baseline, extension = audit["business-analyst"]["answer"]["children"]
    assert _edges(baseline) == {"INV-410a", "INV-410d-1"}
    assert {"INV-410a-1", "INV-410b-1"} <= _edges(extension)
    assert "INV-410b-1" not in _edges(baseline)
    assert "INV-410b-1" in _edges({**baseline, "expects_from.ac_id": "INV-410b-1"})

    review = audit["it-po"]["answer"].lower()
    for part in ("inv-410a-1", "inv-410b-1", "expects_from", "business analyst", "schema"):
        assert part in review
    assert "edit nothing" in review and "caveat only" in review
