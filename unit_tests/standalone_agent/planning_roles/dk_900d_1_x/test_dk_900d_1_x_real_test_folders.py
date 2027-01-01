"""DK-900d-1-x: the test designer is told where the tests of the declared files really are and
is sent the best few of them with their helpers, within a bound.

# covers: DK-900d-1-x

The report comes from the real pre-pass script; the designer runs through the public entry
(run_assignment) with the offline author on the pinned store of the planning roles.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from kernel.standalone_agent.families.planning import authors, design, family
from kernel.standalone_agent.runner import run_assignment
from unit_tests.standalone_agent.planning_roles import _planning_store as ps

DECLARED = "src/shop/availability.py"
FLOW_DIR = "tests/integration/shop_flow"
FLOW = f"{FLOW_DIR}/test_flow.py"
SUPPORT = f"{FLOW_DIR}/_support.py"
CONFTEST = f"{FLOW_DIR}/conftest.py"
WORD = "tests/unit/words/test_word.py"
_IMPORT = "from src.shop.availability import availability\n"
_BODY = "\n\ndef test_it():\n    assert availability(0)\n"


def _put_flow(ws: Path) -> None:
    ps.put(ws / FLOW, f"from tests.integration.shop_flow import _support\n{_IMPORT}{_BODY}")
    ps.put(ws / SUPPORT, "def shopper():\n    return 'ann'\n")
    ps.put(ws / CONFTEST, "import pytest\n")


def _refresh(ws: Path) -> None:
    ps._put_pre_pass(ws)
    policy = {"read_roots": ["docs", "upstream", "src", "unit_tests", "tests"],
              "write_mode": "proposal-only"}
    data = ps.assignment(ws, ps.DESIGNER, role_policy=policy)
    ps.put(ws / "assignment.json", json.dumps(data))


def _workspace(tmp_path: Path) -> Path:
    ws = ps.build_workspace(tmp_path, ps.DESIGNER)
    _put_flow(ws)
    _refresh(ws)
    return ws


def _report(ws: Path) -> dict:
    return ps.read_json(ws / ps.PRE_PASS)["records"][0]


def _listed(ws: Path) -> list[str]:
    return [item["path"] for item in _report(ws).get("existing_tests", [])]


@pytest.fixture
def designer(deployed, monkeypatch):
    """Run the design step once and give back what the author was sent."""
    sent: list[dict] = []
    real = authors.scripted

    def recording(profile, case):
        sent.append(case.evidence)
        return real(profile, case)

    monkeypatch.setattr(authors, "scripted", recording)

    def run(ws: Path) -> tuple[object, dict]:
        data = json.loads((ws / "assignment.json").read_text(encoding="utf-8"))
        _, result = run_assignment(data, workspace=ws, install_root=deployed,
                                   output_dir=ws / f"results-{len(sent)}", provider="scripted")
        return result, sent[-1]

    return run


def test_the_folder_of_the_tests_is_found_by_search_not_by_name(tmp_path):
    # covers: DK-900d-1-x
    # angle: reachability
    ws = _workspace(tmp_path)
    ps.put(ws / WORD, "# the availability of a plant\ndef test_it():\n    pass\n")
    second = f"{FLOW_DIR}/test_flow_second.py"
    ps.put(ws / second, f"{_IMPORT}{_BODY}# {'x' * 400}\n")
    _refresh(ws)
    report = _report(ws)
    # both tests that import come before the folder that only mentions the word
    assert _listed(ws) == [FLOW, second, WORD]
    assert report["existing_tests"][0]["helpers"] == [SUPPORT, CONFTEST]
    assert {"path": FLOW_DIR, "exists": True, "found": True} in report["test_dirs"]


def test_the_folder_whose_helpers_the_tests_share_comes_first(tmp_path):
    # covers: DK-900d-1-x
    # angle: discrimination
    ws = _workspace(tmp_path)
    for number in range(4):
        ps.put(ws / f"{FLOW_DIR}/below_{number}/test_below_{number}.py",
               f"from tests.integration.shop_flow import _support\n{_IMPORT}{_BODY}")
    ps.put(ws / "tests/other/test_other_a.py", _IMPORT)
    ps.put(ws / "tests/other/test_other_b.py", _IMPORT)
    _refresh(ws)
    assert _listed(ws)[0] == FLOW
    assert _report(ws)["existing_tests"][0]["helpers"] == [SUPPORT, CONFTEST]


def test_a_common_word_alone_finds_no_test(tmp_path):
    # covers: DK-900d-1-x
    # angle: discrimination
    ws = ps.build_workspace(tmp_path, ps.DESIGNER)
    for ac_id in ps.L2_IDS:
        ps.write_record(ws, {**ps.stored(ws, ac_id), "declared_files": [
            {"path": "src/shop/state.py", "state": "to_be_created"}]})
    ps.put(ws / "tests/a/test_state_word.py", "# the state of the answer\n")
    ps.put(ws / "tests/b/test_package.py", "import src.shop\n")
    _refresh(ws)
    assert _listed(ws) == ["tests/b/test_package.py"]


def test_hidden_folders_and_nested_checkouts_are_not_searched(tmp_path):
    # covers: DK-900d-1-x
    # angle: boundary
    ws = _workspace(tmp_path)
    ps.put(ws / ".cache/tests/test_hidden.py", _IMPORT)
    ps.put(ws / "node_modules/x/tests/test_vendored.py", _IMPORT)
    ps.put(ws / "lanes/other/.git", "gitdir: elsewhere\n")
    ps.put(ws / "lanes/other/tests/test_copy.py", _IMPORT)
    _refresh(ws)
    assert _listed(ws) == [FLOW]


def test_the_projects_test_file_pattern_is_searched(tmp_path):
    # covers: DK-900d-1-x
    # angle: criterion
    ws = _workspace(tmp_path)
    ps.put(ws / "spec/shop_check.py", _IMPORT)
    ps.put(ws / ".claude/skills_config.json",
           json.dumps({"testing_context": {"naming_pattern": "*_check.py"}}))
    _refresh(ws)
    assert _listed(ws) == ["spec/shop_check.py"]


def test_the_designer_is_sent_the_found_tests_and_their_helpers(designer, tmp_path):
    # covers: DK-900d-1-x
    # angle: criterion
    ws = _workspace(tmp_path)
    result, evidence = designer(ws)
    assert result.status.value == "completed"
    assert {DECLARED, FLOW, SUPPORT, CONFTEST} <= set(evidence["files"])


def test_what_is_over_the_bound_is_named_as_not_sent(designer, tmp_path, monkeypatch):
    # covers: DK-900d-1-x
    # angle: boundary
    ws = _workspace(tmp_path)
    more = [f"{FLOW_DIR}/test_flow_{number}.py" for number in range(6)]
    for path in more:
        ps.put(ws / path, f"{_IMPORT}{_BODY}# {'x' * 200}\n")
    _refresh(ws)
    report = _report(ws)
    listed = _listed(ws)
    assert len(listed) == 4
    assert report["existing_tests_not_listed"] == 3
    found = {*listed, SUPPORT, CONFTEST}
    monkeypatch.setattr(design, "FOUND_CHARS", 500)
    _, evidence = designer(ws)
    sent = found & set(evidence["files"])
    assert sum(len(evidence["files"][path]) for path in sent) <= 500
    assert sent != found
    assert found - sent <= set(evidence["files_not_supplied"])
    # the unlisted tests of a found folder do not come back through the word search
    assert not set(evidence["files"]) & (set(more) - set(listed))


def test_no_more_found_files_than_the_bound_are_sent(designer, tmp_path, monkeypatch):
    # covers: DK-900d-1-x
    # angle: boundary
    ws = _workspace(tmp_path)
    monkeypatch.setattr(design, "FOUND_FILES", 1)
    _, evidence = designer(ws)
    assert FLOW in evidence["files"]
    assert {SUPPORT, CONFTEST} <= set(evidence["files_not_supplied"])


def test_a_declared_file_keeps_its_place_before_the_found_tests(designer, tmp_path, monkeypatch):
    # covers: DK-900d-1-x
    # angle: discrimination
    ws = _workspace(tmp_path)
    monkeypatch.setattr(design, "DESIGN_CHARS", (ws / DECLARED).stat().st_size)
    _, evidence = designer(ws)
    assert set(evidence["files"]) == {DECLARED}
    assert {FLOW, SUPPORT} <= set(evidence["files_not_supplied"])


def test_without_existing_tests_the_report_is_as_before(tmp_path):
    # covers: DK-900d-1-x
    # angle: criterion
    ws = ps.build_workspace(tmp_path, ps.DESIGNER)
    report = _report(ws)
    assert set(report) == {"id", "declared_files", "test_dirs", "reference_files"}
    assert report["test_dirs"] == [{"path": "unit_tests/shop", "exists": True}]


def test_a_new_subfolder_below_a_found_folder_is_taken(designer, tmp_path, monkeypatch):
    # covers: DK-900d-1-x
    # angle: criterion
    ws = _workspace(tmp_path)
    stage = family.STAGES["design"]

    def below(case):
        files = {}
        for name, text in design.stand_in_design(case).items():
            data = yaml.safe_load(text)
            for entry in data.get("test_spec") or []:
                entry["target_dir"] = f"{FLOW_DIR}/notify/"
                entry["convention_test_file"] = FLOW
            files[name] = yaml.safe_dump(data, sort_keys=False)
        return files

    monkeypatch.setitem(family.STAGES, "design", stage._replace(stand_in=below))
    result, _ = designer(ws)
    assert result.status.value == "completed"


def test_the_answer_does_not_depend_on_the_line_endings_or_the_run(tmp_path):
    # covers: DK-900d-1-x
    # angle: criterion
    ws = _workspace(tmp_path)
    ps.put(ws / f"{FLOW_DIR}/test_lines.py", _IMPORT + "#\n" * 40)
    ps.put(ws / f"{FLOW_DIR}/test_wide.py", _IMPORT + "#" + "x" * 90 + "\n")
    _refresh(ws)
    first = (ws / ps.PRE_PASS).read_bytes()
    _refresh(ws)
    assert (ws / ps.PRE_PASS).read_bytes() == first
    for path in ws.rglob("*.py"):
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    _refresh(ws)
    assert (ws / ps.PRE_PASS).read_bytes() == first
    assert len(_listed(ws)) == 3
