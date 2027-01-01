"""
MODULE: kernel.standalone_agent.families.build_checks
GOAL: Check a build specialist's whole proposed batch against the role's boundaries before
    anything is written.
BUSINESS CONTEXT: DK-700a-5-xi. The test-writer proposes only new test files and never
    production code; the python-coder never edits a test and stays inside its targets; neither
    claims an unobserved run or writes into a protected location.
ARCHITECTURE: Called by kernel.standalone_agent.runner.validate_candidate through
    families.build_family. Every role difference is read from the RoleProfile.
    BO-3500e-1: whether a file must parse as Python follows the case's producer.
    BO-3500e-2: web files are not parsed. Every test call of a proposed vitest file carries
    the criterion's covers tag, because the wrong-version runs find a test by it, and has the
    plain form, because vitest counts a file as passed whose tests are skipped.
    BO-3500e-3: a page is prose: it is not parsed and need not name the criterion.
    DK-900b-2-ix: a file that lacks something is refused as incomplete, so its step is asked
    once more; a claimed run and a disallowed test call are not.
    DK-900b-2-xii: so is a coder's answer that names a forbidden or undeclared file; such a
    file of a test writer or a page author is not.
"""

# criterion: BO-3500e-1
# criterion: BO-3500e-2
# criterion: BO-3500e-3
# criterion: DK-900b-2-xii
from __future__ import annotations

import ast
import re
from typing import Any

from kernel.standalone_agent.errors import fail_answer_incomplete, fail_output_rejected
from kernel.standalone_agent.families import profiles
from kernel.standalone_agent.families.admitted import AdmittedRun, Candidate
from kernel.standalone_agent.families.build_case import BuildCase, designed_folders
from kernel.standalone_agent.families.build_paths import (
    is_new_test_file, is_permitted, is_test_path,
)

#: What the Python parser raises on text it cannot (or cannot afford to) read.
PARSE_ERRORS = (SyntaxError, ValueError, RecursionError, MemoryError)
#: Comments, strings and patterns of a web file; what looks like a test call in one is none.
_WEB_TEXTS = re.compile(
    r"""(?P<note>//[^\n]*|/\*.*?\*/)
    |"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`
    |(?:(?<=[(,=:\[!&|?{;])|(?<==>)|(?<=\breturn))\s*
        /(?![/*])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/""", re.DOTALL | re.VERBOSE)
_WEB_TEST_CALL = re.compile(r"(?<![\w$.])(?:it|test)(?:\s*\.\s*\w+)*\s*\(")
#: The import of vitest a proposed test may have: names or types in braces, no test word renamed.
_WEB_IMPORT = re.compile(
    r"""\bimport\s*(?:type\s*)?\{(?![^}]*\b(?:it|test|describe|suite)\s+as\b)[^}]*\}\s*from\s*(["'])vitest\1""")
_WEB_WORD = r"(?<![\w$.])(?:it|test|describe|suite)(?![\w$])"
#: Ways to a test that is skipped, focused, expected to fail, repeated or reached by another name.
_WEB_DETOUR = re.compile(rf"""
    {_WEB_WORD}\s*[!?]?\s*\.\s*[a-z_$]             # it.skip, it?.skip
    |{_WEB_WORD}\s*(?:\?\.)?\s*\[                  # it["skip"]
    |{_WEB_WORD}\s*<(?!/)[^\n=]*>\s*\(             # it<Extra>(
    |[=(\[,:?]\s*{_WEB_WORD}\s*(?:[;,)\]}}\n]|$)   # const check = it
    |\bglobalThis\s*\??\.\s*(?:it|test|describe|suite)(?![\w$])
    |\.\s*(?:it|test|describe|suite)\s*\.\s*(?:skip|only|todo|fails|each|for|runIf)  # any.it.skip
    |\.\s*vitest(?![\w$])""", re.VERBOSE)
