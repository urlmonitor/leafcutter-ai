"""
MODULE: unit_tests/reference/test_tq500g1xxxvi_writes_only_input.py
GOAL: RED tests for TQ-500g-1-xxxvi: an agent may hold Write without requires_verification only when it
    declares one named input file as its only output (writes_only_input); every other case is refused.
BUSINESS CONTEXT: Runs the real validate_verification_flags / validate_agent_registry on temporary template
    folders written with yaml.safe_dump. Today the key is unknown, so the accepted case is refused and no
    refusal names a condition.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
TEMPLATES = REPO_ROOT / "templates" / "agents"
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from registry_validator import validate_agent_registry  # noqa: E402
from registry_verification_flags import validate_verification_flags  # noqa: E402
from template_compiler import parse_frontmatter  # noqa: E402

REPLY_INPUT = {"name": "reply_file", "type": "file_path", "required": True, "description": "The reply file"}
KEY = "writes_only_input"


def _frontmatter(**changes: object) -> dict:
    """E1: Read and Write, declares its file_path input reply_file as the only thing it writes."""
    fm = {
        "name": "sample",
        "description": "A sample agent.",
        "tools": "Read, Write",
        "signoff": False,
        "inputs": [dict(REPLY_INPUT)],
        KEY: "reply_file",
    }
    fm.update(changes)
    return {k: v for k, v in fm.items() if v is not None}


def _write(folder: Path, file_name: str, fm: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    text = "---\n" + yaml.safe_dump(fm, sort_keys=False) + "---\n\nBody.\n"
    (folder / file_name).write_text(text, encoding="utf-8")


def _todays_missing_flag(file_name: str) -> str:
    return f"Template '{file_name}' has Edit/Write in tools but lacks requires_verification: true."


def test_one_declared_output_file_with_read_and_write_is_accepted(tmp_path):
    # covers: TQ-500g-1-xxxvi
    # angle: discrimination
    _write(tmp_path, "read-write.md", _frontmatter())
    _write(tmp_path, "write-only.md", _frontmatter(tools="Write"))

    assert validate_verification_flags(tmp_path) == []


@pytest.mark.parametrize(
    ("changes", "condition_words"),
    [
        pytest.param({"tools": "Read, Write, Bash"}, ("Bash", "tools"), id="E2-bash"),
        pytest.param({"tools": "Read, Write, Agent"}, ("Agent", "tools"), id="E2-agent"),
        pytest.param({"tools": "Read, Write, Edit"}, ("Edit",), id="E3-edit"),
        pytest.param({KEY: "other_file"}, ("inputs",), id="E4-not-an-input"),
        pytest.param({"inputs": [{**REPLY_INPUT, "type": "string"}]}, ("file_path",), id="E4-wrong-type"),
        pytest.param({"signoff": True}, ("signoff",), id="E5-signoff"),
        pytest.param({"tools": "Read"}, ("tools",), id="E7-read-only"),
        pytest.param({"requires_verification": True}, ("requires_verification",), id="E8-flag"),
    ],
)
def test_each_broken_condition_is_refused_naming_template_and_condition(tmp_path, changes, condition_words):
    # covers: TQ-500g-1-xxxvi
    # angle: discrimination
    # Neutral file names, so that no condition word can come from the template's own name.
    _write(tmp_path, "case.md", _frontmatter(**changes))
    _write(tmp_path, "control.md", _frontmatter())

    errors = validate_verification_flags(tmp_path)

    refusals = [e for e in errors if KEY in e]
    assert len(refusals) == 1, f"expected one refusal naming {KEY}, got {errors}"
    assert "case.md" in refusals[0]
    assert any(word in refusals[0] for word in condition_words), refusals[0]
    assert not [e for e in errors if "control.md" in e], errors


def test_write_without_flag_or_key_is_refused_with_todays_message(tmp_path):
    # covers: TQ-500g-1-xxxvi
    # angle: criterion
    _write(tmp_path, "e1.md", _frontmatter())
    _write(tmp_path, "e6.md", _frontmatter(**{KEY: None}))

    assert validate_verification_flags(tmp_path) == [_todays_missing_flag("e6.md")]


def test_exception_follows_the_declaration_not_the_agent_name(tmp_path):
    # covers: TQ-500g-1-xxxvi
    # angle: discrimination
    declared = tmp_path / "declared"
    _write(declared, "test-breaker.md", _frontmatter(name="test-breaker"))
    _write(declared, "another-agent.md", _frontmatter(name="another-agent"))
    undeclared = tmp_path / "undeclared"
    _write(undeclared, "test-breaker.md", _frontmatter(name="test-breaker", **{KEY: None}))

    assert validate_verification_flags(declared) == []
    assert validate_verification_flags(undeclared) == [_todays_missing_flag("test-breaker.md")]


def test_package_templates_using_the_exception_are_exactly_the_expected_ones(tmp_path):
    # covers: TQ-500g-1-xxxvi
    # angle: real_artifact
    templates = [p for p in sorted(TEMPLATES.glob("*.md")) if not p.name.startswith("_")]
    users = {p.stem for p in templates if KEY in parse_frontmatter(p.read_text(encoding="utf-8"))[0]}
    assert "test-breaker" in {p.stem for p in templates}
    # TQ-500g-1-xxiii adds test-breaker to the users; anyone else must be a deliberate change here.
    assert users <= {"test-breaker"}, f"unexpected users of {KEY}: {users}"

    copy = tmp_path / "agents"
    shutil.copytree(TEMPLATES, copy)
    _write(copy, "zz-added-e1.md", _frontmatter())
    assert validate_verification_flags(copy) == []


def test_templates_without_the_key_are_judged_as_before(tmp_path):
    # covers: TQ-500g-1-xxxvi
    # angle: boundary
    plain = {KEY: None}
    _write(tmp_path, "a-accepted.md", _frontmatter())
    _write(tmp_path, "b-edit-no-flag.md", _frontmatter(tools="Read, Edit", **plain))
    _write(tmp_path, "c-flag-no-write.md", _frontmatter(tools="Read, Bash", requires_verification=True, **plain))
    _write(tmp_path, "d-flag-no-bash.md", _frontmatter(requires_verification=True, **plain))

    assert validate_verification_flags(tmp_path) == [
        _todays_missing_flag("b-edit-no-flag.md"),
        "Template 'c-flag-no-write.md' has requires_verification: true but lacks Edit/Write in tools.",
        "Template 'd-flag-no-bash.md' has requires_verification: true but lacks Bash in tools (required for git diff).",
    ]
    assert validate_verification_flags(TEMPLATES) == []


def test_registry_validation_applies_the_exception_end_to_end(tmp_path):
    # covers: TQ-500g-1-xxxvi
    # angle: reachability
    root = tmp_path / "package"
    (root / "config").mkdir(parents=True)
    shutil.copy(REPO_ROOT / "config" / "agent_registry.json", root / "config" / "agent_registry.json")
    shutil.copytree(TEMPLATES, root / "templates" / "agents")
    _write(root / "templates" / "agents", "zz-case-one.md", _frontmatter())
    _write(root / "templates" / "agents", "zz-case-two.md", _frontmatter(tools="Read, Write, Bash"))

    errors = validate_agent_registry(root)

    # The added templates have no registry entry, so only the verification messages are judged.
    verification = [e for e in errors if "requires_verification" in e or KEY in e]
    assert not [e for e in verification if "zz-case-one.md" in e], verification
    assert [e for e in verification if "zz-case-two.md" in e and KEY in e], verification
