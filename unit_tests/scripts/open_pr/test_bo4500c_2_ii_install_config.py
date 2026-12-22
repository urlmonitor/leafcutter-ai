"""
MODULE: unit_tests/scripts/open_pr/test_bo4500c_2_ii_install_config.py
GOAL: BO-4500c-2-ii - an install configuration the step cannot read is never taken to mean "no
    account named", a malformed account is refused, and the configuration is found in a real
    consumer install layout (not only in the package workspace).
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500c_support as S  # noqa: E402

CONFIG_RELPATH = ".leafcutter/derived_skills_config.json"


def _world(tmp_path: Path, name: str = "w") -> S.World:
    root = tmp_path / name
    root.mkdir()
    return S.World(root)


def _make_unreadable(world: S.World, kind: str) -> Path:
    path = world.workspace / CONFIG_RELPATH
    if path.is_dir():
        path.rmdir()
    path.parent.mkdir(parents=True, exist_ok=True)
    if kind == "directory":
        path.mkdir()
    elif kind == "invalid_json":
        path.write_text('{"github_delivery": {"account": ')
    elif kind == "json_array":
        path.write_text('["octo-maintainer"]')
    elif kind == "no_permission":
        path.write_text(json.dumps({"github_delivery": {"account": S.ACCOUNT}}))
        path.chmod(0)
    return path


KINDS = ("directory", "invalid_json", "json_array", "no_permission")


def _applicable(kind: str) -> bool:
    return not (kind == "no_permission" and hasattr(os, "geteuid") and os.geteuid() == 0)


def test_unreadable_or_non_json_install_config_is_failed_step_config_unreadable(tmp_path):
    # covers: BO-4500c-2-ii
    # angle: discrimination
    ran = 0
    for kind in KINDS:
        if not _applicable(kind):
            continue
        world = _world(tmp_path, kind)
        path = _make_unreadable(world, kind)
        try:
            ans = S.run_answer(world)
        finally:
            if kind == "no_permission":
                path.chmod(0o644)
        assert ans["status"] == "failed" and ans["reason_code"] == "step_config_unreadable", (kind, ans)
        assert path.name in ans["reason"], (kind, ans["reason"])
        ran += 1
    assert ran >= 3
    control = _world(tmp_path, "control")
    control.name_account()
    assert S.run_answer(control)["status"] == "opened"


def test_unreadable_install_config_has_no_side_effects(tmp_path):
    # covers: BO-4500c-2-ii
    # angle: criterion
    for kind in KINDS:
        if not _applicable(kind):
            continue
        world = _world(tmp_path, kind)
        path = _make_unreadable(world, kind)
        refs = world.origin_refs()
        try:
            ans = S.run_answer(world)
        finally:
            if kind == "no_permission":
                path.chmod(0o644)
        assert ans["reason_code"] == "step_config_unreadable", (kind, ans)
        assert "switch" not in world.kinds(), kind
        S.assert_nothing_left(world, refs)
        assert world.state()["created"] == []


def test_unreadable_enclosing_install_config_is_failed_not_no_account_named(tmp_path):
    # covers: BO-4500c-2-ii
    # angle: discrimination
    # An enclosing install (the workspace's parent) whose configuration exists but cannot be
    # read must fail the step, never fall through to "no install configuration, no account named".
    world = _world(tmp_path, "enclosing_bad")
    enclosing = world.workspace.parent / ".claude" / "skills_config.json"
    enclosing.parent.mkdir(parents=True, exist_ok=True)
    enclosing.write_text('{"top_level_packages": [')
    refs = world.origin_refs()
    ans = S.run_answer(world)
    assert ans["status"] == "failed" and ans["reason_code"] == "step_config_unreadable", ans
    assert enclosing.name in ans["reason"], ans["reason"]
    assert "switch" not in world.kinds()
    S.assert_nothing_left(world, refs)
    # control: a readable enclosing configuration that does not name the workspace is passed over
    control = _world(tmp_path, "enclosing_ok")
    other = control.workspace.parent / ".claude" / "skills_config.json"
    other.parent.mkdir(parents=True, exist_ok=True)
    other.write_text(json.dumps({"top_level_packages": ["someone-else"],
                                 "github_delivery": {"account": S.OTHER}}))
    ok = S.run_answer(control)
    assert ok["status"] == "opened", ok
    assert "switch" not in control.kinds()


@pytest.mark.parametrize("config, key, found", [
    ({"github_delivery": {"account": ""}}, "account", ""),
    ({"github_delivery": {"account": 42}}, "account", "42"),
    ({"github_delivery": {"account": ["octo-maintainer"]}}, "account", "octo-maintainer"),
    ({"github_delivery": "octo-maintainer"}, "github_delivery", "octo-maintainer"),
    ({"github_delivery": ["a", "b"]}, "github_delivery", "b"),
])
def test_non_string_or_empty_account_is_refused_account_config_invalid_naming_key_and_value(
        tmp_path, config, key, found):
    # covers: BO-4500c-2-ii
    # angle: criterion
    world = _world(tmp_path)
    world.write_install_config(config)
    ans = S.run_answer(world)
    assert ans["status"] == "refused" and ans["reason_code"] == "policy_account_config_invalid", ans
    assert key in ans["reason"], ans["reason"]
    assert found in ans["reason"], ans["reason"]


def test_empty_string_account_is_not_read_as_no_account_named(tmp_path):
    # covers: BO-4500c-2-ii
    # angle: discrimination
    empty = _world(tmp_path, "empty")
    empty.write_install_config({"github_delivery": {"account": ""}})
    refs = empty.origin_refs()
    ans = S.run_answer(empty)
    assert ans["status"] == "refused" and ans["reason_code"] == "policy_account_config_invalid", ans
    assert "switch" not in empty.kinds()
    S.assert_nothing_left(empty, refs)
    for name, content in (("absent_key", {"github_delivery": {}}), ("null", {"github_delivery": {"account": None}})):
        world = _world(tmp_path, name)
        world.write_install_config(content)
        assert S.run_answer(world)["status"] == "opened", name
        assert "switch" not in world.kinds(), name


@pytest.mark.shared_layout_reader
def test_consumer_layout_install_config_is_found_and_the_account_switched(tmp_path, shared_reference_layout):
    # covers: BO-4500c-2-ii
    # angle: reachability
    layout = Path(shared_reference_layout)
    candidates = [layout / "scripts" / "open_pr.py", layout / ".leafcutter" / "scripts" / "open_pr.py"]
    deployed = next((c for c in candidates if c.exists()), None)
    assert deployed is not None, f"the build must deploy scripts/open_pr.py; looked in {candidates}"
    world = _world(tmp_path)
    consumer = world.workspace
    # a private consumer copy of the deployed step (the shared layout itself is never written)
    install_root = deployed.parent.parent
    rel = install_root.relative_to(layout)
    target = consumer / rel
    target.mkdir(parents=True, exist_ok=True)
    for sub in ("scripts", "config"):
        if (install_root / sub).exists():
            shutil.copytree(install_root / sub, target / sub, symlinks=True, dirs_exist_ok=True,
                            ignore_dangling_symlinks=True)
    config_dir = next((d for d in (".claude", ".gemini", ".cursor", ".github", ".cline")
                       if (layout / d / "skills_config.json").exists()), ".claude")
    (consumer / config_dir).mkdir(exist_ok=True)
    (consumer / config_dir / "skills_config.json").write_text(
        json.dumps({"github_delivery": {"account": S.ACCOUNT}}))
    script = target / "scripts" / "open_pr.py"
    outside = tmp_path / "outside_the_package"
    outside.mkdir()
    ans = S.answer_of(world.run(script=script, cwd=outside))
    assert ans["status"] == "opened" and ans["account"] == S.ACCOUNT, ans
    assert "switch" in world.kinds()
    # resolution order: the derived file wins over <d>/skills_config.json
    world.set_state(hosts={"github.com": {"logged_in": [S.OTHER, S.ACCOUNT, "octo-alpha"], "active": S.ACCOUNT}})
    world.write_install_config({"github_delivery": {"account": "octo-alpha"}})
    again = S.answer_of(world.run(script=script, cwd=outside))
    assert again["account"] == "octo-alpha", again
