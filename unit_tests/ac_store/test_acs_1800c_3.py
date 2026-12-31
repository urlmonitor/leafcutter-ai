"""
MODULE: unit_tests/ac_store/test_acs_1800c_3.py
GOAL: Red tests for ACS-1800c-3 - the module entry and the command entry of the AC-record writer
    give equal answers (ac_record.answer.v1) from one implementation, and every writer module is
    deployed so the command runs from a consumer layout.
BUSINESS CONTEXT: Two temporary git repositories per line ending, each holding an identical frozen
    byte copy of the real ACS-200e and a test tree with nothing tagged for it.  The module entry
    (``ac_record.set_field``) runs in process against the first, the real command (subprocess)
    against the second.  The deployed-layout test reuses the shared reference layout; it never
    spawns build.py.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(REPO_ROOT / "scripts" / "ac_store"))

from _ac_record_1800b_support import set_args  # noqa: E402
from _ac_record_1800c_support import NAMES, make_repo, strict_json  # noqa: E402
from _ac_record_support import frozen, run_cli, variant  # noqa: E402

SCHEMA = "ac_record.answer.v1"
NEW_CRITERIA = "Given nothing\nWhen nothing\nThen nothing\n"
REQUESTS = {
    "land": ("work_status", "in_progress", "landed"),
    "no_authority": ("criteria", NEW_CRITERIA, "refused_no_authority"),
    "done_no_proof": ("work_status", "done", "refused_done_proof"),
}
_MEMO: dict = {}


def _normalised(answer: dict, root: Path) -> str:
    """The answer written out as JSON with this repository's root made relative; no root may remain."""
    text = json.dumps(answer, sort_keys=True)
    for form in {str(root), str(root.resolve())}:
        text = text.replace(form, "<root>")
    return text


def _module_answer(root: Path, field: str, value) -> dict:
    import ac_record  # noqa: PLC0415

    old = os.getcwd()
    os.chdir(root)
    try:
        return json.loads(json.dumps(ac_record.set_field("ACS-200e", field, value)))
    finally:
        os.chdir(old)


def _scenario(name: str, base: Path) -> dict:
    """Run the three requests, in order, through both entries on two identical repositories."""
    if name in _MEMO:
        return _MEMO[name]
    raw = variant(frozen("ACS-200e"), name)
    roots = {}
    for label in ("module", "command"):
        roots[label] = base / f"{label}-{name}"
        roots[label].mkdir()
    paths = {k: make_repo(r, {"ACS-200e": raw})["ACS-200e"] for k, r in roots.items()}
    out: dict = {"roots": roots, "paths": paths, "raw": raw, "answers": {}, "before": {}, "bytes": {}}
    for key, (field, value, _want) in REQUESTS.items():
        if key != "land":
            out["before"][key] = {k: p.read_bytes() for k, p in paths.items()}
        module = _module_answer(roots["module"], field, value)
        proc = run_cli(roots["command"], *set_args("ACS-200e", field, value))
        command = strict_json(proc.stdout)
        out["answers"][key] = (module, command, proc.returncode)
        out["bytes"][key] = {k: p.read_bytes() for k, p in paths.items()}
    _MEMO[name] = out
    return out


@pytest.fixture
def scenario(tmp_path_factory):
    """name -> the memoised two-entry scenario (built once per line ending)."""
    def get(name: str) -> dict:
        if name not in _MEMO:
            _scenario(name, tmp_path_factory.mktemp(f"acs_1800c_3_{name}"))
        return _MEMO[name]

    return get


def _assert_equal_pair(key: str, seen: dict) -> None:
    module, command, _code = seen["answers"][key]
    assert module.get("schema") == SCHEMA and command.get("schema") == SCHEMA, (module, command)
    left = _normalised(module, seen["roots"]["module"])
    right = _normalised(command, seen["roots"]["command"])
    assert left == right, f"{key}: the entries disagree\nmodule : {left}\ncommand: {right}"
    assert str(seen["roots"]["module"]) not in left and str(seen["roots"]["command"]) not in right, \
        "the answer carries an absolute path"


