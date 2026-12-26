"""
MODULE: scripts/build_orchestration/_wvr_vitest.py
GOAL: The wrong-version runs for TypeScript (vitest) covering tests: name each ``// covers:``
    tag in a ``.ts`` / ``.tsx`` spec by the title of the ``it(...)`` / ``test(...)`` call it sits
    in, so a test_spec name matches a vitest title, and run the selected titles under vitest with
    a name filter, read the way ``_wvr_pytest`` reads a pytest run.
BUSINESS CONTEXT: TQ-500g-1-xix. Found in the DIAGraph adopter on 2026-12-09: a frontend ticket
    whose requirement declared four vitest tests with ``must_catch`` could never finish. done_proof's
    TypeScript scan names no test (``function`` is ``None``), the runner's tag reader walked
    ``.py`` files only and its scope dropped every non-``.py`` tag, so each declared name came back
    "declared test not found" and the wrong-version gate stopped with ``unfinished``, although
    each test existed under exactly that title with the tag in its body.
ARCHITECTURE: Tag detection is done_proof's own ``_scan_single_ts_file``; this module only adds
    the title. A title is a plain string literal ('...', "...", or `...` without ``${``); any other
    first argument, or a tag outside every call and not in the ``//`` comment block directly above
    one, gets no title, so a declared name is still refused when no test carries it. The run
    reuses the red-baseline launcher ``_fl_vitest_red._launch`` (node_modules and binary checks,
    done_proof's command, launcher and JSON parser) with ``--testNamePattern``, and the same
    missing-name rule for the failure kind (``_fl_vitest_red.message_kind``). A runner that cannot
    judge comes back as status ``crash`` with the launcher's refusal text, so the runner reports
    ``not_run`` rather than any pass. Imports nothing from ``_wvr_pytest`` (which imports this).
"""

from __future__ import annotations

import bisect
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import _wvg_limits as limits
import _wvg_tree as tree
from _fl_vitest_red import _item_path, _launch, message_kind
from _wvg_progress import watching_whole_files
from done_proof import _discover_project_dir, _resolve_pytest_timeout_seconds, _scan_single_ts_file

TS_SUFFIXES = frozenset({".ts", ".tsx"})
_CALL = re.compile(r"(?<![\w$.])(?:it|test)(?:\s*\.\s*(?:only|skip|concurrent|sequential))*\s*\(\s*")
_PLAIN_ESCAPES = {"\\": "\\", "'": "'", '"': '"', "`": "`"}
_REGEX_AFTER = frozenset("(,=:[!&|?{};")
_JS_SPECIAL = re.compile(r"[\\^$.*+?()[\]{}|/]")
_OUTCOMES = {"passed": "PASSED", "failed": "FAILED"}
_LAUNCH_LIMIT_SECONDS = 120  # done_proof's vitest budget, shown on progress lines


def is_ts_file(path: Path) -> bool:
    """True for a ``.ts`` / ``.tsx`` file."""
    return Path(path).suffix in TS_SUFFIXES


def _string_end(text: str, start: int) -> int:
    """Index just past the string literal opening at *start* (``len(text)`` when unclosed)."""
    quote, i = text[start], start + 1
    while i < len(text):
        if text[i] == "\\":
            i += 2
            continue
        if text[i] == quote:
            return i + 1
        i += 1
    return len(text)


def _literal(text: str, start: int) -> str | None:
    """The value of the plain string literal at *start*, or ``None`` when it is not one."""
    if start >= len(text) or text[start] not in "'\"`":
        return None
    quote, i, out = text[start], start + 1, []
    while i < len(text) and text[i] != quote:
        if text[i] == "\\":
            if text[i + 1:i + 2] not in _PLAIN_ESCAPES:
                return None
            out.append(_PLAIN_ESCAPES[text[i + 1]])
            i += 2
            continue
        if (quote == "`" and text.startswith("${", i)) or (text[i] == "\n" and quote != "`"):
            return None
        out.append(text[i])
        i += 1
    return "".join(out) if i < len(text) else None


