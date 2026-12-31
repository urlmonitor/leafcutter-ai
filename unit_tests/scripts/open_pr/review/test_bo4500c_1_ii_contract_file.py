"""
MODULE: unit_tests/scripts/open_pr/review/test_bo4500c_1_ii_contract_file.py
GOAL: BO-4500c-1-ii - the step's answer vocabulary (statuses, reason-code families, answer keys,
    answer_version, re-reads, time limit) is read from config/open_pr_step.json, so a data edit extends
    it with no code change; a missing or schema-invalid contract is failed + step_config_unreadable
    before the step touches anything and without any vocabulary of its own; the contract file is
    deployed and found in a consumer layout that has no package source tree.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import jsonschema
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the shared open_pr support modules
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500c_3_support as T  # noqa: E402
import _bo4500c_4_support as F  # noqa: E402
import _bo4500c_support as S  # noqa: E402

OVERRIDE = "LEAFCUTTER_OPEN_PR_STEP_CONFIG"
_DROP = object()
# (what is wrong, the contract key, its wrong value or _DROP): each is refused by the schema AND the step.
FAULTS: tuple[tuple[str, str, object], ...] = (
    ("no answer_keys", "answer_keys", _DROP),
    ("answer_version as text", "answer_version", "1"),
    ("no time limit", "step_time_limit_seconds", 0),
    ("empty marker", "emu_block_marker", ""),
    ("families not an object", "status_families", ["policy"]),
    ("no install_config", "install_config", _DROP),
    ("no denial marker", "emu_denial_marker", _DROP),
    ("no confirmation spacing", "confirmation_interval_seconds", _DROP),
    ("no statuses", "statuses", _DROP),
    ("empty statuses", "statuses", []),
    ("no protected branches", "always_protected_branches", _DROP),
    ("protected branch not text", "always_protected_branches", ["main", 7]),
    ("empty protected branches", "always_protected_branches", []),
    ("empty awaited-input markers", "awaited_input_markers", []),
    ("no awaited-input markers", "awaited_input_markers", _DROP),
    ("empty awaited-input marker", "awaited_input_markers", [""]),
)


def _contract(**changes) -> dict:
    data = json.loads(S.STEP_CONFIG.read_text())
    for key, value in changes.items():
        if value is _DROP:
            del data[key]
        else:
            data[key] = value
    return data


def _copy(tmp_path: Path, name: str, **changes) -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(_contract(**changes)))
    return path


def _world_for(tmp_path: Path, name: str, contract: Path, **state) -> tuple[S.World, dict]:
    world = F.rich_world(tmp_path, name, **state)
    return world, world.env({OVERRIDE: str(contract)})


def _example_copy(tmp_path: Path) -> Path:
    keys = {**_contract()["answer_keys"], "example_key": None}
    return _copy(tmp_path, "disposable.json", answer_keys=keys)


def test_added_answer_key_appears_in_every_answer_without_code_change(tmp_path):
    # covers: BO-4500c-1-ii
    # angle: criterion
    # catches: a step that builds its answer from keys written in its code instead of the contract's answer_keys.
    world, env = _world_for(tmp_path, "w", _example_copy(tmp_path))
    for outcome in ("opened", "reused", "failed", "refused"):  # one repository, one outcome after the other
        if outcome == "failed":
            world.set_state(list_error="boom\n")
        if outcome == "refused":
            world.set_state(list_error="")
            world.checkout("main")
        ans = S.run_answer(world, env=env)
        assert ans["status"] == outcome, ans
        assert "example_key" in ans and ans["example_key"] is None, (outcome, ans)
    assert "example_key" not in S.run_answer(world), "without the copy the key must not appear"


def test_added_step_code_is_accepted_as_a_step_family_member(tmp_path, monkeypatch):
    # covers: BO-4500c-1-ii
    # angle: criterion
    # catches: a composer with a code list of its own, or one that ignores which family a status may carry.
    reasons = {"reason": "probe"}
    step_codes = _contract()["reason_codes"]
    as_step = _copy(tmp_path, "as_step.json", reason_codes={**step_codes, "step": [*step_codes["step"], "step_example_added"]})
    as_policy = _copy(tmp_path, "as_policy.json",
                      reason_codes={**step_codes, "policy": [*step_codes["policy"], "step_example_added"]})
    S.load_step_module()
    import open_pr_config as cfg

    def answer(path: Path, status: str) -> dict:
        monkeypatch.setenv(OVERRIDE, str(path))
        return cfg.compose(cfg.load_contract(), status, {"reason_code": "step_example_added", **reasons})

    ok = answer(as_step, "failed")
    assert (ok["status"], ok["reason_code"]) == ("failed", "step_example_added"), ok
    wrong = answer(as_step, "refused")
    assert (wrong["status"], wrong["reason_code"]) == ("failed", "step_internal_error"), wrong
    moved = answer(as_policy, "failed")
    assert moved["reason_code"] == "step_internal_error", moved
    assert answer(as_policy, "refused")["reason_code"] == "step_example_added"


def test_answer_key_outside_the_contract_is_failed_step_internal_error(tmp_path, monkeypatch):
    # covers: BO-4500c-1-ii
    # angle: discrimination
    # catches: a composer that passes through an answer key the contract does not declare.
    monkeypatch.delenv(OVERRIDE, raising=False)
    S.load_step_module()
    import open_pr_config as cfg

    contract = cfg.load_contract()
    fields = {"pr_number": 1, "pr_url": "https://github.com/octo/demo/pull/1", "path_used": "cli"}
    assert cfg.compose(contract, "opened", fields)["status"] == "opened"
    stray = cfg.compose(contract, "opened", {**fields, "example_stray": True})
    assert (stray["status"], stray["reason_code"]) == ("failed", "step_internal_error"), stray
    assert "example_stray" not in stray and "example_stray" in stray["reason"], stray


def test_missing_or_schema_invalid_contract_is_failed_step_config_unreadable_naming_the_file(tmp_path):
    # covers: BO-4500c-1-ii
    # angle: criterion
    # catches: a hand check weaker than the schema (accepts a contract the schema refuses), or an answer that omits the file.
    schema = json.loads(S.STEP_SCHEMA.read_text())
    jsonschema.validate(_contract(), schema)  # the shipped contract is schema-valid, so the faults below are the cause
    cases = [("missing file", tmp_path / "absent.json")]
    for i, (label, key, value) in enumerate(FAULTS):
        cases.append((label, _copy(tmp_path, f"fault{i}.json", **{key: value})))
    world = F.rich_world(tmp_path, "w")
    for label, path in cases:
        if path.exists():
            with pytest.raises(jsonschema.ValidationError):
                jsonschema.validate(json.loads(path.read_text()), schema)
        ans = S.answer_of(world.run(env=world.env({OVERRIDE: str(path)})))
        assert (ans["status"], ans["reason_code"], ans["answer_version"]) == ("failed", "step_config_unreadable", None), (label, ans)
        assert str(path) in ans["reason"], (label, ans)


def _on_branch(tmp_path: Path, name: str, branch: str) -> S.World:
    """A rich world whose workspace sits on a new branch *branch* (two commits ahead of main)."""
    world = F.rich_world(tmp_path, name)
    T.git(world, "checkout", "-q", "-b", branch)
    return world


def test_protected_branch_names_are_read_from_the_contract_file(tmp_path):
    # covers: BO-4500c-1-ii
    # angle: discrimination
    # catches: main/master held in the step's code (the file's always_protected_branches list changes nothing).
    master = _on_branch(tmp_path, "master", "master")
    refused = S.answer_of(master.run())
    assert (refused["status"], refused["reason_code"]) == ("refused", "policy_protected_branch"), refused
    only_main = _copy(tmp_path, "only_main.json", always_protected_branches=["main"])
    master_again = _on_branch(tmp_path, "master-again", "master")
    ans = S.answer_of(master_again.run(env=master_again.env({OVERRIDE: str(only_main)})))
    assert ans["status"] == "opened", ans  # master is protected only because the file says so
    release = _on_branch(tmp_path, "release", "release")
    assert S.answer_of(release.run())["status"] == "opened"
    widened = _copy(tmp_path, "widened.json", always_protected_branches=["main", "master", "release"])
    release_again = _on_branch(tmp_path, "release-again", "release")
    ans = S.answer_of(release_again.run(env=release_again.env({OVERRIDE: str(widened)})))
    assert (ans["status"], ans["reason_code"]) == ("refused", "policy_protected_branch"), ans
    assert release_again.kinds().count("push") == 0, release_again.kinds()


def test_a_status_outside_the_contracts_statuses_is_a_contract_violation(tmp_path):
    # covers: BO-4500c-1-ii
    # angle: discrimination
    # catches: statuses held in code or derived from the families instead of read from the statuses key.
    without_refused = _copy(tmp_path, "no_refused.json", statuses=["opened", "reused", "failed"])
    world, env = _world_for(tmp_path, "w", without_refused)
    world.checkout("main")  # an otherwise plain refusal: policy_protected_branch
    ans = S.answer_of(world.run(env=env))
    assert (ans["status"], ans["reason_code"]) == ("failed", "step_internal_error"), ans
    assert "refused" in ans["reason"], ans
    plain, env_plain = _world_for(tmp_path, "plain", _copy(tmp_path, "plain.json"))
    plain.checkout("main")
    assert S.answer_of(plain.run(env=env_plain))["status"] == "refused"


def test_unreadable_contract_makes_no_gh_call_and_sends_no_branch(tmp_path):
    # covers: BO-4500c-1-ii
    # angle: criterion
    # catches: a step that pushes or calls gh before (or without) its contract being usable.
    world, env = _world_for(tmp_path, "w", tmp_path / "absent.json")
    refs = world.origin_refs()
    assert S.answer_of(world.run(env=env))["reason_code"] == "step_config_unreadable"
    assert T.gh_calls(world) == []
    assert world.calls() == []
    assert world.origin_refs() == refs


def test_unreadable_contract_has_no_builtin_vocabulary_fallback(tmp_path):
    # covers: BO-4500c-1-ii
    # angle: criterion
    # catches: a step that falls back to a vocabulary of its own (refusing or opening with a built-in code).
    missing = tmp_path / "absent.json"
    protected, env = _world_for(tmp_path, "protected", missing)
    protected.checkout("main")  # an otherwise refusable request: policy_protected_branch
    openable, env_open = _world_for(tmp_path, "openable", missing)
    for world, run_env in ((protected, env), (openable, env_open)):
        ans = S.answer_of(world.run(env=run_env))
        assert set(ans) == set(S.ANSWER_KEYS), sorted(ans)
        assert (ans["status"], ans["reason_code"]) == ("failed", "step_config_unreadable"), ans
        assert ans["pr_number"] is None and ans["path_used"] is None, ans
        assert world.calls() == []


def _beside(text: str) -> bool:
    """Every commit_step.json in *text* has open_pr_step.json on the same or the next line."""
    lines = text.splitlines()
    spots = [i for i, line in enumerate(lines) if "commit_step.json" in line]
    near = all("open_pr_step.json" in " ".join(lines[i:i + 4]) for i in spots)
    return bool(spots) and near and len(re.findall("open_pr_step.json", text)) == len(spots)


@pytest.mark.shared_layout_reader
def test_deployed_consumer_layout_carries_the_contract_file_and_the_step_runs_there(tmp_path, shared_reference_layout):
    # covers: BO-4500c-1-ii
    # angle: reachability
    # catches: a contract file missing from the deploy (or the step unable to find it) in a layout without the source tree.
    layout = Path(shared_reference_layout)
    candidates = [layout / "scripts" / "open_pr.py", layout / ".leafcutter" / "scripts" / "open_pr.py"]
    deployed = next((c for c in candidates if c.exists()), None)
    assert deployed is not None, f"the build must deploy scripts/open_pr.py; looked in {candidates}"
    assert not (layout / "templates" / "scripts" / "open_pr.py").exists(), "a consumer layout has no package source tree"
    shipped = deployed.parent.parent / "config" / "open_pr_step.json"
    assert shipped.is_file(), f"config/open_pr_step.json must be deployed beside the install: {shipped}"
    no_bytecode = {"PYTHONDONTWRITEBYTECODE": "1"}  # the shared layout is read, never written
    world = F.rich_world(tmp_path, "deployed")
    plain = S.answer_of(world.run(script=deployed, cwd=tmp_path, env=world.env(no_bytecode)))
    assert plain["status"] == "opened" and plain["reason_code"] is None, plain  # found beside the install
    contract = _example_copy(tmp_path)
    world = F.rich_world(tmp_path, "deployed-copy")
    ans = S.answer_of(world.run(script=deployed, cwd=tmp_path, env=world.env({OVERRIDE: str(contract), **no_bytecode})))
    assert ans["reason_code"] != "step_config_unreadable" and ans["status"] == "opened", ans
    assert "example_key" in ans and ans["example_key"] is None, ans
    root = Path(__file__).resolve().parents[4]
    for declaration in ("scripts/build.py", "scripts/build_closure_guard.py", "scripts/build_phases_ac_store.py"):
        assert _beside((root / declaration).read_text(encoding="utf-8")), declaration
