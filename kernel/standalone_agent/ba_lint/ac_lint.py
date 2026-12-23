"""
MODULE: kernel.standalone_agent.ba_lint.ac_lint
GOAL: Run the installed BA-stage requirement rule check and the six AC commit hooks over one
    staged snapshot, and say whether the verdict is sound, passing or correctable.
BUSINESS CONTEXT: DK-700f-5 / -5-iii. The checkers are run as a consumer runs them, never
    re-implemented. The hooks fail open, so a skipped, empty, fail-open or unresolvable check
    is a checker error: never a pass and never something the specialist is asked to fix. A
    lint pass says nothing about behavioural correctness.
ARCHITECTURE: lint() runs the seven checks concurrently and returns every result plus diagnostics. Only violations of what the
    specialist authors (behaviour clauses and title) are BA-fixable; renderer-owned fields are not.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys
from typing import Any

from kernel.standalone_agent.ba_lint.ac_snapshot import STORE, clean_env, git, run_process

RULE_CHECK = "requirement_rule_check"
HOOKS = {
    "check-ac-schema": "check_ac_schema.py",
    "check-ac-tree-limits": "check_ac_limits.py",
    "check-ac-governance": "check_ac_governance.py",
    "check-ac-parent-covered-by": "check_ac_parent_covered_by.py",
    "check-ac-circular-deps": "check_ac_circular_deps.py",
    "check-ac-pattern-refs": "check_ac_pattern_refs.py",
}
#: Rule families the specialist can correct through its behaviour clauses.
_FIXABLE_FAMILIES = ("test intent coverage",)
#: Output that shows a hook did not really judge the change.
_UNSOUND_MARKERS = ("fail-open", "RESULT: not_run", "Traceback (most recent", "not found at",
                    "could not ")
_AUTHOR = "business-analyst"
#: A hook message is about specialist-authored text only when it opens with one of these fields.
_AUTHORED_SUBJECT = re.compile(
    r"(?:file '[^']*': )?(?:missing required field: )?'?(?:title|criteria)\b")
#: Renderer-owned fields: a message naming one is not remedied by the specialist's text.
_RENDERER_FIELDS = ("declares_side_effect", "amended_by", "origin_agent")


@dataclass(frozen=True)
class LintOutcome:
    """The whole batch's verdict: every check result and every diagnostic."""

    checks: list[dict[str, Any]]
    diagnostics: list[dict[str, Any]]
    sound: bool
    passed: bool
    fixable: bool


def _result(name: str, verdict: str, exit_code: int, count: int, ids: list[str],
            output: str = "") -> dict[str, Any]:
    """One check's machine-readable result."""
    return {"check_name": name, "verdict": verdict, "exit_code": exit_code,
            "records_checked": count, "scope_asserted": ids, "output": output[-1500:]}


def _remedy(finding: dict[str, Any]) -> str:
    """The change that would satisfy one rule-check finding."""
    detail = finding.get("detail") or {}
    if finding["rule_family"] in _FIXABLE_FAMILIES and detail.get("clause"):
        return (f"Make the Then clause state the observable outcome and keep its test intent "
                f"in step with it (currently {detail.get('kind')}: '{detail['clause']}').")
    return f"Resolve: {finding['message']}"


def _read_report(stdout: str) -> dict[str, Any]:
    """The rule check's JSON report, or {} when it is unreadable."""
    try:
        report = json.loads(stdout)
    except ValueError:
        return {}
    return report if isinstance(report, dict) else {}


def _rule_check(
    root: Path, install_root: Path, files: list[str], ids: list[str],
) -> tuple[dict[str, Any], list[dict[str, Any]], bool]:
    """Run the BA-stage check; return (result, diagnostics, every violation is fixable)."""
    done = run_process(
        [sys.executable, str(install_root / "scripts" / "ac_store" / f"{RULE_CHECK}.py"),
         "--stage", "ba", "--changed-since", "HEAD", "--before-ref", "HEAD",
         "--repo-root", str(root), "--store-root", str(root / STORE)], root,
        {**clean_env(), "GIT_OPTIONAL_LOCKS": "0"})
    report = _read_report(done.stdout)
    verdict, count = report.get("verdict"), report.get("records_checked")
    findings = [f for f in report.get("findings", []) if f.get("disposition") == "needs a decision"]
    sound = (
        (verdict, done.returncode) in (("passed", 0), ("failed", 1))
        and count == len(files) and sorted(report.get("records_to_commit", [])) == files
        and not any(f.get("disposition") in ("failed", "fixed") for f in report.get("findings", []))
        and (verdict == "passed") == (not findings)
        and not git(root, "diff", "--name-only", "--", STORE).strip()
    )
    result = _result(RULE_CHECK, str(verdict) if sound else "error", done.returncode,
                     count if isinstance(count, int) else 0, ids if sound else [],
                     done.stdout if verdict != "passed" else "")
    diagnostics = [
        {"record_id": f.get("record_id"), "check": RULE_CHECK,
         "rule": f"{f['rule_family']}: {f['message']}", "remedy": _remedy(f)}
        for f in findings
    ]
    return result, diagnostics, all(f["rule_family"] in _FIXABLE_FAMILIES for f in findings)


