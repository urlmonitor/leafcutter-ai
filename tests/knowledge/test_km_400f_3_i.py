"""KM-400f-3-i: a published limit is reported as a published limit, never as the point writes stop.

Two real hosted instances latched read-only BELOW the published 200,000 nodes / 400,000 relationships:
at 169,568 / 251,326 and at 189,950 / 304,498. Every test here therefore runs at usages under the
published limits, where the verdict is the same for a correct and an incorrect report, and asserts on
what the report SAYS about its own basis.

Entry point: ``python -m knowledge sync ...`` (``knowledge.__main__.main()`` with real argv in a fresh
subprocess), through the parent's ``_run_cli`` harness; only the writer's Neo4j driver is replaced by
the parent's ``CapacityDouble``, which answers the whole-database counts with the declared usage.

Contract these tests pin (the implementation must provide it):
  * ``sync`` accepts ``--capacity-recorded-refusal NODES,RELATIONSHIPS`` (e.g. ``169568,251326``),
    optional and repeatable, independent of the four ``--capacity-*`` ceiling flags. It is resolved
    alongside the ceiling and passed into the headroom report;
  * the headroom report (``result["capacity"]``) additionally carries::

        {"ceiling_basis": "published_limits" | "unknown",   # unknown when no ceiling is declared
         "refusal_point": "undetermined" | "unknown",        # unknown when no ceiling is declared
         "recorded_refusals": [{"nodes": int, "relationships": int}, ...]}  # declared order, [] if none

  * with a ceiling, ``statement`` names the compared figures as the published limits, says the usage
    at which the backend actually begins refusing changes is not determined, and either names each
    recorded refusal usage or says no refusal is recorded. Without a ceiling it names the measured
    usage and says both the published limits and the refusal point are unknown;
  * verdicts and thresholds are unchanged; ``satisfied`` stays False when the ceiling is unknown.
"""

import json
import re

from tests.knowledge.test_km_400f_3 import ARGV_FLAGS, NODES, RELS, _flat, _fresh, _run_cli

# The two recorded latches, in the order they happened.
FIRST_LATCH = (169_568, 251_326)
SECOND_LATCH = (189_950, 304_498)
REFUSAL_FLAGS = ["--capacity-recorded-refusal", "{},{}".format(*FIRST_LATCH),
                 "--capacity-recorded-refusal", "{},{}".format(*SECOND_LATCH)]
USAGE = (150_000, 280_000)  # the AC's measured usage: under the published limits on both axes
NOT_DETERMINED = re.compile(r"\bnot determined\b|\bundetermined\b")
FIT_CLAIM = re.compile(r"\bfits?\b|\bsafe\b|\bwithin (the )?(published )?limits?\b|\bwithin headroom\b")


def _capacity(done):
    """The headroom report of a successful ``sync`` run, failing loudly on any other outcome."""
    assert "unrecognized arguments" not in done.stderr, (
        "the --capacity-recorded-refusal declaration was not accepted by sync", done.stderr)
    assert done.returncode == 0, (done.stdout, done.stderr)
    payload = json.loads(next(r for r in done.stdout.splitlines() if r.startswith("{")))
    assert payload["published"] is True
    return payload["capacity"]


def _assert_published_basis(cap):
    """The report says its ceiling is the published limits and that the refusal point is not known."""
    statement = cap["statement"]
    assert cap.get("ceiling_basis") == "published_limits", ("ceiling basis not reported", cap)
    assert cap.get("refusal_point") == "undetermined", ("refusal point not reported as undetermined", cap)
    assert "published limit" in statement.lower(), ("statement does not name the published limits", statement)
    assert str(NODES) in _flat(statement) and str(RELS) in _flat(statement), statement
    assert "refus" in statement.lower() and NOT_DETERMINED.search(statement), (
        "statement does not say the refusal point is not determined", statement)
    assert not FIT_CLAIM.search(statement.lower()), ("statement claims a fit", statement)


