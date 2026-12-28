"""DK-900e-1-iv from a deployed install: `list` starts an interrupted watching again."""

from __future__ import annotations

import json
import os
import sys

import pytest

from tests.kernel.integration.pr_watch import _support as watch
from tests.kernel.integration.run_feedback import _gh_stand_in as gh
from unit_tests.standalone_agent.run_list._run_list_install import launch
from unit_tests.standalone_agent.run_start._watch_install import Installed


@pytest.fixture
def installed(deployed, tmp_path, monkeypatch):
    made = Installed(deployed, tmp_path, monkeypatch)
    try:
        yield made
    finally:
        made.kill()


@pytest.mark.skipif(sys.platform == "win32",
                    reason="SIGKILL and the shebang gh of the stand-in: POSIX only")
def test_the_installed_list_restarts_interrupted_watching_and_the_run_is_woken(installed):
    # covers: DK-900e-1-iv
    # angle: reachability
    installed.show(5)
    installed.start()
    installed.driver("watch", installed.run_id)
    saved = installed.run_dir() / "watch.json"
    watch.until(lambda: saved.is_file() and json.loads(saved.read_text("utf-8")).get(
        "last_look_at"), "a first look")
    lock = installed.run_dir() / watch.watcher().LOCK_FILE
    assert watch.held(lock), "the watcher that will be killed does not hold its lock"
    installed.kill()
    assert not watch.held(lock)
    last_look = json.loads(saved.read_text("utf-8"))["last_look_at"]
    installed.show(6)

    done = launch(installed.install, ["list"], installed.project.workspace,
                  extra_env={name: os.environ[name] for name in (gh.STATE, "GH_CONFIG_DIR")})

    assert done.returncode == 0, done.stdout + done.stderr
    listing = json.loads(done.stdout.strip().splitlines()[-1])
    entry = watch.entry(listing, installed.run_id)
    assert entry["status"] == "waiting_host"
    shown = entry["watch"]
    assert (shown["interrupted"], shown["started_again"], shown["last_look_at"]) == (
        True, True, last_look), shown
    watch.until(installed.wakes, "the restarted watcher to wake the run without an interval")
    assert len(installed.wakes()) == 1
