"""One project per test: the checkout's kernel with a minimal install and its own run root."""

from __future__ import annotations

import pytest

from tests.kernel.integration.run_start import _support as sup
from tests.kernel.run_list_support import make_install


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    install, log_root = make_install(tmp_path)
    made = sup.Project(sup.ROOT, install, log_root, tmp_path)
    try:
        yield made
    finally:
        made.stop()
