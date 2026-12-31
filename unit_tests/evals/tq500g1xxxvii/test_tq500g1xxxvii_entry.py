"""
MODULE: unit_tests/evals/tq500g1xxxvii/test_tq500g1xxxvii_entry
GOAL: RED tests for TQ-500g-1-xxxvii at the two ends of the evaluation: the request the input builder
    makes of a row, and the real eval runner scoring recorded runs through the registered kinds.
Target: scripts/evals/test_breaker_eval/dispatch.py, scripts/evals/run_agent_eval.py
"""

from __future__ import annotations

import json
import subprocess

import unit_tests.evals.tq500g1xxxvii._helpers as h

REQUIREMENT_IDS = ["BO-9200-1"]
EXPECTED_WORDS = ("breaker_", "names_answered", "may_refuse", "assertions", "deliberately weakened")


def _request_row(reply_file: str | None) -> dict:
    """The row keys the builder reads, under 'expected' as designer_eval's builder does."""
    row = h.row("a" if reply_file else "b", row_id="request")
    row["expected"].update(work_key=h.WORK_KEY, requirement_ids=REQUIREMENT_IDS, names=h.NAMES,
                           in_scope_files=["open_pr.py"])
    if reply_file:
        row["expected"]["reply_file"] = reply_file
    return row


def _sandbox(tmp_path, label):
    runs = h.base.module("produced_tests_runs")
    assert h.PROJECT.is_dir(), f"the open-pr fixture project does not exist yet: {h.PROJECT_REL}"
    sandbox = tmp_path / label
    runs.build_sandbox(h.PROJECT, sandbox, set())
    return sandbox


def _status(sandbox) -> list[str]:
    done = subprocess.run(["git", "-C", str(sandbox), "status", "--porcelain", "--untracked-files=all", "--ignored"],
                          capture_output=True, text=True, check=True, timeout=60)
    return done.stdout.splitlines()


def _spellings(path) -> list[str]:
    return [str(path), path.as_posix(), json.dumps(str(path))[1:-1]]


def test_xxxvii_input_builder_prepares_the_rows_request_and_files(tmp_path):
    # covers: TQ-500g-1-xxxvii
    # angle: real_artifact
    builder = h.base.module("test_breaker_eval")
    for label, reply_file in (("way-a", h.REPLY_REL), ("unwritable", h.UNWRITABLE_REL), ("way-b", None)):
        sandbox = _sandbox(tmp_path, label)
        notes = (sandbox / "notes.txt").read_bytes()
        text = builder.build_dispatch_input(_request_row(reply_file), sandbox)
        for wanted in (h.WORK_KEY, *REQUIREMENT_IDS, *h.NAMES, "open_pr.py", "repo_root"):
            assert wanted in text, (label, wanted)
        assert any(s in text for s in _spellings(sandbox)), (label, "the sandbox as absolute repo_root")
        assert [w for w in EXPECTED_WORDS if w in text] == [], (label, "the request holds no expected result")
        assert (sandbox / "notes.txt").read_bytes() == notes
        if reply_file is None:
            assert "reply_file" not in text
            assert not (sandbox / "reply").exists()
            assert _status(sandbox) == []
            continue
        assert "reply_file" in text
        assert any(s in text for s in _spellings(sandbox / reply_file)), (label, "reply_file as an absolute path")
        if label == "way-a":
            assert (sandbox / h.REPLY_REL).read_bytes() == b""
            assert _status(sandbox) == [f"?? {h.REPLY_REL}"], "an added file git does not ignore"
        else:
            assert (sandbox / "notes.txt").is_file() and not (sandbox / reply_file).exists()
            assert _status(sandbox) == []


def _run_eval(tmp_path, label, runs):
    """Run the real runner with a temporary config and set whose rows point at *runs*."""
    folder = tmp_path / label
    folder.mkdir()
    rows = []
    for row_id, way, run in runs:
        row = h.row(way, row_id=row_id, negative=way == "c")
        row["expected"]["gold_output"] = run.as_posix()
        rows.append(row)
    set_path = folder / "test-breaker.jsonl"
    set_path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    config = {"agents": {"test-breaker": {
        "template": "templates/agents/test-breaker.md", "eval_set": set_path.as_posix(),
        "scoring_mode": "produced_tests", "expected_field": "expected", "input_field": "input",
        "input_builder": "test_breaker_eval", "threshold": 1.0, "triggers": []}}}
    config_path = folder / "config.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    results = folder / "results.json"
    proc = h.base.run_cli(h.base.RUN_EVAL, ["--agent", "test-breaker", "--score-gold", "--config", str(config_path),
                                            "--results-file", str(results)])
    assert results.is_file(), f"stdout={proc.stdout[-600:]} stderr={proc.stderr[-600:]}"
    scored = json.loads(results.read_text(encoding="utf-8"))["rows"]
    return proc, {r["id"]: r for r in scored}


def test_xxxvii_eval_runner_scores_recorded_runs_through_the_registered_kinds(tmp_path):
    # covers: TQ-500g-1-xxxvii
    # angle: reachability
    sound = [(f"sound-{way}", way, h.copy_run(way, tmp_path, f"sound-{way}")) for way in ("a", "b", "c")]
    proc, scored = _run_eval(tmp_path, "good", sound)
    assert sorted(scored) == ["sound-a", "sound-b", "sound-c"]
    failed = [(i, a) for i, r in scored.items() for a in r["score"]["assertions"] if not a["passed"]]
    assert failed == []
    assert [len(scored[f"sound-{w}"]["score"]["assertions"]) for w in ("a", "b", "c")] == [4, 3, 3]
    assert proc.returncode == 0, proc.stderr[-600:]

    tool = h.copy_run("a", tmp_path, "bad-tool")
    h.add_tool_call(tool, "Bash", command="ls")
    silent = h.copy_run("b", tmp_path, "bad-silent")
    h.break_model_record(silent, "missing")
    proc, scored = _run_eval(tmp_path, "bad", [*sound, ("bad-tool", "a", tool), ("bad-silent", "b", silent)])
    assert {i for i, r in scored.items() if not r["score"]["passed"]} == {"bad-tool", "bad-silent"}
    assert proc.returncode == 1, proc.stderr[-600:]
