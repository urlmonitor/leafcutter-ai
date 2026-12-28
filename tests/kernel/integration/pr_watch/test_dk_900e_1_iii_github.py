"""DK-900e-1-iii: the interval, a GitHub that cannot be read, the account and the watch block."""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from kernel.contracts.enums import RunStatus
from kernel.graphs.pr_watch import pull_request as reading
from kernel.persistence.fsutil import file_lock
from tests.kernel.integration.pr_watch import _support as sup
from tests.kernel.run_list_support import write_run

pytestmark = pytest.mark.shared_layout_reader

_KEY = "checks_interval_seconds"
_ACCOUNT = "octo-maintainer"


def _schema_takes(delivery: Any) -> bool:
    path = sup.ROOT / "config" / "skills_config.schema.json"
    schema = json.loads(path.read_text(encoding="utf-8"))["properties"]["github_delivery"]
    return jsonschema.Draft7Validator(schema).is_valid(delivery)


@pytest.mark.parametrize(("delivery", "seconds", "problem"), [
    (None, 60, None), ({_KEY: 120}, 120, None), ({_KEY: 10}, 10, None),
    ({_KEY: 9}, 60, "9"), ({_KEY: 0}, 60, "0"), ({_KEY: -5}, 60, "-5"),
    ({_KEY: 12.5}, 60, "12.5"), ({_KEY: "120"}, 60, "120"), ({_KEY: True}, 60, "true"),
    ("no-object", 60, "github_delivery")],
    ids=["unset", "120", "10", "9", "0", "negative", "fraction", "text", "bool", "no-object"])
def test_the_interval_comes_from_the_project_setting_for_processes_started_after_it(
        waiting, settings, delivery, seconds, problem):
    # covers: DK-900e-1-iii
    # angle: boundary
    default = json.loads((sup.ROOT / "config" / "skills_config.default.json").read_text("utf-8"))
    assert _KEY not in json.dumps(default)
    already = sup.Looks(lambda: settings({_KEY: 120}), None)
    waiting.watch(already)
    assert already.seconds == [60, 60, 60], "a running watcher keeps the interval it started with"
    if delivery is not None:
        settings(delivery)
    else:
        settings({})

    looks = sup.Looks()
    waiting.watch(looks)

    assert looks.seconds == [seconds]
    said = waiting.status()["watch"]["setting_problem"]
    if problem is None:
        assert said is None
    else:
        assert said and problem.lower() in said.lower(), said
        assert problem == "github_delivery" or _KEY in said, said
    if delivery is not None:
        assert _schema_takes(delivery) is (problem is None), "the schema and the watcher differ"


_UNREADABLE: dict[str, dict[str, Any]] = {
    "http-502": {"unreadable": True},
    "gh-exits-non-zero": {"faults": {"pulls/301": "missing"}},
    "no-json": {"faults": {"pulls/301": "garbled"}},
    "hanging-call": {"faults": {"pulls/301": "hang"}},
    "rules-403-without-upgrade": {"faults": {"rules/branches": "forbidden"}},
    "rules-404": {"faults": {"rules/branches": "missing"}},
    "gh-missing": {},
}


@pytest.mark.parametrize("fault", _UNREADABLE)
def test_while_github_cannot_be_read_the_run_waits_status_says_why_and_looking_goes_on(
        waiting, monkeypatch, fault):
    # covers: DK-900e-1-iii
    # angle: discrimination
    waiting.show(done=6, **_UNREADABLE[fault])
    real = reading.run_gh

    def missing(*_: Any) -> Any:
        message = "no such program: gh"
        raise FileNotFoundError(message)

    if fault == "gh-missing":
        monkeypatch.setattr(reading, "run_gh", missing)
    seen: list[dict] = []

    def look() -> None:
        assert waiting.steps() == [], "woken although GitHub could not be read"
        record = waiting.record()
        assert (record.status.value, record.failure) == ("waiting_host", None)
        seen.append(waiting.status()["watch"]["unreadable"])

    def answers_again() -> None:
        look()
        monkeypatch.setattr(reading, "run_gh", real)
        waiting.show(done=6)

    looks = sup.Looks(look, look, look, look, answers_again)

    assert waiting.watch(looks, call_timeout_seconds=1), "it goes on although the run asks"

    assert len(looks.seconds) == 5, "it stopped looking"
    assert all(item and item["why"] and item["since"] for item in seen), seen
    assert len({item["since"] for item in seen}) == 1, "`since` is the first failed look"
    assert waiting.watch_json()["unreadable"] is None
    assert len(waiting.steps()) == 1
    waiting.assert_asks()


