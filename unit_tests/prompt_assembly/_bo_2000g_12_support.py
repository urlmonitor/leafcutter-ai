"""Shared readers for the BO-2000g-1 and BO-2000g-2 tests (Comments-entry examples in prompt templates).

Nothing here is a test. The conventions the tests rely on, so that the template edit and the tests agree:

* An EXAMPLE is a ``### <date> <time> — <agent> (status: <tag>)`` line, inside or outside a fence, plus the body lines
  directly below it. The body ends at the first blank line, fence line, further ``###`` line, or line indented less
  than the heading. Examples are located by agent name plus an anchor text in the body, never by line number.
* The signoff skill's placeholder list lives in ONE subsection whose heading contains ``placeholder``; every
  spelling is an inline code span containing ``fb_`` in that subsection.
* The heading-schema-illustration mark is defined in ONE subsection whose heading contains ``illustration``; the mark
  is the FIRST inline code span of that subsection.
* The not-a-signoff value is defined in ONE subsection whose heading contains ``not-a-signoff``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = REPO_ROOT / "templates"
SIGNOFF_SKILL = "skills/signoff/SKILL.md"
VOCABULARY = TEMPLATES / "scripts" / "feedback" / "submit_failure_reasons.json"
NOT_A_SIGNOFF_LINE = "feedback-id: (not-a-signoff)"

_HEADING = re.compile(
    r"^(?P<indent> *)### (?P<date>YYYY-MM-DD HH:MM|<today> <time>|\d{4}-\d{2}-\d{2} \d{2}:\d{2}) — "
    r"(?P<agent>[\w<>-]+) \(status: (?P<status>[^)]*)\)")
_MD_HEADING = re.compile(r"^(#{2,6}) +(.*?)\s*$")
_SPAN = re.compile(r"`([^`\n]+)`")


def template_lines(rel: str) -> list[str]:
    return (TEMPLATES / rel).read_text(encoding="utf-8").splitlines()


@dataclass(frozen=True)
class Example:
    file: str
    line: int
    heading: str
    agent: str
    status: str
    body: tuple[str, ...]  # dedented by the heading's indentation, relative indentation kept

    @property
    def first(self) -> str | None:
        return self.body[0].strip() if self.body else None

    def feedback_lines(self) -> list[str]:
        return [b.strip() for b in self.body if b.strip().startswith("feedback-id:")]


def examples_in(lines: list[str], file: str = "?") -> list[Example]:
    found = []
    for i, line in enumerate(lines):
        m = _HEADING.match(line)
        if not m:
            continue
        indent = len(m["indent"])
        body: list[str] = []
        for nxt in lines[i + 1:]:
            stripped = nxt.strip()
            if not stripped or stripped.startswith("```") or nxt.lstrip().startswith("### "):
                break
            if len(nxt) - len(nxt.lstrip()) < indent:
                break
            body.append(nxt[indent:])
        found.append(Example(file, i + 1, line.strip(), m["agent"], m["status"], tuple(body)))
    return found


def locate(lines: list[str], agent: str, anchor: str, occurrence: int = 0, file: str = "?") -> Example:
    """The ``occurrence``-th example by ``agent`` whose body contains ``anchor``; fails loudly when absent."""
    hits = [e for e in examples_in(lines, file) if e.agent == agent and any(anchor in b for b in e.body)]
    assert len(hits) > occurrence, f"{file}: no example #{occurrence} for agent {agent!r} with body text {anchor!r}"
    return hits[occurrence]


def outside_fences(lines: list[str]) -> list[str]:
    kept, inside = [], False
    for line in lines:
        if line.strip().startswith("```"):
            inside = not inside
        elif not inside:
            kept.append(line)
    return kept


def subsections(lines: list[str], needle: str) -> list[list[str]]:
    """Every non-fenced markdown subsection (heading line included) whose title contains ``needle`` (any case)."""
    heads, inside = [], False
    for i, line in enumerate(lines):
        if line.strip().startswith("```"):
            inside = not inside
        m = None if inside else _MD_HEADING.match(line)
        if m:
            heads.append((i, len(m[1]), m[2]))
    out = []
    for n, (i, level, title) in enumerate(heads):
        if needle.lower() not in title.lower():
            continue
        end = next((j for j, lv, _ in heads[n + 1:] if lv <= level), len(lines))
        out.append(lines[i:end])
    return out


def only_subsection(lines: list[str], needle: str, what: str) -> list[str]:
    found = subsections(lines, needle)
    assert len(found) == 1, f"{what}: expected exactly one subsection titled with {needle!r}, found {len(found)}"
    return found[0]


def code_spans(lines: list[str]) -> list[str]:
    return [s for line in outside_fences(lines) for s in _SPAN.findall(line)]


def placeholder_spellings(skill_lines: list[str]) -> list[str]:
    section = only_subsection(skill_lines, "placeholder", "signoff skill placeholder list")
    spans = [s for s in code_spans(section[1:]) if "fb_" in s and not re.match(r"^fb_\d{4}-", s)]
    assert spans, "the signoff skill's placeholder subsection holds no real-id placeholder code spans"
    return spans


def illustration_mark(skill_lines: list[str]) -> str:
    section = only_subsection(skill_lines, "illustration", "signoff skill heading-schema-illustration mark")
    spans = code_spans(section[1:])
    assert spans, "the signoff skill's illustration subsection defines no mark (no inline code span)"
    return spans[0]


def vocabulary() -> dict:
    return json.loads(VOCABULARY.read_text(encoding="utf-8"))


def fallback_forms() -> list[str]:
    """The failure-fallback values as the skill and vocabulary document them (not hard-coded)."""
    vocab = vocabulary()
    marker = vocab["marker_form"].removeprefix("feedback-id: ")
    return [marker, "(submit-failed)"]


def classify_value(value: str, placeholders: list[str]) -> str:
    """'placeholder' | 'fallback' | 'invalid' for a feedback-id value."""
    vocab = vocabulary()
    if value in placeholders:
        return "placeholder"
    patterns = (vocab["patterns"]["reasoned_marker"], vocab["patterns"]["legacy_bare"])
    if value in fallback_forms() or any(re.match(p, value) for p in patterns):
        return "fallback"
    return "invalid"


def sentences(lines: list[str]) -> list[str]:
    text = " ".join(s.strip() for s in lines if s.strip())
    return [s for s in re.split(r"(?<=[.!?])\s+", text) if s]


_NEGATION = re.compile(r"\b(never|not|must not|do not|don't)\b", re.I)


def says_written_without_submission(sentence: str) -> bool:
    low = sentence.lower()
    return "without" in low and ("submit_feedback" in low or "feedback submission" in low
                                 or "submission step" in low) and bool(re.search(r"call|run|invok", low))


def says_never_an_id_on_own_signoff(sentence: str) -> bool:
    low = sentence.lower()
    return bool(_NEGATION.search(sentence)) and "own phase" in low and bool(re.search(r"\bid\b", low))


def says_never_replaces_fallback(sentence: str) -> bool:
    low = sentence.lower()
    return bool(_NEGATION.search(sentence)) and "fallback" in low and "fail" in low


def agent_skill_files() -> list[Path]:
    """Every .md under templates/agents and templates/skills at any depth, sorted."""
    return sorted(p for d in ("agents", "skills") for p in (TEMPLATES / d).rglob("*.md"))


def _output_root(layout: Path) -> Path:
    for cand in (layout / ".claude" / "skills_config.json", layout / "config" / "skills_config.default.json"):
        if cand.is_file():
            name = json.loads(cand.read_text(encoding="utf-8")).get("output_root")
            if name:
                return layout / name
    return layout / ".leafcutter"


def deployed_skill_files(layout: Path, skill: str) -> list[Path]:
    """The deployed ``<skill>/SKILL.md`` copies under the layout's declared output root."""
    return sorted(_output_root(layout).rglob(f"skills/{skill}/SKILL.md"))


def deployed_agent_files(layout: Path, agent: str) -> list[Path]:
    """The compiled ``<agent>.md`` prompts in every platform's agents directory under the output root."""
    return sorted(d / f"{agent}.md" for d in _output_root(layout).rglob("agents") if (d / f"{agent}.md").is_file())