def _is_fixable(line: str, record: str) -> bool:
    """Whether a hook line's message, after the record's path, is about an authored field."""
    message = line.strip().rsplit(f"{record}.yaml: ", 1)[-1]
    return (_AUTHORED_SUBJECT.match(message) is not None
            and not any(field in message for field in _RENDERER_FIELDS))


def _hook_diagnostics(name: str, output: str, ids: list[str]) -> tuple[list[dict[str, Any]], bool]:
    """Diagnostics for a refusing hook, and whether all of them are BA-fixable."""
    found, fixable = [], True
    for line in output.splitlines():
        record = next((i for i in sorted(ids, key=len, reverse=True) if i in line), None)
        if record is None:
            continue
        found.append({"record_id": record, "check": name, "rule": line.strip(),
                      "remedy": f"Change {record} so that {name} accepts it: {line.strip()}"})
        fixable = fixable and _is_fixable(line, record)
    if not found:
        return [{"record_id": None, "check": name, "rule": output.strip()[-500:],
                 "remedy": "Inspect the hook output."}], False
    return found, fixable


def _hook(
    name: str, root: Path, install_root: Path, ids: list[str],
) -> tuple[dict[str, Any], list[dict[str, Any]], bool]:
    """Run one commit hook through the installed dispatcher, as pre-commit does."""
    guardian = install_root / "scripts" / "commit_guardian"
    judged = git(root, "diff", "--cached", "--name-only", "--diff-filter=AM", "--", STORE).splitlines()
    done = run_process(
        [sys.executable, str(guardian / "run_hook.py"), str(guardian / HOOKS[name])], root,
        # Hooks run side by side, so their `git status` calls must not take the index lock.
        {**clean_env(), "HOOK_AGENT_ID": _AUTHOR, "GIT_OPTIONAL_LOCKS": "0"})
    output = done.stdout + done.stderr
    sound = (done.returncode in (0, 1) and bool(judged) and (guardian / HOOKS[name]).is_file()
             and not any(marker in line for line in output.splitlines()
                         if not line.startswith("[_ac_store_index]")  # cache noise, not a verdict
                         for marker in _UNSOUND_MARKERS))
    verdict = ("passed" if done.returncode == 0 else "failed") if sound else "error"
    result = _result(name, verdict, done.returncode, len(judged) if sound else 0,
                     ids if sound else [], output if verdict != "passed" else "")
    if verdict != "failed":
        return result, [], True
    diagnostics, fixable = _hook_diagnostics(name, output, ids)
    return result, diagnostics, fixable


def _verdict(checks: list[dict[str, Any]]) -> tuple[bool, bool]:
    """Whether every check really judged the change, and whether every check passed it."""
    sound = (len(checks) == len(HOOKS) + 1
             and all(c["verdict"] != "error" and c["records_checked"] > 0 for c in checks))
    passed = sound and all(c["verdict"] == "passed" and c["exit_code"] == 0 for c in checks)
    return sound, passed


def lint(root: Path, install_root: Path, files: list[str]) -> LintOutcome:
    """Check the whole staged batch with the rule check, then all six hooks.

    Args:
        root: The snapshot holding the staged change.
        install_root: The installed .leafcutter root the checkers are run from.
        files: The staged diff's repo-relative paths (the proposal scope).

    Returns:
        LintOutcome: Sound only when every check really judged the staged change.
    """
    ids = sorted(Path(name).stem for name in files)
    # All checks only judge the same staged change, so they run side by side; results keep order.
    with ThreadPoolExecutor(max_workers=len(HOOKS) + 1) as pool:
        pending = [pool.submit(_rule_check, root, install_root, files, ids)]
        pending += [pool.submit(_hook, name, root, install_root, ids) for name in HOOKS]
        runs = [future.result() for future in pending]
    checks = [run[0] for run in runs]
    sound, passed = _verdict(checks)
    return LintOutcome(
        checks=checks, diagnostics=[d for run in runs for d in run[1]], sound=sound,
        passed=passed, fixable=sound and not passed and all(run[2] for run in runs),
    )


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-22 12:00 [python-coder]: New module. Soundness is asserted from the outside because the
#   hooks exit 0 when they fail open. (#DK-700f-5)
# - 2026-12-23 [python-coder]: Hook lines are classified on the message after the path; the store
#   path holds "criteria", which made every schema error look BA-fixable. (#DK-700f-5)
# ====================================================================