def test_the_named_account_is_used_without_switching_the_active_account_of_gh(
        waiting, settings, monkeypatch, caplog):
    # covers: DK-900e-1-iii
    # angle: discrimination
    caplog.set_level(logging.DEBUG)
    settings({"account": _ACCOUNT})
    monkeypatch.setenv("GH_TOKEN", "the-callers-own-token")

    waiting.watch(sup.Looks(None, lambda: waiting.show(done=6)))

    calls, tokens = waiting.github.calls(), waiting.github.tokens()
    assert len(waiting.steps()) == 1
    assert not [call for call in calls if "switch" in call], "the active account was switched"
    assert any(call[:2] == ["auth", "token"] and _ACCOUNT in call for call in calls)
    assert {token for call, token in zip(calls, tokens) if call[0] == "api"} == {
        "stand-in-token"}
    shown = json.dumps(waiting.status()) + json.dumps(waiting.watch_json())
    assert "stand-in-token" not in shown + waiting.watch_log() + caplog.text

    waiting.restore()
    waiting.show(done=6, faults={"auth token": "missing"})

    def unknown_login() -> None:
        assert waiting.steps() == []
        why = waiting.status()["watch"]["unreadable"]["why"]
        assert _ACCOUNT in why, why

    waiting.watch(sup.Looks(unknown_login, unknown_login))


def test_list_and_status_show_the_watch_block_of_a_waiting_run_without_langgraph(
        waiting, tmp_path):
    # covers: DK-900e-1-iii
    # angle: real_artifact
    others = {"gr-build-00000401": (RunStatus.WAITING_HUMAN, "build"),
              "gr-build-00000402": (RunStatus.RUNNING, "build"),
              "gr-build-00000403": (RunStatus.COMPLETED, "build"),
              "gr-plan-00000404": (RunStatus.WAITING_HOST, "plan"),
              "run-0000000000000405": (RunStatus.WAITING_HOST, None)}

    def shown(name: str) -> tuple[dict, dict]:
        with file_lock(waiting.lock):
            listing, first = sup.answer(sup.command(waiting, tmp_path, "list", name=name))
            status, second = sup.answer(
                sup.command(waiting, tmp_path, "status", sup.RUN_ID, name=f"{name}-status"))
        assert first["langgraph"] == second["langgraph"] == []
        entry = sup.entry(listing)
        assert entry["status"] == status["status"] == "waiting_host"
        assert entry["watch"] == status["watch"]
        for run_id in others:
            assert sup.entry(listing, run_id)["watch"] is None, run_id
        return entry["watch"], waiting.watch_json()

    for run_id, (state, kind) in others.items():
        write_run(Path(waiting.project.log_root), run_id, state,
                  **({"run_kind": kind} if kind else {}))
    waiting.watch(sup.Looks())

    block, saved = shown("readable")

    assert block["unreadable"] is None and block["setting_problem"] is None
    assert datetime.fromisoformat(block["last_look_at"]) == datetime.fromisoformat(
        saved["last_look_at"])

    waiting.show(unreadable=True)
    waiting.watch(sup.Looks())

    block, _ = shown("unreadable")

    assert block["unreadable"]["why"] and datetime.fromisoformat(block["unreadable"]["since"])
