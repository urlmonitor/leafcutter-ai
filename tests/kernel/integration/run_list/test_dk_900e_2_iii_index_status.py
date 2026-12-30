"""
MODULE: tests.kernel.integration.run_list.test_dk_900e_2_iii_index_status
GOAL: The status answer of the derived run index when nothing can be asked (DK-900e-2-iii).
BUSINESS CONTEXT: A missing index must be named with its reason and never look like no runs.
ARCHITECTURE: Enters through kernel.standalone_agent.cli.main, as the installed launcher does. No
    test needs Neo4j: refused, silent and hanging addresses are made here, the driver is a fake
    where its own answer matters.
"""

from __future__ import annotations

import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from kernel.contracts.enums import RunStatus
from tests.kernel.run_list_support import (
    QUESTION_ID, ROOT, call, make_install, ok, snapshot, states, write_question, write_run,
)

VARIABLE = "LEAFCUTTER_NEO4J_URI"
ADDRESS = "bolt://localhost:7687"
SESSIONS = ("agent-session", "terminal")
CASES = {"A": ("none", None), "B": ("neo4j", ADDRESS)}
DISABLED = {"state": "unavailable", "reason_code": "disabled", "reason": "not configured"}


def _unreachable(address):
    return {"state": "unavailable", "reason_code": "unreachable", "reason": "not reachable",
            "address": address}


def _driver_failed(address, error):
    return {"state": "unavailable", "reason_code": "driver_failed",
            "reason": f"the driver reported {error}", "address": address}


def _write_config(install, backend):
    (install / "config" / "kernel_config.default.json").write_text(json.dumps({"knowledge": {
        "backend": backend, "neo4j_uri_env": VARIABLE,
        "neo4j_username_env": "LEAFCUTTER_NEO4J_USERNAME",
        "neo4j_password_env": "LEAFCUTTER_NEO4J_PASSWORD"}}), encoding="utf-8")


@pytest.fixture
def project(tmp_path, monkeypatch):
    """An install with the two runs of the requirement; nothing listens at ADDRESS."""
    for name in (VARIABLE, "LEAFCUTTER_KERNEL_CONFIG", "LEAFCUTTER_NEO4J_USERNAME",
                 "LEAFCUTTER_NEO4J_PASSWORD", "CLAUDECODE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    install, log_root = make_install(tmp_path)
    write_run(log_root, "gr-build-0301", RunStatus.COMPLETED)
    write_question(write_run(log_root, "gr-plan-0203", RunStatus.WAITING_HUMAN), "gr-plan-0203")
    connect = socket.create_connection
    contacted = []

    def _connect(target, *args, **kwargs):
        contacted.append(target)
        if target == ("localhost", 7687):  # a developer may run a real Neo4j there
            raise ConnectionRefusedError
        return connect(target, *args, **kwargs)

    monkeypatch.setattr(socket, "create_connection", _connect)

    def configure(backend, address=None):
        _write_config(install, backend)
        if address is None:
            monkeypatch.delenv(VARIABLE, raising=False)
        else:
            monkeypatch.setenv(VARIABLE, address)

    return SimpleNamespace(install=install, log_root=log_root, configure=configure,
                           contacted=contacted)


def _as_session(monkeypatch, session):
    monkeypatch.delenv("CLAUDECODE", raising=False)
    if session == "agent-session":
        monkeypatch.setenv("CLAUDECODE", "1")


@pytest.fixture
def listener():
    """A socket that takes connections and never says a word."""
    with socket.create_server(("127.0.0.1", 0)) as server:
        yield f"bolt://127.0.0.1:{server.getsockname()[1]}"


def _fake_driver(monkeypatch, error=None):
    """Install a fake neo4j whose server check raises error; return what driver() was given."""
    given = {}

    class _Driver:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return None

        def verify_connectivity(self):
            if error is not None:
                raise error

    def _open(address, **options):
        given.update(options, address=address)
        return _Driver()

    monkeypatch.setitem(sys.modules, "neo4j",
                        SimpleNamespace(GraphDatabase=SimpleNamespace(driver=_open)))
    return given


@pytest.mark.parametrize(("backend", "address"),
                         [("none", None), ("none", ADDRESS), ("neo4j", None), ("neo4j", " ")])
def test_an_index_without_backend_or_address_is_not_configured_and_nothing_is_contacted(
    project, capsys, monkeypatch, backend, address,
):
    # covers: DK-900e-2-iii
    # angle: criterion
    lookups = []
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: lookups.append(a) or [])
    project.configure(backend, address)
    assert ok(["index-status"], project.install, capsys) == DISABLED
    assert project.contacted == lookups == []


