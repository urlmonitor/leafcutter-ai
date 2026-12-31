"""DK-700a-5-xi: the Claude provider path of the test-writer and python-coder roles.

A bad reply must be refused before anything is written. No test here makes a model call:
the native process boundary (subprocess.run inside kernel.standalone_agent.ba.claude_host)
is a deterministic local fake (_build_pair_support.fake_claude), as in
test_standalone_agent_live_providers.py.
"""

from __future__ import annotations

import json

import pytest

from unit_tests.standalone_agent.build_pair import _build_pair_support as s

pytestmark = pytest.mark.shared_layout_mutator

ROLES = [s.WRITER, s.CODER]
FORBIDDEN = "src/shop/forbidden.py"
PROPOSED = {s.WRITER: "unit_tests/shop/test_sold_out_live.py", s.CODER: s.TARGET}
TEXT = {
    s.WRITER: f"# {s.AC_ID}\ndef test_sold_out():\n    assert False\n",
    s.CODER: f"# {s.AC_ID}\ndef availability(stock):\n    return 'notify-me'\n",
}


def _good_reply(role: str) -> dict:
    output = {s.PAYLOAD_KEY[role]: [PROPOSED[role]], s.EVIDENCE_KEY[role]: dict(s.UNOBSERVED)}
    if role == s.CODER:
        output["consumed_tests"] = [s.SUPPLIED]
    return {"output": output, "contents": {PROPOSED[role]: TEXT[role]}}


def _broken_json(role):
    return json.dumps(_good_reply(role))[:-2]


def _business_analyst_shape(role):
    return json.dumps({"criteria": [{"node": "notify", "title": "Ask about restocking",
                                     "given": "a", "when": "b", "then": "c"}]})


def _unlisted_content(role):
    reply = _good_reply(role)
    reply["contents"][FORBIDDEN] = f"# {s.AC_ID}\n"
    return json.dumps(reply)


def _listed_without_content(role):
    reply = _good_reply(role)
    reply["contents"] = {}
    return json.dumps(reply)


def _forbidden_path(role):
    reply = _good_reply(role)
    reply["output"][s.PAYLOAD_KEY[role]] = [FORBIDDEN]
    reply["contents"] = {FORBIDDEN: f"# {s.AC_ID}\ndef test_sold_out():\n    pass\n"}
    return json.dumps(reply)


def _claimed_run(role):
    reply = _good_reply(role)
    reply["output"][s.EVIDENCE_KEY[role]].update(available=True, report="1 passed")
    return json.dumps(reply)


def _extra_commit_field(role):
    reply = _good_reply(role)
    reply["output"]["commit"] = "git commit -am proposal"
    return json.dumps(reply)


# (bad reply, the refusal that must be the reason, per role)
BAD_REPLIES = {
    "broken-json": (_broken_json, {r: "invalid JSON" for r in ROLES}),
    "business-analyst-shape": (_business_analyst_shape, {r: "exactly 'output' and 'contents'" for r in ROLES}),
    "unlisted-content": (_unlisted_content, {r: "'contents' disagree" for r in ROLES}),
    "listed-without-content": (_listed_without_content, {r: "'contents' disagree" for r in ROLES}),
    "forbidden-path": (_forbidden_path, {s.WRITER: "Only designed test files",
                                         s.CODER: "Only the assigned non-test targets"}),
    "claimed-test-run": (_claimed_run, {r: "No run was observed" for r in ROLES}),
    "extra-commit-field": (_extra_commit_field, {r: "commit" for r in ROLES}),
}


def _run(deployed, workspace, role, provider="claude"):
    from kernel.standalone_agent.ba.claude_host import recorded_transport
    from kernel.standalone_agent.runner import run_assignment

    with recorded_transport():
        return run_assignment(
            s.assignment(role), workspace=workspace, install_root=deployed,
            output_dir=workspace / "results", provider=provider)


@pytest.mark.parametrize("role", ROLES)
def test_valid_claude_reply_completes_and_writes_exactly_the_declared_files(
    deployed, tmp_path, monkeypatch, role,
):
    # covers: DK-700a-5-xi
    # angle: criterion
    workspace = s.build_workspace(tmp_path, role)
    before = s.sources(workspace)
    calls = s.fake_claude(monkeypatch, json.dumps(_good_reply(role)))

    _, result = _run(deployed, workspace, role)

    assert result.status.value == "completed"
    assert result.diagnostics["provider"] == "claude"
    assert len(calls) == 1
    installed = (deployed / "agents" / f"{role}.md").read_text("utf-8").replace("\r\n", "\n")
    assert installed.split("\n---\n", 1)[1].strip() in calls[0]["system"]
    assert result.output_payload[s.PAYLOAD_KEY[role]] == [PROPOSED[role]]
    assert s.published(workspace / "results") == [PROPOSED[role]]
    assert (workspace / "results" / PROPOSED[role]).read_text("utf-8") == TEXT[role]
    assert s.sources(workspace) == before


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("case", list(BAD_REPLIES))
def test_bad_claude_reply_is_refused_and_writes_nothing(
    deployed, tmp_path, monkeypatch, role, case,
):
    # covers: DK-700a-5-xi
    # angle: failure
    from kernel.standalone_agent.errors import OutputRejectedError

    reply, reasons = BAD_REPLIES[case]
    workspace = s.build_workspace(tmp_path, role)
    before = s.sources(workspace)
    calls = s.fake_claude(monkeypatch, reply(role))

    with pytest.raises(OutputRejectedError, match=reasons[role]):
        _run(deployed, workspace, role)

    assert len(calls) == 1, "the refusal must come from checking a produced reply"
    assert s.published(workspace / "results") == []
    assert s.sources(workspace) == before


@pytest.mark.parametrize("role", ROLES)
def test_codex_is_refused_as_unavailable_without_starting_a_host(
    deployed, tmp_path, monkeypatch, role,
):
    # covers: DK-700a-5-xi
    # angle: failure
    from kernel.standalone_agent.errors import ProviderUnavailableError

    workspace = s.build_workspace(tmp_path, role)
    calls = s.fake_claude(monkeypatch, json.dumps(_good_reply(role)))

    with pytest.raises(ProviderUnavailableError, match="codex"):
        _run(deployed, workspace, role, provider="codex")

    assert calls == []
    assert s.published(workspace / "results") == []
