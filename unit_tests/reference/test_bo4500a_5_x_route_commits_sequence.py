"""
MODULE: unit_tests/reference/test_bo4500a_5_x_route_commits_sequence.py
GOAL: BO-4500a-5-x - the "a route commits" sequence diagram draws the call in order, the checks'
    re-runs as one loop bounded by config/commit_step.json max_automated_fix_retries that ends in a
    pass or in hook_failed / check_unsettled with no run beyond it, all four answers with what the
    route does on each, every non-committed answer labelled with a reason_code family that the
    contract gives its status, and the engage-specialist handoff carried past the commit agent to
    the depth-0 caller.
BUSINESS CONTEXT: The contract file and the agent template change independently of the drawing;
    a renamed code, a changed retry ceiling, a re-run beyond the ceiling or the agent drawn as
    spawning the specialist must make this test name the stale part.
ARCHITECTURE: Pure checker over the mermaid sequence text and the contract JSON; damaged copies
    prove it discriminates.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
PARENT_PAGE = _REPO_ROOT / "docs" / "architecture" / "agent_delivery_workflows.md"
CONTRACT_PATH = _REPO_ROOT / "config" / "commit_step.json"
_LINK_RE = re.compile(r"\]\(diagrams/(c3-\d+-shared-commit-step-route-commits-[^)]*\.md)\)")
_MERMAID_RE = re.compile(r"```mermaid\n(.*?)```", re.DOTALL)
_ANSWER_RE = re.compile(r"^\s*S-->>A:\s*(\w+)\s+\[(\w+)_\]\s+(.*)$")
_CODE_RE = re.compile(r"\b[a-z]+_[a-z_]+\b")
_BLOCK_STARTS = ("alt ", "opt ", "loop ", "par ", "critical ", "break ", "rect ")
CEILING_KEY = "max_automated_fix_retries"
# docs/reference/shared-commit-step.md, "Reason Codes": the families each status may carry.
STATUS_FAMILIES = {"refused": {"policy", "step"}, "hook_failed": {"check"}, "nothing_to_commit": {"nothing"}}
STATUSES = ("committed", "nothing_to_commit", "refused", "hook_failed")
# The criteria's order of one call, as (participant-arrow prefix, text it carries).
ORDER = (
    ("R->>A:", "dispatch"),
    ("A->>A:", "message"),
    ("A->>S:", "commit_changes.py"),
    ("S-->>A:", "policy_protected_branch"),
    ("S->>K:", "run 1"),
    ("K-->>S:", "changed a named file"),
    ("S->>K:", "re-run"),
    ("A-->>R:", "envelope"),
)


def diagram_path() -> Path:
    """Return the sequence diagram agent_delivery_workflows.md links."""
    match = _LINK_RE.search(PARENT_PAGE.read_text(encoding="utf-8"))
    assert match, "agent_delivery_workflows.md links no shared-commit-step sequence diagram"
    return PARENT_PAGE.parent / "diagrams" / match.group(1)


def lines(text: str) -> list[str]:
    """Return the stripped lines of every mermaid block."""
    return [ln.strip() for block in _MERMAID_RE.findall(text) for ln in block.splitlines()]


def _first(seq: list[str], prefix: str, needle: str, start: int = 0) -> int:
    """Index of the first line from start that begins with prefix and contains needle, else -1."""
    return next((i for i in range(start, len(seq)) if seq[i].startswith(prefix) and needle in seq[i]), -1)


def loops(seq: list[str]) -> list[tuple[int, int]]:
    """Return (header index, matching end index) for every loop block, nesting respected."""
    stack: list[int] = []
    found = []
    for i, ln in enumerate(seq):
        if ln.startswith(_BLOCK_STARTS):
            stack.append(i)
        elif ln == "end" and stack:
            start = stack.pop()
            if seq[start].startswith("loop "):
                found.append((start, i))
    return found


def check_rerun_loop(seq: list[str], ceiling: int) -> list[str]:
    """Return every way the check runs depart from one loop bounded by the configured ceiling."""
    runs = [i for i, ln in enumerate(seq) if ln.startswith("S->>K:")]
    run_loops = [(s, e) for s, e in loops(seq) if any(s < r < e for r in runs)]
    if len(run_loops) != 1:
        return [f"loop: {len(run_loops)} loops re-run the checks, expected exactly one"]
    start, end = run_loops[0]
    return _loop_header_problems(seq[start], ceiling) + _run_count_problems(runs, start, end) + _loop_exit_problems(seq, end)


def _loop_header_problems(header: str, ceiling: int) -> list[str]:
    """Return the problems with the loop header's bound."""
    problems = []
    if CEILING_KEY not in header:
        problems.append(f"loop: '{header}' is not bounded by {CEILING_KEY}")
    problems += [f"loop: header states {n}, {CEILING_KEY} is {ceiling}" for n in re.findall(r"\b\d+\b", header) if int(n) != ceiling]
    return problems


