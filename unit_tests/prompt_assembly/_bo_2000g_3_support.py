"""
MODULE: unit_tests/prompt_assembly/_bo_2000g_3_support.py
COVERS: BO-2000g-3 -- the template lint's enumeration and verdict logic, shared by the lint
    tests (BO-2000g-3, -3-i, -3-ii) and by the real-hook proof (BO-2000g-4).

GOAL: Decide, on every call, which Comments-heading examples the agent and skill templates
    carry and whether each one opens its body with an approved ``feedback-id:`` line. The
    population is derived by walking ``<root>/agents`` and ``<root>/skills`` freshly; this
    module holds no list of files or examples.

READ-ONLY CONTRACT (the sources of every accepted value, no copies):
    * heading pattern -- imported from ``templates/scripts/commit_guardian/check_feedback_id.py``
      by file path (``load_hook_heading_pattern``); the lint adds only the placeholder date
      and time spellings and the agent / status tail.
    * placeholder spellings, the illustration mark and ``(not-a-signoff)`` -- read from
      ``<root>/skills/signoff/SKILL.md``. A section is found by a words-in-its-heading match
      (case-insensitive) and runs to the next heading of the same or a higher level; headings
      and code spans inside fenced blocks are ignored. BO-2000g-1/-2's tests
      (``_bo_2000g_12_support``) find the same sections:
        - heading holds "placeholder": the FIRST inline code span of each bullet / table line
          (other than a concrete ``fb_<year>-`` id) is one accepted spelling; prose code spans
          in the section are not spellings. On the real skill this reads the same list as
          ``_bo_2000g_12_support``'s ``fb_`` filter, and it also reads a spelling without
          ``fb_`` (``<new_id>``) that a copy of the skill adds;
        - heading holds "illustration": the FIRST inline code span is the mark;
        - heading holds "not-a-signoff": the first inline code span, or plain line, that starts
          with ``feedback-id:`` gives the value after that prefix.
      Each must be defined exactly once; a missing or doubled definition is reported in
      ``vocabulary_missing`` and nothing is substituted for it.
    * concrete id shape, failure fallback patterns and the reason ids -- read from
      ``<root>/scripts/feedback/submit_failure_reasons.json``.

MARK PLACEMENT: the mark exempts exactly one heading: the one carrying the token on its own
    line, or the one directly below a line (itself not a heading example) that carries it.

ENTRY POINT: ``lint(root)`` returns ``{examined, exempted, failures, vocabulary_missing,
    exempted_examples}``; ``python -I _bo_2000g_3_support.py <root>`` prints it as JSON.
    ``root`` is a directory holding ``agents/``, ``skills/`` and ``scripts/feedback/`` (the
    real one is ``<repo>/templates``); reported files are relative to ``root``'s parent.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = REPO_ROOT / "templates"
HOOK_PATH = TEMPLATES / "scripts" / "commit_guardian" / "check_feedback_id.py"
SIGNOFF_REL = Path("skills") / "signoff" / "SKILL.md"
REASONS_REL = Path("scripts") / "feedback" / "submit_failure_reasons.json"
ID_PREFIX = "feedback-id:"

_PLACEHOLDER_NEEDLE = "placeholder"
_MARK_NEEDLE = "illustration"
_NOTE_NEEDLE = "not-a-signoff"
_MD_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_CODE_SPAN = re.compile(r"`([^`]+)`")


class LintError(Exception):
    """The lint could not run or ran over nothing (a vacuous pass is a defect)."""


@dataclass
class Vocabulary:
    """Every accepted value, each read from its one source."""

    placeholders: tuple[str, ...] = ()
    mark: str = ""
    note_value: str = ""
    real_id: re.Pattern[str] | None = None
    reasoned: re.Pattern[str] | None = None
    legacy: re.Pattern[str] | None = None
    reasons: tuple[str, ...] = ()
    missing: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Example:
    """One Comments-heading example found in a template file."""

    file: str
    heading_line: int
    heading: str
    body: tuple[str, ...]
    first_body_line: str | None
    kind: str
    exempt: bool


def load_hook_heading_pattern() -> re.Pattern[str]:
    """Return the commit-time check's own ``_HEADING_RE``, loaded from its file path."""
    spec = importlib.util.spec_from_file_location("_bo_2000g_hook_check_feedback_id", HOOK_PATH)
    if spec is None or spec.loader is None:
        message = f"cannot load the commit-time check from {HOOK_PATH}"
        raise LintError(message)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    pattern: re.Pattern[str] = module._HEADING_RE
    return pattern


def heading_pattern() -> re.Pattern[str]:
    """The lint's heading recogniser: the hook's pattern plus placeholder slots and the tail."""
    core = load_hook_heading_pattern().pattern
    if not core.startswith("^"):
        message = f"the hook's heading pattern is not line-anchored: {core!r}"
        raise LintError(message)
    slots = f"(?:{core[1:]}|### YYYY-MM-DD HH:MM — |### <today> <time> — )"
    return re.compile(rf"^(?P<indent>[ \t]*){slots}(?P<agent>\S+) \(status: (?P<status>[^)\n]*)\)")


