"""The installs the tests of this folder replace the workspace maker in."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from tests.kernel.integration.build_run import _support as build
from tests.kernel.integration.planning_run import _support as sup


@pytest.fixture
def project(shared_reference_layout, tmp_path, monkeypatch) -> sup.Project:
    """A planning project on an install of its own, so that its maker can be replaced."""
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    install = tmp_path / "consumer" / ".leafcutter"
    shutil.copytree(shared_reference_layout / ".leafcutter", install)
    shutil.copyfile(sup.HERE / "_commit_stand_in.py", install / "scripts" / "commit_changes.py")
    return sup.make_project(install, tmp_path)


@pytest.fixture
def build_install(shared_reference_layout, tmp_path, tmp_path_factory) -> Path:
    """A build install of this test's own.

    `build.install_copy` hands one copy to every caller in the process, so a maker replaced in
    it would reach other tests, and it would vanish with the folder of the test that made it.
    """
    shared = build.install_copy(
        Path(shared_reference_layout), tmp_path_factory.mktemp("build-install"))
    install = tmp_path / "consumer" / ".leafcutter"
    shutil.copytree(shared, install)
    return install
