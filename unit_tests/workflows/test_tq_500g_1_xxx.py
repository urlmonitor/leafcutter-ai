"""
MODULE: unit_tests/workflows/test_tq_500g_1_xxx.py
GOAL: RED tests for TQ-500g-1-xxx: in templates/workflows-js/fast-lane-ship.js a path with spaces or
    backslashes reaches every command whole, and an id or path with shell characters halts the run
    before any command carries it.
BUSINESS CONTEXT: The lane pasted paths and ids into its commands unquoted, so a workspace with a space
    (or Windows backslashes) stopped a finished run, and a hostile id would have run a command nobody
    wrote. The TEMPLATE runs under unit_tests/_workflow_engine_harness.py; the spaced-workspace test
    executes the recorded commands in a REAL shell against the real scripts on a real git repository.
ARCHITECTURE: Assertions are on recorded dispatches and the terminal payload only. A "command" is a
    command-step dispatch's JSON ``command`` or, for a prompt, the text from ``python`` to the line end.
"""

from __future__ import annotations

import json
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

_UNIT_TESTS_DIR = Path(__file__).resolve().parent.parent
if str(_UNIT_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_UNIT_TESTS_DIR))

import unit_tests.build_orchestration._tq500f3i_fixtures as gitfx  # noqa: E402
import unit_tests.build_orchestration._tq500g1ix_fixtures as ix  # noqa: E402
import unit_tests.build_orchestration._tq500g1v_gate_fixtures as g  # noqa: E402
import unit_tests.build_orchestration._tq500g1x_fixtures as x  # noqa: E402
import workflows._tq500g1v_fixtures as fx  # noqa: E402
from _workflow_engine_harness import (  # noqa: E402
    run_workflow_under_e2,
    shell_step_reply,
    workspace_ensure_reply,
)

SCRIPTS_SOURCE = g.GATE.parent.parent  # <repo>/scripts
STORE_REL = "docs/acceptance-criteria"
CLEAN_ID = "TQ-9101"
HOSTILE_RUN_IDS = ("TQ-9101; echo extra", "TQ-9101$(whoami)")
HOSTILE_STORE_ID = "TQ-9102`date`"
PATH_FLAGS = ("--ac-root", "--test-root", "--working-dir", "--workspace", "--reply-file", "--changelog-dir")
REDIRECTS = (">", "2>>")
COMMAND_RE = re.compile(r"\bpython3?\s+[\"A-Za-z/\\.][^\n]*?\.py\b[^\n]*")


def _commands(result) -> list[tuple[str, str]]:
    """Every ``(label, command)`` the drive dispatched, as a command step or written into a prompt."""
    found: list[tuple[str, str]] = []
    for call in result.agent_calls:
        text = str(call.prompt)
        if text.lstrip().startswith('{"step"'):
            found.append((str(call.label), fx.command_of(call)))
            continue
        found.extend((str(call.label), m.group(0)) for m in COMMAND_RE.finditer(text))
    return found


def _command(result, label: str, verb: str) -> str:
    """The one command dispatched under *label* that carries the word *verb*."""
    hits = [c for lbl, c in _commands(result) if lbl == label and re.search(rf"\s{verb}\b", c)]
    assert len(hits) == 1, f"expected one {verb!r} command under {label!r}, got {hits}; {fx.labels_of(result)}"
    return hits[0]


def _tokens(command: str) -> list[str]:
    """The shell words of *command*'s first line (a here-document body is not a command)."""
    return shlex.split(command.partition("<<")[0])


def _assert_paths_whole(label: str, command: str, wt: str, repo_root: str) -> set[str]:
    """Every path in *command* is one double-quoted, forward-slash word naming the intended file or folder.

    Returns the path-carrying flags (and ``script``) that were checked.
    """
    store, log = f"{wt}/{STORE_REL}", f"{wt}/.git/leafcutter-sync-with-main"
    expected = {
        "--ac-root": {store},
        "--test-root": {wt},
        "--working-dir": {wt},
        "--workspace": {wt},
        "--reply-file": {f"{log}-reply.json"},
        "--changelog-dir": {f"{wt}/changelogs"},
        ">": {f"{log}-reply.json"},
        "2>>": {f"{log}.log"},
    }
    where = f"{label}: {command.partition('<<')[0]!r}"
    try:
        tokens = _tokens(command)
    except ValueError as exc:
        pytest.fail(f"{where} does not split as a shell command: {exc}")
    script = tokens[1]
    root = repo_root if re.search(r"/scripts/(worktree|sync_with_main\w*)\.py$", script) else wt
    assert script.startswith(f"{root}/{{{{config.output_root}}}}/scripts/") and script.endswith(".py"), (
        f"{where}: the script path did not arrive as one whole argument: {tokens[:4]}")
    assert f'"{script}"' in command, f"{where}: the script path is not one double-quoted word"
    checked = {"script"}
    for index, token in enumerate(tokens[:-1]):
        if token not in PATH_FLAGS and token not in REDIRECTS:
            continue
        value = tokens[index + 1]
        assert value in expected[token], f"{where}: {token} received {value!r}, expected one of {expected[token]}"
        assert f'"{value}"' in command, f"{where}: {token} is not one double-quoted word"
        checked.add(token)
    return checked


