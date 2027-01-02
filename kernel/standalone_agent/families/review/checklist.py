"""
MODULE: kernel.standalone_agent.families.review.checklist
GOAL: The lines of a requirement a review has to answer one by one, what is wrong with such an
    answer, and the finding an unmet line becomes.
BUSINESS CONTEXT: DK-900b-1-xix. A reviewer that saw every technical requirement still let a half
    built change pass, because nothing asked it about each of them.
ARCHITECTURE: Pure functions without imports of the reviewer, so that the build run can load them;
    files are read through the function the caller hands over. An id is C<n> for the n-th outcome of the
    criteria, T<n> for the n-th technical requirement and F<n> for the n-th declared file, which is
    asked about only when the change left it alone. The ids come from the record alone, so the
    build run finds the text of an id again without the reviewer's evidence.
"""

# criterion: DK-900b-1-xix
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping
import json
import re
from typing import Any, NamedTuple

from kernel.standalone_agent.families.build_paths import is_plain_relative, is_test_path

CRITERION, TECHNICAL, UNTOUCHED = "C", "T", "F"
#: The reviewer is sent the whole record, so a line only has to be recognised.
_SHOWN = 150
_STEP = re.compile(r"(Given|When|Then|And|But)\b[,:]?\s*(.*)")
_BULLET = re.compile(r"[-*]\s+(.*)")
_PLACE = re.compile(r"(.+?):(\d+)(?:-\d+)?")
_MARKS = " \t`*"

#: Reads a file of the workspace as text; None when it is not there or no text.
Reader = Callable[[str], str | None]


class Line(NamedTuple):
    """One line to answer."""

    id: str
    text: str


def _unwrapped(text: object) -> str:
    """A text on one line."""
    return " ".join(str(text).split())


def outcomes(criteria: object) -> list[str]:
    """The outcome clauses of the criteria: each Then and the And/But lines after it, unwrapped.

    Criteria without a Then are one clause. The rules are those of
    scripts/ac_store/_test_intent.py, which the install keeps apart; a test holds both together.
    """
    found: list[list[str]] = []
    after_then = open_clause = header = False
    for raw in str(criteria or "").splitlines():
        text = raw.strip()
        step, bullet = _STEP.match(text), _BULLET.match(text) if after_then else None
        word = step.group(1) if step else ""
        open_clause = open_clause and bool(text)
        if word in ("Given", "When"):
            after_then = open_clause = header = False
        elif step and (word == "Then" or (word in ("And", "But") and after_then)):
            after_then = open_clause = True
            found.append([step.group(2)])
            header = step.group(2).endswith(":")
        elif bullet:
            if header:
                found.pop()
            header, open_clause = False, True
            found.append([bullet.group(1)])
        elif open_clause:
            found[-1].append(text)
            header = False
    clauses = filter(None, (_unwrapped(" ".join(parts)) for parts in found))
    return list(clauses) or list(filter(None, [_unwrapped(criteria or "")]))


def _technical(stored: object) -> list[str]:
    """The technical requirements of a record as texts, whatever form they are stored in."""
    if isinstance(stored, Mapping):
        entries: list[Any] = [{name: value} for name, value in stored.items()]
    else:
        entries = stored if isinstance(stored, list) else [stored] if stored else []
    return [" ".join((entry if isinstance(entry, str) else json.dumps(
        entry, ensure_ascii=False, default=str)).split()) for entry in entries]


def _declared(record: Mapping[str, Any]) -> list[str]:
    return [str(item.get("path") if isinstance(item, Mapping) else item)
            for item in record.get("declared_files") or []]


def _changed(path: str, changed: Collection[str]) -> bool:
    """Whether the change holds this file, or a file below this folder."""
    return path in changed or any(name.startswith(f"{path.rstrip('/')}/") for name in changed)


def lines(record: Mapping[str, Any], changed: Collection[str]) -> list[Line]:
    """Every line the review has to answer for a change of these files."""
    return [
        *(Line(f"{CRITERION}{number}", text)
          for number, text in enumerate(outcomes(record.get("criteria")), 1)),
        *(Line(f"{TECHNICAL}{number}", text)
          for number, text in enumerate(_technical(record.get("it_requirements")), 1)),
        *(Line(f"{UNTOUCHED}{number}", path) for number, path in enumerate(_declared(record), 1)
          if not _changed(path, changed))]


def shown(asked: Iterable[Line]) -> list[dict[str, str]]:
    """The lines as the reviewer is sent them; a long one is shortened."""
    return [{"id": line.id, "line": (
        f"declared, but not changed: {line.text}" if line.id.startswith(UNTOUCHED)
        else line.text if len(line.text) <= _SHOWN else f"{line.text[:_SHOWN]} [...]")}
        for line in asked]


def _plain(text: object) -> str:
    return " ".join(str(text).split()).rstrip(",;. ")


def without_test(record: Mapping[str, Any]) -> set[str]:
    """The ids of the outcomes the record's test intent asks no test for."""
    free = {_plain(entry.get("clause")) for entry in record.get("test_intent") or []
            if isinstance(entry, Mapping) and entry.get("needs_test") is False}
    every = record.get("test_required") is False
    return {f"{CRITERION}{number}" for number, text in enumerate(
        outcomes(record.get("criteria")), 1) if every or _plain(text) in free}


