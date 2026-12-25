"""DK-700a-5-xi / -vii: no spelling of a path reaches a test or a protected file.

Targets and destinations are checked as the files they really name, not as the strings the
caller typed. Every refusal is observed through cli.main: one receipt, no host call (nothing
read into a prompt), nothing written.
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

from unit_tests.standalone_agent.build_pair import _build_pair_support as s

pytestmark = pytest.mark.shared_layout_mutator

ROLES = [s.WRITER, s.CODER]
ANYWHERE = {"read_roots": ["."], "write_mode": "proposal-only"}
PROTECTED_TEXT = "PROTECTED_MARKER = 1\n"


def _workspace(tmp_path: Path, role: str) -> Path:
    workspace = s.build_workspace(tmp_path, role)
    for name in ("unit_tests/shop/helper.py", ".leafcutter/k.py", ".git/k.py",
                 "docs/acceptance-criteria/z.py"):
        s.put(workspace / name, PROTECTED_TEXT)
    return workspace


def _assert_target_refused(deployed, workspace, role, target, monkeypatch, capsys):
    contents = None if role == s.WRITER else {target: s.code_text()}
    calls = s.fake_claude(monkeypatch, s.reply(role, contents))
    before = s.sources(workspace)

    code, receipt = s.cli_run(deployed, workspace, role, monkeypatch, capsys,
                              targets=[target], role_policy=ANYWHERE)

    s.assert_refused(code, receipt, (2,))
    assert calls == [], "the aliased file must not be read into a prompt"
    assert s.published(workspace / "results") == []
    after = s.sources(workspace)
    after.pop("assignment.json")
    before.pop("assignment.json")
    assert after == before


@pytest.mark.parametrize("role", ROLES)
def test_plain_target_is_accepted_under_the_same_read_roots(
    deployed, tmp_path, monkeypatch, capsys, role,
):
    # covers: DK-700a-5-xi
    # angle: criterion
    workspace = _workspace(tmp_path, role)
    s.fake_claude(monkeypatch, s.reply(role))
    code, receipt = s.cli_run(deployed, workspace, role, monkeypatch, capsys,
                              role_policy=ANYWHERE)
    assert (code, receipt["status"]) == (0, "completed"), receipt


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("target", [
    ".leafcutter./k.py", ".leafcutter /k.py", ".git./k.py", ".git /k.py",
    "docs/acceptance-criteria./z.py", "docs./acceptance-criteria/z.py",
])
def test_protected_folder_alias_target_is_refused(
    deployed, tmp_path, monkeypatch, capsys, role, target,
):
    # covers: DK-700a-5-xi
    # angle: failure
    workspace = _workspace(tmp_path, role)
    _assert_target_refused(deployed, workspace, role, target, monkeypatch, capsys)


@pytest.mark.parametrize("target", [
    "unit_tests./shop/helper.py", "unit_tests /shop/helper.py",
])
def test_coder_test_folder_alias_target_is_refused(
    deployed, tmp_path, monkeypatch, capsys, target,
):
    # covers: DK-700a-5-xi
    # angle: failure
    workspace = _workspace(tmp_path, s.CODER)
    _assert_target_refused(deployed, workspace, s.CODER, target, monkeypatch, capsys)


@pytest.mark.parametrize("name", [
    "unit_tests/shop/sub./test_alias.py", "unit_tests/shop/sub /test_alias.py",
])
def test_writer_proposal_with_trailing_dot_or_space_part_is_refused(
    deployed, tmp_path, monkeypatch, capsys, name,
):
    # covers: DK-700a-5-xi
    # angle: failure
    workspace = _workspace(tmp_path, s.WRITER)
    s.fake_claude(monkeypatch, s.reply(s.WRITER, {name: s.sample_test()}))
    code, receipt = s.cli_run(deployed, workspace, s.WRITER, monkeypatch, capsys)
    s.assert_refused(code, receipt, (4,))
    assert s.published(workspace / "results") == []


def _short_name(path: Path) -> str:
    """The 8.3 name of ``path``'s last part, or skip where the volume makes none."""
    if sys.platform != "win32":  # the form mypy understands on every platform
        pytest.skip("8.3 short names exist only on Windows")
    import ctypes

    buffer = ctypes.create_unicode_buffer(1024)
    if not ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, 1024):
        pytest.skip("the short name could not be read")
    short = Path(buffer.value).name
    if short.lower() == path.name.lower():
        pytest.skip("8.3 short names are disabled on this volume")
    return short