def _run_in_shell(command: str, script: Path, cwd: Path) -> subprocess.CompletedProcess:
    """Run a recorded command in a real shell with only the interpreter and the script path swapped."""
    swap = f'"{Path(sys.executable).as_posix()}" "{script.as_posix()}"'
    swapped, count = re.subn(r'^\s*python3?\s+(?:"[^"]*"|\S+)', lambda _m: swap, command, count=1)
    assert count == 1, f"not a python command: {command!r}"
    with tempfile.TemporaryDirectory() as scratch:
        sh = Path(scratch) / "step.sh"
        sh.write_bytes((swapped + "\n").encode("utf-8"))
        return subprocess.run([fx._bash(), sh.as_posix()], cwd=cwd, capture_output=True, timeout=900)


def _stdout_json(proc: subprocess.CompletedProcess) -> dict:
    lines = [ln for ln in proc.stdout.decode("utf-8", "replace").splitlines() if ln.strip().startswith(("{", "["))]
    assert lines, f"no JSON printed (exit {proc.returncode}): {proc.stdout[-300:]!r} {proc.stderr[-600:]!r}"
    return json.loads(lines[-1])


def _knowledge_deployment(root: Path) -> Path:
    """A real deployed copy of the knowledge scripts whose declared sink is an empty file under *root*."""
    out = root / "kn_out"
    shutil.copytree(SCRIPTS_SOURCE / "knowledge", out / "scripts" / "knowledge",
                    ignore=shutil.ignore_patterns("__pycache__"))
    sink = root / "kn_sink" / "knowledge_emissions.jsonl"
    sink.parent.mkdir(parents=True)
    sink.write_bytes(b"")
    (out / "config").mkdir(parents=True)
    (out / "config" / "knowledge_sink.json").write_text(
        json.dumps({"knowledge_emission_sink": sink.as_posix()}), encoding="utf-8")
    return out / "scripts" / "knowledge" / "completion_routing_cli.py"


def _run_id(ac_id: str, overrides: dict | None = None):
    """Drive the template aimed at *ac_id*, with the green baseline replies for a clean run."""
    labels = fx.green_labels()
    labels.update(overrides or {})
    return run_workflow_under_e2(fx.WORKFLOW, timeout=60, label_responses=labels, args={"ac": ac_id})


def _refusal_text(result) -> str:
    return json.dumps(result.result).lower().replace("_", " ")


def _store_drive():
    """A drive whose resolver reports the clean id and then the hostile id from the store."""
    ids = [CLEAN_ID, HOSTILE_STORE_ID]
    return fx.run_lane({"resolve-connected": shell_step_reply(ids, command="fast_lane.py select_connected (test)")},
                       ac_ids=(CLEAN_ID,))


def _path_drive(path: str):
    """A drive whose workspace maker answers with *path*."""
    return fx.run_lane({"workspace-ensure": workspace_ensure_reply(path, branch="fast-lane/tq-9101", created=True)},
                       ac_ids=(CLEAN_ID,))


