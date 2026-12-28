"""DK-900e-1-iii from a deployed install: the run's own process leaves the watcher behind."""

from __future__ import annotations

import sys

import pytest

from tests.kernel.integration.pr_watch import _support as watch
from unit_tests.standalone_agent.run_start._watch_install import Installed


@pytest.fixture
def installed(deployed, tmp_path, monkeypatch):
    made = Installed(deployed, tmp_path, monkeypatch)
    try:
        yield made
    finally:
        made.kill()


@pytest.mark.skipif(sys.platform == "win32",
                    reason="the started watcher needs the shebang gh of the stand-in")
def test_the_started_run_gets_a_watcher_from_its_own_process_that_wakes_it(installed):
    # covers: DK-900e-1-iii
    # angle: reachability
    installed.settings({"checks_interval_seconds": 10})
    installed.show(5)

    installed.start()

    lock = installed.run_dir() / watch.watcher().LOCK_FILE
    watch.until(lambda: watch.held(lock),
                f"a watcher left behind by the run's process (it holds {lock.name})")
    assert installed.wakes() == []
    installed.show(6)
    watch.until(installed.wakes, "the watcher to wake the run")
    assert len(installed.wakes()) == 1
    event = installed.wakes()[0].output
    assert (event["checks_done"], event["checks_total"]) == (6, 6), event
