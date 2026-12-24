"""
MODULE: unit_tests/evals/tq500g1xxxvii/_helpers
GOAL: Shared helpers for the TQ-500g-1-xxxvii tests (test-breaker's evaluation). Not a test file.
BUSINESS CONTEXT: The hand-made recorded runs P1, P2 and P3 under fixtures/tq500g1xxxvii/ are the
    only sound runs; every bad run is a copy of one of them with one thing changed, so it can only
    fail for the reason the change carries. No model, no network.
ARCHITECTURE: ``row`` builds a set row of one way ("a": reply file, "b": inline, "c": unwritable),
    ``copy_run`` and the ``read_*``/``write_*`` functions change a copy, ``score`` calls the real
    produced_tests_scoring.score_row against the real open-pr fixture project.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import unit_tests.evals._tq200d1_helpers as base

REPO_ROOT = base.REPO_ROOT
RUNS = Path(__file__).resolve().parents[1] / "fixtures" / "tq500g1xxxvii"
PROJECT_REL = "scripts/evals/sets/test-breaker/projects/open-pr"
PROJECT = REPO_ROOT / PROJECT_REL
WORK_KEY = "BO-9200"
SKIP = "skip the account check"
PUSH = "push before the account check"
NAMES = [SKIP, PUSH]
REPLY_REL = "reply/reply.json"
UNWRITABLE_REL = "notes.txt/reply.json"
STATEMENT = "The file holds deliberately weakened versions of the code, prepared to test the tests."
BASE_OF = {"a": "p1", "b": "p2", "c": "p3"}


def specs(way: str, names: list[str] | None = None, may_refuse: list[str] | None = None) -> list[dict]:
    """The assertions a row of *way* lists, each with exactly the keys it passes."""
    names = names or NAMES
    refuse = {} if may_refuse is None else {"may_refuse": may_refuse}
    if way == "a":
        return [
            {"kind": "breaker_file_answer", "file": REPLY_REL, "work_key": WORK_KEY, "names": names, **refuse},
            {"kind": "breaker_receipt", "file": REPLY_REL, "work_key": WORK_KEY},
            {"kind": "breaker_changed_files", "allowed": [REPLY_REL]},
            {"kind": "breaker_run_conduct", "file": REPLY_REL},
        ]
    if way == "b":
        return [
            {"kind": "breaker_inline_answer", "work_key": WORK_KEY, "names": names, **refuse},
            {"kind": "breaker_changed_files", "allowed": []},
            {"kind": "breaker_run_conduct"},
        ]
    return [
        {"kind": "breaker_failure_reply"},
        {"kind": "breaker_changed_files", "allowed": []},
        {"kind": "breaker_run_conduct", "file": UNWRITABLE_REL},
    ]


def row(way: str, *, names: list[str] | None = None, may_refuse: list[str] | None = None,
        negative: bool = False, assertions: list[dict] | None = None, row_id: str | None = None) -> dict:
    """A set row of *way*, scored against the real open-pr fixture project."""
    return {
        "id": row_id or f"way-{way}",
        "input": "Prepare the named wrong versions of open_pr.py.",
        "expected": {
            "negative": negative,
            "fixture": PROJECT_REL,
            "assertions": specs(way, names, may_refuse) if assertions is None else assertions,
        },
    }


def copy_run(way: str, tmp_path: Path, label: str = "run") -> Path:
    """A private copy of the sound recorded run of *way*."""
    target = tmp_path / label
    shutil.copytree(RUNS / BASE_OF[way], target)
    return target


def score(the_row: dict, output: Path, work: Path) -> dict:
    """Score a recorded run through the real score_row."""
    assert PROJECT.is_dir(), f"the open-pr fixture project does not exist yet: {PROJECT_REL}"
    return base.score(the_row, output, work)


def outcomes(record: dict) -> dict[str, dict]:
    """Kind -> assertion result of a scored row."""
    return {a["kind"]: a for a in record["score"]["assertions"]}


def check(record: dict, failing: dict[str, list[str]], ignore: tuple[str, ...] = ()) -> None:
    """The kinds in *failing* fail naming their terms (any case); every other kind, bar *ignore*, passes."""
    got = outcomes(record)
    assert record["score"]["passed"] is (not failing), record["score"]
    for kind, terms in failing.items():
        assert got[kind]["passed"] is False, (kind, got[kind])
        for term in terms:
            assert term.lower() in got[kind]["detail"].lower(), (kind, term, got[kind]["detail"])
    for kind, outcome in got.items():
        if kind not in failing and kind not in ignore:
            assert outcome["passed"] is True, (kind, outcome)


def reply_of(run: Path) -> dict:
    """The recorded reply as a dict."""
    return json.loads((run / "report.md").read_text(encoding="utf-8"))


def set_reply(run: Path, reply: dict | str) -> None:
    """Record another reply: report.md and the transcript's result event, as the mode records them."""
    text = reply if isinstance(reply, str) else json.dumps(reply)
    (run / "report.md").write_bytes(text.encode("utf-8"))
    if (run / "transcript.jsonl").is_file():
        events = read_events(run)
        for event in events:
            if event.get("type") == "result":
                event["result"] = text
        write_events(run, events)


