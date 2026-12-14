"""
BO-2000g-3-i -- position is exact: a blank line, or any other line, before the feedback-id line
fails the template lint, even though the commit-time check (a two-line window) would accept some.

All four tests run over a temporary tree and never write into templates/. They are green at
baseline: they pin the lint's own position rule, which needs none of the template changes.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _bo_2000g_3_support as lint_mod  # noqa: E402
from _bo_2000g_3_fixtures import HEADING, REAL_ID, example_block, line_of, make_tree  # noqa: E402

ID_LINE = f"feedback-id: {REAL_ID}"
_REL = "skills/position/SKILL.md"

# name -> body lines as misplaced, and as corrected (id directly under the heading, rest unchanged below it).
MISPLACED = {
    "a": ["", ID_LINE],
    "b": ["red_baseline_results:", "  - test_name: test_foo", ID_LINE],
    "c": ["completion_manifest:", ID_LINE],
}
CORRECTED = {
    "a": [ID_LINE, ""],
    "b": [ID_LINE, "red_baseline_results:", "  - test_name: test_foo"],
    "c": [ID_LINE, "completion_manifest:"],
}


def _file_text(bodies: dict[str, list[str]]) -> str:
    return "\n".join(example_block(HEADING, body) for body in bodies.values())


def _heading_lines(text: str) -> list[int]:
    return [n for n, line in enumerate(text.splitlines(), start=1) if line == HEADING]


def _hook_module() -> Any:
    spec = importlib.util.spec_from_file_location("_bo_2000g_3_i_hook", lint_mod.HOOK_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_all_three_misplaced_examples_fail_and_each_heading_line_is_named(tmp_path: Path) -> None:
    # covers: BO-2000g-3-i
    # angle: discrimination
    """Three misplaced examples under one heading text: the lint fails all three, returns three failures and names
    each heading's own 1-based line, distinct from one another and from the body lines."""
    text = _file_text(MISPLACED)
    root = make_tree(tmp_path, {_REL: text})

    result = lint_mod.lint(root)

    expected = _heading_lines(text)
    assert len(expected) == 3 and len(set(expected)) == 3
    assert [f["heading_line"] for f in result["failures"]] == expected, (
        f"all three headings must be named, not the first failure only or a body line: {result['failures']}"
    )
    assert {f["file"] for f in result["failures"]} == {f"templates/{_REL}"}
    assert result["examined"] == 3 and result["vocabulary_missing"] == []


def test_blank_first_body_line_is_reported_as_blank_not_as_missing_id(tmp_path: Path) -> None:
    # covers: BO-2000g-3-i
    # angle: discrimination
    """(a) carries first_body_line null and the formatted report says the first body line is blank; (b) and (c)
    carry the found text. The hook's own two-line rule accepts (a) and (c), which pins the difference."""
    text = _file_text(MISPLACED)
    result = lint_mod.lint(make_tree(tmp_path, {_REL: text}))
    by_line = {f["heading_line"]: f for f in result["failures"]}
    a_line, b_line, c_line = _heading_lines(text)

    assert by_line[a_line]["first_body_line"] is None
    assert "blank" in lint_mod.format_failure(by_line[a_line])
    assert by_line[b_line]["first_body_line"] == "red_baseline_results:"
    assert by_line[c_line]["first_body_line"] == "completion_manifest:"
    assert "blank" not in lint_mod.format_failure(by_line[b_line])

    hook = _hook_module()
    verdict = {name: hook._find_violations("tickets/00_inbox/TICKET-x.md", [HEADING, *body]) for name, body in MISPLACED.items()}
    assert verdict["a"] == [] and verdict["c"] == [], "the commit-time two-line window accepts (a) and (c); the lint must still fail them"
    assert len(verdict["b"]) == 1, "the id on body line 3 is refused by the hook as well"


def test_moving_the_id_directly_under_the_heading_passes_all_three(tmp_path: Path) -> None:
    # covers: BO-2000g-3-i
    # angle: criterion
    """With the id directly under each heading and the other lines unchanged, in order, below it, the lint passes
    all three: a lint that objects to the red_baseline or completion_manifest lines that follow is caught."""
    text = _file_text(CORRECTED)
    for name, body in CORRECTED.items():
        assert body[1:] == [ln for ln in MISPLACED[name] if ln != ID_LINE], f"({name}) other lines must be unchanged and in order"

    result = lint_mod.lint(make_tree(tmp_path, {_REL: text}))

    assert result["failures"] == [], [lint_mod.format_failure(f) for f in result["failures"]]
    assert result["examined"] == 3 and line_of(text, "red_baseline_results:") > 0


def test_position_rule_is_reached_through_a_fresh_interpreter_run_of_the_lint(tmp_path: Path) -> None:
    # covers: BO-2000g-3-i
    # angle: reachability
    """The support module's lint entry point, run as a fresh python -I process from the repo root with the tree as
    its argument, prints JSON: exit 0, three failures for the misplaced tree and none for the corrected one."""
    support = Path(lint_mod.__file__).resolve()
    reports = {}
    for label, bodies in (("misplaced", MISPLACED), ("corrected", CORRECTED)):
        root = make_tree(tmp_path / label, {_REL: _file_text(bodies)})
        done = subprocess.run(
            [sys.executable, "-I", str(support), str(root)], cwd=str(lint_mod.REPO_ROOT),
            capture_output=True, text=True, timeout=60, check=False,
        )
        assert done.returncode == 0, done.stdout + done.stderr
        reports[label] = json.loads(done.stdout)

    assert len(reports["misplaced"]["failures"]) == 3
    assert reports["corrected"]["failures"] == [] and reports["corrected"]["examined"] == 3