def _is_fence(line: str) -> bool:
    return line.lstrip().startswith(("```", "~~~"))


def _sections(lines: list[str], needle: str) -> list[list[str]]:
    """Body lines of every Markdown section whose heading text holds ``needle``."""
    found: list[list[str]] = []
    open_levels: list[tuple[int, list[str]]] = []
    in_fence = False
    for line in lines:
        if _is_fence(line):
            in_fence = not in_fence
        match = None if in_fence else _MD_HEADING.match(line)
        if match is not None:
            level = len(match.group(1))
            open_levels = [(lv, body) for lv, body in open_levels if lv < level]
            if needle in match.group(2).lower():
                body: list[str] = []
                found.append(body)
                open_levels.append((level, body))
            continue
        for _, body in open_levels:
            body.append(line)
    return found


def _single(lines: list[str], needle: str, label: str, missing: list[str]) -> list[str] | None:
    sections = _sections(lines, needle)
    if len(sections) != 1:
        state = "is not defined" if not sections else f"is defined {len(sections)} times"
        missing.append(f"signoff skill: {label} {state} (one section whose heading holds {needle!r})")
        return None
    return sections[0]


def _read_signoff_vocabulary(root: Path, vocab: Vocabulary) -> None:
    path = root / SIGNOFF_REL
    if not path.is_file():
        vocab.missing.append(f"signoff skill not found at {path}")
        return
    lines = path.read_text(encoding="utf-8").splitlines()
    _read_placeholders(lines, vocab)
    _read_mark(lines, vocab)
    _read_note_value(lines, vocab)


def _spans(lines: list[str]) -> list[str]:
    """Every inline code span outside fenced blocks."""
    found: list[str] = []
    in_fence = False
    for line in lines:
        if _is_fence(line):
            in_fence = not in_fence
        elif not in_fence:
            found.extend(_CODE_SPAN.findall(line))
    return found


def _list_items(lines: list[str]) -> list[str]:
    """Bullet and table lines outside fenced blocks."""
    items: list[str] = []
    in_fence = False
    for line in lines:
        if _is_fence(line):
            in_fence = not in_fence
        elif not in_fence and line.lstrip().startswith(("-", "*", "|")):
            items.append(line)
    return items


def _read_placeholders(lines: list[str], vocab: Vocabulary) -> None:
    section = _single(lines, _PLACEHOLDER_NEEDLE, "the real-id placeholder list", vocab.missing)
    if section is None:
        return
    firsts = (_spans([item])[:1] for item in _list_items(section))
    vocab.placeholders = tuple(s for first in firsts for s in first if not re.match(r"fb_\d{4}-", s))
    if not vocab.placeholders:
        vocab.missing.append("signoff skill: the real-id placeholder list holds no code span")


def _read_mark(lines: list[str], vocab: Vocabulary) -> None:
    section = _single(lines, _MARK_NEEDLE, "the heading-schema-illustration mark", vocab.missing)
    if section is None:
        return
    spans = _spans(section)
    vocab.mark = spans[0] if spans else ""
    if not vocab.mark:
        vocab.missing.append("signoff skill: the heading-schema-illustration mark holds no code span")


def _read_note_value(lines: list[str], vocab: Vocabulary) -> None:
    section = _single(lines, _NOTE_NEEDLE, "the (not-a-signoff) subsection", vocab.missing)
    if section is None:
        return
    candidates = [*_spans(section), *(ln.strip() for ln in section)]
    found = next((c for c in candidates if c.startswith(ID_PREFIX)), "")
    vocab.note_value = found[len(ID_PREFIX):].strip()
    if not vocab.note_value:
        vocab.missing.append("signoff skill: the (not-a-signoff) subsection holds no `feedback-id: ...` line or code span")


def _read_reasons(root: Path, vocab: Vocabulary) -> None:
    path = root / REASONS_REL
    try:
        data: Any = json.loads(path.read_text(encoding="utf-8"))
        patterns = data["patterns"]
        compiled = {k: re.compile(patterns[k]) for k in ("real_id", "reasoned_marker", "legacy_bare")}
        vocab.reasons = tuple(r["id"] for r in data["reasons"])
    except (OSError, ValueError, KeyError, TypeError, re.error) as exc:
        vocab.missing.append(f"{REASONS_REL.as_posix()} unreadable or missing a pattern ({type(exc).__name__}: {exc})")
        return
    vocab.real_id, vocab.reasoned, vocab.legacy = compiled["real_id"], compiled["reasoned_marker"], compiled["legacy_bare"]


def read_vocabulary(root: Path) -> Vocabulary:
    """Read every accepted value from its source under ``root``; never substitute a built-in."""
    vocab = Vocabulary()
    _read_signoff_vocabulary(Path(root), vocab)
    _read_reasons(Path(root), vocab)
    return vocab


def value_is_approved(vocab: Vocabulary, value: str) -> bool:
    """True when ``value`` is a concrete id, a documented placeholder, the fallback or the note value."""
    if not value:
        return False
    if vocab.real_id is not None and vocab.real_id.fullmatch(value):
        return True
    if value in vocab.placeholders or (vocab.note_value and value == vocab.note_value):
        return True
    if vocab.legacy is not None and vocab.legacy.fullmatch(value):
        return True
    reasoned = vocab.reasoned.fullmatch(value) if vocab.reasoned is not None else None
    return reasoned is not None and reasoned.group(1) in vocab.reasons


