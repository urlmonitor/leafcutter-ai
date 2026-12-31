"""One movable install shared by the standalone CLI and live-provider contract tests.

Both test_standalone_agent_cli.py and test_standalone_agent_live_providers.py build
against the same deployed consumer install (session-scoped) instead of each paying
its own ~60s build.py invocation. Tests that mutate the deployed install (renaming,
corrupting or swapping an asset) are responsible for restoring it in a `finally`
block -- the fixture itself is produced exactly once per test session.
"""
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from tests.kernel.integration.run_feedback._no_watchers import no_real_gh_and_no_watchers

__all__ = ["deployed", "no_real_gh_and_no_watchers", "workspace"]

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "eval" / "standalone-agent"


@pytest.fixture(scope="session")
def deployed(tmp_path_factory):
    base = tmp_path_factory.mktemp("dk700")
    target = base / "install with spaces"
    target.mkdir()
    built = subprocess.run(
        [sys.executable, str(ROOT / "scripts/build.py"), "--target-dir", str(target), "--no-log-root"],
        cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace", timeout=600,
    )
    assert built.returncode == 0, (built.stdout + built.stderr)[-3000:]
    target.rename(base / "moved consumer")
    return base / "moved consumer" / ".leafcutter"


@pytest.fixture
def workspace(tmp_path):
    return shutil.copytree(FIXTURE / "consumer", tmp_path / "consumer with spaces")
