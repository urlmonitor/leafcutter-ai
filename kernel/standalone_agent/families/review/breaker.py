"""
MODULE: kernel.standalone_agent.families.review.breaker
GOAL: The test-breaker: what it is sent, what its reply must satisfy and the offline stand-in.
BUSINESS CONTEXT: DK-700a-5 / TQ-500g-1-iv. Every named wrong version gets exactly one answer
    and every replacement passes the writer's own checks. One bad entry refuses the whole
    reply. No test file is ever sent. DK-900b-1-xvi: a wrong version asked for again is sent
    with the alteration planted before and the words that the tests passed with it.
ARCHITECTURE: One gather / check / stand-in set, listed in family.STAGES. The reply is checked
    by wrong_version_check.py, a separate process that runs the installed writer modules of
    scripts/build_orchestration.
"""

# criterion: DK-900b-1-xvi
from __future__ import annotations

from pathlib import Path
from typing import Any

from kernel.standalone_agent.errors import fail_admission, fail_output_rejected
from kernel.standalone_agent.families.build_paths import is_test_path
from kernel.standalone_agent.families.planning import guard, validators
from kernel.standalone_agent.families.planning.case import Gathering, PlanningCase
from kernel.standalone_agent.families.review import common

NOTE = """
This is a standalone run: you see the named files below and nothing else. Copy each `old` from
the supplied file text so that it occurs exactly once, and change only files listed for that
name. A name whose file is not supplied is could_not_prepare. Your role describes one bare
object as the reply: that object goes under "output", and "contents" is empty.
"""
#: Said to the preparer about a name it prepared before.
PREVIOUS_NOTICE = (
    "For the names in previous_alterations you prepared the alteration shown before, and the "
    "tests passed with it: they did not notice it. Do not plant the same thing again; prepare "
    "a different alteration that changes what the checked program does.")
#: The writer's spellings of "the fix undone": such a name needs no entry.
ALIASES = frozenset({"revert the fix", "the fix undone"})
_WRITER = "scripts/build_orchestration"
_TS_TESTS = (".test.ts", ".test.tsx", ".spec.ts")


def _is_alias(name: str) -> bool:
    """True for a name the runner prepares from git."""
    return name.strip().casefold() in ALIASES


def _is_test(path: str) -> bool:
    """True for a file of the test suite, which the preparer must not see."""
    lowered = path.casefold()
    return (is_test_path(path) or lowered.endswith(_TS_TESTS)
            or "__tests__" in lowered.split("/"))


def _item(item: object) -> tuple[str, list[str]]:
    """The name and files of one item of the writer's list step."""
    if isinstance(item, dict):
        name, files = item.get("name"), item.get("files")
        if isinstance(name, str) and name.strip() and isinstance(files, list) \
                and all(isinstance(path, str) for path in files):
            return name, files
    fail_admission("Every entry of wrong_versions needs a name and a list of files")


def _scope(wrong_versions: object) -> dict[str, list[str]]:
    """Each named wrong version with its in-scope files."""
    if not isinstance(wrong_versions, list) or not wrong_versions:
        fail_admission("wrong_versions must name at least one wrong version")
    items = [_item(item) for item in wrong_versions]
    scope = dict(items)
    if len(scope) != len(items):
        fail_admission("wrong_versions names one wrong version twice")
    return scope


def _previous(wrong_versions: list[Any]) -> dict[str, list[dict[str, Any]]]:
    """The alteration planted before, by name, for the entries that carry one."""
    found: dict[str, list[dict[str, Any]]] = {}
    for item in wrong_versions:
        before = item.get("previous_alteration") if isinstance(item, dict) else None
        if isinstance(before, list) and before:
            found[item["name"]] = before
    return found


def _contents(gathering: Gathering, paths: list[str]) -> tuple[dict[str, str], list[str]]:
    """The text of each in-scope file, and the ones not supplied (test, absent or not text)."""
    files: dict[str, str] = {}
    withheld, left = [], common.SENT_CHARS
    for path in paths:
        common.check_sendable(gathering, path, "wrong_versions file")
        if _is_test(path) or not common.is_text(gathering, path):
            withheld.append(path)
            continue
        files[path] = gathering.sources.read(path, "source file")
        left -= len(files[path])
        if left < 0:
            fail_admission(f"The in-scope files exceed {common.SENT_CHARS} characters")
    return files, withheld


def gather_breaker(gathering: Gathering) -> PlanningCase:
    """The named wrong versions and their in-scope source files."""
    inputs = gathering.inputs
    work_key, requirement_ids = inputs["work_key"], inputs["requirement_ids"]
    if not isinstance(work_key, str) or not work_key.strip():
        fail_admission("A non-empty work_key is required")
    if not isinstance(requirement_ids, list) or not requirement_ids:
        fail_admission("requirement_ids must name at least one requirement")
    for ac_id in requirement_ids:
        common.requirement(gathering, ac_id, "requirement_ids")
    scope = _scope(inputs["wrong_versions"])
    files, withheld = _contents(
        gathering, list(dict.fromkeys(path for paths in scope.values() for path in paths)))
    evidence = {**inputs, "files": files, "files_not_supplied": withheld}
    previous = _previous(inputs["wrong_versions"])
    if previous:
        evidence["previous_alterations"] = previous
        evidence["previous_alteration_notice"] = PREVIOUS_NOTICE
    facts = {"work_key": work_key, "scope": scope, "workspace": gathering.sources.workspace}
    return PlanningCase(evidence, facts)


def check_breaker(admitted: Any, decision: dict[str, Any]) -> None:
    """One good answer per name, held to the writer's own checks.

    Raises:
        OutputRejectedError: Naming every entry that breaks a rule.
    """
    facts = admitted.detail.facts
    # A file edited during the call is reported as that, not as a replacement that misses.
    guard.check_unchanged(*facts["guard"])
    payload = {"reply": decision, "work_key": facts["work_key"], "in_scope": facts["scope"],
               "optional": [name for name in facts["scope"] if _is_alias(name)]}
    errors = validators.script_errors(
        admitted.install_root, Path(__file__).with_name("wrong_version_check.py"),
        [str(admitted.install_root / _WRITER), str(facts["workspace"])], payload,
        "wrong-version reply", fail_output_rejected)
    if errors:
        fail_output_rejected("; ".join(errors[:5]))


def stand_in_breaker(case: PlanningCase) -> dict[str, Any]:
    """The offline answer: nothing was prepared."""
    names = list(case.facts["scope"])
    reason = "offline stand-in: no model prepared this wrong version"
    return {
        "work_key": case.facts["work_key"],
        "entries": [{"name": name, "status": "could_not_prepare", "reason": reason,
                     "replacements": []} for name in names if not _is_alias(name)],
        "anomalies": [f"alias skipped: {name}" for name in names if _is_alias(name)],
    }


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-28 [python-coder]: The note says where the role's reply object goes. (#DK-900b-2-vi)
# - 2026-12-25 [python-coder]: New module. (#DK-700a-5)
# - 2027-01-01 [python-coder]: The preparer is told the earlier alteration and that the tests
#   passed with it. (#DK-900b-1-xvi)
# ====================================================================