#: A variable or parameter that has the name of a test call, which reads like a detour.
_WEB_VARIABLE = re.compile(rf"""
    \b(?:const|let|var)\s+(?P<variable>{_WEB_WORD})
    |(?P<bare>{_WEB_WORD})\s*=>
    |\(\s*(?:[^()]*,\s*)?(?P<parameter>{_WEB_WORD})[^()]*\)\s*(?::[^=;(){{}}]*)?=>
    |\bfunction\b[^()]*\(\s*(?:[^()]*,\s*)?(?P<argument>{_WEB_WORD})[^()]*\)""", re.VERBOSE)
_WEB_SUITE_CALL = re.compile(r"(?<![\w$.])(?:it|test|describe|suite)\s*\(")
#: What follows the bracket of a plain call once strings are blanked: a title, then a function.
_WEB_PLAIN = re.compile(r"\s*,\s*(?:async\b\s*)?(?:\(|function\b|[\w$]+\s*=>)")


def parse_python(text: str) -> ast.Module:
    """Parse source text, accepting a leading byte order mark (raises PARSE_ERRORS)."""
    return ast.parse(text.removeprefix("\ufeff"))


def defines_test(tree: ast.Module) -> bool:
    """True when the module defines a function or method a test runner collects by name.

    pytest and unittest both collect the prefix ``test``, so ``testSoldOut`` counts.
    """
    return any(
        isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name.startswith("test")
        for node in ast.walk(tree))


def _blank(found: re.Match[str]) -> str:
    """The match as spaces, so every other character keeps its place and line."""
    return re.sub(r"[^\n]", " ", found[0])


def _without_notes(text: str) -> str:
    """A web file's text with its comments blanked."""
    return _WEB_TEXTS.sub(lambda found: _blank(found) if found["note"] else found[0], text)


def web_test_calls(text: str) -> list[int]:
    """Return where each it(...) / test(...) call of a web file starts."""
    return [call.start() for call in _WEB_TEST_CALL.finditer(_WEB_TEXTS.sub(_blank, text))]


def _not_plain(text: str) -> str | None:
    """The first line of a web test that may hide a test from the runner and why, or None.

    A text rule: a test in a loop over nothing or behind a false condition is not seen.
    """
    spoken = _WEB_IMPORT.sub(_blank, _without_notes(text))
    code = _WEB_TEXTS.sub(_blank, spoken)
    places = [found.start() for found in _WEB_DETOUR.finditer(code)]
    places += [found.start() for found in re.finditer(r"""(["'`])vitest\1""", spoken)]
    for call in _WEB_SUITE_CALL.finditer(code):
        plain = _WEB_PLAIN.match(code, call.end())
        if plain is None or "${" in spoken[call.end():plain.end()]:
            places.append(call.start())
    if not places:
        return None
    place = min(places)
    why = ("only plain it(...), test(...) and describe(...) calls are allowed, with a fixed text "
           "as title and then the function in place; no .skip, .only, .todo, .fails or .each, no "
           "options object and no other name for them")
    named = next((found for found in _WEB_VARIABLE.finditer(code)
                  if found.start() <= place), None)
    if named is not None and named.lastgroup:
        place = named.start(named.lastgroup)
        why = (f"'{named[named.lastgroup]}' names a variable or parameter, which cannot be told "
               "from the plain test call of that name; rename it")
    return f"line {text.count(chr(10), 0, place) + 1}: {why}"


def _call_end(code: str, start: int) -> int:
    """Where the call that starts at ``start`` is closed, in text without strings and comments."""
    depth = 0
    for bracket in re.finditer(r"[()]", code[start:]):
        depth += 1 if bracket[0] == "(" else -1
        if depth == 0:
            return start + bracket.end()
    return len(code)


def _with_comment_above(text: str, start: int) -> int:
    """Where the ``//`` lines directly above the call at ``start`` begin, or its own line."""
    line = text.rfind("\n", 0, start) + 1
    while line:
        above = text.rfind("\n", 0, line - 1) + 1
        if not text[above:line].lstrip().startswith("//"):
            break
        line = above
    return line