def _run_count_problems(runs: list[int], start: int, end: int) -> list[str]:
    """Return the problems with how many check runs sit before, inside and after the loop."""
    before = [r for r in runs if r < start]
    inside = [r for r in runs if start < r < end]
    after = [r for r in runs if r > end]
    problems = []
    if len(before) != 1:
        problems.append(f"checks: {len(before)} runs before the loop, expected the one first run")
    if len(inside) != 1:
        problems.append(f"checks: {len(inside)} runs inside the loop, expected one re-run")
    if after:
        problems.append(f"checks: {len(after)} run(s) after the loop - a re-run beyond the ceiling")
    return problems


def _loop_exit_problems(seq: list[str], end: int) -> list[str]:
    """Return the problems with the answers the step gives after the loop."""
    exits = [ln for ln in seq[end:] if ln.startswith("S-->>A:")]
    problems = []
    if not any("committed" in ln for ln in exits):
        problems.append("loop: no exit in a pass (committed)")
    if not any("hook_failed" in ln and "check_unsettled" in ln for ln in exits):
        problems.append("loop: no exit in hook_failed / check_unsettled when the ceiling is reached")
    return problems


def check_answers(text: str, contract: dict) -> list[str]:
    """Return every answer arrow whose status, family label or codes disagree with the contract."""
    codes = contract["reason_codes"]
    problems, seen = [], set()
    for ln in lines(text):
        match = _ANSWER_RE.match(ln)
        if not match:
            continue
        status, family, rest = match.groups()
        seen.add(family)
        if family not in STATUS_FAMILIES.get(status, set()):
            problems.append(f"answer {status} [{family}_]: status carries {sorted(STATUS_FAMILIES.get(status, []))}")
        named = _CODE_RE.findall(rest)
        if not named:
            problems.append(f"answer {status} [{family}_]: names no reason code")
        problems += [f"answer {status} [{family}_] {c}: not a {family} code" for c in named if c not in codes.get(family, [])]
    problems += [f"family {f}_: no answer carries it" for f in sorted(codes) if f not in seen]
    return problems


def _order_problems(seq: list[str]) -> list[str]:
    """Return the first departure from the criteria's order of one call."""
    at = -1
    for prefix, needle in ORDER:
        found = _first(seq, prefix, needle, at + 1)
        if found < 0:
            return [f"order: no '{prefix} ... {needle}' after step {at}"]
        at = found
    return []


def _answer_problems(seq: list[str]) -> list[str]:
    """Return the statuses the step never answers or the route has no branch for."""
    answered = {s for s in STATUSES if any(ln.startswith("S-->>A:") and s in ln for ln in seq)}
    problems = [f"answer: the step never answers {s}" for s in STATUSES if s not in answered]
    problems += [f"route: no branch for {s}" for s in STATUSES if not any(ln.startswith(("alt ", "else ")) and s in ln for ln in seq)]
    return problems


def _branch_return_problems(seq: list[str]) -> list[str]:
    """Return every status branch that never returns the answer to the route."""
    problems = []
    branches = [i for i, ln in enumerate(seq) if ln.startswith(("alt ", "else "))]
    for i in branches:
        nxt = min([j for j in branches if j > i] + [len(seq)])
        body = seq[i + 1:nxt]
        if any(s in seq[i] for s in STATUSES) and "hook_failed" not in seq[i] and not any(b.startswith("A-->>R:") for b in body):
            problems.append(f"route: branch '{seq[i]}' never returns the answer to the route")
    return problems


def _engage_problems(seq: list[str]) -> list[str]:
    """Return the problems with the own-context fix and the specialist handoff."""
    problems = []
    fix = _first(seq, "A->>A:", "precommit-autofix")
    if fix < 0 or _first(seq, "A->>S:", "fresh call", fix) < 0:
        problems.append("hook_failed: no own-context fix by the commit agent before a fresh call")
    if any(ln.startswith(("A->>X:", "S->>X:")) for ln in seq):
        problems.append("engage: the specialist is engaged below depth 0")
    handoff = _first(seq, "A-->>R:", "handoff")
    engage = _first(seq, "R->>X:", "at most once", max(handoff, 0))
    if handoff < 0 or engage < 0 or _first(seq, "A->>S:", "fresh call", engage) < 0:
        problems.append("engage: the handoff does not reach the depth-0 caller, engage once and re-offer through a fresh call")
    return problems


