"""
MODULE: unit_tests/prompt_assembly/_bo_2000g_4_cases.py
COVERS: BO-2000g-4 -- builds the per-example proof cases from BO-2000g-3's enumeration and runs
    them through the scratch-repository harness. Holds no tests.

GOAL: One case per example the lint examines and does not exempt. The population comes from
    ``_bo_2000g_3_support.enumerate_examples`` in the same run; this module holds no list and no
    count of its own. Only placeholders are filled: the heading's date and time (the current local
    time), an agent-name slot (taken from the template's own name, or for a skill the first agent
    template that mentions it), and a documented real-id placeholder (filled from a real run of the
    deployed submit_feedback.py, or the fallback built from that run's own output by signoff
    section 2a step 4). A concrete id and ``feedback-id: (not-a-signoff)`` are committed exactly as
    written. For every case the same entry without its feedback-id line is committed first and must be
    refused, so a heading the hook does not recognise fails by name rather than passing vacuously.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import _bo_2000g_3_support as lint_mod
from _bo_2000g_4_support import ScratchRepo, Submission, Submitter, hook_passed

_AGENT_SLOT = re.compile(r"^### .+? — (?P<agent>\S+) \(status:")
_HEAD_TAIL = re.compile(r"^### .+? — \S+ (\(status:)")
_SIDECAR = re.compile(r"^sidecar:(\S+)")
_FAILURE_LINE = "submit-failed:"
CATEGORY = "complete"


@dataclass
class Case:
    """One example, filled, with its negative twin and the record of where its id came from."""

    file: str
    heading_line: int
    heading: str
    entry: list[str]
    negative_entry: list[str]
    id_source: dict[str, Any]
    blocker: str | None = None


@dataclass
class Record:
    """What happened to one case: the refused twin and the real commit."""

    case: Case
    negative: dict[str, Any]
    positive: dict[str, Any]
    stanza: dict[str, Any] = field(default_factory=dict)

    @property
    def refused(self) -> bool:
        """The twin without its id line was refused, naming the heading, with HEAD unchanged."""
        neg = self.negative
        return self.case.blocker is None and (not neg["committed"] and neg["exit_code"] != 0 and self.case.heading in neg["hook_output"]
                and neg["head_before"] == neg["head_after"])

    @property
    def proven(self) -> bool:
        """The real commit landed and pre-commit's own output shows the hook ran and Passed."""
        return (self.case.blocker is None and bool(self.positive["committed"])
                and hook_passed(self.positive["hook_output"], self.stanza))


@dataclass
class Proof:
    """The whole run: one record per example, the repository and the time it took."""

    records: list[Record]
    repo: ScratchRepo
    seconds: float
    submissions: list[Submission]
    vocabulary_missing: list[str]

    @property
    def proven_count(self) -> int:
        """Number of examples whose real commit passed the real hook."""
        return sum(1 for r in self.records if r.proven)

    def problems(self) -> list[str]:
        """One line per example that was not proven or whose negative twin was not refused."""
        found = [f"vocabulary: {m}" for m in self.vocabulary_missing]
        for rec in self.records:
            where = f"{rec.case.file}:{rec.case.heading_line}"
            if rec.case.blocker is not None:
                found.append(f"{where}: not provable: {rec.case.blocker}")
                continue
            if not rec.refused:
                found.append(f"{where}: the entry without its feedback-id line was NOT refused naming the heading "
                             f"(exit {rec.negative['exit_code']}): {rec.negative['hook_output'].strip()[:200]!r}")
            if not rec.proven:
                found.append(f"{where}: the example as the template gives it was refused or never passed the hook "
                             f"(exit {rec.positive['exit_code']}): {rec.positive['hook_output'].strip()[:300]!r}")
        return found


def stamp_now() -> str:
    """The current local date and time in the commit check's heading format."""
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def resolve_agent(templates_root: Path, file: str, slot: str) -> str | None:
    """The heading's agent name; for a ``<...>`` slot, the template's own name or an agent that loads the skill.

    None when the slot is a placeholder and no agent template mentions the skill: the case cannot be proven.
    """
    if not re.fullmatch(r"<[^>]*>", slot):
        return slot
    parts = Path(file).parts
    if parts[1] == "agents":
        return Path(file).stem
    skill = parts[2]
    for path in sorted((templates_root / "agents").glob("*.md")):
        if not path.name.startswith("_") and skill in path.read_text(encoding="utf-8"):
            return path.stem
    return None


