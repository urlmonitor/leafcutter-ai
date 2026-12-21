"""
MODULE: unit_tests/reference/test_bo4500d_1_reference_page.py
GOAL: BO-4500d-1 - docs/reference/sync-with-main-step.md must list exactly the statuses, answer
    keys and reason codes (each under its family) that config/sync_step.json holds.
BUSINESS CONTEXT: The page holds no vocabulary of its own; a code added to the configuration but
    missing from the page (or the reverse) must fail here, naming it. Only the page's Statuses
    headings, Answer Keys table and Reason Codes tables are compared, so prose mentions of a bare
    family prefix or of main, always_run or SKIP are not counted.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
CONFIG_PATH = _REPO_ROOT / "config" / "sync_step.json"
PAGE_PATH = _REPO_ROOT / "docs" / "reference" / "sync-with-main-step.md"

_ROW = re.compile(r"^\|\s*(?:<a id=\"[^\"]*\"></a>)?`([a-z_]+)`\s*\|")
_FAMILY = re.compile(r"^###\s+([a-z]+)_\b")
_STATUS = re.compile(r"^###\s+([a-z_]+)\s*$")


def _section(text: str, title: str) -> list[str]:
    lines = text.splitlines()
    start = lines.index(f"## {title}")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return lines[start + 1:end]


def parse_page(text: str) -> tuple[set[str], set[str], dict[str, set[str]]]:
    """(statuses, answer keys, {family: codes}) exactly as the page states them."""
    statuses = {m.group(1) for line in _section(text, "Statuses") if (m := _STATUS.match(line))}
    keys = {m.group(1) for line in _section(text, "Answer Keys") if (m := _ROW.match(line))}
    families: dict[str, set[str]] = {}
    current = None
    for line in _section(text, "Reason Codes"):
        family = _FAMILY.match(line)
        if family:
            current = family.group(1)
            families.setdefault(current, set())
            continue
        row = _ROW.match(line)
        if row and current:
            families[current].add(row.group(1))
    return statuses, keys, families


def config_vocabulary(config: dict) -> tuple[set[str], set[str], dict[str, set[str]]]:
    statuses = set(config["statuses"])
    keys = set(config["answer_keys"])
    families: dict[str, set[str]] = {}
    for codes in config["reason_codes"].values():
        for code in codes:
            families.setdefault(code.split("_")[0], set()).add(code)
    return statuses, keys, families


def check_page(config: dict, text: str) -> list[str]:
    """Problems found comparing the page with the configuration; each names the offending item."""
    page_statuses, page_keys, page_families = parse_page(text)
    cfg_statuses, cfg_keys, cfg_families = config_vocabulary(config)
    problems = []
    for label, page, cfg in (("status", page_statuses, cfg_statuses), ("answer key", page_keys, cfg_keys)):
        problems += [f"{label} {item}: in the configuration, missing on the page" for item in sorted(cfg - page)]
        problems += [f"{label} {item}: on the page, not in the configuration" for item in sorted(page - cfg)]
    for family in sorted(set(cfg_families) | set(page_families)):
        cfg, page = cfg_families.get(family, set()), page_families.get(family, set())
        problems += [f"reason code {c}: in the configuration under {family}_, missing on the page" for c in sorted(cfg - page)]
        problems += [f"reason code {c}: on the page under {family}_, not in the configuration" for c in sorted(page - cfg)]
    return problems


def test_reference_page_vocabulary_matches_sync_step_config_exactly():
    # covers: BO-4500d-1
    # angle: criterion
    """Wrong versions caught: a code row removed from the page; a code on the page the config lacks; a
    configured code or key the page lacks."""
    assert CONFIG_PATH.is_file(), "config/sync_step.json must exist"
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    text = PAGE_PATH.read_text(encoding="utf-8")
    statuses, keys, families = parse_page(text)
    assert len(statuses) == 6 and len(keys) >= 20 and sum(len(v) for v in families.values()) >= 20, (statuses, keys)
    assert check_page(config, text) == []

    dropped = "\n".join(line for line in text.splitlines()
                        if not ((row := _ROW.match(line)) and row.group(1) == "step_fetch_failed"))
    assert any("step_fetch_failed" in p for p in check_page(config, dropped))

    extra_row = '| <a id="policy_extra_on_page"></a>`policy_extra_on_page` | A code only the page holds. |'
    with_extra = text.replace("### step_ (status `refused`)", extra_row + "\n\n### step_ (status `refused`)", 1)
    assert any("policy_extra_on_page" in p for p in check_page(config, with_extra))

    more_codes = copy.deepcopy(config)
    first_family = next(iter(more_codes["reason_codes"]))
    more_codes["reason_codes"][first_family].append("policy_only_in_config")
    assert any("policy_only_in_config" in p for p in check_page(more_codes, text))

    fewer_keys = copy.deepcopy(config)
    del fewer_keys["answer_keys"]["hook_output"]
    assert any("hook_output" in p for p in check_page(fewer_keys, text))