def check_flow(text: str, contract: dict) -> list[str]:
    """Return every way the drawn flow departs from BO-4500a-5-x's order, re-runs and branches."""
    seq = lines(text)
    problems = check_rerun_loop(seq, contract[CEILING_KEY])
    problems += _order_problems(seq)
    problems += _answer_problems(seq)
    if any(ln.startswith(("S-->>R:", "S->>R:", "R->>S:")) for ln in seq):
        problems.append("route: the route and the step talk directly, not through the commit agent")
    problems += _branch_return_problems(seq)
    problems += _engage_problems(seq)
    return problems


def test_one_call_is_drawn_in_order_with_bounded_reruns_and_every_answer():
    # covers: BO-4500a-5-x
    # angle: criterion
    """Wrong versions caught: a re-run path beyond the ceiling; a loop with no check_unsettled
    exit; a loop not bounded by the configured ceiling, or stating a ceiling the config does not
    hold; the branch refusal after the checks; an answer with no route branch; the route talking
    to the step directly; the commit agent engaging the specialist."""
    text = diagram_path().read_text(encoding="utf-8")
    contract = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    assert check_flow(text, contract) == []
    seq = lines(text)
    assert len(seq) >= 40 and len(loops(seq)) == 1  # the real diagram was parsed

    beyond = text.replace("        S->>K: re-run the checks\n    end\n",
                          "        S->>K: re-run the checks\n    end\n    S->>K: one more run of the checks\n", 1)
    assert beyond != text
    assert any("beyond the ceiling" in p for p in check_flow(beyond, contract))

    no_unsettled = text.replace("S-->>A: hook_failed [check_] check_unsettled", "S-->>A: hook_failed [check_] check_failed", 1)
    assert any("check_unsettled" in p for p in check_flow(no_unsettled, contract))

    unbounded = text.replace(f"at most {CEILING_KEY} re-runs", "until the checks settle", 1)
    assert any(f"not bounded by {CEILING_KEY}" in p for p in check_flow(unbounded, contract))

    raised = json.loads(json.dumps(contract))
    raised[CEILING_KEY] = contract[CEILING_KEY] + 2
    assert any("header states" in p for p in check_flow(text, raised))

    late_refusal = text.replace("    S-->>A: refused [policy_] policy_protected_branch, policy_detached_head\n", "", 1)
    assert any(p.startswith("order:") for p in check_flow(late_refusal, contract))

    spawning = text.replace("R->>X: engage at most once", "A->>X: engage at most once", 1)
    assert any(p.startswith("engage:") for p in check_flow(spawning, contract))

    bypass = text.replace("R->>A: re-offer the identical commit", "R->>S: re-offer the identical commit", 1)
    assert any("talk directly" in p for p in check_flow(bypass, contract))

    no_branch = text.replace("else nothing_to_commit", "else empty", 1)
    assert any("no branch for nothing_to_commit" in p for p in check_flow(no_branch, contract))


def test_every_non_committed_answer_carries_its_reason_code_family():
    # covers: BO-4500a-5-x
    # angle: discrimination
    """Wrong versions caught: a refused answer labelled check_; a code the contract does not hold;
    a code moved to another family in the contract; a family no answer carries."""
    text = diagram_path().read_text(encoding="utf-8")
    contract = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    assert check_answers(text, contract) == []
    assert sum(1 for ln in lines(text) if _ANSWER_RE.match(ln)) >= 6  # the real answers were parsed

    swapped = text.replace("refused [step_] step_index_locked", "refused [check_] step_index_locked", 1)
    assert any("[check_]" in p and "refused" in p for p in check_answers(swapped, contract))

    unknown = text.replace("policy_path_not_found", "policy_path_vanished", 1)
    assert any("policy_path_vanished" in p for p in check_answers(unknown, contract))

    moved = json.loads(json.dumps(contract))
    moved["reason_codes"]["step"].remove("step_index_locked")
    moved["reason_codes"]["policy"].append("step_index_locked")
    assert any("step_index_locked" in p for p in check_answers(text, moved))

    no_nothing = text.replace("nothing_to_commit [nothing_] nothing_changed", "nothing_to_commit - nothing_changed", 1)
    assert any("family nothing_" in p for p in check_answers(no_nothing, contract))
