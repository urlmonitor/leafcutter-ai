"""KM-400f-3-i live proof: the headroom report states its basis against a real loaded backend.

Needs the isolated local Neo4j service used by neo4j_checks.py; skips when it is not reachable. A real
Git commit (AC YAML written by yaml.safe_dump, loaded by the real loader) is published through the real
``cli_sync.sync`` with a declared ceiling far above the measured usage, so the publication proceeds.
Contract: ``db.publication_capacity`` carries the backend's own measured ``nodes`` / ``relationships``
usage, ``ceiling_basis == "published_limits"``, ``refusal_point == "undetermined"``,
``recorded_refusals == []`` and a ``statement`` that names the declared figures as the published limits,
says the refusal point is not determined and that no refusal is recorded.
"""

import asyncio
import hashlib
import re
import time

import pytest

from tests.knowledge.test_km_400b_2_i import _repository
from tests.knowledge_live.publication.test_km_400f_3 import _backend


def test_live_headroom_report_states_its_basis_against_a_real_backend(tmp_path):
    # covers: KM-400f-3-i
    # angle: real_artifact
    from knowledge import cli_sync
    from knowledge.adapters import neo4j_backend
    from knowledge.adapters.retention.capacity import CapacityCeiling
    from knowledge.errors import BackendUnavailable

    repo = "km400f3i-" + hashlib.sha1(str(time.time()).encode()).hexdigest()[:8]
    sha = _repository(tmp_path, ["tests/test_widget.py"])

    async def totals(db):
        nodes = await db._run("MATCH (n) RETURN count(n) AS count")
        links = await db._run("MATCH ()-[r]->() RETURN count(r) AS count")
        return nodes[0]["count"], links[0]["count"]

    async def scenario():
        db = _backend(neo4j_backend)
        try:
            await db.setup()
        except (OSError, BackendUnavailable) as exc:
            from tests.knowledge_live.lane._live_skip import unreachable_reason  # noqa: PLC0415 -- the one shared no-database skip reason

            pytest.skip(unreachable_reason(exc))
        try:
            before = await totals(db)
            ceiling = CapacityCeiling(max_nodes=before[0] * 10 + 1000, max_relationships=before[1] * 10 + 1000,
                                      refuse_percent=90, warn_percent=75, source="live-test-config")
            result = await cli_sync.sync(tmp_path, repo, sha, db, capacity=ceiling)
            return before, ceiling, result
        finally:
            await db._run("MATCH (n {repository_id:$repo}) DETACH DELETE n", {"repo": repo}, True)
            await db.close()

    before, ceiling, result = asyncio.run(scenario())
    cap = result["capacity"]
    assert result["published"] is True and cap["verdict"] == "within_headroom"  # control: far under the limits
    assert cap["nodes"]["usage"] == before[0] and cap["relationships"]["usage"] == before[1]  # the backend's own counts
    assert cap["nodes"]["ceiling"] == ceiling.max_nodes and cap["relationships"]["ceiling"] == ceiling.max_relationships
    assert cap.get("ceiling_basis") == "published_limits", cap
    assert cap.get("refusal_point") == "undetermined", cap
    assert cap.get("recorded_refusals") == [], cap
    statement = cap["statement"]
    flat = statement.replace(",", "")
    assert "published limit" in statement.lower(), statement
    assert str(ceiling.max_nodes) in flat and str(ceiling.max_relationships) in flat, statement
    assert re.search(r"\bnot determined\b|\bundetermined\b", statement), statement
    assert re.search(r"\bno refusal\b[^.;]*\brecorded\b", statement.lower()), statement