def first_line_is_approved(vocab: Vocabulary, first_body_line: str | None) -> bool:
    """The exact rule: the line directly under the heading is ``feedback-id: <approved value>``."""
    if first_body_line is None or not first_body_line.startswith(ID_PREFIX):
        return False
    return value_is_approved(vocab, first_body_line[len(ID_PREFIX):].strip())


def _extent(lines: list[str], index: int, indent: int, heading_re: re.Pattern[str]) -> tuple[str, ...]:
    """Heading's following lines up to a blank line, fence, next heading or a dedent; dedented."""
    body: list[str] = []
    for line in lines[index + 1:]:
        shallow = len(line) - len(line.lstrip()) < indent
        if not line.strip() or _is_fence(line) or heading_re.match(line) or shallow:
            break
        body.append(line[indent:])
    return tuple(body)


def _is_marked(lines: list[str], index: int, mark: str, heading_re: re.Pattern[str]) -> bool:
    if not mark:
        return False
    if mark in lines[index]:
        return True
    return index > 0 and mark in lines[index - 1] and not heading_re.match(lines[index - 1])


def _first_line(lines: list[str], index: int) -> tuple[str | None, str]:
    if index + 1 >= len(lines):
        return None, "absent"
    text = lines[index + 1].strip()
    return (text, "text") if text else (None, "blank")


def scan_text(text: str, rel: str, mark: str) -> list[Example]:
    """Every Comments-heading example in ``text`` (line start after indentation only)."""
    heading_re = heading_pattern()
    lines = text.splitlines()
    found: list[Example] = []
    for index, line in enumerate(lines):
        match = heading_re.match(line)
        if match is None:
            continue
        indent = len(match.group("indent"))
        first, kind = _first_line(lines, index)
        found.append(Example(
            file=rel, heading_line=index + 1, heading=line[indent:],
            body=_extent(lines, index, indent, heading_re), first_body_line=first, kind=kind,
            exempt=_is_marked(lines, index, mark, heading_re),
        ))
    return found


def collect(root: Path) -> tuple[list[Example], Vocabulary]:
    """Walk ``<root>/agents`` and ``<root>/skills`` freshly; fail on a missing tree or zero examples."""
    root = Path(root)
    trees = [root / "agents", root / "skills"]
    for tree in trees:
        if not tree.is_dir():
            message = f"template tree missing: {tree}"
            raise LintError(message)
    vocab = read_vocabulary(root)
    examples: list[Example] = []
    for tree in trees:
        for path in sorted(tree.rglob("*.md")):
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError as exc:
                message = f"{path} is not valid UTF-8: {exc}"
                raise LintError(message) from exc
            examples.extend(scan_text(text, path.relative_to(root.parent).as_posix(), vocab.mark))
    if not examples:
        message = f"no Comments-heading example found under {trees[0]} and {trees[1]}"
        raise LintError(message)
    return examples, vocab


def lint(root: Path) -> dict[str, Any]:
    """Examine every example and report ``examined``, ``exempted`` and every failure in one run."""
    examples, vocab = collect(root)
    failures = [
        {"file": ex.file, "heading_line": ex.heading_line, "first_body_line": ex.first_body_line, "kind": ex.kind}
        for ex in examples if not ex.exempt and not first_line_is_approved(vocab, ex.first_body_line)
    ]
    exempted = [{"file": ex.file, "heading_line": ex.heading_line} for ex in examples if ex.exempt]
    return {
        "examined": len(examples), "exempted": len(exempted), "failures": failures,
        "exempted_examples": exempted, "vocabulary_missing": list(vocab.missing),
    }


def enumerate_examples(root: Path) -> list[dict[str, Any]]:
    """The examined, non-exempt examples as ``{file, heading_line, heading, body}`` (BO-2000g-4's population)."""
    examples, _ = collect(root)
    return [
        {"file": ex.file, "heading_line": ex.heading_line, "heading": ex.heading, "body": list(ex.body)}
        for ex in examples if not ex.exempt
    ]


def format_failure(failure: dict[str, Any]) -> str:
    """One line naming the file, the heading's line number and the text found (or that it is blank)."""
    where = f"{failure['file']}:{failure['heading_line']}"
    if failure["first_body_line"] is None:
        what = "the first body line is blank" if failure.get("kind") == "blank" else "the heading has no body line"
        return f"{where}: {what}; expected a `feedback-id:` line directly under the heading"
    return f"{where}: first body line is {failure['first_body_line']!r}; expected an approved `feedback-id:` line"


def main(argv: list[str]) -> int:
    """Print ``lint(root)`` as JSON; exit 0 whether or not examples fail (the caller reads the report)."""
    if len(argv) != 1:
        print("usage: _bo_2000g_3_support.py <templates-root>", file=sys.stderr)
        return 2
    print(json.dumps(lint(Path(argv[0]))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
