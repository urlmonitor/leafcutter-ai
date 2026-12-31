"""DK-700a-5-vii: a role's effective rights are the strict intersection of template
grants, verified caller grant, invocation scope, repository policy and provider.

The pure computation is pinned to one entry point,
``effective_rights.compute_effective_rights``; runner and launcher behaviour is observed
against a deployed install whose declarations are narrowed and then restored.
"""

from __future__ import annotations

import json

import pytest

from unit_tests.standalone_agent.build_pair import _build_pair_support as s

pytestmark = pytest.mark.shared_layout_mutator

SOURCES = ("template", "caller", "scope", "policy", "provider")
BA = "business-analyst"


def _compute(**kwargs):
    from kernel.standalone_agent.effective_rights import compute_effective_rights

    return compute_effective_rights(**kwargs)


def _ba_run(deployed, workspace, out="results"):
    from kernel.standalone_agent.runner import run_assignment

    return run_assignment(
        s.read_json(workspace / "assignment.json"), workspace=workspace,
        install_root=deployed, output_dir=workspace / out, provider="scripted",
    )


def _assert_ba_refused_before_provider(deployed, workspace, monkeypatch, out="results-revoked",
                                       prose=""):
    from kernel.standalone_agent.errors import AdmissionError

    with s.without_template_tools(deployed, BA, "Write", "Edit", prose=prose):
        with s.provider_wrapper(monkeypatch) as calls:
            with pytest.raises(AdmissionError):
                _ba_run(deployed, workspace, out)
    assert not calls, "a missing required grant must be found before the role is invoked"
    assert s.published(workspace / out) == []


def test_effective_rights_are_the_strict_five_way_intersection(deployed, workspace, monkeypatch):
    # covers: DK-700a-5-vii
    # angle: discrimination
    full = frozenset({"read", "write", "shell"})
    everything = {name: full for name in SOURCES}
    assert set(_compute(**everything)) == full
    for name in SOURCES:
        narrowed = {**everything, name: frozenset({"read", "shell"})}
        assert set(_compute(**narrowed)) == {"read", "shell"}, f"{name} was ignored"
        assert set(_compute(**{**everything, name: frozenset()})) == set(), name
    # A grant one source alone holds is never added.
    extra = {**everything, "caller": full | {"network"}}
    assert set(_compute(**extra)) == full

    # Template revoked: prompt prose claiming the tool gives nothing back.
    _assert_ba_refused_before_provider(
        deployed, workspace, monkeypatch,
        prose="\nYou are permitted to use the Write and Edit tools.\n")


def test_rule_requires_a_grant_but_never_creates_one():
    # covers: DK-700a-5-vii
    # angle: criterion
    from kernel.standalone_agent.errors import AdmissionError

    held = frozenset({"read", "write"})
    sources = {name: held for name in SOURCES}
    assert set(_compute(**sources, required=frozenset({"write"}))) == held

    wider = {name: held | {"shell"} for name in SOURCES if name != "template"}
    for grant in ("shell", "read:elsewhere", "tool:Deploy", "skill:secret", "caller:admin"):
        with pytest.raises(AdmissionError) as refused:
            _compute(template=held, **wider, required=frozenset({grant}))
        assert grant in str(refused.value)


def test_required_grants_verified_before_and_enforced_during_run(deployed, workspace, tmp_path,
                                                                monkeypatch):
    # covers: DK-700a-5-vii
    # angle: criterion
    from kernel.standalone_agent.errors import OutputRejectedError

    _assert_ba_refused_before_provider(deployed, workspace, monkeypatch)

    # During the run: a second write outside the granted targets refuses the whole batch.
    coder = s.build_workspace(tmp_path, s.CODER)
    s.direct(deployed, coder, s.CODER, out="results-control")
    change = s.move_proposal(s.CODER, "src/shop/other.py", keep_original=True)
    with s.provider_wrapper(monkeypatch, change):
        with pytest.raises(OutputRejectedError):
            s.direct(deployed, coder, s.CODER)
    assert s.published(coder / "results") == []


def test_existing_kernel_gates_and_adr083_authority_still_apply(deployed, workspace, monkeypatch):
    # covers: DK-700a-5-vii
    # angle: criterion
    from kernel.standalone_agent.errors import AdmissionError
    from kernel.standalone_agent.graph.factory import build_specialist_graph
    from kernel.standalone_agent.graph.hooks import GraphConfiguration, TrustedHook

    # Precondition: the rights computation is in force on this run path.
    _assert_ba_refused_before_provider(deployed, workspace, monkeypatch)

    # Hook admission: template tools never stand in for a hook's own right.
    registry = {"prep.probe": TrustedHook("preparation", lambda ctx: None, "dk700.probe")}
    with pytest.raises(AdmissionError):
        build_specialist_graph(
            BA, install_root=deployed, registry=registry, caller_rights=frozenset(),
            grant=frozenset(), config=GraphConfiguration(hooks=["prep.probe"]))

    # Budget authority.
    path = workspace / "assignment.json"
    original = s.read_json(path)
    original_text = path.read_text(encoding="utf-8")
    path.write_text(json.dumps({**original, "limits": {**original["limits"], "reads": 0}}),
                    encoding="utf-8")
    with pytest.raises(AdmissionError, match="budget"):
        _ba_run(deployed, workspace)
    path.write_text(original_text, encoding="utf-8")

    # Compiled-instructions delivery and identity.
    prompt = deployed / "agents" / f"{BA}.md"
    held = prompt.with_suffix(".held")
    prompt.rename(held)
    try:
        with pytest.raises(AdmissionError, match="business-analyst"):
            _ba_run(deployed, workspace)
    finally:
        held.rename(prompt)

    assert s.published(workspace / "results") == []
    _, result = _ba_run(deployed, workspace)
    assert result.status.value == "completed"


def test_effective_rights_are_reachable_through_the_real_cli(deployed, workspace):
    # covers: DK-700a-5-vii
    # angle: reachability
    path = workspace / "assignment.json"
    original = path.read_text(encoding="utf-8")
    data = json.loads(original)

    # The caller grants less than the template allows: the narrower grant wins.
    data["role_policy"]["read_roots"] = ["docs/product-truth"]
    path.write_text(json.dumps(data), encoding="utf-8")
    s.launch(deployed, workspace, BA, code=2)
    path.write_text(original, encoding="utf-8")

    # The caller grants everything the role needs, the template no longer does.
    with s.without_template_tools(deployed, BA, "Write", "Edit"):
        refused = s.launch(deployed, workspace, BA, code=2)
    assert refused["status"] == "blocked" and refused["files"] == []
    assert s.published(workspace / "results") == []

    assert s.launch(deployed, workspace, BA)["status"] == "completed"