def _untagged_web_test(text: str, ac: str) -> bool:
    """True when a test call has no ``// covers:`` tag of the criterion in or directly above it."""
    code = _WEB_TEXTS.sub(_blank, text)
    noted = _WEB_TEXTS.sub(lambda found: found[0] if found["note"] else _blank(found), text)
    calls = web_test_calls(text)
    starts = [_with_comment_above(text, call) for call in calls]
    ends = [min(_call_end(code, call), following)
            for call, following in zip(calls, [*starts[1:], len(text)], strict=True)]
    tag = re.compile(rf"//\s*covers:(?:\s*[\w-]+\s*,)*\s*{re.escape(ac)}(?![^\s,])")
    return any(tag.search(noted[start:end]) is None
               for start, end in zip(starts, ends, strict=True))


def writes_python(producer: str) -> bool:
    """True when the producer's files, its tests among them, are Python."""
    return ".py" in profiles.PRODUCERS[producer]["suffixes"]


def writes_page(producer: str) -> bool:
    """True when the producer owes a documentation page instead of tested code."""
    return profiles.PRODUCERS[producer]["proof"] == "page"


def _names_criterion(text: str, ac: str) -> bool:
    """True when the text names exactly this criterion id, not a longer one containing it."""
    pattern = rf"(?<![A-Za-z0-9_-]){re.escape(ac)}(?![A-Za-z0-9_]|-[A-Za-z0-9])"
    return re.search(pattern, text) is not None


def _out_of_scope(admitted: AdmittedRun, name: str) -> str | None:
    """Say why a path lies outside this role's write scope; None when it lies inside."""
    case: BuildCase = admitted.detail
    if admitted.profile.writes == "new-tests":
        if name.endswith(".py") is not writes_python(case.producer) or not is_new_test_file(
                name, designed_folders(case.design)):
            return f"Only designed test files may be proposed, not {name}"
        if name not in case.targets and (admitted.workspace / name).exists():
            return f"An existing file outside the targets may not change: {name}"
    elif writes_page(case.producer):
        if name not in case.targets:
            return f"Only the declared page may be written, not {name}"
    elif name not in case.targets or is_test_path(name):
        return f"Only the assigned non-test targets may change, not {name}"
    return None


def _check_paths(admitted: AdmittedRun, names: list[str]) -> None:
    """Check each proposed path as a source file, then as the destination it is published to.

    A coder's refused files are all named at once and carry content_findings, so the step is
    asked once more; nothing of the answer is published.
    """
    case: BuildCase = admitted.detail
    faults = [fault for name in names if (fault := (
        _out_of_scope(admitted, name) if is_permitted(admitted.workspace, name)
        else f"Forbidden proposal path: {name!r}"))]
    if faults:
        if admitted.profile.writes != "targets" or writes_page(case.producer):
            fail_output_rejected(faults[0])
        fail_answer_incomplete(faults[0], "\n".join([
            *faults, f"The only files you may give are: {', '.join(sorted(case.targets))}"]))
    for name in names:
        destination = (admitted.output_target.relative_to(admitted.workspace) / name).as_posix()
        if not is_permitted(admitted.workspace, destination):
            fail_output_rejected(f"Forbidden destination: {destination!r}")


def _web_test_lacks(name: str, text: str, ac: str) -> str | None:
    """Require plain, tagged vitest tests, so that each one runs and is found by the gates.

    Returns what is missing; a call of a form that is not allowed is refused at once.
    """
    fault = _not_plain(text)
    if fault is not None:
        fail_output_rejected(f"Proposal {name}, {fault}")
    if not web_test_calls(text):
        return f"Proposal {name} defines no vitest test"
    if _untagged_web_test(text, ac):
        return f"Proposal {name} has a test without the tag '// covers: {ac}'"
    return None


