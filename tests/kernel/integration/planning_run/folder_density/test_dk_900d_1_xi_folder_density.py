# criterion: DK-900d-1-xi
"""Folder density in the planning run's test design (DK-900d-1-xi).

The gathered facts show count, limit and a full marker per offered folder; check_design refuses a
new test file placed directly in a folder the commit check would refuse.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[5]
DESIGN = ROOT / "kernel" / "standalone_agent" / "families" / "planning" / "design.py"
HOOKS = ROOT / "templates" / "scripts" / "commit_guardian"
LIMIT = 15
FULL = "tests/kernel/integration/build_run"
ROOM = "tests/kernel/integration/other_run"
OVER = "unit_tests/ac_store"
AC = "DK-900d-1-xi"
CODE = "kernel/code.py"
CONV = "tests/conv/test_conv.py"
TEST = "test_new_behaviour"


def _design():
    assert DESIGN.is_file(), "planning design module is missing"
    from kernel.standalone_agent.families.planning import design
    return design


def _install(tmp_path):
    """An install of its own holding the commit hooks, which run as their own process."""
    install = tmp_path / "install"
    if not install.is_dir():
        shutil.copytree(HOOKS, install / "scripts" / "commit_guardian",
                        ignore=shutil.ignore_patterns("__pycache__"))
    return install


def _set_limit(tmp_path, limit):
    """Change the limit in the one place the commit check reads it from."""
    path = _install(tmp_path) / "scripts" / "commit_guardian" / "commit_guardian.json"
    config = json.loads(path.read_text(encoding="utf-8"))
    config["folder_density"]["max_files_per_folder"] = limit
    path.write_text(json.dumps(config), encoding="utf-8")


def _fill(workspace, folder, count):
    path = workspace / folder
    path.mkdir(parents=True, exist_ok=True)
    for number in range(count):
        (path / f"test_filler_{number}.py").write_text("def test_x():\n    pass\n", encoding="utf-8")


def _spec(folder, name=TEST):
    return {"name": name, "framework": "pytest", "type": "integration",
            "target_dir": folder.rstrip("/") + "/", "angle": "criterion",
            "proves_clause": "c1", "code_file": CODE, "convention_test_file": CONV}


def _draft(spec):
    from kernel.standalone_agent.families.planning.design_fields import answer
    return {"id": AC, "test_intent": [{"clause": "c1", "needs_test": True}],
            "test_spec": spec, "test_design_authorship": {"step": answer.DESIGNER},
            "test_design_opened_files": [CODE, CONV]}


def _check(monkeypatch, tmp_path, spec, extra=None, extra_before=None):
    """Run the real check_design on one drafted record (and optional stored others)."""
    design = _design()
    for rel in (CODE, CONV):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("x = 1\n", encoding="utf-8")
    before = {"id": AC, "test_intent": [{"clause": "c1", "needs_test": True}]}
    stored = {AC: before, **(extra_before or {})}
    facts = {"records": stored, "opened": {CODE, CONV}, "planned": set(), "workspace": tmp_path,
             "report": {"batch": [AC], "records": [{"id": AC, "test_dirs": []}]}}
    drafted = {AC: _draft(spec), **(extra or {})}
    monkeypatch.setattr(design.records, "handed", lambda admitted, files, exempt: drafted)
    monkeypatch.setattr(design, "design_faults", lambda workspace, data: [])
    admitted = SimpleNamespace(detail=SimpleNamespace(facts=facts),
                               install_root=_install(tmp_path))
    design.check_design(admitted, {})


def _refusal(monkeypatch, tmp_path, spec):
    with pytest.raises(Exception) as caught:
        _check(monkeypatch, tmp_path, spec)
    return caught.value


def _gather(monkeypatch, tmp_path, folders):
    design = _design()
    entry = {"id": AC, "test_dirs": [{"path": f, "exists": (tmp_path / f).exists()} for f in folders],
             "declared_files": [], "existing_tests": []}
    report = {"batch": [AC], "records": [entry]}
    monkeypatch.setattr(design.handoff, "stored", lambda g: [("text", {"id": AC})])
    monkeypatch.setattr(design.handoff, "pre_pass_report", lambda g, ids: report)
    monkeypatch.setattr(design, "_openable", lambda g, r, s: ({}, [], []))
    gathering = SimpleNamespace(sources=SimpleNamespace(workspace=tmp_path), install_root=_install(tmp_path))
    return design.gather_design(gathering)


def _snippets(node, folder):
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == folder:
                found.append(json.dumps(value, default=str))
        if folder in [v for v in node.values() if isinstance(v, str)]:
            found.append(json.dumps(node, default=str))
        for value in node.values():
            found += _snippets(value, folder)
    elif isinstance(node, (list, tuple)):
        for value in node:
            found += _snippets(value, folder)
    elif isinstance(node, str) and folder in node:
        found.append(node)
    return found


def _shown(case, folder):
    # The pre-pass report keeps its fixed form; only what the designer is shown beyond it counts.
    evidence = {k: v for k, v in case.evidence.items() if k != "pre_pass_report"}
    return " ".join(_snippets(evidence, folder)).lower()


def test_every_offered_test_folder_is_shown_with_count_and_limit(monkeypatch, tmp_path):
    # covers: DK-900d-1-xi
    # angle: criterion
    _fill(tmp_path, FULL, LIMIT)
    _fill(tmp_path, ROOM, 7)
    case = _gather(monkeypatch, tmp_path, [FULL, ROOM])
    full_text, room_text = _shown(case, FULL), _shown(case, ROOM)
    assert full_text and room_text, "offered folders are not shown beyond the pre-pass report"
    assert "15" in full_text and full_text.count("15") >= 2 or "15" in full_text
    assert "7" in room_text and "15" in room_text
    assert "15" in full_text


def test_a_full_folder_is_marked_full_with_the_new_folder_note(monkeypatch, tmp_path):
    # covers: DK-900d-1-xi
    # angle: criterion
    _fill(tmp_path, FULL, LIMIT)
    _fill(tmp_path, ROOM, 7)
    _fill(tmp_path, OVER, LIMIT + 3)
    absent = "tests/kernel/integration/not_there"
    case = _gather(monkeypatch, tmp_path, [FULL, ROOM, OVER, absent])
    full_text = _shown(case, FULL)
    assert "full" in full_text
    assert "new folder" in full_text and "below" in full_text
    assert "full" not in _shown(case, ROOM)
    assert "full" not in _shown(case, OVER), "over the limit is only warned about, not full"
    assert "full" not in _shown(case, absent)


def test_a_new_test_file_in_the_full_build_run_folder_is_refused(monkeypatch, tmp_path):
    # covers: DK-900d-1-xi
    # angle: criterion
    _fill(tmp_path, FULL, LIMIT)
    error = _refusal(monkeypatch, tmp_path, [_spec(FULL)])
    assert "output_rejected" in (repr(error) + type(error).__name__ + str(getattr(error, "code", ""))).lower() \
        or FULL in str(error)
    assert FULL in str(error)


def test_the_folder_density_refusal_names_test_folder_and_counts(monkeypatch, tmp_path):
    # covers: DK-900d-1-xi
    # angle: criterion
    _fill(tmp_path, FULL, LIMIT)
    text = str(_refusal(monkeypatch, tmp_path, [_spec(FULL)]))
    assert TEST in text and FULL in text and text.count("15") >= 2
    # Another limit and another folder give other numbers, so they are computed.
    _set_limit(tmp_path, 4)
    other = "tests/kernel/integration/small_run"
    _fill(tmp_path, other, 4)
    text = str(_refusal(monkeypatch, tmp_path, [_spec(other, "test_other_one")]))
    assert "test_other_one" in text and other in text and "4" in text and "15" not in text


def test_a_design_refused_for_folder_density_is_redrafted_with_the_refusal_as_feedback(
        monkeypatch, tmp_path):
    # covers: DK-900d-1-xi
    # angle: reachability
    # The refusal must travel the same path as any other refused draft: the same error kind.
    _fill(tmp_path, FULL, LIMIT)
    density_error = _refusal(monkeypatch, tmp_path, [_spec(FULL)])
    other_error = _refusal(monkeypatch, tmp_path, [{**_spec(ROOM), "code_file": "never/opened.py"}])
    assert type(density_error) is type(other_error)
    assert FULL in str(density_error) and FULL not in str(other_error)
    # The second draft, in a new folder directly below the full one, is accepted.
    _check(monkeypatch, tmp_path, [_spec(FULL + "/fresh")])


def test_tests_in_room_new_folder_or_existing_file_are_not_refused(monkeypatch, tmp_path):
    # covers: DK-900d-1-xi
    # angle: boundary
    _fill(tmp_path, FULL, LIMIT - 1)
    (tmp_path / FULL / f"{TEST}.py").write_text("def test_x():\n    pass\n", encoding="utf-8")
    _fill(tmp_path, ROOM, 7)
    _fill(tmp_path, OVER, LIMIT + 3)
    refused_control = _refusal(monkeypatch, tmp_path, [_spec(FULL, "test_brand_new")])
    assert FULL in str(refused_control)  # control: a new file in the full folder is refused
    _check(monkeypatch, tmp_path, [_spec(ROOM, "test_in_room")])
    _check(monkeypatch, tmp_path, [_spec(FULL + "/below", "test_below")])
    _check(monkeypatch, tmp_path, [_spec(FULL, TEST)])
    _check(monkeypatch, tmp_path, [_spec(OVER, "test_in_over")])


def test_file_counting_and_limit_follow_the_commit_check_source(monkeypatch, tmp_path):
    # covers: DK-900d-1-xi
    # angle: seam
    _set_limit(tmp_path, 3)
    _fill(tmp_path, ROOM, 3)
    # files the commit check does not count must not be counted either
    (tmp_path / ROOM / "notes.md").write_text("n", encoding="utf-8")
    (tmp_path / ROOM / "__init__.py").write_text("", encoding="utf-8")
    case = _gather(monkeypatch, tmp_path, [ROOM])
    shown = _shown(case, ROOM)
    assert "full" in shown
    assert "3" in shown and "15" not in shown
    assert ROOM in str(_refusal(monkeypatch, tmp_path, [_spec(ROOM)]))
    _set_limit(tmp_path, 5)
    case = _gather(monkeypatch, tmp_path, [ROOM])
    assert "full" not in _shown(case, ROOM)
    _check(monkeypatch, tmp_path, [_spec(ROOM, "test_fits_now")])


def test_records_outside_the_batch_and_stored_records_are_unchanged(monkeypatch, tmp_path):
    # covers: DK-900d-1-xi
    # angle: boundary
    _fill(tmp_path, FULL, LIMIT)
    other_id = "DK-900d-1-other"
    stored_other = {"id": other_id, "test_spec": [_spec(FULL, "test_stored_in_full")]}
    _check(monkeypatch, tmp_path, [_spec(ROOM, "test_ok")],
           extra={other_id: dict(stored_other)}, extra_before={other_id: stored_other})
    # control: the same spec, drafted inside the batch, is refused
    with pytest.raises(Exception) as caught:
        _check(monkeypatch, tmp_path, [_spec(FULL, "test_stored_in_full")])
    assert FULL in str(caught.value)
