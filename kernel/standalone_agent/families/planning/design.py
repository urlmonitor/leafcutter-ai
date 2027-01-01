"""
MODULE: kernel.standalone_agent.families.planning.design
GOAL: The test-designer: what it reads, what its design and findings may claim and the offline
    stand-in.
BUSINESS CONTEXT: DK-700a-5-x. Nothing is claimed about a file that was not sent. A record the
    pre-pass leaves out, or a test-free one, passes through unchanged. Deciding a file finding
    is not supported in a standalone run. DK-900d-1-iv: a starting context over its allowance
    is cut by leaving out the tests that only mention a declared file, largest first.
ARCHITECTURE: One gather / check / stand-in triple, listed in family.STAGES. A declared file
    that is protected, denied or a folder is named as not supplied and never opened; of the
    test files only the named ones and those mentioning a declared file are sent, up to
    DESIGN_CHARS in total. The case carries a shrink function that drops the largest
    mention-only test, names it as not supplied and removes it from the opened files.
    DK-900d-1-x: the tests the pre-pass found by search, with their helpers, come after the
    declared and named files and before the mention-only tests, within FOUND_FILES and
    FOUND_CHARS; on shrinking they outlast the mention-only tests, the helpers longest.
"""

# criterion: DK-900d-1-vi
from __future__ import annotations

from datetime import date
from pathlib import Path, PurePosixPath
import re
from typing import Any

from kernel.standalone_agent.errors import fail_output_rejected
from kernel.standalone_agent.families.build_demands import design_faults
from kernel.standalone_agent.families.build_paths import is_permitted
from kernel.standalone_agent.families.planning import guard, handoff, records
from kernel.standalone_agent.families.planning.case import Gathering, PlanningCase
from kernel.standalone_agent.families.planning.design_fields import answer as design_answer
from kernel.standalone_agent.families.planning.design_fields import folder_room

_DESIGNER = design_answer.DESIGNER
_PENDING = design_answer.PENDING
_ABSENT = "absent, not to-be-created"
#: Most characters of source and test files sent to the designer.
DESIGN_CHARS = 600_000
#: Most tests and helpers found by the pre-pass's search that are sent, and their characters.
FOUND_FILES = 12
FOUND_CHARS = 150_000


def _declared(report: dict[str, Any]) -> list[str]:
    """Every existing declared file of the pre-pass."""
    return [item["path"] for entry in report["records"] for item in entry["declared_files"]
            if item["state"] == "exists"]


def _candidates(entry: dict[str, Any]) -> list[str]:
    """The reference files the pre-pass qualifies for one record."""
    return [item["path"] for item in entry.get("reference_files", [])
            if item["exists"] and item["same_type"] and item["same_area"]]


def _named_tests(stored: dict[str, dict[str, Any]]) -> list[str]:
    """The test files the records themselves name."""
    named = []
    for data in stored.values():
        spec = data.get("test_spec") or []
        named += [e.get("convention_test_file") for e in spec if isinstance(e, dict)]
        named += [*(data.get("covered_by") or []), *(data.get("verified_by") or [])]
    return [str(item).split("::")[0] for item in named
            if isinstance(item, str) and item.split("::")[0].endswith(".py")]


def _found(report: dict[str, Any]) -> tuple[list[str], set[str]]:
    """The searched tests with their helpers, best of every record first; and which are helpers."""
    listed = [entry.get("existing_tests", []) for entry in report["records"]]
    ordered, helpers = [], set()
    for rank in range(max(map(len, listed), default=0)):
        for item in [tests[rank] for tests in listed if rank < len(tests)]:
            ordered += [item["path"], *item["helpers"]]
            helpers |= set(item["helpers"])
    return list(dict.fromkeys(ordered)), helpers


def _mentioning(gathering: Gathering, report: dict[str, Any]) -> list[str]:
    """The tests of the named folders that mention a declared file, smallest first."""
    workspace = gathering.sources.workspace
    words = {PurePosixPath(path).stem for path in _declared(report)} - {"__init__"}
    folders = {folder["path"] for entry in report["records"]
               for folder in entry["test_dirs"]
               if folder.get("exists") and not folder.get("found")}
    found: list[Path] = []
    for folder in sorted(folders):
        for path in sorted((workspace / folder).glob("test_*.py")):
            relative = path.relative_to(workspace).as_posix()
            if guard.may_open_design(gathering.install_root, gathering.sources, relative) \
                    and _mentions(path, words):
                found.append(path)
    return [path.relative_to(workspace).as_posix()
            for path in sorted(found, key=lambda p: p.stat().st_size)]