def _lacks(admitted: AdmittedRun, name: str, text: object) -> str | None:
    """Say what a file lacks: text, the criterion's id or, by the producer, valid code and a test."""
    ac = admitted.detail.ac
    if writes_page(admitted.detail.producer):
        if not isinstance(text, str) or not text.strip():
            return f"Proposal {name} is empty"
        return None
    if not isinstance(text, str) or not _names_criterion(text, ac):
        return f"Proposal {name} is not linked to {ac}"
    new_test = admitted.profile.writes == "new-tests"
    if not writes_python(admitted.detail.producer):
        return _web_test_lacks(name, text, ac) if new_test else None
    try:
        tree = parse_python(text)
    except PARSE_ERRORS as exc:
        return f"Proposal {name} is not valid Python: {type(exc).__name__}"
    return f"Proposal {name} defines no test" if new_test and not defines_test(tree) else None


def check(admitted: AdmittedRun, candidate: Candidate, result_files: list[str]) -> None:
    """Check the whole proposed batch against the role's boundaries before any write.

    Every path is checked before any content, so that the reason of an answer that names a
    forbidden place is that place; all refused or incomplete files are named at once.

    Raises:
        OutputRejectedError: On an unobserved run claim, a manifest that disagrees with the
            files, a path or destination outside the role's scope, or content unlinked to the
            criterion. An answer that only lacks something, or a coder's that names a file out
            of scope, carries content_findings.
    """
    profile, case = admitted.profile, admitted.detail
    payload: dict[str, Any] = dict(candidate.result.output_payload or {})
    evidence = payload.get(profile.evidence_key) or {}
    if evidence.get("available") is not False or evidence.get("report") or evidence.get("summary"):
        fail_output_rejected("No run was observed, so no execution evidence may be claimed")
    if sorted(result_files) != sorted(item.filename for item in candidate.proposals):
        fail_output_rejected("The result and the proposed files disagree")
    _check_paths(admitted, [item.filename for item in candidate.proposals])
    if profile.needs_supplied_tests and sorted(payload.get("consumed_tests", [])) != sorted(
            case.supplied_tests):
        fail_answer_incomplete(
            "consumed_tests must name exactly the supplied tests",
            f"consumed_tests must name exactly the supplied tests: {sorted(case.supplied_tests)}")
    faults = [fault for item in candidate.proposals
              if (fault := _lacks(admitted, item.filename, item.data))]
    if faults:
        fail_answer_incomplete(faults[0], "\n".join(faults))


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 18:00 [python-coder]: New module, split from build_family. Destinations are
#   checked, the criterion id is matched whole, an existing file outside the targets is
#   refused and parser resource errors are refusals. (#DK-700a-5-xi)
# - 2026-12-24 21:00 [python-coder]: A test is any function named test*, as the runners
#   collect it. (#DK-700a-5-xi)
# - 2026-12-29 [python-coder]: The parse rule follows the case's producer. (#BO-3500e-1)
# - 2026-12-30 [python-coder]: The rules of a vitest file; a proposed test is of the producer's
#   language. (#BO-3500e-2)
# - 2026-12-30 [python-coder]: A review found that skipped vitest tests passed every gate: only
#   plain calls are accepted, and a tag counts only in or directly above its test. (#BO-3500e-2)
# - 2026-12-30 [python-coder]: A type import of vitest is allowed; a variable named like a test
#   call is refused by its name. (#BO-3500e-2)
# - 2026-12-30 [python-coder]: The rules of a page proposal. (#BO-3500e-3)
# - 2026-12-31 [python-coder]: What an answer lacks is refused as incomplete, after every path
#   was checked, so the step is asked once more. (#DK-900b-2-ix)
# - 2027-01-01 [python-coder]: A coder's forbidden or undeclared files are all named and asked
#   for once more. (#DK-900b-2-xii)
# ====================================================================
