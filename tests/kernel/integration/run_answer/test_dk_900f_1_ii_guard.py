"""DK-900f-1-ii: no prompt and no answer unless a person runs it at an interactive terminal."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from kernel.graphs import run_control
from tests.kernel.integration.run_answer import _support as sup
from tests.kernel.integration.run_start._support import clean_env


def _untouched(project):
    project.assert_still_waiting()
    assert not (project.config_dir / "answer.key").exists(), "the key was read or created"


@pytest.mark.parametrize("source", ["pipe", "null-device"])
def test_terminal_answer_cli_subprocess_with_pipe_exits_nonzero(project, source):
    # covers: DK-900f-1-ii
    # angle: reachability
    """On Windows the null device says isatty() True, so isatty() alone is not enough."""
    project.seed()
    stdin = subprocess.PIPE if source == "pipe" else subprocess.DEVNULL
    text = f"{sup.RUN}\n{sup.ANSWER}\n" if source == "pipe" else None

    answered = project.finish(project.popen(["answer"], stdin=stdin), text)

    reason = answered.refused("input_not_interactive")
    assert "interactive terminal" in reason["text"]
    assert sup.QUESTION not in answered.err
    _untouched(project)


def test_refused_start_records_no_answer_and_run_keeps_waiting(project):
    # covers: DK-900f-1-ii
    # angle: criterion
    project.seed()
    answered, person = project.answer(sup.RUN, sup.ANSWER, interactive=False)
    answered.refused("input_not_interactive")
    assert person.reads == 0
    _untouched(project)


@pytest.mark.parametrize("marker", run_control.HOST_CLI_MARKERS)
def test_answer_command_refuses_piped_stdin_and_host_cli_marker_before_prompting(project, monkeypatch, marker):
    # covers: DK-900f-1-ii
    # angle: discrimination
    project.seed()
    monkeypatch.setenv(marker, "1")

    answered, person = project.answer(sup.RUN, sup.ANSWER)

    reason = answered.refused("agent_session")
    assert "agent session" in reason["text"]
    assert person.reads == 0
    monkeypatch.delenv(marker)
    piped, person = project.answer(sup.RUN, sup.ANSWER, interactive=False)
    piped.refused("input_not_interactive")
    assert person.reads == 0
    _untouched(project)


@pytest.mark.skipif(sys.platform == "win32", reason="needs a POSIX pseudo terminal")
def test_real_terminal_inside_an_agent_session_is_refused(project):
    # covers: DK-900f-1-ii
    # angle: deployed
    if sys.platform == "win32":
        return
    project.seed()
    master, slave = os.openpty()
    try:
        process = project.popen(["answer"], stdin=slave, session=True, start_new_session=True)
        os.write(master, f"{sup.RUN}\n{sup.ANSWER}\n".encode())
        answered = project.finish(process)
    finally:
        os.close(master)
        os.close(slave)
    answered.refused("agent_session")
    _untouched(project)


@pytest.mark.parametrize("word", ["--yes", "--interactive", "--config-dir"])
def test_no_option_of_the_command_line_changes_the_check(project, word):
    # covers: DK-900f-1-ii
    # angle: boundary
    project.seed()
    project.call("answer", word, console=sup.Person(sup.RUN, sup.ANSWER)).refused("usage")
    _untouched(project)


def test_answer_command_runs_as_a_subprocess_and_prints_one_json_object(project):
    # covers: DK-900f-1-ii
    # angle: reachability
    """What the launcher runs: standalone_agent.cli.main(argv, install_root=...)."""
    project.seed()
    code = ("import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); "
            "from kernel.standalone_agent.cli import main; "
            "sys.exit(main(['answer'], install_root=Path(sys.argv[2])))")

    done = subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", "-c", code, str(sup.ROOT),
         str(project.install)], input=f"{sup.RUN}\n{sup.ANSWER}\n", capture_output=True,
        encoding="utf-8", env=clean_env(), timeout=60, check=False)

    assert done.returncode == 2, done.stdout + done.stderr
    assert json.loads(done.stdout)["reason"]["code"] == "input_not_interactive"
    project.assert_still_waiting()
