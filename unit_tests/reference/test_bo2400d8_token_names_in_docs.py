"""
MODULE: unit_tests/reference/test_bo2400d8_token_names_in_docs.py
GOAL: BO-2400d-8 - the three telemetry docs pages name the token counts as the shipped code does,
    and the old names appear only where the reference explains older entries.
BUSINESS CONTEXT: The expected names are not typed here: they are the token keys of the entry
    emit_agent_telemetry writes and of the report build_lane_comparison_report returns. Only the old
    names are literals, because no current output carries them any more.
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
REFERENCE = "docs/reference/build-telemetry.md"
HOW_TO = "docs/how-to/compare-build-lanes.md"
COMPONENT = "docs/architecture/components/agent-telemetry.md"
PAGES = (REFERENCE, HOW_TO, COMPONENT)

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_ROW = re.compile(r"^\|\s*`([a-z_]+)`\s*\|")
_QUOTED_KEY = re.compile(r"\"([a-z_]+)\"\s*:")
_FENCE = re.compile(r"^```(\w*)[^\n]*\n(.*?)^```", re.M | re.S)
_SUM = re.compile(r"\(([a-z_]+(?: \+ [a-z_]+)+)")
_REPORT_TOTAL = re.compile(r"\btotal_[a-z_]*tokens[a-z_]*")
_OLD_NAME = re.compile(r"\btokens_(?:in|out)\b")
_OLD_TOTAL = re.compile(r"\btotal_tokens_(?:in|out)\b")


def _read(page: str) -> str:
    return (_REPO_ROOT / page).read_text(encoding="utf-8")


def _load(name: str):
    path = _REPO_ROOT / "scripts" / "agent-health" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"_bo2400d8_{name}", path)
    assert spec is not None and spec.loader is not None, f"cannot load {path}"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _sections(text: str) -> list[tuple[str, str]]:
    """(heading, body) per heading of any level; '#' lines inside code fences are not headings."""
    sections: list[tuple[str, list[str]]] = [("", [])]
    fenced = False
    for line in text.splitlines():
        if line.startswith("```"):
            fenced = not fenced
        heading = None if fenced else _HEADING.match(line)
        if heading:
            sections.append((heading.group(2), []))
        else:
            sections[-1][1].append(line)
    return [(title, "\n".join(body)) for title, body in sections]


def _section(text: str, title_part: str) -> str:
    found = [body for title, body in _sections(text) if title_part in title]
    assert len(found) == 1, f"expected one heading containing {title_part!r}, found {len(found)}"
    return found[0]


def _table_names(body: str) -> list[str]:
    return [m.group(1) for line in body.splitlines() if (m := _ROW.match(line))]


def _real_names(tmp_path: Path) -> tuple[set[str], set[str]]:
    """(token keys of the written entry, token total keys of the report) from the real code."""
    sink = tmp_path / "telemetry.jsonl"
    _load("agent_telemetry").emit_agent_telemetry(
        {"lane": "fast", "agent": "python-coder", "duration_ms": 1200,
         "input_tokens": 500, "output_tokens": 300, "cache_read_tokens": 100},
        sink_path=sink,
    )
    written = {key for key in json.loads(sink.read_text(encoding="utf-8")) if "tokens" in key}
    report = _load("generate_health_report").build_lane_comparison_report(sink)
    totals = {key for key in report["fast"] if _REPORT_TOTAL.fullmatch(key)}
    return written, totals


def _mismatch(label: str, found: set[str], expected: set[str]) -> list[str]:
    """One problem naming the page or field when the documented names differ, otherwise none."""
    if found == expected:
        return []
    return [f"{label}: documents {sorted(found)}, the code gives {sorted(expected)}"]


def _tokens(names) -> set[str]:
    return {name for name in names if "tokens" in name}


def _totals_in(names) -> set[str]:
    return {name for name in names if _REPORT_TOTAL.fullmatch(name)}


def _table_problems(
    reference: str, how_to: str, component: str, written: set[str], totals: set[str]
) -> list[str]:
    problems: list[str] = []
    for label, text, title in (
        ("reference record table", reference, "Record fields"),
        ("how-to record table", how_to, "Option B"),
        ("component record table", component, "JSONL Record Schema"),
    ):
        problems += _mismatch(label, _tokens(_table_names(_section(text, title))), written)

    for label, text, title in (
        ("reference aggregate table", reference, "Aggregate output fields"),
        ("how-to totals table", how_to, "token volumes"),
    ):
        problems += _mismatch(label, _totals_in(_table_names(_section(text, title))), totals)
    return problems


def _example_problems(
    texts: tuple[str, str, str], written: set[str], totals: set[str]
) -> tuple[list[str], int, int]:
    """(problems, record examples seen, report examples seen) over the code blocks of all pages."""
    problems: list[str] = []
    record_examples = report_examples = 0
    for page, text in zip(PAGES, texts):
        for _language, block in _FENCE.findall(text):
            keys = _tokens(_QUOTED_KEY.findall(block))
            if not keys:
                continue
            if "\"total_duration_ms\"" in block:
                report_examples += 1
                problems += _mismatch(f"{page} report example", _totals_in(keys), totals)
            else:
                record_examples += 1
                problems += _mismatch(f"{page} record example {record_examples}", keys, written)
        for name in sorted(set(_REPORT_TOTAL.findall(text)) - totals):
            problems.append(f"{page}: names report field {name}, which the report does not return")
    return problems, record_examples, report_examples


def _parameter_row_problems(reference: str, written: set[str]) -> list[str]:
    parameter = [line for line in reference.splitlines() if line.startswith("| `record` |")]
    assert len(parameter) == 1, parameter
    documented = _tokens(re.findall(r"`([a-z_]+)`", parameter[0]))
    return _mismatch("reference emitter parameter row", documented, written)


def _formula_problems(reference: str, how_to: str, written: set[str]) -> list[str]:
    problems: list[str] = []
    for label, text in (("reference formula", reference), ("how-to cost formula", how_to)):
        formulas = [set(m.split(" + ")) for m in _SUM.findall(text) if "tokens" in m]
        assert formulas, f"{label}: no token sum formula found"
        for formula in formulas:
            problems += _mismatch(label, formula, written)
    return problems


def test_field_tables_examples_and_formulas_use_the_new_names(tmp_path):
    # covers: BO-2400d-8
    # angle: criterion
    """Wrong versions caught: a table row, JSON or call example, report example or cost formula that
    keeps an old name, misspells a name or drops a token count."""
    written, totals = _real_names(tmp_path)
    assert len(written) == 3 and len(totals) == 3, (written, totals)
    reference, how_to, component = (_read(page) for page in PAGES)

    problems = _table_problems(reference, how_to, component, written, totals)

    found, record_examples, report_examples = _example_problems(
        (reference, how_to, component), written, totals)
    problems += found
    assert record_examples >= 3 and report_examples >= 2, (record_examples, report_examples)

    problems += _parameter_row_problems(reference, written)
    problems += _formula_problems(reference, how_to, written)

    assert not problems, "\n".join(problems)


def _old_name_holders() -> tuple[list[tuple[str, str, str]], list[str]]:
    """((page, title, body) of each section naming an old name, old report totals left anywhere)."""
    holders: list[tuple[str, str, str]] = []
    leftover_totals: list[str] = []
    for page in PAGES:
        text = _read(page)
        leftover_totals += [f"{page}: {name}" for name in sorted(set(_OLD_TOTAL.findall(text)))]
        holders += [(page, title, body) for title, body in _sections(text)
                    if _OLD_NAME.search(f"{title}\n{body}")]
    return holders, leftover_totals


def _plain(text: str) -> str:
    """Lower-case text on one line, without code and emphasis marks."""
    return " ".join(re.sub(r"[`*]", "", text).split()).lower()


def _says_older_entries_count(sentence: str) -> bool:
    return bool(
        re.search(r"\b(old|older|earlier)\b", sentence) and re.search(r"\bcount(ed|s)\b", sentence)
        and not re.search(r"\b(twice|not counted|never counted)\b", sentence))


def _says_nothing_counts_twice(sentence: str) -> bool:
    return bool(
        re.search(r"\b(no|not|never|only once|exactly once)\b", sentence)
        and re.search(r"\b(twice|double[- ]count\w*|once)\b", sentence))


def _says_new_name_wins(passage: str) -> bool:
    return bool(
        re.search(r"\bentry\b[^.]*\bboth\b|\bboth\b[^.]*\bentry\b", passage)
        and re.search(r"\b(new (name|one)|input_tokens)\b", passage)
        and re.search(r"\b(wins?|precedence|priority|preferred|overrides?|is used|is counted)\b",
                      passage))


def _unstated_claims(prose: str, body: str) -> list[str]:
    """The claims about older entries that the explaining section does not make."""
    sentences = re.split(r"(?<=[.!?:;])\s+", prose)
    claims = {
        "older entries are still counted": _says_older_entries_count,
        "no entry is counted twice": _says_nothing_counts_twice,
    }
    unstated = [claim for claim, holds in claims.items() if not any(map(holds, sentences))]
    # A rule for stored entries: a sentence about what a caller passes does not satisfy it.
    passages = [_plain(p) for p in re.split(r"\n\s*\n|\n(?=\s*[-*] )", body)]
    if not any(map(_says_new_name_wins, passages)):
        unstated.append("the new name wins when an entry holds both")
    return unstated


def test_old_names_appear_only_in_the_one_older_entries_section(tmp_path):
    # covers: BO-2400d-8
    # angle: criterion
    """Wrong versions caught: an old name left elsewhere on any page; no explaining section; a section
    that omits that older entries count, that the new name wins, or that nothing counts twice."""
    written, _totals = _real_names(tmp_path)
    holders, leftover_totals = _old_name_holders()

    where = [f"{page} :: {title or '(before the first heading)'}" for page, title, _ in holders]
    one_section = len(holders) == 1 and holders[0][0] == REFERENCE
    assert one_section and not leftover_totals, (
        f"tokens_in / tokens_out must be in exactly one section of {REFERENCE}; found in: {where}\n"
        f"old report field names (allowed nowhere): {leftover_totals}")

    _page, title, body = holders[0]
    prose = _plain(f"{title}. {body}")
    assert set(_OLD_NAME.findall(prose)) == {"tokens_in", "tokens_out"}, prose
    missing = [name for name in sorted(written - {"cache_read_tokens"}) if name not in prose]
    assert not missing, f"the older-entries section does not name {missing}"

    unstated = _unstated_claims(prose, body)
    assert not unstated, f"the older-entries section does not state: {unstated}"