def _mentions(path: Path, words: set[str]) -> bool:
    """True if a test file names one of the declared files."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return False
    return any(re.search(rf"(?<![A-Za-z0-9]){re.escape(word)}(?![A-Za-z0-9])", text)
               for word in words)


def _supplied(
    gathering: Gathering, wanted: list[str], bounded: set[str],
) -> tuple[dict[str, str], list[str]]:
    """Read the wanted files in order while they fit; name the others.

    The ``bounded`` ones (found by search) also have their own number and size.
    """
    workspace = gathering.sources.workspace
    sent: dict[str, str] = {}
    withheld, left = [], DESIGN_CHARS
    files_left, chars_left = FOUND_FILES, FOUND_CHARS
    for path in dict.fromkeys(wanted):
        file = workspace / path
        if not guard.may_open(gathering.install_root, workspace, path) or not file.is_file() \
                or file.stat().st_size > left \
                or (path in bounded and (not files_left or file.stat().st_size > chars_left)):
            withheld.append(path)
            continue
        sent[path] = gathering.sources.read(path, "source file")
        left -= len(sent[path])
        if path in bounded:
            files_left, chars_left = files_left - 1, chars_left - len(sent[path])
    return sent, withheld


def _openable(
    gathering: Gathering, report: dict[str, Any], stored: dict[str, dict[str, Any]],
) -> tuple[dict[str, str], list[str], list[str]]:
    """The files sent, the ones named but not supplied, and the ones that may be left out.

    The last list holds no declared, pending or named file; the next to leave out is at its end.
    """
    pending = [path for entry in report["records"]
               if stored[entry["id"]].get("hold_reason") == _PENDING for path in _candidates(entry)]
    mentioning = _mentioning(gathering, report)
    searched, helpers = _found(report)
    firm = {*_declared(report), *pending, *_named_tests(stored)}
    wanted = [*_declared(report), *pending, *_named_tests(stored), *searched, *mentioning]
    sent, withheld = _supplied(gathering, wanted, set(searched) - firm)
    others = [path for path in sent if path not in firm and path in mentioning]
    # Dropped from the end: mention-only tests first, then searched tests, their helpers last.
    leavable = sorted((path for path in sent if path not in firm and path in searched),
                      key=lambda p: (p not in helpers, len(sent[p])))
    return sent, withheld, leavable + sorted(
        (path for path in others if path not in searched), key=lambda p: len(sent[p]))


def _leave_out(case: PlanningCase) -> PlanningCase | None:
    """Leave the largest mention-only test out of the case, or None when none is left."""
    # DK-900d-1-iv: the facts object is kept, because the check reads the case as admitted.
    leavable = case.facts["leavable"]
    if not leavable:
        return None
    path = leavable.pop()
    case.facts["opened"].discard(path)
    files = {name: text for name, text in case.evidence["files"].items() if name != path}
    evidence = {**case.evidence, "files": files,
                "files_not_supplied": [*case.evidence["files_not_supplied"], path]}
    return PlanningCase(evidence, case.facts, case.source_hash, _leave_out)


def gather_design(gathering: Gathering) -> PlanningCase:
    """The handed-over records, the checked pre-pass and the files the design may open."""
    handed = handoff.stored(gathering)
    stored = {data["id"]: data for _, data in handed}
    report = handoff.pre_pass_report(gathering, list(stored))
    files, withheld, leavable = _openable(gathering, report, stored)
    planned = {item["path"] for entry in report["records"] for item in entry["declared_files"]
               if item["state"] == "to_be_created"}
    rooms = folder_room.offered(gathering.install_root, gathering.sources.workspace, report)
    evidence = {"records": list(stored.values()), "pre_pass_report": report, "files": files,
                "test_folders": rooms,
                "files_not_supplied": withheld, "size_limit_chars": DESIGN_CHARS,
                "today": date.today().isoformat()}
    facts = {"records": stored, "texts": {data["id"]: text for text, data in handed},
             "opened": set(files), "planned": planned,
             "report": report, "workspace": gathering.sources.workspace, "leavable": leavable}
    return PlanningCase(evidence, facts, shrink=_leave_out)


def _strings(value: Any) -> list[str] | None:
    """A list of strings, or None."""
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return value
    return None


def _check_test(facts: dict[str, Any], ac_id: str, entry: dict[str, Any],
                grounded: set[str]) -> None:
    """One designed test names only files that were opened and a folder of the project."""
    code = entry.get("code_file")
    if code is not None and str(code) not in grounded:
        fail_output_rejected(f"{ac_id}: a test names a code_file that was not opened")
    convention = entry.get("convention_test_file")
    if convention is not None and str(convention) not in facts["opened"]:
        fail_output_rejected(f"{ac_id}: convention_test_file {convention} was not opened")
    folder = str(entry.get("target_dir", "")).rstrip("/")
    if not is_permitted(facts["workspace"], folder):
        fail_output_rejected(f"{ac_id}: target_dir {folder!r} does not stay inside the project")


def _check_design_of(facts: dict[str, Any], ac_id: str, data: dict[str, Any]) -> None:
    """One record's design covers exactly its needed clauses and is marked as the designer's."""
    needed = {e["clause"] for e in data.get("test_intent", []) if e.get("needs_test")}
    spec = data.get("test_spec")
    entries = [e for e in spec if isinstance(e, dict)] if isinstance(spec, list) else []
    if {str(e.get("proves_clause")) for e in entries} != needed:
        fail_output_rejected(f"{ac_id}: test_spec proves_clause must be exactly the needed clauses")
    if (data.get("test_design_authorship") or {}).get("step") != _DESIGNER:
        fail_output_rejected(f"{ac_id}: test_design_authorship must name {_DESIGNER}")
    opened = _strings(data.get("test_design_opened_files"))
    if opened is None:
        fail_output_rejected(f"{ac_id}: test_design_opened_files is missing")
    unseen = sorted(set(opened) - facts["opened"])
    if unseen or (facts["opened"] and not opened):
        fail_output_rejected(f"{ac_id}: opened files that were not supplied: {', '.join(unseen)}")
    for entry in entries:
        _check_test(facts, ac_id, entry, set(opened) | facts["planned"])


def _check_findings(
    facts: dict[str, Any], before: dict[str, Any], data: dict[str, Any],
) -> None:
    """A new finding is about an opened file and carries no decision."""
    ac_id = data["id"]
    listed = set(_strings(data.get("file_findings_opened_files")) or [])
    unseen = sorted(listed - facts["opened"] - set(before.get("file_findings_opened_files") or []))
    if unseen:
        fail_output_rejected(f"{ac_id}: findings opened files never supplied: {', '.join(unseen)}")
    declared = {item["path"] for item in data.get("declared_files") or []}
    stored = before.get("file_findings") or []
    for finding in [f for f in data.get("file_findings") or [] if f not in stored]:
        if finding.get("decision") is not None:
            fail_output_rejected(
                f"{ac_id}: file-findings decisions are not supported in a standalone run")
        allowed = declared if finding["verdict"] == _ABSENT else listed
        other = finding.get("found_in")
        if finding["file"] not in allowed or (other is not None and other not in facts["opened"]):
            fail_output_rejected(f"{ac_id}: a finding names a file not opened: {finding['file']}")


def _pending_keys(before: dict[str, Any]) -> set[str]:
    """The stored fields the designer may touch on a record that awaits its reference file."""
    return {"it_requirements", "hold_reason"} if before.get("hold_reason") == _PENDING else set()


def _check_reference(
    facts: dict[str, Any], before: dict[str, Any], data: dict[str, Any],
) -> None:
    """Only the reference file is filled, from the pre-pass candidates, before the hold goes."""
    ac_id = data["id"]
    old = before.get("it_requirements") or {}
    new = data.get("it_requirements") or {}
    filled = new.get("reference_file_path")
    if {k: v for k, v in new.items() if k != "reference_file_path"} \
            != {k: v for k, v in old.items() if k != "reference_file_path"}:
        fail_output_rejected(f"{ac_id}: only reference_file_path may be filled")
    qualified = [path for entry in facts["report"]["records"] if entry["id"] == ac_id
                 for path in _candidates(entry)]
    if filled != old.get("reference_file_path") and filled not in qualified:
        fail_output_rejected(f"{ac_id}: reference_file_path is not a pre-pass candidate")
    if data.get("hold_reason") not in (_PENDING, None) or (not data.get("hold_reason")
                                                          and not filled):
        fail_output_rejected(f"{ac_id}: hold_reason is cleared only with a reference file")


def check_design(admitted: Any, files: dict[str, str]) -> None:
    """Each designed record is grounded in the supplied files; the others pass unchanged.

    A design that asks for a file the test writer may not write is refused (build_demands), as is
    one that puts a new test file into a full folder (folder_room).
    """
    unwritable, designed = [], []
    facts = admitted.detail.facts
    exempt = {ac_id: _pending_keys(data) for ac_id, data in facts["records"].items()}
    batch = set(facts["report"]["batch"])
    for ac_id, data in records.handed(admitted, files, exempt).items():
        before = facts["records"][ac_id]
        if data == before and (ac_id not in batch or data.get("test_required") is False):
            continue
        if ac_id not in batch:
            fail_output_rejected(f"{ac_id} is outside the pre-pass batch and must pass unchanged")
        if before.get("hold_reason") == _PENDING:
            _check_reference(facts, before, data)
        _check_findings(facts, before, data)
        if data.get("test_required") is not False or "test_spec" in data:
            _check_design_of(facts, ac_id, data)
            unwritable += [f"{ac_id}: {fault}" for fault in design_faults(facts["workspace"], data)]
            designed.append((ac_id, data))
    unwritable += folder_room.refusals(admitted.install_root, facts["workspace"], designed)
    if unwritable:
        fail_output_rejected("\n".join(unwritable))


def _designed(
    facts: dict[str, Any], data: dict[str, Any], folders: list[str], code: list[str],
) -> dict[str, Any]:
    """The answer for one record: a placeholder test per needed clause and no findings."""
    slug = re.sub(r"[^a-z0-9]+", "_", data["id"].lower())
    clauses = [e["clause"] for e in data.get("test_intent", []) if e.get("needs_test")]
    spec = [{
        "name": f"test_{slug}_{number}", "framework": "pytest", "type": "unit",
        "target_dir": (folders or ["unit_tests"])[0] + "/", "angle": "criterion",
        "proves_clause": clause, **({"code_file": code[0]} if code else {}),
    } for number, clause in enumerate(clauses, 1)]
    return {"id": data["id"], "test_spec": spec,
            "test_design_opened_files": sorted(facts["opened"])}


def _undesigned(data: dict[str, Any]) -> dict[str, Any]:
    """The answer for a record the designer writes nothing for."""
    return {"id": data["id"], "test_spec": [], "test_design_opened_files": []}


def stand_in_design(case: PlanningCase) -> dict[str, str]:
    """One placeholder test per needed clause, naming only supplied or planned files."""
    facts = case.facts
    opened = sorted(facts["opened"])
    code = sorted(facts["planned"] | {p for p in opened if "test_" not in p}) or opened
    folders = {entry["id"]: [f["path"] for f in entry["test_dirs"]]
               for entry in facts["report"]["records"]}
    return design_answer.written(case, [
        _undesigned(data) if ac_id not in folders or data.get("test_required") is False
        else _designed(facts, data, folders[ac_id], code)
        for ac_id, data in facts["records"].items()])


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 23:00 [python-coder]: Split from records. Sends only the tests that concern the
#   records, opens no protected file, holds every claim to the sent files. (#DK-700a-5-x)
# - 2026-12-28 [python-coder]: The case gets a shrink function that leaves out the largest
#   test that only mentions a declared file, names it as not supplied and drops it from the
#   opened files in place. (#DK-900d-1-iv)
# - 2026-12-30 [python-coder]: The role answers with its fields only; the case keeps the exact
#   text of each record and design_fields writes into it. (#DK-900d-2-v)
# - 2026-12-31 [python-coder]: A design that asks for a file the test writer may not write is
#   refused with the way out. (#DK-900d-1-vi)
# - 2026-12-31 [python-coder]: The tests the pre-pass finds by search are sent with their
#   helpers, within their own bound. (#DK-900d-1-x)
# - 2027-01-01 [python-coder]: The designer is shown the room of each test folder, and a new
#   test file in a full one is refused. (#DK-900d-1-xi)
# ====================================================================