def fill_heading(heading: str, stamp: str, agent: str) -> str:
    """The heading with its date / time slot and agent slot filled; the status tag is kept as written."""
    return _HEAD_TAIL.sub(lambda m: f"### {stamp} — {agent} {m.group(1)}", heading, count=1)


def capture_value(sub: Submission) -> tuple[str, str]:
    """The value to commit for one run, by signoff section 2a step 4's precedence: ``(value, kind)``."""
    stdout = sub.stdout.strip()
    if sub.returncode == 0 and stdout:
        return stdout, "run_output"
    lines = sub.stderr.splitlines()
    for line in lines:
        found = _SIDECAR.match(line)
        if found and Path(found.group(1)).is_file() and Path(found.group(1)).read_text(encoding="utf-8").strip():
            return Path(found.group(1)).read_text(encoding="utf-8").strip(), "run_output"
    for line in lines:
        if line.startswith(_FAILURE_LINE):
            return f"({line.strip()})", "fallback"
    if any(ln.startswith(("sidecar:", "[submit_feedback] sink:")) for ln in lines):
        return f"(submit-failed:written-uncited:{CATEGORY})", "fallback"
    return f"(submit-failed:facility-unavailable:{CATEGORY})", "fallback"


def _fill_id(body: list[str], vocab: lint_mod.Vocabulary, agent: str, submitter: Submitter, runs: list[Submission]) -> tuple[list[str], dict[str, Any]]:
    first = body[0] if body else ""
    value = first[len(lint_mod.ID_PREFIX):].strip() if first.startswith(lint_mod.ID_PREFIX) else None
    if value is None or value not in vocab.placeholders:
        return list(body), {"kind": "template", "value": value, "run": None}
    sub = submitter.submit(agent)
    runs.append(sub)
    committed, kind = capture_value(sub)
    return [f"{lint_mod.ID_PREFIX} {committed}", *body[1:]], {"kind": kind, "value": committed, "run": sub}


def build_cases(templates_root: Path, submitter: Submitter, runs: list[Submission]) -> tuple[list[Case], list[str]]:
    """One case per examined, non-exempt example of ``templates_root``; also the vocabulary problems found."""
    examples = lint_mod.enumerate_examples(templates_root)
    vocab = lint_mod.read_vocabulary(templates_root)
    stamp = stamp_now()
    cases = []
    for ex in examples:
        slot = _AGENT_SLOT.match(ex["heading"])
        agent = resolve_agent(templates_root, ex["file"], slot.group("agent") if slot else "")
        if agent is None:
            note = f"no agent template mentions the skill that holds {ex['file']}, so its agent-name slot cannot be filled"
            cases.append(Case(ex["file"], ex["heading_line"], ex["heading"], [], [], {"kind": "none", "value": None, "run": None}, note))
            continue
        heading = fill_heading(ex["heading"], stamp, agent)
        body, source = _fill_id(ex["body"], vocab, agent, submitter, runs)
        twin = body[1:] if body and body[0].startswith(lint_mod.ID_PREFIX) else body
        cases.append(Case(ex["file"], ex["heading_line"], heading, [heading, *body], [heading, *twin], source))
    return cases, list(vocab.missing)


def run_proof(repo: ScratchRepo, templates_root: Path, submitter: Submitter) -> Proof:
    """Commit every example through the real hook, each after its refused twin, and time the whole run."""
    started = time.perf_counter()
    runs: list[Submission] = []
    cases, missing = build_cases(templates_root, submitter, runs)
    records = []
    for index, case in enumerate(cases):
        if case.blocker is not None:
            idle = {"committed": False, "exit_code": -1, "hook_output": case.blocker, "head_before": "", "head_after": ""}
            records.append(Record(case, idle, dict(idle), repo.stanza))
            continue
        negative = repo.append_and_commit(case.negative_entry, f"negative control {index}")
        positive = repo.append_and_commit(case.entry, f"proof example {index}")
        records.append(Record(case, negative, positive, repo.stanza))
    return Proof(records, repo, time.perf_counter() - started, runs, missing)