def test_xxx_spaced_workspace_reaches_the_real_scripts_as_one_argument(tmp_path: Path):
    # covers: TQ-500g-1-xxx
    # angle: discrimination
    # must_catch: claim --ac-root unquoted
    # must_catch: finish --test-root unquoted
    # must_catch: backslashes kept in the wrong-version commands
    # must_catch: knowledge-routing stage / observe --working-dir unquoted
    root = tmp_path / "My Projects"
    root.mkdir()
    sb = x.build(root)
    gitfx.write_ac_yaml(sb.work / "docs" / "acceptance-criteria", ix.AC_ID, x.test_spec(), work_status="todo")
    wt = sb.work.as_posix()
    given = str(sb.work)  # backslashes on Windows, as the workspace maker reports it
    assert " " in wt
    proc, listed = x.run_list(sb, base_ref="HEAD")
    assert proc.returncode == 0 and listed["error"] is None, listed
    entries = g.full_entries()
    entries[0] = ix.prep(x.N1, ("refresh_config.py", x.COND, "if refresh_due:  # spaced"))
    reply = json.dumps(ix.reply_obj(entries, work_key=ix.AC_ID), indent=2, ensure_ascii=False)
    result = fx.run_lane({fx.LIST: fx.ran(listed), fx.BREAKER: json.loads(reply)}, worktree=given,
                         ac_ids=(ix.AC_ID,), created=False)
    assert result.result and result.result.get("status") == "ok" and fx.calls(result, fx.PR), (
        result.result, fx.labels_of(result))

    steps = {
        "claim": ("claim-connected", "claim", "build_orchestration/fast_lane.py"),
        "recover": (fx.RECOVER, "recover", "build_orchestration/wrong_version_runner.py"),
        "list": (fx.LIST, "list", "build_orchestration/wrong_version_writer.py"),
        "finish": (fx.FINISH, "finish", "build_orchestration/wrong_version_gate.py"),
        "stage": ("knowledge-routing-step", "stage", "knowledge/completion_routing_cli.py"),
        "observe": ("knowledge-routing-observe", "observe", "knowledge/completion_routing_cli.py"),
    }
    needed = {"claim": "--ac-root", "recover": "--test-root", "list": "--test-root", "finish": "--test-root",
              "stage": "--working-dir", "observe": "--working-dir"}
    commands = {}
    for key, (label, verb, rel) in steps.items():
        command = _command(result, label, verb)
        checked = _assert_paths_whole(label, command, wt, wt)
        assert needed[key] in checked, (key, command)
        assert _tokens(command)[1].endswith(rel), (key, command)
        commands[key] = command

    cli = _knowledge_deployment(tmp_path)

    def run(key: str, script: Path) -> dict:
        return _stdout_json(_run_in_shell(commands[key], script, tmp_path))

    orchestration = SCRIPTS_SOURCE / "build_orchestration"
    assert run("recover", orchestration / "wrong_version_runner.py")["ok"] is True
    claimed = run("claim", orchestration / "fast_lane.py")
    assert claimed["claimed"] == [ix.AC_ID], claimed
    listing = run("list", orchestration / "wrong_version_writer.py")
    assert listing["error"] is None and listing["owed"], listing
    done = run("finish", orchestration / "wrong_version_gate.py")
    assert isinstance(done.get("gate_passed"), bool) and done["writer"]["written"] is True, done
    assert isinstance(done.get("verdict"), dict), done
    staged = run("stage", cli)
    assert staged["case"] == "completed", staged
    record = sb.work / ".git" / "knowledge_routing_run.json"
    assert record.is_file(), "stage recorded nothing in the workspace's git dir"
    observed = run("observe", cli)
    assert observed["case"] != "did_not_run", observed


def test_xxx_recorded_commands_quote_every_path(tmp_path: Path):
    # covers: TQ-500g-1-xxx
    # angle: seam
    # must_catch: release --ac-root unquoted
    repo = f"{tmp_path.as_posix()}/My Repo"
    worktree = str(tmp_path / "My Projects" / "app")
    wt = Path(worktree).as_posix()
    base = {"resolve-maker-path": shell_step_reply(f"{repo}/.git")}
    passing = fx.run_lane(base, worktree=worktree, ac_ids=(CLEAN_ID,), created=False)
    assert passing.result and passing.result.get("status") == "ok", (passing.result, fx.labels_of(passing))
    red_coder = {**fx.green_labels()[fx.CODER], "green": False}
    halting = fx.run_lane({**base, fx.CODER: red_coder}, worktree=worktree, ac_ids=(CLEAN_ID,))
    assert fx.released(halting), fx.labels_of(halting)

    seen: set[str] = set()
    for result in (passing, halting):
        for label, command in _commands(result):
            _assert_paths_whole(label, command, wt, repo)
            seen.add(_tokens(command)[1].rsplit("/", 1)[1] + " " + _tokens(command)[2])
    fast = ("select_connected", "check_producibility", "claim", "verify_red_baseline", "verify_green_and_coverage",
            "changelog_payload", "mark_done", "release")
    wanted = {f"fast_lane.py {verb}" for verb in fast} | {
        "completion_routing_cli.py stage", "completion_routing_cli.py observe", "scratch.py new-item",
        "wrong_version_runner.py recover", "wrong_version_writer.py list", "wrong_version_gate.py finish",
        "sync_with_main.py --workspace", "sync_with_main_answer.py --reply-file"}
    assert wanted <= seen, f"commands never checked: {sorted(wanted - seen)}; saw {sorted(seen)}"


def test_xxx_hostile_run_id_halts_before_any_dispatch():
    # covers: TQ-500g-1-xxx
    # angle: discrimination
    # must_catch: no character check on the run's own id before the Worktree phase
    for bad in HOSTILE_RUN_IDS:
        result = _run_id(bad)
        assert result.dispatch_count == 0, f"{bad!r}: dispatched {fx.labels_of(result)}"
        assert result.result and result.result.get("status") != "ok", (bad, result.result, result.stderr[-300:])
        assert bad in str(result.result.get("message")), f"the refused value is not quoted: {result.result}"


