"""
MODULE: unit_tests/scripts/sync_with_main/test_bo4500d_1_answer_contract.py
GOAL: BO-4500d-1 - every call of the catch-up step ends in one machine-readable answer with one of
    six outcomes, readable by a graph node, a person at the command line or any other caller.
BUSINESS CONTEXT: Six real repositories (a local bare origin each) are caught up by running
    templates/scripts/sync_with_main.py as a subprocess; the tests read stdout, the repository and
    config/sync_step.json. No test imports the step, so every red is an assertion about the
    step's real output.
"""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _sync_step_support as S  # noqa: E402

NOT_APPLICABLE = {
    "up_to_date": ["conflicted_files", "base_branch", "head_branch", "hook_name", "failing_files", "hook_output",
                   "deleted_shared_content", "merge_sha", "merge_commits"],
    "merged": ["conflicted_files", "base_branch", "head_branch", "hook_name", "failing_files", "hook_output",
               "deleted_shared_content"],
    "conflict": ["merge_sha", "merge_commits", "hook_name", "failing_files", "hook_output", "deleted_shared_content"],
    "deletions_found": ["merge_sha", "merge_commits", "conflicted_files", "base_branch", "head_branch", "hook_name",
                        "failing_files", "hook_output"],
    "hook_failed": ["merge_sha", "merge_commits", "conflicted_files", "base_branch", "head_branch",
                    "deleted_shared_content"],
    "refused": ["merge_sha", "merge_commits", "conflicted_files", "base_branch", "head_branch", "hook_name",
                "failing_files", "hook_output", "deleted_shared_content", "audit"],
}
FAMILY_PREFIX = {"refused": ("policy_", "step_"), "conflict": ("conflict_",), "deletions_found": ("deletions_",),
                 "hook_failed": ("check_",)}


def test_whole_stdout_is_one_json_object_in_all_six_states(tmp_path):
    # covers: BO-4500d-1
    # angle: reachability
    """Wrong versions caught: git progress text or a banner on stdout; a state that prints two objects."""
    runs = S.six_runs(tmp_path)
    for status, run in runs.items():
        text = run.out.strip()
        assert text.startswith("{") and text.endswith("}"), (status, run.out[:200])
        assert isinstance(run.ans, dict), status
        assert text.count("\n") == 0 or json.loads(text), status  # one object, however it is formatted
        for progress in ("Merge made", "Fast-forward", "Auto-merging", "CONFLICT (", "From "):
            assert progress not in run.out, (status, progress)
    assert runs["merged"].proc.returncode == 0 and runs["up_to_date"].proc.returncode == 0
    assert all(runs[s].proc.returncode == 1 for s in ("conflict", "deletions_found", "hook_failed", "refused"))


def test_six_states_give_the_six_statuses(tmp_path):
    # covers: BO-4500d-1
    # angle: criterion
    """Each repository state yields its own status."""
    runs = S.six_runs(tmp_path)
    assert {name: run["status"] for name, run in runs.items()} == {name: name for name in S.SIX}


def test_all_six_answers_carry_the_same_keys(tmp_path):
    # covers: BO-4500d-1
    # angle: criterion
    """All six key sets are equal; a key that does not apply holds null or an empty list."""
    runs = S.six_runs(tmp_path)
    key_sets = {name: set(run.ans) for name, run in runs.items()}
    first = key_sets["merged"]
    assert len(first) >= 20, first
    for name, keys in key_sets.items():
        assert keys == first, (name, keys ^ first)
    for status, run in runs.items():
        for key in NOT_APPLICABLE[status]:
            assert run[key] in (None, []), (status, key, run[key])


