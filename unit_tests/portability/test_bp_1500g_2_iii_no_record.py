"""
MODULE: unit_tests/portability/test_bp_1500g_2_iii_no_record.py
GOAL: AC BP-1500g-2-iii, second scenario -- with no usable record of the
    previous install, a differing item is kept and named.
AC: docs/acceptance-criteria/build_pipeline/BP-1500-honest-builds/BP-1500g-2-iii.yaml

The copy layout is reached through the CONFIG route here
(`shim_strategy: copy`, LEAFCUTTER_SHIM_STRATEGY unset).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import NamedTuple

import pytest

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

import _bp1500g2iii_harness as h  # noqa: E402


class _Scenario(NamedTuple):
    shared: h.Shared
    differing: tuple[h.Item, ...]
    before: dict[str, bytes]
    first: tuple[str, dict[str, bytes]]
    second: tuple[str, dict[str, bytes]]


def _use_config_route(target: Path) -> None:
    path = target / ".claude" / "skills_config.json"
    config = json.loads(path.read_text(encoding="utf-8"))
    config["shim_strategy"] = "copy"
    path.write_text(json.dumps(config), encoding="utf-8")


def _assert_kept(before: dict[str, bytes], after: dict[str, bytes], items) -> None:
    changed = []
    for item in items:
        prefix = f".claude/skills/{item.name}"
        if item.family == "skills":
            old, new = h.folder(before, prefix), h.folder(after, prefix)
            changed += sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))
        elif after.get(item.installed) != before[item.installed]:
            changed.append(item.installed)
    assert not changed, f"items were not kept byte for byte: {changed}"


@pytest.fixture(scope="module")
def no_manifest() -> _Scenario:
    shared = h.shared_project()
    target = h.clone(shared)
    _use_config_route(target)
    h.edit(target, h.AGENT)
    h.edit(target, h.SKILL)
    (target / ".build_manifest.json").unlink()
    before = h.state(target)
    runs = []
    for _ in range(2):
        output = h.build(shared, target, strategy=None)
        runs.append((output, h.state(target)))
    h.assert_v2_reached_output(shared, runs[0][1])
    differing = (h.AGENT, h.SKILL, *shared.changed.values())
    return _Scenario(shared, differing, before, runs[0], runs[1])


def test_bp_1500g_2_iii_without_a_manifest_a_differing_item_is_kept(no_manifest) -> None:
    # covers: BP-1500g-2-iii
    # angle: discrimination
    _assert_kept(no_manifest.before, no_manifest.first[1], no_manifest.differing)


def test_bp_1500g_2_iii_without_a_manifest_each_kept_item_is_named_once_and_identical_items_are_silent(
    no_manifest,
) -> None:
    # covers: BP-1500g-2-iii
    # angle: criterion
    h.assert_named_once(no_manifest.shared, no_manifest.first[0], no_manifest.differing)


def test_bp_1500g_2_iii_an_item_kept_without_a_record_is_still_kept_on_the_next_run(
    no_manifest,
) -> None:
    # covers: BP-1500g-2-iii
    # angle: seam
    output, files = no_manifest.second
    _assert_kept(no_manifest.before, files, no_manifest.differing)
    h.assert_named_once(no_manifest.shared, output, no_manifest.differing)


def test_bp_1500g_2_iii_an_item_with_no_entry_in_a_readable_record_is_kept() -> None:
    # covers: BP-1500g-2-iii
    # angle: boundary
    shared = h.shared_project()
    target = h.clone(shared)
    h.edit(target, h.AGENT)
    command = shared.changed["commands"]
    unrecorded = (h.AGENT, command)

    manifest_path = target / ".build_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for item in unrecorded:
        keys = [k for k in (item.installed, item.mirror) if k in manifest["output_mappings"]]
        assert item.installed in keys, f"premise: no record entry for {item.installed}"
        for key in keys:
            del manifest["output_mappings"][key]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    before = h.state(target)
    output = h.build(shared, target)
    after = h.state(target)
    h.assert_v2_reached_output(shared, after)
    _assert_kept(before, after, unrecorded)
    for item in shared.changed.values():
        if item != command:
            h.assert_current_version(after, item)
    h.assert_named_once(shared, output, unrecorded)