def test_xxx_hostile_id_from_the_store_halts_before_claim():
    # covers: TQ-500g-1-xxx
    # angle: discrimination
    # must_catch: build-set ids from the resolver's list are not checked
    result = _store_drive()
    labels = fx.labels_of(result)
    assert "resolve-connected" in labels, labels
    later = labels[labels.index("resolve-connected") + 1:]
    assert not later, f"dispatched after a refused store id: {later}"
    after = result.agent_calls[labels.index("resolve-connected") + 1:]
    assert not [c.label for c in after if HOSTILE_STORE_ID in str(c.prompt)]
    assert not fx.released(result), labels
    assert result.result and result.result.get("status") != "ok", result.result
    assert HOSTILE_STORE_ID in str(result.result.get("message")), result.result


def test_xxx_hostile_workspace_path_halts_before_resolve():
    # covers: TQ-500g-1-xxx
    # angle: discrimination
    # must_catch: no character check on the workspace path before the resolve command
    # must_catch: a backtick accepted in the workspace path
    control = _path_drive("/tmp/My Projects/wsMARK/app")
    assert "claim-connected" in fx.labels_of(control), f"a clean spaced path was refused: {control.result}"
    for name, char in (("double quote", '"'), ("dollar", "$"), ("backtick", "`"), ("line break", "\n")):
        result = _path_drive(f"/tmp/wsMARK{char}x/app")
        labels = fx.labels_of(result)
        assert "workspace-ensure" in labels, (name, labels)
        after = result.agent_calls[labels.index("workspace-ensure") + 1:]
        assert not [c.label for c in after if "wsMARK" in str(c.prompt)], f"{name}: the path was carried: {labels}"
        assert "resolve-connected" not in labels and "claim-connected" not in labels, f"{name}: ran on: {labels}"
        assert result.result and result.result.get("status") != "ok", (name, result.result)
        assert re.search(r"input[ -](was )?refused", _refusal_text(result)), (name, result.result)


def test_xxx_refused_value_is_never_cleaned_and_used():
    # covers: TQ-500g-1-xxx
    # angle: failure
    # must_catch: shell characters stripped from a refused store id and the run goes on
    stripped = {HOSTILE_RUN_IDS[0]: ("TQ-9101",), HOSTILE_RUN_IDS[1]: ("TQ-9101",)}
    for bad, forms in stripped.items():
        result = _run_id(bad)
        carried = [c.label for c in result.agent_calls if any(f in str(c.prompt) for f in forms)]
        assert not carried and "claim-connected" not in fx.labels_of(result), (bad, carried, fx.labels_of(result))
    result = _store_drive()
    labels = fx.labels_of(result)
    assert "claim-connected" not in labels, f"the run reached claim: {labels}"
    after = result.agent_calls[labels.index("resolve-connected") + 1:]
    assert not [c.label for c in after if "TQ-9102" in str(c.prompt)], labels


def test_xxx_refusal_is_named_input_refused_not_a_gate_refusal():
    # covers: TQ-500g-1-xxx
    # angle: criterion
    drives = {"run id": _run_id(HOSTILE_RUN_IDS[0]), "store id": _store_drive(),
              "workspace path": _path_drive("/tmp/wsMARK$x/app")}
    for name, result in drives.items():
        payload, text = result.result, _refusal_text(result)
        assert payload, (name, result.stderr[-300:])
        assert re.search(r"input[ -](was )?refused", text), f"{name}: not named input refused: {payload}"
        assert re.search(r"no command (has )?carried", text), f"{name}: does not say no command carried it: {payload}"
        assert payload.get("status") not in {"ok", "halt", "blocked", "error", "refused"}, (name, payload.get("status"))
        assert payload.get("gate") is None and "wrong version cause" not in text, (name, payload)
        assert "refused by the gate" not in text and "gate refusal" not in text, (name, payload)


def test_xxx_lane_body_refuses_and_accepts_through_the_real_workflow():
    # covers: TQ-500g-1-xxx
    # angle: reachability
    plain = _run_id(CLEAN_ID, {"resolve-connected": shell_step_reply([], command="select_connected (test)")})
    assert "resolve-connected" in fx.labels_of(plain), (fx.labels_of(plain), plain.result)
    assert plain.result.get("nothing_to_build") is True, plain.result
    hostile = _run_id(HOSTILE_RUN_IDS[0])
    assert hostile.dispatch_count == 0, fx.labels_of(hostile)
    assert re.search(r"input[ -](was )?refused", _refusal_text(hostile)), hostile.result