def _starts_regex(text: str, i: int) -> bool:
    """True when the ``/`` at *i* opens a regex literal (it follows an operator or opening bracket)."""
    before = text[:i].rstrip()
    return not before or before[-1] in _REGEX_AFTER


def _skip(text: str, i: int) -> int | None:
    """Index past a string, comment or regex literal at *i*; ``None`` when none starts there."""
    if text[i] in "'\"`":
        return _string_end(text, i)
    if text.startswith("//", i):
        end = text.find("\n", i)
        return len(text) if end < 0 else end
    if text.startswith("/*", i):
        end = text.find("*/", i + 2)
        return len(text) if end < 0 else end + 2
    if text[i] == "/" and _starts_regex(text, i):
        return _string_end(text, i)
    return None


def _close_paren(text: str, open_pos: int) -> int | None:
    """Index of the ``)`` matching the ``(`` at *open_pos*, skipping strings, comments and regexes."""
    depth, i = 0, open_pos
    while i < len(text):
        skipped = _skip(text, i)
        if skipped is not None:
            i = skipped
            continue
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return None


def _calls(text: str) -> list[tuple[str, int, int]]:
    """``(title, first line, last line)`` of every ``it`` / ``test`` call whose title is a plain literal."""
    starts = [0] + [m.end() for m in re.finditer("\n", text)]
    found: list[tuple[str, int, int]] = []
    for match in _CALL.finditer(text):
        title = _literal(text, match.end())
        close = _close_paren(text, text.rfind("(", match.start(), match.end()))
        if title is not None and close is not None:
            found.append((title, bisect.bisect_right(starts, match.start()), bisect.bisect_right(starts, close)))
    return found


def titles_by_line(text: str) -> dict[int, str]:
    """Map each 1-indexed line inside a test call, or in the ``//`` block directly above it, to its title.

    A line inside a call nested in another takes the inner call's title.
    """
    lines = text.split("\n")  # the same line numbering as done_proof's readlines() and _calls
    mapping: dict[int, str] = {}
    for title, first, last in _calls(text):
        above = first - 1
        while above >= 1 and lines[above - 1].lstrip().startswith("//"):
            mapping[above] = title
            above -= 1
        mapping.update(dict.fromkeys(range(first, last + 1), title))
    return mapping


def title_chains(file: Path, title: str) -> list[tuple[str, ...]]:
    """One ``(title,)`` chain per test call in *file* titled *title* (the runner needs exactly one).

    Raises:
        OSError, UnicodeDecodeError: When the file cannot be read.
    """
    return [(title,) for t, _first, _last in _calls(Path(file).read_text(encoding="utf-8")) if t == title]


