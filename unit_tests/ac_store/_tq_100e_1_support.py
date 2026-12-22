"""Support helpers for the TQ-100e-1 family tests (enforcement-mode selection).

Every run goes through real pytest in a subprocess with the repository's own
pytest.ini (the production entry point of the enforcement plugin).  The AC store
is serialized with yaml.safe_dump and the guardian config with json.dumps, never
hand-typed.

Interface the tests assume (the contract the coder must satisfy):

  * ``scripts.ac_store.enforcement_mode`` exposes ``VALID_MODES``, ``DEFAULT_MODE``,
    ``ENV_VAR`` ("LEAFCUTTER_TEST_ENFORCEMENT_MODE"), ``EnforcementModeError``
    (a ValueError) and ``resolve_enforcement_mode(env=None, config_path=None)``.
  * the mode lives at ``testing_quality.enforcement_mode`` in commit_guardian.json;
    the env var wins over the file.
  * ``LEAFCUTTER_COMMIT_GUARDIAN_CONFIG`` names the config file the pytest plugin
    reads (default: the commit_guardian.json next to the plugin's scripts).
  * the pytest plugin resolves the mode once per session; an invalid value aborts
    the session (non-zero exit, message naming the three valid modes).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from unittest import mock

from unit_tests.ac_store import _tq_100b_1_support as sup

ENV_VAR = "LEAFCUTTER_TEST_ENFORCEMENT_MODE"
CONFIG_ENV_VAR = "LEAFCUTTER_COMMIT_GUARDIAN_CONFIG"
MODES = ("report-only", "exclude-unbuilt", "blocking")

DONE_AC = "ZZ-8001-done"
TODO_AC = "ZZ-8002-todo"
ABSENT_AC = "ZZ-8003-absent"


def write_config(path: Path, mode: str | None) -> Path:
    """Write a guardian config with (or, for None, without) the mode key."""
    body: dict = {"_comment": "synthetic"}
    if mode is not None:
        body["testing_quality"] = {"enforcement_mode": mode}
    path.write_text(json.dumps(body), encoding="utf-8")
    return path


def make_suite(root: Path, tags: dict[str, str | None], passing: tuple[str, ...] = ()):
    """Build a store and suite; *tags* maps failing-test name -> covered AC id.

    A None id writes an untagged failing test.  Returns (store, suite, paths).
    """
    store = sup.make_store(root / "store", {DONE_AC: "done", TODO_AC: "todo"})
    suite = root / "suite"
    suite.mkdir()
    paths: list[Path] = []
    for name, ac_id in tags.items():
        if ac_id is None:
            p = suite / f"test_{name}.py"
            p.write_text(f"def test_{name}():\n    assert False, 'intentional'\n", encoding="utf-8")
            paths.append(p)
        else:
            paths.append(sup.write_failing_test(suite, name, ac_id))
    for name in passing:
        p = suite / f"test_{name}.py"
        p.write_text(f"def test_{name}():\n    assert True\n", encoding="utf-8")
        paths.append(p)
    return store, suite, paths


def run(paths, store, mode: str | None = None, config: Path | None = None):
    """Run real pytest; mode/config are the ONLY levers (unset means unset)."""
    extra = {}
    if mode is not None:
        extra[ENV_VAR] = mode
    if config is not None:
        extra[CONFIG_ENV_VAR] = str(config)
    scrubbed = {k: v for k, v in os.environ.items() if k not in (ENV_VAR, CONFIG_ENV_VAR)}
    with mock.patch.dict(os.environ, scrubbed, clear=True):
        return sup.run_pytest(paths, store, extra_env=extra)
