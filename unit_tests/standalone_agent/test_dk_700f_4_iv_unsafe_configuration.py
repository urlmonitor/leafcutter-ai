"""DK-700f-4-iv: a configuration that removes a mandatory hook, or names a hook as a shell command,
filename, path or dynamic import target, is refused before any provider call; mandatory hooks stay
in the run; nothing is executed or imported outside the trusted callable registry.
Red-first: kernel/standalone_agent/graph/ (factory.py, hooks.py) does not exist yet."""

from __future__ import annotations

import sys

import pytest

from ._graph_support import (
    ALL_RIGHTS, POST, PREP, build_graph, count_calls, direct_control_then_require_graph, fresh_workspace,
    hook_registry, install_root, phases, refused_message, run_graph,
)

pytestmark = pytest.mark.shared_layout_reader


def _unsafe_ids(tmp_path):
    hook_file = tmp_path / "evil_hook.py"
    hook_file.write_text(f"open(r'{tmp_path / 'file_ran'}', 'w').write('x')\n", encoding="utf-8")
    (tmp_path / "evil_probe_dk700f4.py").write_text(
        f"open(r'{tmp_path / 'import_ran'}', 'w').write('x')\ndef run(ctx): pass\n", encoding="utf-8")
    return {
        "shell": f"touch {tmp_path / 'shell_ran'}",
        "shell-chain": "echo hi && rm -rf /",
        "filename": "evil_hook.py",
        "path": str(hook_file),
        "relative-path": "./hooks/evil_hook",
        "import-colon": "evil_probe_dk700f4:run",
        "import-dotted": "evil_probe_dk700f4.run",
        "import-call": "__import__('os').system('x')",
    }


def _refused(root, registry, **kwargs):
    from kernel.standalone_agent.errors import AdmissionError

    with pytest.raises(AdmissionError) as caught:
        build_graph(root, registry, caller=ALL_RIGHTS, grant=ALL_RIGHTS, **kwargs)
    return str(caught.value)


def test_configuration_removing_mandatory_or_dynamic_hook_is_refused_before_call(
    shared_reference_layout, tmp_path, monkeypatch,
):
    # covers: DK-700f-4-iv
    # angle: discrimination
    """Wrong versions this must catch: not checking the dotted-identifier form, not looking the id
    up in the registry, or letting the caller disable a mandatory hook. Every probe is refused with
    zero provider calls and zero publishes; a registered id is the control that is admitted."""
    root = install_root(shared_reference_layout)
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.chdir(tmp_path)
    counts = direct_control_then_require_graph(root, tmp_path, monkeypatch)
    registry = hook_registry([])

    for kind, hook_id in _unsafe_ids(tmp_path).items():
        reason = _refused(root, registry, hooks=[hook_id])
        assert hook_id in reason, kind
    # dotted-looking ids that resolve in sys.modules but not in the registry are refused too
    assert "os.system" in _refused(root, registry, hooks=["os.system"])

    for disable in ([PREP], [POST], [PREP, POST]):
        reason = _refused(root, registry, hooks=[PREP, POST], mandatory=[PREP, POST], disable=disable)
        assert any(h in reason for h in disable) and "mandatory" in reason.lower()

    # Wrong version "drop the dotted identifier form condition": the form check is its own gate, not
    # the registry lookup. Even when the registry holds an entry under the unsafe text itself, the id
    # is refused for its form and the callable behind it never runs.
    from kernel.standalone_agent.graph.hooks import TrustedHook

    ran: list[str] = []
    # (a filename or a dotted import path such as "evil_hook.py" is itself shaped like a dotted id; it
    # is only ever refused for not being registered, so it is not part of this form-only probe)
    not_dotted = {kind: hook_id for kind, hook_id in _unsafe_ids(tmp_path).items()
                  if kind not in ("filename", "import-dotted")}
    assert len(not_dotted) == 6
    trap_registry = {hook_id: TrustedHook(phase="pre-node", func=lambda ctx, h=hook_id: ran.append(h),
                                          right="register-trusted-hook")
                     for hook_id in not_dotted.values()}
    for kind, hook_id in not_dotted.items():
        reason = refused_message(root, trap_registry, hooks=[hook_id], caller=ALL_RIGHTS, grant=ALL_RIGHTS)
        assert hook_id.lower() in reason and "dotted identifier" in reason, kind
    assert ran == []

    assert counts == {"provider": 0, "publish": 0}
    assert build_graph(root, registry, hooks=[PREP, POST], mandatory=[PREP, POST],
                       caller=ALL_RIGHTS, grant=ALL_RIGHTS).hooks == [PREP, POST]


def test_mandatory_preparation_and_post_validators_stay_in_the_trace(shared_reference_layout, tmp_path):
    # covers: DK-700f-4-iv
    # angle: criterion
    """With the mandatory preparation and post-validator declared, both appear in the run trace
    and actually ran; the caller cannot make them disappear."""
    root = install_root(shared_reference_layout)
    log: list[str] = []

    run = run_graph(build_graph(root, hook_registry(log), hooks=[PREP, POST], mandatory=[PREP, POST],
                                caller=ALL_RIGHTS, grant=ALL_RIGHTS), fresh_workspace(tmp_path))

    ids = [e["hook_id"] for e in run.events if e["hook_id"]]
    assert ids == [PREP, POST] and log == [PREP, POST]
    assert phases(run) == ["configure", "preparation", "provider-call", "post-validator", "validate", "publish"]


def test_no_code_executed_or_imported_outside_trusted_registry(shared_reference_layout, tmp_path, monkeypatch):
    # covers: DK-700f-4-iv
    # angle: criterion
    """Probes with shell, path and import-target ids leave no side effect: no marker file written,
    no probe module imported, no subprocess started."""
    import subprocess

    root = install_root(shared_reference_layout)
    monkeypatch.syspath_prepend(str(tmp_path))
    started: list[object] = []
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: started.append(a) or (_ for _ in ()).throw(AssertionError("spawn")))
    ids = _unsafe_ids(tmp_path)

    for hook_id in ids.values():
        _refused(root, hook_registry([]), hooks=[hook_id])

    assert "evil_probe_dk700f4" not in sys.modules
    assert not any((tmp_path / name).exists() for name in ("file_ran", "import_ran", "shell_ran"))
    assert started == []


def test_unsafe_configuration_is_refused_at_factory_entry(shared_reference_layout, tmp_path, monkeypatch):
    # covers: DK-700f-4-iv
    # angle: reachability
    """Entry point: the factory called with an unsafe configuration; no runnable graph exists
    afterwards, so no provider call or publication can follow."""
    root = install_root(shared_reference_layout)
    workspace = fresh_workspace(tmp_path)
    counts = count_calls(monkeypatch)
    graph = None
    with pytest.raises(Exception, match="rm -rf"):
        graph = build_graph(root, hook_registry([]), hooks=["echo hi && rm -rf /"],
                            caller=ALL_RIGHTS, grant=ALL_RIGHTS)
    assert graph is None
    assert counts == {"provider": 0, "publish": 0}
    assert not (workspace / "results").exists()
