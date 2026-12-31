"""
MODULE: kernel.graphs.planning.checks.scripts
GOAL: Run the store's own generator, validator, rule check and tree limits and turn their
    findings into a failed check.
BUSINESS CONTEXT: DK-900d-1. The rules stay where the repository keeps them.
ARCHITECTURE: Each runs as its own process on the root it is given. DK-900d-1-i replaces
    `failed` by a repair round and a failure gate. An exit code alone never says whether the
    draft was refused or the script broke, so only findings a script states count as a verdict:
    the validator's FAIL lines and the rule check's findings on a record. What is a verdict goes
    to an author and loses every local path; the rest is for a person and keeps them.
"""

from __future__ import annotations

from pathlib import Path
import re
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
#: The exit code of a truth script that has checked and refuses.
_REFUSED = 1
#: Absolute paths of this machine outside the checked folder; the last part stays readable.
_LOCAL = re.compile(
    r"(?:\b[A-Za-z]:[\\/]+|(?<![\w./])/(?:home|Users|root|tmp|var|opt|usr|mnt|private)/)"
    r"(?:[^\s'\";,|<>\\/]+[\\/]+)*")


def failed(node: str, code: str, remedy: str, answer: str) -> StageStop:
    """What a failed check does: the run stops with the findings; the drafts stay."""
    return StageStop(node, kind="check_failed", code=code, remedy=remedy[:_WORDS],
                     step_answer=answer)


def _for_the_author(words: str, root: Path) -> str:
    """The words of a verdict without a path of this machine; paths below ``root`` get relative."""
    for folder in (root, Path.home()):
        for spelled in (str(folder).replace("\\", "\\\\"), str(folder), folder.as_posix()):
            words = re.sub(re.escape(spelled) + r"[\\/]*", "", words)
    return _LOCAL.sub("", words)


def run_truth_script(root: Path, node: str, relative: str, code: str) -> None:
    """Run one of the store's own product-truth scripts, where the project has it.

    Raises:
        StageStop: With ``code`` when the script states findings. The generator states none, so
            its failure, every other one without a FAIL line and every exit code but 1 (2 says
            that the script cannot run) is ``product_truth_check_unanswered``.
    """
    script = root / relative
    if not script.is_file():
        return
    answer = runtime.run_code_step(script, ["--quiet"], cwd=root)
    if answer.exit_code != 0:
        output = answer.stdout + answer.stderr
        found = [line for line in output.splitlines() if line.startswith("FAIL")]
        if found and answer.exit_code == _REFUSED:
            words = _for_the_author("; ".join(found), root)
            raise failed(node, code, f"{script.name} failed: {words}", output)
        raise failed(node, "product_truth_check_unanswered",
                     f"{script.name} gave no answer: {output.strip()[-600:]}", output)


def _judges_a_record(finding: dict[str, Any]) -> bool:
    """True for a finding on a record; false when the check says that it could not judge.

    The rule check reports both as failed: an unreadable schema or a git failure names no record,
    and a rule that crashed on one is marked check-error.
    """
    detail = finding.get("detail")
    if isinstance(detail, dict) and detail.get("kind") == "check-error":
        return False
    return bool(finding.get("record_id")) or str(finding.get("file")).endswith((".yaml", ".yml"))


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
    blocking = [item for item in report.get("findings", [])
                if item.get("disposition") in ("failed", "needs a decision")]
    unjudged = [item for item in blocking if not _judges_a_record(item)]
    findings = "; ".join(f"{item.get('file')}: {item.get('message')}"
                         for item in unjudged or blocking)
    if unjudged or not blocking:  # the check itself broke: no new draft would pass it
        raise failed(node, "rule_check_unanswered", "the AC store check gave no answer: "
                     f"{findings or answer.stderr.strip()[-600:]}", answer.stdout or answer.stderr)
    raise failed(node, "rule_check_failed",
                 f"the AC store check failed: {_for_the_author(findings, root)}",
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
# - 2026-12-30 [python-coder]: A script that broke is told apart from a refused draft, and a
#   verdict names no local path. (#DK-900d-2-iv)
# ====================================================================
