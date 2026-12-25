"""
MODULE: kernel.graphs.planning.checks.scripts
GOAL: Run the store's own generator, validator, rule check and tree limits and turn their
    findings into a failed check.
BUSINESS CONTEXT: DK-900d-1. The rules stay where the repository keeps them.
ARCHITECTURE: Each runs as its own process on the root it is given. DK-900d-1-i replaces
    `failed` by a repair round and a failure gate.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from kernel.graphs import runtime
from kernel.graphs.planning import workspace
from kernel.graphs.planning.request import StageStop
from kernel.graphs.planning.state import RunEnv

GENERATOR = f"{workspace.TRUTH_ROOT}/scripts/generate_product_truth.py"
VALIDATOR = f"{workspace.TRUTH_ROOT}/scripts/validate_product_truth.py"
_RULE_CHECK = "scripts/ac_store/requirement_rule_check.py"
_HOOKS = "scripts/commit_guardian"
_WORDS = 1500


def failed(node: str, code: str, remedy: str, answer: str) -> StageStop:
    """What a failed check does: the run stops with the findings; the drafts stay."""
    return StageStop(node, kind="check_failed", code=code, remedy=remedy[:_WORDS],
                     step_answer=answer)


def run_truth_script(root: Path, node: str, relative: str, code: str) -> None:
    """Run one of the store's own product-truth scripts, where the project has it."""
    script = root / relative
    if not script.is_file():
        return
    answer = runtime.run_code_step(script, ["--quiet"], cwd=root)
    if answer.exit_code != 0:
        output = answer.stdout + answer.stderr
        found = [line for line in output.splitlines() if line.startswith("FAIL")]
        words = "; ".join(found) or output.strip()[-600:]
        raise failed(node, code, f"{script.name} failed: {words}", output)


def check_rules(env: RunEnv, root: Path, rule_stage: str, node: str) -> None:
    """The store's rule check, called as the plan-feature workflow calls it."""
    answer = runtime.run_code_step(env.install_root / _RULE_CHECK, [
        "--stage", rule_stage, "--changed-since", "HEAD",
        "--store-root", str(root / workspace.AC_ROOT), "--repo-root", str(root),
        "--before-ref", "HEAD"], cwd=root)
    report = answer.answer if isinstance(answer.answer, dict) else {}
    if (answer.exit_code == 0 and report.get("verdict") == "passed"
            and report.get("records_checked", 0) > 0):
        return
    if not report:  # the check itself broke: nothing is wrong with the draft that we know of
        raise failed(node, "rule_check_unanswered",
                     f"the AC store check gave no answer: {answer.stderr.strip()[-600:]}",
                     answer.stdout or answer.stderr)
    findings = "; ".join(f"{item.get('file')}: {item.get('message')}"
                         for item in report.get("findings", [])
                         if item.get("disposition") in ("failed", "needs a decision"))
    raise failed(node, "rule_check_failed",
                 f"the AC store check failed: {findings or answer.stderr.strip()[-600:]}",
                 answer.stdout or answer.stderr)


def tree_limits(env: RunEnv, root: Path, arguments: list[str], node: str) -> dict[str, Any]:
    """Ask the tree limits of ``root`` one question."""
    answer = runtime.run_code_step(
        Path(__file__).with_name("tree_limits.py"),
        [str(env.install_root / _HOOKS), str(root), *arguments], cwd=root)
    if answer.exit_code != 0 or not isinstance(answer.answer, dict):
        raise failed(node, "tree_limit_check_failed",
                     f"the tree limits could not be checked: {answer.stderr.strip()[-600:]}",
                     answer.stdout or answer.stderr)
    return answer.answer


def check_limits(env: RunEnv, root: Path, ids: list[str], node: str) -> None:
    """The child limits of the AC tree."""
    report = tree_limits(env, root, ids, node)
    if report["violations"]:
        words = "; ".join(
            f"{item['parent']} has {item['children']} {item['child_level']} children, the "
            f"limit is {item['limit']}" for item in report["violations"])
        raise failed(node, "tree_limit_exceeded", words, str(report))


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: Moved out of the check step. (#DK-900d-1)
# ====================================================================
