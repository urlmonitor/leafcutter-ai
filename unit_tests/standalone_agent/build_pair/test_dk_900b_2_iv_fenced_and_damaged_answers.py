"""DK-900b-2-iv: a complete answer in a fence or sentence is accepted; a damaged one never repaired."""

from __future__ import annotations

import pytest

from kernel.standalone_agent.errors import OutputRejectedError
from unit_tests.standalone_agent.build_pair import _build_pair_support as build

_FILE_TEXT = ("# PLT-100a-1\nDOC = '''\n```\n{ \"a\": [1] }\n```\n'''\n"
              "def availability(stock):\n    return 'notify-me'\n")

_WRAPS = {
    "json-fence": lambda raw: "```json\n" + raw + "\n```",
    "bare-fence": lambda raw: "```\n" + raw + "\n```",
    "sentence": lambda raw: "Here is my answer: " + raw + "\nThat is all.",
}


def _run(deployed, tmp_path, role, monkeypatch, text):
    from kernel.standalone_agent.runner import run_assignment

    workspace = build.build_workspace(tmp_path, role)
    build.fake_claude(monkeypatch, text)
    out = workspace / "results"
    result = run_assignment(
        build.assignment(role), workspace=workspace, install_root=deployed,
        output_dir=out, provider="claude")
    return result, out


def _text(role):
    """The file text; a proposed test file must also define a test."""
    return _FILE_TEXT + build.sample_test() if role == build.WRITER else _FILE_TEXT


@pytest.mark.parametrize("wrap", sorted(_WRAPS))
@pytest.mark.parametrize("role", [build.WRITER, build.CODER])
def test_a_complete_answer_inside_a_fence_or_a_sentence_is_accepted(
        deployed, tmp_path, monkeypatch, role, wrap):
    # covers: DK-900b-2-iv
    # angle: criterion
    path = build.NEW_TEST if role == build.WRITER else build.TARGET
    raw = build.reply(role, {path: _text(role)})
    _, out = _run(deployed, tmp_path, role, monkeypatch, _WRAPS[wrap](raw))
    files = [p for p in out.rglob("*") if p.is_file() and p.name == path.rsplit("/", 1)[-1]]
    assert len(files) == 1
    assert files[0].read_text(encoding="utf-8") == _text(role)


@pytest.mark.parametrize("role", [build.WRITER, build.CODER])
def test_a_fenced_answer_with_a_forbidden_path_is_still_refused(
        deployed, tmp_path, monkeypatch, role):
    # covers: DK-900b-2-iv
    # angle: failure
    raw = build.reply(role, {"src/forbidden/x.py": _text(role)})
    refusal = {build.WRITER: "Only designed test files", build.CODER: "assigned non-test targets"}
    with pytest.raises(OutputRejectedError, match=refusal[role]):
        _run(deployed, tmp_path, role, monkeypatch, _WRAPS["json-fence"](raw))


def _valid():
    return build.reply(build.CODER, {build.TARGET: _FILE_TEXT})


_DAMAGED = {
    "line-break": lambda v: v.replace("\\n", "\n", 1),
    "unescaped-quote": lambda v: v.replace("def availability", 'def "availability', 1),
    "cut-off": lambda v: v[:-20],
    "twice": lambda v: v + "\n" + v,
    "extra-brace": lambda v: v + "}",
    "cut-list": lambda v: "[" + v,
    "extra-square": lambda v: v + "]",
}


@pytest.mark.parametrize("fenced", [False, True])
@pytest.mark.parametrize("kind", sorted(_DAMAGED))
def test_a_damaged_answer_is_refused_and_never_repaired(
        deployed, tmp_path, monkeypatch, kind, fenced):
    # covers: DK-900b-2-iv
    # angle: discrimination
    raw = _DAMAGED[kind](_valid())
    text = "```json\n" + raw + "\n```" if fenced else raw
    with pytest.raises(OutputRejectedError, match="returned invalid JSON"):
        _run(deployed, tmp_path, build.CODER, monkeypatch, text)
    out = tmp_path / f"consumer for {build.CODER}" / "results"
    assert not out.exists() or not [p for p in out.rglob("*") if p.is_file()]
