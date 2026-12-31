"""DK-900b-2-iv: planning and BA readers accept one complete object in a fence or sentence."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from kernel.standalone_agent.ba import claude as ba_claude
from kernel.standalone_agent.errors import OutputRejectedError
from kernel.standalone_agent.families.planning import authors

_WRAPS = (
    lambda raw: "```json\n" + raw + "\n```",
    lambda raw: "```\n" + raw + "\n```",
    lambda raw: "Here it is: " + raw + "\nDone.",
)

_PLANNING = json.dumps({"output": {"files": ["a.yaml"]}, "contents": {"a.yaml": "x: 1\n"}})
_BA = json.dumps({"criteria": [
    {"node": "N1", "title": "T", "given": "g.", "when": "w", "then": ["t"]}]})
_FLOWLESS = json.dumps({"criteria": [
    {"key": "a", "under": "", "title": "T", "given": "g", "when": "w", "then": ["t"],
     "relates_to": []}]})


@pytest.mark.parametrize("wrap", range(len(_WRAPS)))
def test_a_planning_answer_inside_a_fence_is_accepted(wrap):
    # covers: DK-900b-2-iv
    # angle: seam
    wrapped = _WRAPS[wrap]
    assert authors._reply(wrapped(_PLANNING)) == authors._reply(_PLANNING)
    flow = SimpleNamespace(nodes={"N1": object()})
    assert ba_claude._drafts(wrapped(_BA), flow) == ba_claude._drafts(_BA, flow)
    assert ba_claude._request_entries(wrapped(_FLOWLESS)) == ba_claude._request_entries(_FLOWLESS)


@pytest.mark.parametrize("opening", ["[", '{"a":'])
def test_a_too_deeply_nested_answer_stays_a_refusal(opening):
    # covers: DK-900b-2-iv
    # angle: boundary
    with pytest.raises(OutputRejectedError, match="returned invalid JSON"):
        ba_claude.read_answer(opening * 100_000)