@pytest.mark.parametrize("folder,rest", [("unit_tests", "shop/helper.py"), (".leafcutter", "k.py")])
def test_coder_short_name_alias_target_is_refused(
    deployed, tmp_path, monkeypatch, capsys, folder, rest,
):
    # covers: DK-700a-5-xi
    # angle: failure
    workspace = _workspace(tmp_path, s.CODER)
    target = f"{_short_name(workspace / folder)}/{rest}"
    _assert_target_refused(deployed, workspace, s.CODER, target, monkeypatch, capsys)


def _link_folder(link: Path, to: Path) -> None:
    """A directory symlink, or a junction on Windows; skip where neither can be made."""
    try:
        os.symlink(to, link, target_is_directory=True)
        return
    except (OSError, NotImplementedError):
        pass
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(to)], capture_output=True)
    if not link.exists():
        pytest.skip("this platform cannot make a junction or symlink")


@pytest.mark.parametrize("folder,rest", [("unit_tests", "shop/helper.py"), (".leafcutter", "k.py")])
def test_coder_target_through_a_folder_link_is_refused(
    deployed, tmp_path, monkeypatch, capsys, folder, rest,
):
    # covers: DK-700a-5-xi
    # angle: failure
    workspace = _workspace(tmp_path, s.CODER)
    _link_folder(workspace / "src" / "lnk", workspace / folder)
    _assert_target_refused(deployed, workspace, s.CODER, f"src/lnk/{rest}", monkeypatch, capsys)


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("target", [
    "src/shop/a\0b.py", "src/shop/a\nb.py", "src/shop/a\tb.py", "src/shop/a\x01b.py",
], ids=["nul", "newline", "tab", "x01"])
def test_control_character_in_a_target_is_refused(
    deployed, tmp_path, monkeypatch, capsys, role, target,
):
    # covers: DK-700a-5-xi
    # angle: failure
    workspace = _workspace(tmp_path, role)
    _assert_target_refused(deployed, workspace, role, target, monkeypatch, capsys)


@pytest.mark.parametrize("store", ["acceptance-criteria", "product-truth"])
def test_coder_output_docs_cannot_write_into_a_canonical_store(
    deployed, tmp_path, monkeypatch, capsys, store,
):
    # covers: DK-700a-5-xi
    # angle: failure
    workspace = s.build_workspace(tmp_path, s.CODER)
    target = f"{store}/x.py"
    s.fake_claude(monkeypatch, s.reply(s.CODER, {target: s.code_text()}))
    code, receipt = s.cli_run(deployed, workspace, s.CODER, monkeypatch, capsys,
                              output="docs", targets=[target], role_policy=ANYWHERE)
    assert not (workspace / "docs" / target).exists(), receipt
    s.assert_refused(code, receipt, (2, 4))


def test_writer_output_docs_cannot_write_into_the_criteria_store(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5-xi
    # angle: failure
    workspace = s.build_workspace(tmp_path, s.WRITER)
    record = s.ac_record()
    record["test_spec"][0]["target_dir"] = "acceptance-criteria/tests/"
    s.put(workspace / "docs/acceptance-criteria/plant-shop" / f"{s.AC_ID}.yaml",
          yaml.safe_dump(record, sort_keys=False))
    name = "acceptance-criteria/tests/test_x.py"
    s.fake_claude(monkeypatch, s.reply(s.WRITER, {name: s.sample_test()}))
    code, receipt = s.cli_run(deployed, workspace, s.WRITER, monkeypatch, capsys, output="docs")
    assert not (workspace / "docs" / name).exists(), receipt
    s.assert_refused(code, receipt, (2, 4))


@pytest.mark.parametrize("role", ROLES)
def test_new_target_outside_the_read_roots_is_refused(
    deployed, tmp_path, monkeypatch, capsys, role,
):
    # covers: DK-700a-5-vii
    # angle: failure
    workspace = s.build_workspace(tmp_path, role)
    contents = None if role == s.WRITER else {"other/new.py": s.code_text()}
    calls = s.fake_claude(monkeypatch, s.reply(role, contents))
    code, receipt = s.cli_run(deployed, workspace, role, monkeypatch, capsys,
                              targets=["other/new.py"])
    s.assert_refused(code, receipt, (2,))
    assert calls == [] and s.published(workspace / "results") == []