def test_unreachable_index_status_is_unavailable_not_reachable_naming_the_address(
    project, capsys, monkeypatch,
):
    # covers: DK-900e-2-iii
    # angle: criterion
    project.configure("neo4j", ADDRESS)
    for session in SESSIONS:
        _as_session(monkeypatch, session)
        assert ok(["index-status"], project.install, capsys) == _unreachable(ADDRESS)
    assert project.contacted == [("localhost", 7687)] * 2
    monkeypatch.setitem(sys.modules, "neo4j", None)
    assert ok(["index-status"], project.install, capsys) == _unreachable(ADDRESS)


def test_a_silent_server_and_a_hanging_name_lookup_are_given_up_within_two_seconds(
    project, capsys, monkeypatch, listener,
):
    # covers: DK-900e-2-iii
    # angle: failure
    """The silent server is asked with the real driver. Its connection stood: not "unreachable"."""
    import neo4j  # noqa: F401, PLC0415 - loaded before the clock starts

    project.configure("neo4j", listener)
    started = time.monotonic()
    assert ok(["index-status"], project.install, capsys) == _driver_failed(
        listener, "TimeoutError")
    assert time.monotonic() - started < 2

    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: time.sleep(5) or [])
    project.configure("neo4j", "bolt://slow.invalid:7687")
    started = time.monotonic()
    assert ok(["index-status"], project.install, capsys) == _unreachable(
        "bolt://slow.invalid:7687")
    assert time.monotonic() - started < 2


def test_a_name_lookup_that_hangs_does_not_keep_the_process(project):
    # covers: DK-900e-2-iii
    # angle: failure
    project.configure("neo4j", "bolt://slow.invalid")
    script = (
        "import socket, sys, time\n"
        "from pathlib import Path\n"
        "from kernel.standalone_agent.cli import main\n"
        "socket.getaddrinfo = lambda *a, **k: time.sleep(120)\n"
        f"sys.exit(main(['index-status'], install_root=Path({str(project.install)!r})))\n")
    done = subprocess.run(
        [sys.executable, "-c", script], cwd=ROOT, capture_output=True, encoding="utf-8",
        errors="replace", timeout=30, env=dict(os.environ, PYTHONPATH=str(ROOT)))
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == _unreachable("bolt://slow.invalid")


def test_an_address_without_a_port_is_asked_at_the_bolt_port(project, capsys):
    # covers: DK-900e-2-iii
    # angle: criterion
    project.configure("neo4j", "bolt://localhost")
    assert ok(["index-status"], project.install, capsys) == _unreachable("bolt://localhost")
    assert project.contacted == [("localhost", 7687)]


@pytest.mark.parametrize("address", ["localhost", "bolt://", "bolt://[::1", "bolt://h:port",
                                     "bolt://h:99999", f"bolt://{'a' * 64}.invalid"])
def test_an_address_that_is_none_is_not_reachable(project, capsys, address):
    # covers: DK-900e-2-iii
    # angle: failure
    project.configure("neo4j", address)
    assert ok(["index-status"], project.install, capsys) == _unreachable(address)


def test_a_listening_server_without_the_driver_is_unavailable_with_its_own_reason(
    project, capsys, monkeypatch, listener,
):
    # covers: DK-900e-2-iii
    # angle: failure
    monkeypatch.setitem(sys.modules, "neo4j", None)
    project.configure("neo4j", listener)
    assert ok(["index-status"], project.install, capsys) == {
        "state": "unavailable", "reason_code": "driver_missing",
        "reason": "the neo4j driver is not installed", "address": listener}


def test_whatever_the_driver_raises_is_an_answer(project, capsys, monkeypatch, listener):
    # covers: DK-900e-2-iii
    # angle: failure
    """DriverError and Neo4jError share no base class but Exception."""
    from neo4j.exceptions import AuthError, ServiceUnavailable  # noqa: PLC0415

    project.configure("neo4j", listener)
    for error in (ServiceUnavailable("x"), AuthError("x"), RuntimeError("x"), KeyError("x")):
        _fake_driver(monkeypatch, error)
        assert ok(["index-status"], project.install, capsys) == _driver_failed(
            listener, type(error).__name__)


