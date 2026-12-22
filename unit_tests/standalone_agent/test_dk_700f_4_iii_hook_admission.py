"""DK-700f-4-iii: an unresolved, duplicate, missing-mandatory or un-permitted hook is rejected at
configure time, before any provider call, naming the hook id and the cause. A hook is admitted only
when BOTH the effective caller's rights and the invocation's rights permit it.
Red-first: kernel/standalone_agent/graph/ (factory.py, hooks.py) does not exist yet."""

from __future__ import annotations

import pytest

from ._graph_support import (
    ALL_RIGHTS, BASE_RIGHTS, POST, PRE, PREP, build_graph, count_calls, direct_control_then_require_graph,
    fresh_workspace, hook_registry, install_root, phases, refused_message, run_graph,
)

pytestmark = pytest.mark.shared_layout_reader

UNKNOWN = "prenode.unregistered-xyz"


def _rejection(root, registry, **kwargs):
    from kernel.standalone_agent.graph.hooks import GraphConfigurationError

    with pytest.raises(GraphConfigurationError) as caught:
        build_graph(root, registry, **kwargs)
    return str(caught.value).lower()


def test_unresolved_duplicate_or_missing_mandatory_hook_rejected_naming_id_and_cause(shared_reference_layout):
    # covers: DK-700f-4-iii
    # angle: criterion
    """Each defect is rejected with a reason naming the hook id and the cause; several defects in
    one configuration are all reported in one pass."""
    root = install_root(shared_reference_layout)
    registry = hook_registry([])

    unresolved = _rejection(root, registry, hooks=[UNKNOWN], caller=ALL_RIGHTS, grant=ALL_RIGHTS)
    assert UNKNOWN in unresolved and ("registry" in unresolved or "resolve" in unresolved)

    duplicate = _rejection(root, registry, hooks=[PRE, PRE], caller=ALL_RIGHTS, grant=ALL_RIGHTS)
    assert PRE in duplicate and "duplicate" in duplicate

    missing = _rejection(root, registry, hooks=[PRE], mandatory=[POST], caller=ALL_RIGHTS, grant=ALL_RIGHTS)
    assert POST in missing and "mandatory" in missing

    combined = _rejection(root, registry, hooks=[UNKNOWN, PRE, PRE], mandatory=[POST],
                          caller=ALL_RIGHTS, grant=ALL_RIGHTS)
    for needle in (UNKNOWN, PRE, POST, "duplicate", "mandatory"):
        assert needle in combined


def test_hook_admitted_only_when_caller_and_invocation_rights_both_permit(
    shared_reference_layout, tmp_path, monkeypatch,
):
    # covers: DK-700f-4-iii
    # angle: discrimination
    """Truth table over (caller holds right, invocation holds right) for a known hook: only
    (True, True) is admitted; each one-sided and the neither case names the hook and the right."""
    root = install_root(shared_reference_layout)
    direct_control_then_require_graph(root, tmp_path, monkeypatch)
    registry = hook_registry([])
    right = "register-trusted-hook"

    admitted = build_graph(root, registry, hooks=[PRE], caller=ALL_RIGHTS, grant=ALL_RIGHTS)
    assert admitted.hooks == [PRE]

    for caller, grant, who in (
        (ALL_RIGHTS, BASE_RIGHTS, "invocation"), (BASE_RIGHTS, ALL_RIGHTS, "caller"),
        (BASE_RIGHTS, BASE_RIGHTS, "neither"),
    ):
        reason = _rejection(root, registry, hooks=[PRE], caller=caller, grant=grant)
        assert PRE in reason and right in reason, who

    # The other admission conditions are separate wrong versions: each defect below must be refused
    # with the hook id and the cause named, and the valid control row beside them must be admitted.
    unresolved = refused_message(root, registry, hooks=[UNKNOWN], caller=ALL_RIGHTS, grant=ALL_RIGHTS)
    assert UNKNOWN in unresolved and ("registry" in unresolved or "resolve" in unresolved)
    duplicate = refused_message(root, registry, hooks=[PRE, PRE], caller=ALL_RIGHTS, grant=ALL_RIGHTS)
    assert PRE in duplicate and "duplicate" in duplicate
    missing = refused_message(root, registry, hooks=[PRE], mandatory=[POST], caller=ALL_RIGHTS, grant=ALL_RIGHTS)
    assert POST in missing and "mandatory" in missing
    kept = build_graph(root, registry, hooks=[PRE, POST], mandatory=[POST], caller=ALL_RIGHTS, grant=ALL_RIGHTS)
    assert kept.hooks == [PRE, POST]

    # A hook that needs no extra right stays admissible with base rights only (control row).
    from kernel.standalone_agent.graph.hooks import TrustedHook

    open_registry = {PREP: TrustedHook(phase="preparation", func=lambda ctx: None, right=None)}
    assert build_graph(root, open_registry, hooks=[PREP]).hooks == [PREP]


def test_rejected_configuration_has_zero_provider_calls_and_zero_publishes(
    shared_reference_layout, tmp_path, monkeypatch,
):
    # covers: DK-700f-4-iii
    # angle: criterion
    """Rejection happens while configuring: the real provider entry and the real batch writer are
    never reached, and nothing appears in the output location. A valid control run in the same
    test shows the counters are live."""
    root = install_root(shared_reference_layout)
    workspace = fresh_workspace(tmp_path)
    counts = count_calls(monkeypatch)

    for kwargs in (
        {"hooks": [UNKNOWN]}, {"hooks": [PRE, PRE]}, {"hooks": [PRE], "mandatory": [POST]},
        {"hooks": [PRE], "grant": BASE_RIGHTS}, {"hooks": [PRE], "caller": BASE_RIGHTS},
    ):
        kwargs.setdefault("caller", ALL_RIGHTS)
        kwargs.setdefault("grant", ALL_RIGHTS)
        _rejection(root, hook_registry([]), **kwargs)
    assert counts == {"provider": 0, "publish": 0}
    assert not (workspace / "results").exists()

    control = run_graph(build_graph(root, hook_registry([]), hooks=[PRE], caller=ALL_RIGHTS, grant=ALL_RIGHTS), workspace)
    assert control.disposition == "accepted" and "publish" in phases(control)
    assert counts == {"provider": 1, "publish": 1}


def test_rejected_configuration_is_refused_at_factory_entry(shared_reference_layout):
    # covers: DK-700f-4-iii
    # angle: reachability
    """Entry point: build_specialist_graph itself raises an AdmissionError subclass (the launcher
    maps it to exit code 2) and no graph object is returned for a rejected configuration."""
    from kernel.standalone_agent.errors import AdmissionError
    from kernel.standalone_agent.graph.factory import build_specialist_graph
    from kernel.standalone_agent.graph.hooks import GraphConfiguration, GraphConfigurationError

    root = install_root(shared_reference_layout)
    assert issubclass(GraphConfigurationError, AdmissionError)
    graph = None
    with pytest.raises(AdmissionError, match=UNKNOWN):
        graph = build_specialist_graph(
            "business-analyst", install_root=root, registry=hook_registry([]),
            caller_rights=frozenset(ALL_RIGHTS), grant=frozenset(ALL_RIGHTS),
            config=GraphConfiguration(hooks=[UNKNOWN]),
        )
    assert graph is None