def test_headroom_result_names_its_basis_and_states_the_refusal_point_is_undetermined(tmp_path):
    # covers: KM-400f-3-i
    # angle: criterion
    # Driven at the AC's usage and at the FIRST latch itself: both under the published limits, both
    # a mere warning by the thresholds, and the second is exactly where this backend refused before.
    for label, usage in (("ac_usage", USAGE), ("first_latch", FIRST_LATCH)):
        done, driver = _run_cli(_fresh(tmp_path, label), list(usage), ARGV_FLAGS + REFUSAL_FLAGS)
        cap = _capacity(done)

        assert driver["active_moved"] is True  # control: publication proceeded, verdict path unchanged
        assert cap["verdict"] == "warning", (label, cap["verdict"])  # control: thresholds unchanged
        assert cap["nodes"]["usage"] == usage[0] and cap["relationships"]["usage"] == usage[1]
        assert cap["nodes"]["ceiling"] == NODES and cap["relationships"]["ceiling"] == RELS
        _assert_published_basis(cap)
        assert cap.get("recorded_refusals") == [
            {"nodes": FIRST_LATCH[0], "relationships": FIRST_LATCH[1]},
            {"nodes": SECOND_LATCH[0], "relationships": SECOND_LATCH[1]},
        ], (label, cap.get("recorded_refusals"))
        # each recorded refusal usage is named as the reason the refusal point is not determined
        flat = _flat(cap["statement"])
        for figure in (*FIRST_LATCH, *SECOND_LATCH):
            assert str(figure) in flat, (label, figure, cap["statement"])


def test_no_recorded_refusal_is_not_evidence_the_published_limit_is_the_real_one(tmp_path):
    # covers: KM-400f-3-i
    # angle: boundary
    # Same published limits and usage, no refusal declared: an empty history confirms nothing.
    done, _driver = _run_cli(_fresh(tmp_path, "none"), list(USAGE), ARGV_FLAGS)
    cap = _capacity(done)

    assert cap["verdict"] == "warning"  # control: thresholds unchanged
    assert cap.get("recorded_refusals") == [], cap.get("recorded_refusals")
    _assert_published_basis(cap)  # still undetermined: the published limit is not promoted to the refusal point
    statement = cap["statement"].lower()
    assert re.search(r"\bno refusal\b[^.;]*\brecorded\b", statement), (
        "statement does not say no refusal is recorded", cap["statement"])
    for figure in (*FIRST_LATCH, *SECOND_LATCH):  # control: nothing from another run leaks in
        assert str(figure) not in _flat(json.dumps(cap)), (figure, cap)


def test_unreported_published_limit_and_no_history_is_two_unknowns_not_a_pass(tmp_path):
    # covers: KM-400f-3-i
    # angle: failure
    # No ceiling declared (the backend did not report its published limits), no refusal recorded.
    done, _driver = _run_cli(_fresh(tmp_path, "unknown"), list(USAGE), [])
    cap = _capacity(done)

    assert cap["verdict"] == "unknown" and cap["satisfied"] is False and cap["ceiling_known"] is False
    assert cap["nodes"]["ceiling"] is None and cap["relationships"]["ceiling"] is None
    assert cap.get("ceiling_basis") == "unknown", ("ceiling basis not reported as unknown", cap)
    assert cap.get("refusal_point") == "unknown", ("refusal point not reported as unknown", cap)
    assert cap.get("recorded_refusals") == [], cap.get("recorded_refusals")
    statement = cap["statement"]
    assert str(USAGE[0]) in _flat(statement) and str(USAGE[1]) in _flat(statement), statement
    assert "published limit" in statement.lower() and "unknown" in statement.lower(), statement
    assert re.search(r"refus[^.;]*unknown|unknown[^.;]*refus", statement.lower()), (
        "statement does not report the refusal point as unknown", statement)
    # no built-in published limit was substituted for the one the backend never gave
    report = _flat(json.dumps(cap))
    assert str(NODES) not in report and str(RELS) not in report, cap
    assert "within_headroom" not in report and not FIT_CLAIM.search(statement.lower()), cap