def test_a_driver_that_breaks_while_loading_is_an_answer(
    project, tmp_path, capsys, monkeypatch, listener,
):
    # covers: DK-900e-2-iii
    # angle: failure
    (tmp_path / "broken" / "neo4j").mkdir(parents=True)
    (tmp_path / "broken" / "neo4j" / "__init__.py").write_text(
        "raise AttributeError('x')", encoding="utf-8")
    for name in [m for m in sys.modules if m.split(".")[0] == "neo4j"]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.syspath_prepend(str(tmp_path / "broken"))
    project.configure("neo4j", listener)
    assert ok(["index-status"], project.install, capsys) == _driver_failed(
        listener, "AttributeError")


def test_a_server_that_answers_the_driver_is_available(project, capsys, monkeypatch, listener):
    # covers: DK-900e-2-iii
    # angle: criterion
    """The driver gets the login of the config, not the address's own, and what follows ?."""
    monkeypatch.setenv("LEAFCUTTER_NEO4J_USERNAME", "reader")
    monkeypatch.setenv("LEAFCUTTER_NEO4J_PASSWORD", "marker-login")
    given = _fake_driver(monkeypatch)
    project.configure("neo4j", listener.replace("//", "//xyzzy:xyzzy@") + "?policy=xyzzy")
    assert ok(["index-status"], project.install, capsys) == {
        "state": "available", "reason_code": None, "reason": None, "address": listener}
    assert given["address"] == f"{listener}?policy=xyzzy"
    assert given["auth"] == ("reader", "marker-login")


@pytest.mark.parametrize(("address", "shown"), [
    ("bolt://localhost:7687?user=u&password=xyzzy", ADDRESS),
    ("bolt://localhost:7687#xyzzy", ADDRESS),
    ("bolt://localhost:7687?password=a@xyzzy", "bolt://"),
    ("bolt://xyzzy:p?q@localhost:7687", "bolt://"),
    ("xyzzy:x://xyzzy@localhost:7687", "localhost:7687"),
])
def test_what_may_be_a_password_elsewhere_in_the_address_is_not_printed(
    project, capsys, address, shown,
):
    # covers: DK-900e-2-iii
    # angle: failure
    project.configure("neo4j", address)
    assert ok(["index-status"], project.install, capsys) == _unreachable(shown)


@pytest.mark.parametrize("login", ["xyzzy:xyzzy@", "xyzzy:a/xyzzy@", "xyzzy@b:xyzzy@"])
@pytest.mark.parametrize("scheme", ["bolt://", ""])
def test_a_login_inside_the_address_is_neither_printed_nor_logged(
    project, capsys, caplog, scheme, login,
):
    # covers: DK-900e-2-iii
    # angle: failure
    caplog.set_level("DEBUG")
    project.configure("neo4j", f"{scheme}{login}localhost:7687")
    capsys.readouterr()
    from kernel.standalone_agent.cli import main  # noqa: PLC0415

    assert main(["index-status"], install_root=project.install) == 0
    printed = capsys.readouterr()
    assert json.loads(printed.out) == _unreachable(f"{scheme}localhost:7687")
    for text in (printed.out, printed.err, caplog.text):
        assert "xyzzy" not in text


def test_the_override_file_of_the_kernel_config_configures_the_index(
    project, tmp_path, capsys, monkeypatch,
):
    # covers: DK-900e-2-iii
    # angle: criterion
    """The shipped file is replaced by every build, so this is where a person sets the backend."""
    project.configure("none", ADDRESS)
    override = tmp_path / "mine.json"
    override.write_text('{"knowledge": {"backend": "neo4j"}}', encoding="utf-8")
    monkeypatch.setenv("LEAFCUTTER_KERNEL_CONFIG", str(override))
    assert ok(["index-status"], project.install, capsys) == _unreachable(ADDRESS)


