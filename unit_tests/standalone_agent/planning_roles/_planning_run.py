"""Running a planning role: the installed launcher, the shared runner and the CLI surface,
the fake Claude host and the tamper seams on the installed catalog.
"""

from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import subprocess
import sys

import jsonschema

from unit_tests.standalone_agent.planning_roles import _planning_store as st


def published(directory: Path) -> list[str]:
    return sorted(p.relative_to(directory).as_posix() for p in directory.rglob("*") if p.is_file())


def sources(workspace: Path) -> dict[str, bytes]:
    """Every consumer file outside the output folders and the assignment."""
    return {
        p.relative_to(workspace).as_posix(): p.read_bytes()
        for p in workspace.rglob("*")
        if p.is_file() and p.name != "assignment.json"
        and not p.relative_to(workspace).parts[0].startswith(("results", "."))
    }


def folders(workspace: Path) -> set[str]:
    return {p.relative_to(workspace).as_posix() for p in workspace.rglob("*") if p.is_dir()}


def launch(deployed: Path, workspace: Path, role: str, *, out: str = "results") -> dict:
    """Run the installed launcher as a real process; expects success and returns the receipt."""
    launcher = deployed / "bin" / ("leafcutter.cmd" if os.name == "nt" else "leafcutter")
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "PATH", "PATHEXT", "HOME", "USERPROFILE",
    }}
    env["PATH"] = os.pathsep.join(
        [str(launcher.parent), str(Path(sys.executable).parent), env["PATH"]])
    env["PYTHONUTF8"] = "1"
    run = subprocess.run(
        [str(launcher), "agent", "run", role, "--provider", "scripted",
         "--input", "assignment.json", "--output", out],
        cwd=workspace, env=env, encoding="utf-8", capture_output=True, timeout=900,
    )
    assert run.returncode == 0, (run.stdout, run.stderr)
    receipt = json.loads(run.stdout)
    jsonschema.validate(receipt, st.read_json(st.SCHEMAS / "standalone-cli-result.schema.json"))
    return receipt


def reply(output: dict, contents: dict[str, str] | None = None) -> str:
    """The text of one Claude reply: the role's output and the full text of each listed file."""
    return json.dumps({"output": output, "contents": contents or {}})


def fake_claude(monkeypatch, reply_text: str, *, during=None) -> list[dict]:
    """Stub the native process boundary; returns one entry per attempted host call."""
    from kernel.standalone_agent.ba import claude_host

    calls: list[dict] = []
    envelope = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 1,
                "usage": {"input_tokens": 5, "output_tokens": 5}, "result": reply_text}

    def run(argv, **kwargs):
        system = Path(argv[argv.index("--system-prompt-file") + 1]).read_text("utf-8")
        calls.append({"argv": argv, "system": system, "input": kwargs.get("input")})
        if during:
            during()
        return subprocess.CompletedProcess(argv, 0, json.dumps(envelope), "")

    monkeypatch.setattr(claude_host, "find_claude", lambda: "/fake/claude")
    monkeypatch.setattr(subprocess, "run", run)
    return calls


def cli_run(deployed: Path, workspace: Path, role: str, monkeypatch, capsys, *,
            provider: str = "claude", output: str = "results", **overrides):
    """Run cli.main in this process; returns (exit code, receipt). A traceback propagates."""
    from kernel.standalone_agent import cli

    data = st.assignment(workspace, role, **overrides)
    st.put(workspace / "assignment.json", json.dumps(data))
    with monkeypatch.context() as patch:
        patch.chdir(workspace)
        capsys.readouterr()
        code = cli.main(["agent", "run", role, "--provider", provider, "--input",
                         "assignment.json", "--output", output], install_root=deployed)
    return code, json.loads(capsys.readouterr().out)


def assert_completed(code: int, receipt: dict) -> None:
    assert (code, receipt["status"]) == (0, "completed"), receipt


def assert_refused(code: int, receipt: dict, expected: int, *rules: str) -> None:
    """A refusal by the role's own rule: the exit code, an empty manifest and, when ``rules``
    are given, an error that names one of them. "Role has no runnable specialist" never counts.
    """
    assert code == expected, (code, receipt)
    assert receipt["status"] == {2: "blocked", 3: "failed", 4: "failed"}[code]
    assert receipt["files"] == [] and receipt["error"]
    assert "no runnable specialist" not in receipt["error"], receipt["error"]
    if rules:
        assert any(rule.lower() in receipt["error"].lower() for rule in rules), (
            f"the refusal names none of {rules}: {receipt['error']}")


@contextlib.contextmanager
def catalog_fields(deployed: Path, role: str, **fields):
    """Overwrite fields of the role's installed catalog entry, then restore the file."""
    catalog = deployed / "role_catalog.json"
    original = catalog.read_bytes()
    try:
        data = json.loads(original)
        data["roles"][role].update(fields)
        catalog.write_text(json.dumps(data), encoding="utf-8", newline="\n")
        yield
    finally:
        catalog.write_bytes(original)


def installed_body(deployed: Path, role: str) -> str:
    text = (deployed / "agents" / f"{role}.md").read_text("utf-8").replace("\r\n", "\n")
    return text.split("\n---\n", 1)[1].strip()
