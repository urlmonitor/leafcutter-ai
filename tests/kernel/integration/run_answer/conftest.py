"""One project per test: minimal install, own run root, own user config folder, plain terminal."""

from __future__ import annotations

import os

import pytest

from tests.kernel.integration.run_answer import _support as sup
from tests.kernel.run_list_support import make_install


@pytest.fixture
def project(tmp_path, monkeypatch, capsys):
    for name in list(os.environ):
        if name.upper().startswith(("CLAUDE", "CODEX")):
            monkeypatch.delenv(name)  # the suite itself may run inside an agent session
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    install, log_root = make_install(tmp_path)
    made = sup.Project(install, log_root, tmp_path, monkeypatch, capsys)
    try:
        yield made
    finally:
        made.stop()