def ts_covers_tags(ts_file: Path) -> list[dict]:
    """done_proof's covers tags of *ts_file*, each with ``function`` set to its test's title (or ``None``)."""
    tags = _scan_single_ts_file(ts_file)
    if not tags:
        return []
    try:
        mapping = titles_by_line(ts_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        mapping = {}  # done_proof read it a moment ago; a vanished file names no test
    return [{**tag, "function": mapping.get(int(tag["location"].rsplit(":", 1)[1]))} for tag in tags]


class VitestNode(Protocol):
    """What the run needs of a selected test (``_wvr_pytest.NodeSpec`` satisfies it)."""

    @property
    def file(self) -> Path:
        """The test file."""

    @property
    def chain(self) -> tuple[str, ...]:
        """The selector chain; its last item is the vitest title."""

    @property
    def identity(self) -> str:
        """The key the reading is filed under (absolute POSIX file plus ``::`` chain)."""


@dataclass
class VitestReading:
    """The reading of the vitest runs, keyed like a pytest reading (``status`` ``ran`` or ``crash``)."""

    status: str = "ran"
    detail: str = ""
    outcome: dict[str, str] = field(default_factory=dict)
    kind: dict[str, str] = field(default_factory=dict)
    collection_failed: set[str] = field(default_factory=set)


def name_pattern(titles: list[str]) -> str:
    """The ``--testNamePattern`` selecting exactly tests whose full name ends with one of *titles*."""
    return "(?:" + "|".join(_JS_SPECIAL.sub(r"\\\g<0>", t) for t in dict.fromkeys(titles)) + ")$"


def _read(item: dict, node: VitestNode, reading: VitestReading) -> None:
    """Record *node*'s outcome (and failure kind) from its file's vitest item."""
    title, file = node.chain[-1], Path(node.file).resolve()
    hits = [a for a in item.get("assertionResults") or [] if isinstance(a, dict) and a.get("title") == title]
    if not hits:
        if str(item.get("status", "")).lower() == "failed":
            reading.collection_failed.add(file.as_posix())  # the file failed with no test of that title: did not load
        return
    outcomes = [_OUTCOMES.get(str(a.get("status", "")).lower(), "SKIPPED") for a in hits]
    outcome = "FAILED" if "FAILED" in outcomes else outcomes[0]
    reading.outcome[node.identity] = outcome
    kind = message_kind([str(m) for a in hits for m in a.get("failureMessages") or []])
    if outcome == "FAILED" and kind is not None:
        reading.kind[node.identity] = kind


def _spent(limit: float | None) -> bool:
    """True when the gate has no time left for a run; the place is then recorded."""
    if limit is None or limit > 0:
        return False
    limits.note_cut()
    return True


def _start_without_gate(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess:
    """Start a test run through the guard, without the gate's deadline and state variables."""
    env = {k: v for k, v in os.environ.items() if k not in limits.GATE_ENV}
    return tree.run(cmd, env=env, **kwargs)


def run_vitest_selected(nodes: list[VitestNode]) -> VitestReading:
    """Run vitest once per project directory over *nodes*' files, filtered to their titles.

    Returns:
        The :class:`VitestReading`; status ``crash`` (with the launcher's refusal) when any project's
        vitest could not judge, so nothing is read as a pass.
    """
    groups: dict[Path, list[VitestNode]] = {}
    for node in nodes:
        groups.setdefault(_discover_project_dir([Path(node.file).resolve()]).resolve(), []).append(node)
    reading = VitestReading()
    for project, group in groups.items():
        files = list(dict.fromkeys(Path(n.file).resolve() for n in group))
        names = [f.relative_to(project).as_posix() if f.is_relative_to(project) else f.as_posix() for f in files]
        # Without a gate deadline the launcher's own limit stays.
        limit = None if limits.remaining() is None else limits.run_budget(_resolve_pytest_timeout_seconds(files))
        if _spent(limit):
            return VitestReading("timeout", "not started: the gate's overall time limit was reached")
        with watching_whole_files(names, limit or _LAUNCH_LIMIT_SECONDS):
            data, refusal = _launch(project, files, name_pattern([n.chain[-1] for n in group]),
                                    limit=limit, start=_start_without_gate)
        if data is None:
            limits.note_cut()
            return VitestReading("crash", refusal or f"vitest returned no report for {project}")
        items = {str(Path(_item_path(i)).resolve()): i for i in data.get("testResults") or [] if _item_path(i)}
        for node in group:
            item = items.get(str(Path(node.file).resolve()))
            if item is not None:
                _read(item, node, reading)
    return reading


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-09 [python-coder/TQ-500g-1-xix]: New module. TypeScript covers
#   tags are named by their it()/test() title so declared test_spec names
#   match vitest tests; the selected titles run under vitest with
#   --testNamePattern through the red-baseline launcher.
# - 2026-12-24 07:00 [python-coder]: vitest runs name their files and get heartbeats; no per-test time is invented. (#fast-lane/TQ-500g-1-xxv)
# - 2026-12-25 23:44 [python-coder]: A vitest run gets the gate's per-run limit and is started through the guard. (#fast-lane/TQ-500g-1-xxiv)
# ====================================================================