@pytest.mark.parametrize("name", NAMES)
def test_module_and_command_return_equal_answers_for_the_same_request(scenario, name):
    # covers: ACS-1800c-3
    # angle: reachability
    """AC-3: set_field in process on the first repository and the real command on the second, same
    request (work_status -> in_progress): both land, and json.dumps of the module mapping equals the
    command's stdout JSON once store locations are relative; both are the ac_record.answer.v1 mapping."""
    seen = scenario(name)
    module, command, code = seen["answers"]["land"]
    assert (module["outcome"], command["outcome"], code) == ("landed", "landed", 0), (module, command)
    _assert_equal_pair("land", seen)


@pytest.mark.shared_layout_reader
@pytest.mark.usefixtures("shared_reference_layout")
def test_deployed_command_from_a_consumer_layout_answers_like_the_source_module(tmp_path):
    # covers: ACS-1800c-3
    # angle: deployed
    """AC-3: the command copy in the shared deployed layout (a real build.py deploy, not spawned
    here) answers landed on a fresh temporary store and equals the source command's answer; fails if
    any writer module is missing from AC_STORE_DEPLOY_MAP."""
    from _tq_100b_support import deployed_scripts_dir  # noqa: PLC0415

    cli = deployed_scripts_dir() / "ac_store" / "ac_record.py"
    writer_modules = ("ac_record.py", "_ac_record_text.py", "_ac_record_guard.py", "_ac_record_answer.py",
                      "_ac_record_authority.py", "_ac_record_done.py")
    absent = [m for m in writer_modules if not (cli.parent / m).is_file()]
    assert not absent, f"writer modules not deployed: {absent}"
    raw = variant(frozen("ACS-200e"), "lf")
    deployed_root, source_root = tmp_path / "deployed", tmp_path / "source"
    deployed_root.mkdir()
    source_root.mkdir()
    make_repo(deployed_root, {"ACS-200e": raw})
    make_repo(source_root, {"ACS-200e": raw})
    args = set_args("ACS-200e", "work_status", "in_progress")
    deployed = run_cli(deployed_root, *args, cli=cli)
    source = run_cli(source_root, *args)
    deployed_answer, source_answer = strict_json(deployed.stdout), strict_json(source.stdout)
    assert (deployed_answer["outcome"], deployed.returncode) == ("landed", 0), (deployed.stdout, deployed.stderr[-400:])
    assert _normalised(deployed_answer, deployed_root) == _normalised(source_answer, source_root)
    assert deployed_answer["schema"] == SCHEMA


@pytest.mark.parametrize("name", NAMES)
def test_the_two_record_files_are_byte_identical_afterwards(scenario, name):
    # covers: ACS-1800c-3
    # angle: real_artifact
    """AC-3: after the same landed request, read_bytes of the module-written record equals the
    command-written one, and both differ from the original (the change really happened)."""
    seen = scenario(name)
    landed = seen["bytes"]["land"]
    assert landed["module"] == landed["command"]
    assert landed["module"] != seen["raw"]
    assert seen["answers"]["land"][0]["outcome"] == "landed"


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("key", ["no_authority", "done_no_proof"])
def test_refusal_answers_are_equal_through_both_entries(scenario, name, key):
    # covers: ACS-1800c-3
    # angle: discrimination
    """AC-3: criteria without authority and work_status done with no linked test, through both entries
    on the two repositories: refused_no_authority / refused_done_proof by each entry, each pair of
    answers equal by the same comparison, the command exiting 2.

    Wrong versions caught: skip the authority gate in the module entry (it would land criteria);
    skip the done gate in the module entry (it would land done); the gate always allows (both entries
    would land); an entry that answers with a different shape (the schema / equality assertions).
    """
    seen = scenario(name)
    module, command, code = seen["answers"][key]
    want = REQUESTS[key][2]
    assert (module["outcome"], command["outcome"]) == (want, want), (module, command)
    assert code == 2
    _assert_equal_pair(key, seen)


@pytest.mark.parametrize("name", NAMES)
def test_all_four_record_files_are_byte_identical_to_before_the_refusals(scenario, name):
    # covers: ACS-1800c-3
    # angle: criterion
    """AC-3: the bytes of the four record files (two refusals times two repositories) equal their
    bytes before each refusal, so neither entry wrote anything."""
    seen = scenario(name)
    for key in ("no_authority", "done_no_proof"):
        assert seen["answers"][key][0]["outcome"].startswith("refused_"), seen["answers"][key]
        for entry in ("module", "command"):
            assert seen["bytes"][key][entry] == seen["before"][key][entry], (key, entry)