@pytest.mark.parametrize(("place", "text"), [
    ("shipped", None), ("shipped", "{"), ("shipped", "[]"), ("shipped", '{"knowledge": {}}'),
    ("shipped", '{"knowledge": {"backend": "x"}}'),
    ("shipped", '{"knowledge": {"backend": "neo4j"}}'),
    ("shipped", '{"knowledge": {"backend": "neo4j", "neo4j_uri_env": null}}'),
    pytest.param("shipped", "[" * 200_000, id="nested too deep"),
    ("override", None), ("override", '{"knowledge": []}'), ("override", '{"knowledge": ""}'),
    ("override", '{"knowledge": null}'), ("override", '{"knowledge": [["backend", "neo4j"]]}')])
def test_a_config_that_cannot_be_used_is_named_and_not_called_not_configured(
    project, tmp_path, capsys, monkeypatch, place, text,
):
    # covers: DK-900e-2-iii
    # angle: discrimination
    """kernel.config refuses these files too."""
    path = project.install / "config" / "kernel_config.default.json"
    if place == "override":
        project.configure("none", ADDRESS)
        path = tmp_path / "mine.json"
        monkeypatch.setenv("LEAFCUTTER_KERNEL_CONFIG", str(path))
    if text is not None:
        path.write_text(text, encoding="utf-8")
    assert ok(["index-status"], project.install, capsys) == {
        "state": "unavailable", "reason_code": "config_unreadable",
        "reason": f"the kernel config cannot be used: {path}"}


@pytest.mark.parametrize("case", CASES)
def test_unavailable_index_answer_carries_no_run_count_and_no_run_list(project, capsys, case):
    # covers: DK-900e-2-iii
    # angle: criterion
    """Only these fields exist, each a text: nothing can be read as zero runs."""
    project.configure(*CASES[case])
    answer = ok(["index-status"], project.install, capsys)
    assert set(answer) - {"address"} == {"state", "reason_code", "reason"}
    assert all(value and isinstance(value, str) for value in answer.values())


@pytest.mark.parametrize("session", SESSIONS)
@pytest.mark.parametrize("case", CASES)
def test_run_list_and_status_are_unchanged_while_the_index_is_down(
    project, capsys, monkeypatch, case, session,
):
    # covers: DK-900e-2-iii
    # angle: criterion
    """Both answers equal those of an install without any index setting, and load no index code."""
    commands = (["list"], ["status", "gr-plan-0203"])
    before = [call(argv, project.install, capsys)[2] for argv in commands]
    _as_session(monkeypatch, session)
    project.configure(*CASES[case])
    assert ok(["index-status"], project.install, capsys)["state"] == "unavailable"
    assert [call(argv, project.install, capsys)[2] for argv in commands] == before
    assert states(json.loads(before[0])) == {
        "gr-build-0301": "completed", "gr-plan-0203": "waiting_human"}
    status = json.loads(before[1])
    assert status["status"] == "waiting_human"
    assert [p["interaction_id"] for p in status["pending_interactions"]] == [QUESTION_ID]

    script = (
        "import sys\n"
        "from pathlib import Path\n"
        "from kernel.standalone_agent.cli import main\n"
        f"for argv in {commands!r}:\n"
        f"    assert main(argv, install_root=Path({str(project.install)!r})) == 0\n"
        "loaded = [m for m in sys.modules if m.startswith(('neo4j', 'kernel.graphs.run_index'))]\n"
        "assert not loaded, loaded\n")
    done = subprocess.run(
        [sys.executable, "-c", script], cwd=ROOT, capture_output=True, encoding="utf-8",
        errors="replace", timeout=60, env=dict(os.environ, PYTHONPATH=str(ROOT)))
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.parametrize("case", CASES)
def test_index_status_writes_nothing_to_any_run_record(project, capsys, monkeypatch, case):
    # covers: DK-900e-2-iii
    # angle: criterion
    (project.log_root / "runs" / "gr-plan-0203" / "checkpoints.sqlite").write_bytes(b"no database")
    before = snapshot(project.log_root)

    def _no_database(*args, **kwargs):
        raise AssertionError("a checkpoint database was opened")

    monkeypatch.setattr(sqlite3, "connect", _no_database)
    project.configure(*CASES[case])
    assert ok(["index-status"], project.install, capsys)["state"] == "unavailable"
    assert snapshot(project.log_root) == before


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-30 [test-writer]: The index status and its failure cases. (#DK-900e-2-iii)
# ====================================================================