def test_judged_against_is_the_fetched_tip_not_the_prefetch_ref(tmp_path):
    # covers: BO-4500d-1
    # angle: discrimination
    """Wrong versions caught: judged_against read from the pre-fetch origin/main ref; a non-null value
    on a refusal made before the fetch."""
    builders = {
        "merged": S.sc_merged,
        "conflict": S.sc_conflict,
        "deletions_found": S.sc_lossy,
        "hook_failed": S.sc_hook_failed,
        "up_to_date": lambda t: S.sc_up_to_date(t, stale_ref=True),
    }
    for status, build in builders.items():
        w = build(tmp_path / status)
        tip = w.tip()
        stale = w.rev(f"refs/remotes/origin/{w.default}")
        assert stale != tip, f"{status}: the fixture must leave the local origin/main ref old"
        answer = w.run()
        assert answer["status"] == status
        assert answer["judged_against"] == tip, status
    refused = S.sc_refused_main(tmp_path / "refused")
    before = refused.snapshot()
    answer = refused.run()
    assert answer["status"] == "refused" and answer["reason_code"] == "policy_protected_branch"
    assert answer["judged_against"] is None
    assert refused.snapshot()["local_origin_ref"] == before["local_origin_ref"], "a pre-fetch refusal must not fetch"


def test_reason_and_reason_code_follow_the_status_family(tmp_path):
    # covers: BO-4500d-1
    # angle: criterion
    """Non-success answers carry a configured code of the right family plus words; success carries null."""
    codes = set(S.flat_codes(S.load_config()))
    runs = S.six_runs(tmp_path)
    for status in ("up_to_date", "merged"):
        assert runs[status]["reason_code"] is None and runs[status]["reason"] is None, status
    for status, prefixes in FAMILY_PREFIX.items():
        answer = runs[status].ans
        assert answer["reason_code"] in codes, (status, answer["reason_code"])
        assert answer["reason_code"].startswith(prefixes), (status, answer["reason_code"])
        assert isinstance(answer["reason"], str) and len(answer["reason"].split()) >= 3, (status, answer["reason"])


def test_a_code_added_to_the_config_is_accepted_and_emitted(tmp_path):
    # covers: BO-4500d-1
    # angle: discrimination
    """Wrong versions caught: the vocabulary hard-coded in the step. A consumer layout holds a config
    that adds a refused code and a key and changes answer_version; the unchanged step must accept it
    and the answer must carry what the config says (version 7, the extra key)."""

    def mutate(cfg):
        family = next(f for f, codes in cfg["reason_codes"].items() if any(c.startswith("policy_") for c in codes))
        cfg["reason_codes"][family].append("policy_added_by_test")
        cfg["answer_keys"]["added_by_test"] = None
        cfg["answer_version"] = 7

    script = S.make_layout(tmp_path / "lay", mutate)
    original = (S.STEP).read_bytes()
    assert script.read_bytes() == original, "the step source must be unchanged"
    w = S.sc_refused_main(tmp_path / "w")
    answer = w.run(script=script)
    assert answer["status"] == "refused" and answer["reason_code"] == "policy_protected_branch", answer.ans
    assert answer["answer_version"] == 7
    assert "added_by_test" in answer.ans and answer["added_by_test"] is None


def test_missing_or_invalid_config_refuses_before_any_fetch(tmp_path):
    # covers: BO-4500d-1
    # angle: discrimination
    """Wrong versions caught: fall back to a built-in vocabulary; skip the schema check; fetch first."""
    for variant in ("missing", "invalid"):
        base = tmp_path / variant
        script = S.make_layout(base / "lay", with_config=False)
        if variant == "invalid":
            (script.parent.parent / "config" / "sync_step.json").write_text(
                json.dumps({"answer_version": "one", "answer_keys": 5}), encoding="utf-8")
        w = S.sc_merged(base / "w")
        wrapper = S.Wrapper(base)
        before = w.snapshot()
        answer = w.run(script=script, wrapper=wrapper)
        assert answer["status"] == "refused", (variant, answer.ans)
        assert answer["reason_code"] == "step_config_unreadable", variant
        assert "sync_step.json" in answer["reason"], variant
        assert "fetch" not in wrapper.subs(), (variant, wrapper.subs())
        after = w.snapshot()
        assert after["local_origin_ref"] == before["local_origin_ref"] != w.tip()
        assert after["merge_head"] is None and after["head"] == before["head"]


