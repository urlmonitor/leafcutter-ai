"""
MODULE: scripts.ci.whole_module_split
GOAL: Divide the test suite into CI shards of about equal duration while keeping
    every test module whole in one shard.
BUSINESS CONTEXT: A pull request's test result arrives when the slowest shard
    ends. pytest-split's default cuts the collection into consecutive blocks, so
    new, unmeasured tests land together and one shard takes twice the average.
ARCHITECTURE: A pytest plugin, loaded with ``-p scripts.ci.whole_module_split``
    by ci.yml's ``test-shard`` job. It reuses pytest-split's ``--splits``,
    ``--group`` and ``--durations-path`` options and replaces only its selection
    step. Without ``--splits`` and ``--group`` it does nothing.

    Modules are placed heaviest first, each into the shard with the least time
    so far. A test without a recorded duration counts as the average recorded
    one, so a stale durations file degrades balance only. Every shard computes
    the same plan from the same collection and file, so the shards are disjoint
    and together hold every test. Keeping a module whole means its module and
    class fixtures are set up once, and its tests keep their order.

    "The same collection" is checked, not assumed: with ``--shard-fingerprint``
    the plugin writes a record of the list it split, and
    scripts/ci/compare_shard_fingerprints.py compares the records of all shards.
"""

from __future__ import annotations

import hashlib
import heapq
import json
import logging
import math
from pathlib import Path

import pytest

logger = logging.getLogger("whole_module_split")


def module_of(node_id: str) -> str:
    """Return the file part of a pytest node id."""
    return node_id.split("::", 1)[0]


def plan_shards(node_ids: list[str], durations: dict[str, float], splits: int) -> dict[str, int]:
    """Map each module to a shard index in ``range(splits)``."""
    # fsum: a machine that collects in another order must get the same sums.
    known = [durations[node_id] for node_id in node_ids if node_id in durations]
    average = math.fsum(known) / len(known) if known else 1.0
    seconds: dict[str, list[float]] = {}
    for node_id in node_ids:
        seconds.setdefault(module_of(node_id), []).append(durations.get(node_id, average))
    weights = {module: math.fsum(values) for module, values in seconds.items()}
    loads = [(0.0, index) for index in range(splits)]
    plan: dict[str, int] = {}
    for module, weight in sorted(weights.items(), key=lambda item: (-item[1], item[0])):
        load, index = heapq.heappop(loads)
        plan[module] = index
        heapq.heappush(loads, (load + weight, index))
    return plan


def fingerprint(node_ids: list[str]) -> str:
    """Return a digest of the list that does not depend on its order."""
    digest = hashlib.sha256()
    for node_id in sorted(node_ids):
        # surrogatepass: a parametrised id may hold an undecodable byte.
        digest.update(node_id.encode("utf-8", "surrogatepass") + b"\0")
    return digest.hexdigest()


def shard_record(node_ids: list[str], group: int, splits: int) -> dict:
    """Return what one shard reports about the list it split."""
    return {
        "group": group,
        "splits": splits,
        "tests": len(node_ids),
        "sha256": fingerprint(node_ids),
    }


def write_record(path: Path, record: dict) -> None:
    """Write one shard's record, creating its folder."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record), encoding="utf-8")
    except OSError as exc:
        logger.error("Cannot write shard fingerprint %s: %s", path, exc)
        raise


def load_durations(path: Path) -> dict[str, float]:
    """Read the durations file; a missing file means nothing is measured yet."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        logger.warning("No durations file at %s; shards are balanced by test count", path)
        return {}
    except (OSError, ValueError) as exc:
        logger.error("Cannot read durations file %s: %s", path, exc)
        raise


class WholeModuleSplit:
    """Deselect every collected test that belongs to another shard."""

    @pytest.hookimpl(trylast=True)
    def pytest_collection_modifyitems(
        self, config: pytest.Config, items: list[pytest.Item]
    ) -> None:
        """Keep this shard's modules, in collection order."""
        splits, group = config.option.splits, config.option.group
        durations = load_durations(Path(config.option.durations_path))
        node_ids = [item.nodeid for item in items]
        record_path = config.getoption("shard_fingerprint")
        if record_path:
            write_record(Path(record_path), shard_record(node_ids, group, splits))
        plan = plan_shards(node_ids, durations, splits)
        selected: list[pytest.Item] = []
        deselected: list[pytest.Item] = []
        for item in items:
            (selected if plan[module_of(item.nodeid)] == group - 1 else deselected).append(item)
        items[:] = selected
        config.hook.pytest_deselected(items=deselected)


def pytest_addoption(parser: pytest.Parser) -> None:
    """Add the option that names the file for this shard's record."""
    parser.addoption(
        "--shard-fingerprint",
        help="with --splits and --group: write a record of the collected list to this file",
    )


@pytest.hookimpl(trylast=True)
def pytest_configure(config: pytest.Config) -> None:
    """Replace pytest-split's selection plugin when a shard was asked for."""
    if not (config.getoption("splits", None) and config.getoption("group", None)):
        return
    # pytest-split registers its own selector in its (earlier) pytest_configure.
    # Left in place it would cut the collection a second time and drop tests.
    replaced = config.pluginmanager.get_plugin("pytestsplitplugin")
    if replaced is None:
        raise pytest.UsageError("whole_module_split: pytest-split's selector is not registered")
    config.pluginmanager.unregister(replaced)
    config.pluginmanager.register(WholeModuleSplit(), "wholemodulesplit")


# DECISION HISTORY
# ================================================================================
# - 2026-12-27 23:30 [python-coder]: Cut the shards by whole module instead of
#   pytest-split's consecutive blocks (slowest shard twice the average) or its
#   least_duration (splits module fixtures across shards). (#TICKETLESS reason=direct-user-request)
# - 2026-12-28 [python-coder]: Report the split list so CI can compare the shards,
#   and sum with fsum so collection order cannot move a module. (#TICKETLESS reason=direct-user-request)
