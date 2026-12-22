"""
MODULE: unit_tests/reference/test_bo4500a_4_vi_shared_commit_step_reference.py
GOAL: BO-4500a-4-vi - keep docs/reference/shared-commit-step.md true to the shared commit step:
    every reason code in config/commit_step.json is listed under its own family, every answer
    key is a row of the Answer Keys table, each of the four statuses has an example answer
    that is valid JSON carrying exactly the configured keys, and both architecture pages link
    to the page.
BUSINESS CONTEXT: The page holds no vocabulary of its own; a code or key added to the
    configuration but missing from the page (or the reverse) must fail here, naming it.
ARCHITECTURE: Parser over the page text and the config dict; every test reads the real page
    and config at test time.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
CONFIG_PATH = _REPO_ROOT / "config" / "commit_step.json"
PAGE_PATH = _REPO_ROOT / "docs" / "reference" / "shared-commit-step.md"
ARCHITECTURE_PAGES = (
    _REPO_ROOT / "docs" / "architecture" / "agent_delivery_workflows.md",
    _REPO_ROOT / "docs" / "architecture" / "components" / "build-orchestration.md",
)
STATUSES = ("committed", "nothing_to_commit", "refused", "hook_failed")

_ROW = re.compile(r"^\|\s*`([a-z_]+)`\s*\|")
_FAMILY = re.compile(r"^###\s+([a-z]+)\s+\(status `[a-z_]+`\)\s*$")


def _section(text: str, title: str) -> list[str]:
    lines = text.splitlines()
    start = lines.index(f"## {title}")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return lines[start + 1:end]


def _config() -> dict:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def _page() -> str:
    return PAGE_PATH.read_text(encoding="utf-8")


def page_codes_by_family(text: str) -> dict[str, list[str]]:
    """{family: [codes]} read from the Reason Codes tables of the page."""
    families: dict[str, list[str]] = {}
    current = None
    for line in _section(text, "Reason Codes"):
        family = _FAMILY.match(line)
        if family:
            current = family.group(1)
            families.setdefault(current, [])
            continue
        if line.startswith("### "):
            current = None
            continue
        row = _ROW.match(line)
        if row and current:
            families[current].append(row.group(1))
    return families


def page_answer_keys(text: str) -> list[str]:
    return [m.group(1) for line in _section(text, "Answer Keys") if (m := _ROW.match(line))]


def example_answers(text: str) -> dict[str, dict]:
    """{status heading: parsed JSON of the first json block under it}."""
    answers: dict[str, dict] = {}
    lines = _section(text, "Example Answers")
    heading = None
    capturing = False
    buf: list[str] = []
    for line in lines:
        if line.startswith("### "):
            heading = line[4:].strip()
            continue
        if line.strip() == "```json" and heading and heading not in answers:
            capturing, buf = True, []
            continue
        if capturing and line.strip() == "```":
            answers[heading] = json.loads("\n".join(buf))
            capturing = False
            continue
        if capturing:
            buf.append(line)
    return answers


def test_page_lists_every_configured_reason_code_under_its_family():
    # covers: BO-4500a-4-vi
    # angle: discrimination
    """Wrong versions caught: a code missing from the page, listed under another family,
    or listed on the page but absent from the configuration."""
    config = _config()
    listed = page_codes_by_family(_page())
    problems: list[str] = []
    for family, codes in config["reason_codes"].items():
        for code in codes:
            if code not in listed.get(family, []):
                elsewhere = [f for f, c in listed.items() if code in c]
                problems.append(f"{code}: configuration says {family}, page says {elsewhere or 'missing'}")
    configured = {c for codes in config["reason_codes"].values() for c in codes}
    for family, codes in listed.items():
        problems.extend(f"{c}: on the page under {family} but not configured" for c in codes if c not in configured)
    assert problems == []
    # The parse really inspected the page: every configured family produced rows.
    assert all(listed.get(f) for f in config["reason_codes"])


def test_page_lists_every_answer_key_in_configured_order():
    # covers: BO-4500a-4-vi
    # angle: discrimination
    """Wrong versions caught: an answer key missing, extra or out of order on the page."""
    assert page_answer_keys(_page()) == list(_config()["answer_keys"])


def test_every_status_has_an_example_answer_with_exactly_the_configured_keys():
    # covers: BO-4500a-4-vi
    # angle: discrimination
    """Wrong versions caught: a status without an example section; an example that is not
    valid JSON, whose status differs from its heading, or whose keys differ from the
    configured answer keys; a reason_code outside the configuration."""
    config = _config()
    answers = example_answers(_page())
    assert set(answers) == set(STATUSES)
    configured_codes = {c for codes in config["reason_codes"].values() for c in codes}
    for status in STATUSES:
        answer = answers[status]
        assert answer["status"] == status
        assert list(answer) == list(config["answer_keys"]), status
        assert answer["answer_version"] == config["answer_version"]
        if status == "committed":
            assert answer["reason_code"] is None
            assert answer["sha"]
        else:
            assert answer["reason_code"] in configured_codes


def test_both_architecture_pages_link_to_the_page():
    # covers: BO-4500a-4-vi
    # angle: seam
    """Wrong versions caught: only one of the two architecture pages linking to the reference."""
    assert PAGE_PATH.is_file()
    for architecture_page in ARCHITECTURE_PAGES:
        text = architecture_page.read_text(encoding="utf-8")
        assert re.search(r"\]\([^)]*reference/shared-commit-step\.md\)", text), architecture_page.name


def test_page_names_no_engine_framework_or_model_as_a_requirement():
    # covers: BO-4500a-4-vi
    # angle: discrimination
    """Wrong versions caught: the page naming a workflow engine, agent framework or model."""
    text = _page().lower()
    for name in ("langgraph", "langchain", "crewai", "autogen", "claude", "gpt", "gemini", "opus", "sonnet", "haiku"):
        assert name not in text, name
