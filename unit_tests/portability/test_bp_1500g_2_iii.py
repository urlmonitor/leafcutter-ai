"""
MODULE: unit_tests/portability/test_bp_1500g_2_iii.py
GOAL: AC BP-1500g-2-iii, first scenario -- an edit to a shipped item survives
    the build when the project holds copies instead of links.
AC: docs/acceptance-criteria/build_pipeline/BP-1500-honest-builds/BP-1500g-2-iii.yaml

Real `build.py` subprocesses: one shared initial build plus two rebuilds that
every test in this file only reads.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import NamedTuple

import pytest

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

import _bp1500g2iii_harness as h  # noqa: E402


class _Run(NamedTuple):
    output: str
    files: dict[str, bytes]
    mappings: dict[str, dict[str, str]]


class _Scenario(NamedTuple):
    shared: h.Shared
    edits: dict[h.Item, bytes]
    skill_folder: dict[str, bytes]
    runs: tuple[_Run, _Run]


@pytest.fixture(scope="module")
def scenario() -> _Scenario:
    shared = h.shared_project()
    target = h.clone(shared)
    edits = {item: h.edit(target, item) for item in h.ALL_EDITED}
    skill_folder = h.folder(h.state(target), ".claude/skills/ac-audit")
    cache = target / ".claude" / "skills" / shared.changed["skills"].name / "__pycache__"
    cache.mkdir()
    (cache / "x.pyc").write_bytes(b"used, not edited")

    runs = []
    for _ in range(2):
        output = h.build(shared, target)
        manifest = json.loads((target / ".build_manifest.json").read_text(encoding="utf-8"))
        runs.append(_Run(output, h.state(target), manifest["output_mappings"]))
    h.assert_v2_reached_output(shared, runs[0].files)
    return _Scenario(shared, edits, skill_folder, (runs[0], runs[1]))


def test_bp_1500g_2_iii_edits_in_all_five_families_survive_two_rebuilds(scenario) -> None:
    # covers: BP-1500g-2-iii
    # angle: discrimination
    lost = [
        f"run {number}: {item.installed}"
        for number, run in enumerate(scenario.runs, start=1)
        for item, content in scenario.edits.items()
        if run.files.get(item.installed) != content
    ]
    assert not lost, f"adopter edits did not survive: {lost}"


def test_bp_1500g_2_iii_an_edited_skill_folder_is_left_whole(scenario) -> None:
    # covers: BP-1500g-2-iii
    # angle: boundary
    before = scenario.skill_folder
    for number, run in enumerate(scenario.runs, start=1):
        after = h.folder(run.files, ".claude/skills/ac-audit")
        changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
        assert not changed, f"run {number} changed files in the edited skill folder: {changed}"


def test_bp_1500g_2_iii_the_record_does_not_take_over_a_kept_item(scenario) -> None:
    # covers: BP-1500g-2-iii
    # angle: real_artifact
    taken = []
    for number, run in enumerate(scenario.runs, start=1):
        for item, content in scenario.edits.items():
            recorded = run.mappings[item.installed]["expected_output_hash"]
            adopter = hashlib.sha256(content.replace(b"\r\n", b"\n")).hexdigest()
            if recorded.split(":")[-1] == adopter:
                taken.append(f"run {number}: {item.installed}")
    assert not taken, f"the record took over the adopter's content: {taken}"
    lost = [i.installed for i, c in scenario.edits.items() if scenario.runs[1].files.get(i.installed) != c]
    assert not lost, f"kept items are not there for the record to describe: {lost}"


def test_bp_1500g_2_iii_each_run_names_every_edited_item_exactly_once(scenario) -> None:
    # covers: BP-1500g-2-iii
    # angle: criterion
    for run in scenario.runs:
        h.assert_named_once(scenario.shared, run.output, h.ALL_EDITED)
        notices = [ln for ln in run.output.splitlines() if ln.startswith(h.NOTICE_PREFIX)]
        announced = [
            ln
            for ln in notices
            for item in h.ALL_EDITED
            if f"/{item.family}/{item.name}/" in ln
            or f"/{item.family}/{item.name}." in ln
        ]
        assert not announced, f"a kept item is announced as replaced: {announced}"


def test_bp_1500g_2_iii_a_name_shared_by_two_families_can_be_told_apart(scenario) -> None:
    # covers: BP-1500g-2-iii
    # angle: boundary
    for run in scenario.runs:
        agent = [t for t, _ in h.lines_for(scenario.shared, run.output, h.AGENT_COMMIT)]
        command = [t for t, _ in h.lines_for(scenario.shared, run.output, h.COMMAND_COMMIT)]
        lines = h.collision_lines(run.output)
        assert len(agent) == 1 and len(command) == 1, f"agent {agent}, command {command}: {lines}"
        assert agent != command, lines
        assert "agents" in agent[0].split("/") and "commands" in command[0].split("/"), lines


def test_bp_1500g_2_iii_the_stated_winner_holds_on_the_mirror_and_the_output_keeps_the_package_version(
    scenario,
) -> None:
    # covers: BP-1500g-2-iii
    # angle: seam
    for number, run in enumerate(scenario.runs, start=1):
        wrong = [
            item.mirror
            for item, content in scenario.edits.items()
            if item.mirror and run.files.get(item.mirror) != content
        ]
        assert not wrong, f"run {number}: mirror does not hold the adopter's bytes: {wrong}"
        mirrored_skill = {
            k.replace(".gemini/", ".claude/", 1): v
            for k, v in h.folder(run.files, ".gemini/skills/ac-audit").items()
        }
        assert mirrored_skill == scenario.skill_folder, f"run {number}: skill mirror differs"
        assert f".gemini/workflows/{h.WORKFLOW.rel}" not in run.files
        leaked = [i.output for i, c in scenario.edits.items() if run.files[i.output] == c]
        assert not leaked, f"run {number}: adopter content in the output root: {leaked}"


def test_bp_1500g_2_iii_unedited_items_are_updated_and_never_named(scenario) -> None:
    # covers: BP-1500g-2-iii
    # angle: discrimination
    first = scenario.runs[0].files
    edited = {(item.family, item.name) for item in h.ALL_EDITED}
    checked, stale = 0, []
    for key, content in first.items():
        if not key.startswith(".leafcutter/"):
            continue
        _, family, rel = key.split("/", 2)
        if (family, h.Item(family, rel).name) in edited:
            continue
        checked += 1
        if first.get(f".claude/{family}/{rel}") != content:
            stale.append(f"{family}/{rel}")
    assert checked > len(h.FAMILIES), "premise broken: nothing compared"
    assert not stale, f"unedited items not at the package's current version: {stale}"
    for run in scenario.runs:
        unexpected = [
            line
            for line in h.collision_lines(run.output)
            if not any(line in h.lines_for(scenario.shared, run.output, i) for i in h.ALL_EDITED)
        ]
        assert not unexpected, f"collision named for an unedited item: {unexpected}"