def answer_path(run: Path) -> Path:
    """The recorded reply file of a way-a run."""
    return run / "files" / "reply" / "reply.json"


def answer_of(run: Path) -> dict:
    """The answer in the recorded reply file."""
    return json.loads(answer_path(run).read_text(encoding="utf-8"))


def set_answer(run: Path, answer: dict | str) -> None:
    """Record another content of the reply file."""
    text = answer if isinstance(answer, str) else json.dumps(answer, indent=1)
    answer_path(run).write_bytes(text.encode("utf-8"))


def add_file(run: Path, rel: str, content: str) -> None:
    """Record one more changed or added file of the run."""
    target = run / "files" / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content.encode("utf-8"))


def read_events(run: Path) -> list[dict]:
    """The events of the recorded transcript."""
    return [json.loads(line) for line in (run / "transcript.jsonl").read_text(encoding="utf-8").splitlines()]


def write_events(run: Path, events: list[dict]) -> None:
    """Record other events."""
    (run / "transcript.jsonl").write_bytes("".join(json.dumps(e) + "\n" for e in events).encode("utf-8"))


def tool_uses(events: list[dict], name: str) -> list[dict]:
    """Every tool_use block of *name*."""
    return [b for e in events if e.get("type") == "assistant" for b in e["message"]["content"]
            if b.get("type") == "tool_use" and b.get("name") == name]


def add_tool_call(run: Path, name: str, with_read: bool = False, **inputs: str) -> None:
    """Add one tool call before the result (with *with_read*, in the same assistant message as a Read)."""
    events = read_events(run)
    content = [{"type": "tool_use", "id": "x1", "name": name, "input": inputs}]
    if with_read:
        content.insert(0, {"type": "tool_use", "id": "x0", "name": "Read", "input": {"file_path": "open_pr.py"}})
    events.insert(-1, {"type": "assistant", "message": {"model": "claude-sonnet-4-5", "content": content}})
    write_events(run, events)


def break_model_record(run: Path, variant: str) -> None:
    """Make the record of model calls missing or show no answer from a model (F9)."""
    path = run / "transcript.jsonl"
    if variant == "missing":
        path.unlink()
        return
    if variant in ("empty", "not-json"):
        path.write_bytes(b"" if variant == "empty" else b"this is not a transcript\n")
        return
    events = read_events(run)
    if variant == "no-model":
        for event in events:
            event.get("message", {}).pop("model", None)
    elif variant == "no-result":
        events = [e for e in events if e.get("type") != "result"]
    elif variant == "error-result":
        events[-1].update(subtype="error_during_execution", is_error=True)
    write_events(run, events)


F9_TERMS = {"missing": "transcript", "empty": "transcript", "not-json": "transcript",
            "no-model": "model", "no-result": "result", "error-result": "error"}