def _place_fault(name: str, where: str, read: Reader) -> str | None:
    """Why ``where`` is no line of a file of the workspace, or None."""
    found = _PLACE.fullmatch(where.strip(_MARKS))
    if found is None or not is_plain_relative(found.group(1)):
        return f"{name}: where must be <path>:<line>, not {where[:200]!r}"
    path, line = found.group(1), int(found.group(2))
    text = read(path)
    if text is None:
        return f"{name}: where names {path}, which is no text file of the workspace"
    if not 1 <= line <= max(1, len(text.splitlines())):
        return f"{name}: where names line {line}, which {path} does not have"
    return None


def _test_fault(name: str, test: str, read: Reader) -> str | None:
    """Why ``test`` is no test of the workspace, or None."""
    path, _, rest = test.strip(_MARKS).partition("::")
    case = rest.rpartition("::")[2].partition("[")[0].strip()
    if not case or not is_plain_relative(path) or not is_test_path(path):
        return f"{name}: test must be <test file>::<test name>, not {test[:200]!r}"
    text = read(path)
    if text is None or re.search(rf"(?<!\w){re.escape(case)}(?!\w)", text) is None:
        return f"{name}: there is no test {case} in {path}"
    return None


def _faults(
    answer: Mapping[str, Any], read: Reader, free: Collection[str] | None,
) -> list[str | None]:
    """What is wrong with the answer to one line that was asked."""
    name, where, test = str(answer["id"]), str(answer["where"]), str(answer["test"])
    silent = not str(answer["why"]).strip()
    if name.startswith(UNTOUCHED):
        return [f"{name}: why must say why the file stays as it is, or what is missing"
                if silent else None]
    if not answer["met"]:
        placeless = None
        if name.startswith(CRITERION) and free is not None:
            placeless = (f"{name}: where must name the place that has to change, in a test file "
                         "when only the test is missing")
        return [f"{name}: why must say what is missing" if silent else None,
                _place_fault(name, where, read) if where.strip() else placeless]
    found = [_place_fault(name, where, read)]
    if name.startswith(CRITERION) and test.strip():
        found.append(_test_fault(name, test, read))
    elif name.startswith(CRITERION) and free is not None and (silent or name not in free):
        found.append(f"{name}: test must name the test that shows it"
                     + (", or why must say why it has none" if name in free else
                        "; when none does, the line is not met"))
    return found


def faults(
    asked: Iterable[Line], answers: Iterable[Mapping[str, Any]], read: Reader,
    free: Collection[str] | None,
) -> list[str]:
    """Everything that is wrong with a list, so that one repeat can repair it.

    Args:
        asked: The lines the reviewer was sent.
        answers: Its list, already of the right form.
        read: Reads a file of the workspace.
        free: The outcomes that may go without a test when ``why`` says so; None for a page, which
            has no tests.
    """
    given = list(answers)
    count = Counter(str(answer["id"]) for answer in given)
    wanted = [line.id for line in asked]
    missing = [name for name in wanted if not count[name]]
    found: list[str | None] = [f"no answer for {', '.join(missing)}"] if missing else []
    found += [f"{name} is answered {number} times" for name, number in count.items() if number > 1]
    found += [f"{name} was not asked" for name in count if name not in wanted]
    for answer in given:
        if answer["id"] in wanted:
            found += _faults(answer, read, free)
    return [fault for fault in found if fault]


def unmet(record: Mapping[str, Any], answers: Iterable[Mapping[str, Any]]) -> list[str]:
    """Each line that is not met as a finding: place, the whole line, what is missing."""
    text = {line.id: line.text for line in lines(record, ())}
    found = []
    for answer in answers:
        name = answer["id"]
        if answer["met"]:
            continue
        file = name.startswith(UNTOUCHED)
        where = f"{text[name]}:1" if file else str(answer["where"]).strip(_MARKS)
        what = ("declared, but not changed" if file
                else f"{name} of the requirement is not met: \"{text[name]}\"")
        found.append(f"{where} {what}: {str(answer['why']).strip()}".strip())
    return found


def ticked(record: Mapping[str, Any], answers: Iterable[Mapping[str, Any]]) -> list[str]:
    """One short line per answer, for the pull request."""
    text = {line["id"]: line["line"] for line in shown(lines(record, ()))}
    rows = []
    for answer in answers:
        name = answer["id"]
        if name.startswith(UNTOUCHED):
            said = [f"not changed, {str(answer['why']).strip()}"]
        else:
            said = [part for key in ("where", "test") if (part := str(answer[key]).strip(_MARKS))]
        label = text[name].removeprefix("declared, but not changed: ")
        rows.append(f"{name} {label}: {', '.join(said)}")
    return rows


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2027-01-02 [python-coder]: New module. (#DK-900b-1-xix)
# - 2027-01-02 [python-coder]: An outcome that is not met names its place, for the place decides who
#   repairs it. (#DK-900b-1-xix)
# ====================================================================