def test_plain_command_and_argument_list_subprocess_give_the_same_answer(tmp_path):
    # covers: BO-4500d-1
    # angle: criterion
    """A graph node (argument list, no shell) and a plain command line see identical answers."""
    w = S.sc_up_to_date(tmp_path)
    via_list = w.run()
    command = f"{shlex.quote(sys.executable)} {shlex.quote(str(S.STEP))} --workspace {shlex.quote(str(w.ws))}"
    env = {"PATH": S.base_env()["PATH"], "HOME": S.base_env()["HOME"], "GIT_CONFIG_GLOBAL": "/dev/null"}
    plain = subprocess.run(command, shell=True, cwd=str(w.ws), env=env, capture_output=True, text=True, check=False)
    assert via_list["status"] == "up_to_date"
    assert plain.stdout.strip(), plain.stderr[-300:]
    assert json.loads(plain.stdout) == via_list.ans


def test_step_runs_with_only_workspace_and_a_scrubbed_environment(tmp_path):
    # covers: BO-4500d-1
    # angle: failure
    """No engine, agent or relay variable is needed, and one set to garbage changes nothing."""
    clean = S.sc_merged(tmp_path / "clean").run()
    garbage = {"LEAFCUTTER_WORKFLOW_RUN_ID": "garbage", "CLAUDE_AGENT_ID": "???", "WORKFLOW_ENGINE": "nonsense",
               "SHELL_RUNNER_RELAY": "x", "LANGGRAPH_THREAD_ID": "\x01"}
    noisy = S.sc_merged(tmp_path / "noisy").run(env=garbage)
    assert clean["status"] == "merged", clean.ans
    assert noisy["status"] == "merged", noisy.ans
    assert set(clean.ans) == set(noisy.ans)
    assert clean["reason_code"] == noisy["reason_code"] and clean["audit"]["files_differing"] == noisy["audit"]["files_differing"]


def test_rebase_option_is_refused_naming_it(tmp_path):
    # covers: BO-4500d-1
    # angle: discrimination
    """Wrong versions caught: ignore unknown options and merge anyway."""
    w = S.sc_merged(tmp_path)
    answer = w.run("--rebase")
    assert answer["status"] == "refused" and answer["reason_code"] == "policy_unknown_option", answer.ans
    assert "--rebase" in answer["reason"]
    assert answer["status"] != "merged" and len(w.parents()) == 1, "no merge commit may be recorded"


def test_unknown_option_leaves_branch_tree_and_origin_refs_untouched(tmp_path):
    # covers: BO-4500d-1
    # angle: failure
    """The refusal precedes every git command: nothing, not even the local origin ref, moves."""
    w = S.sc_merged(tmp_path)
    before = w.snapshot()
    answer = w.run("--rebase")
    assert answer["reason_code"] == "policy_unknown_option", answer.ans
    assert w.snapshot() == before
    assert before["local_origin_ref"] != w.tip(), "the fixture must have a stale local ref to prove no fetch"


def test_crash_before_answer_leaves_stdout_empty_or_one_refused(tmp_path):
    # covers: BO-4500d-1
    # angle: failure
    """A git wrapper crashes every rev-parse: stdout is empty or one refused answer, never a traceback."""
    w = S.sc_merged(tmp_path)
    wrapper = S.Wrapper(tmp_path, [{"sub": ["rev-parse"], "action": "crash"}])
    run = w.run(wrapper=wrapper)
    assert wrapper.calls(), "the wrapper must have been reached (git is called through PATH)"
    assert "Traceback" not in run.out
    assert run.proc.returncode != 0
    if run.out.strip():
        assert run["status"] == "refused"
    assert "Traceback (most recent call last)" not in run.out


def test_diagnostics_go_to_stderr_only(tmp_path):
    # covers: BO-4500d-1
    # angle: criterion
    """git progress and the failure diagnostic are on stderr, never on stdout."""
    crash = S.sc_merged(tmp_path / "crash")
    run = crash.run(wrapper=S.Wrapper(tmp_path, [{"sub": ["rev-parse"], "action": "crash"}]))
    assert run.err.strip(), "a crash must say so on stderr"
    assert "Traceback" not in run.out
    normal = S.sc_merged(tmp_path / "normal")
    answer = normal.run()
    assert answer["status"] == "merged", answer.ans
    for progress in ("Merge made by", "Fast-forward", "From ", "remote:", "Auto-merging", "hint:"):
        assert progress not in answer.out
