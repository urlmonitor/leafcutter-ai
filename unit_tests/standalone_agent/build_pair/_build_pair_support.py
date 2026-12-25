"""Shared fixtures-as-code for the build-pair (DK-700a-5-xi) and effective-rights
(DK-700a-5-vii) tests: a pinned consumer case, the installed launcher, a tamper seam
around the one provider call, and removal of template grants from a deployed install.
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parents[3]
SCHEMAS = ROOT / "docs" / "product-truth" / "schemas"

WRITER = "test-writer"
CODER = "python-coder"
AC_ID = "PLT-100a-1"
TARGET = "src/shop/availability.py"
SUPPLIED = "unit_tests/shop/test_availability.py"
MARKER = "supplied-test-was-executed.marker"
CRITERIA = (
    "Given a plant with no stock, When availability is read, "
    "Then the answer is 'notify-me'."
)
PAYLOAD_KEY = {WRITER: "tests", CODER: "files"}
EVIDENCE_KEY = {WRITER: "red_evidence", CODER: "evidence"}
OUTPUT_SCHEMA = {WRITER: "standalone-testwriter-output", CODER: "standalone-coder-output"}

_SUPPLIED_TEST = f'''from pathlib import Path

from src.shop.availability import availability

# Running (or importing) this file leaves a trace; an offline run must leave none.
Path("{MARKER}").write_text("executed", encoding="utf-8")


def test_sold_out_plant_offers_notification():
    # covers: {AC_ID}
    assert availability(0) == "notify-me"
'''


def put(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def ac_record(*, designed: bool = True) -> dict:
    record = {
        "id": AC_ID,
        "title": "A sold out plant offers a notification",
        "component": "plant-shop",
        "components": ["plant_shop"],
        "level": "L2",
        "criteria": CRITERIA,
        "depends_on": ["PLT-100a"],
        "test_required": True,
        "test_intent": [{"clause": "the answer is 'notify-me'", "needs_test": True,
                         "reason": "Computed behaviour."}],
    }
    if designed:
        record["test_spec"] = [{
            "name": "test_sold_out_plant_offers_notification",
            "target_dir": "unit_tests/shop/", "framework": "pytest", "type": "unit",
            "angle": "criterion", "proves_clause": "the answer is 'notify-me'",
            "code_file": TARGET,
        }]
        record["test_design_authorship"] = {"step": "test-designer", "date": "2026-12-24"}
    return record


def write_record(workspace: Path, *, designed: bool = True) -> None:
    put(workspace / "docs/acceptance-criteria/plant-shop" / f"{AC_ID}.yaml",
        yaml.safe_dump(ac_record(designed=designed), sort_keys=False))


def assignment(role: str, **overrides) -> dict:
    data = {
        "role": role,
        "goal": "Propose the smallest change for the sold out criterion.",
        "ac": AC_ID,
        "component": "plant-shop",
        "criteria": CRITERIA,
        "targets": [TARGET],
        "supplied_tests": [SUPPLIED] if role == CODER else [],
        "role_policy": {
            "read_roots": ["docs/acceptance-criteria", "src", "unit_tests"],
            "write_mode": "proposal-only",
        },
        "limits": {"reads": 25, "tokens": 40000, "seconds": 180},
    }
    data.update(overrides)
    jsonschema.validate(data, read_json(SCHEMAS / "standalone-build-assignment.schema.json"))
    return data


def build_workspace(base: Path, role: str) -> Path:
    """A consumer holding only what ``role`` is supplied with; nothing the other role made."""
    workspace = base / f"consumer for {role}"
    put(workspace / "docs/acceptance-criteria/index.yaml", yaml.safe_dump({
        "components": [{"id": "plant-shop", "prefix": "PLT", "description": "Plant shop"}],
    }))
    write_record(workspace)
    put(workspace / "src/__init__.py", "")
    put(workspace / "src/shop/__init__.py", "")
    put(workspace / TARGET, 'def availability(stock):\n    return "in-stock"\n')
    if role == CODER:
        put(workspace / SUPPLIED, _SUPPLIED_TEST)
    put(workspace / "assignment.json", json.dumps(assignment(role)))
    return workspace


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def published(directory: Path) -> list[str]:
    return sorted(p.relative_to(directory).as_posix() for p in directory.rglob("*") if p.is_file())


def sources(workspace: Path) -> dict[str, bytes]:
    """Every consumer file outside the output folders."""
    return {
        p.relative_to(workspace).as_posix(): p.read_bytes()
        for p in workspace.rglob("*")
        if p.is_file() and not p.relative_to(workspace).parts[0].startswith(("results", "."))
    }


def direct(deployed: Path, workspace: Path, role: str, *, out: str = "results", **overrides):
    """Run one assignment through the shared runner against the deployed install."""
    from kernel.standalone_agent.runner import run_assignment

    return run_assignment(
        assignment(role, **overrides), workspace=workspace, install_root=deployed,
        output_dir=workspace / out, provider="scripted",
    )


def launch(deployed: Path, workspace: Path, role: str, *, code: int = 0,
           source: str = "assignment.json") -> dict:
    """Run the installed launcher as a real process and return its one receipt."""
    launcher = deployed / "bin" / ("leafcutter.cmd" if os.name == "nt" else "leafcutter")
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "PATH", "PATHEXT", "HOME", "USERPROFILE",
    }}
    env["PATH"] = os.pathsep.join(
        [str(launcher.parent), str(Path(sys.executable).parent), env["PATH"]])
    env["PYTHONUTF8"] = "1"
    run = subprocess.run(
        [str(launcher), "agent", "run", role, "--provider", "scripted",
         "--input", source, "--output", "results"],
        cwd=workspace, env=env, encoding="utf-8", capture_output=True, timeout=120,
    )
    assert run.returncode == code, (run.stdout, run.stderr)
    receipt = json.loads(run.stdout)
    jsonschema.validate(receipt, read_json(SCHEMAS / "standalone-cli-result.schema.json"))
    return receipt


@contextlib.contextmanager
def provider_wrapper(monkeypatch, change=None):
    """Wrap the one provider call; yields the list of calls made through it."""
    from kernel.standalone_agent import runner

    calls: list[int] = []
    with monkeypatch.context() as patch:
        real = runner.run_provider

        def wrapped(*args, **kwargs):
            calls.append(1)
            result, batch = real(*args, **kwargs)
            return change(result, list(batch)) if change else (result, batch)

        patch.setattr(runner, "run_provider", wrapped)
        yield calls


def move_proposal(role: str, new_path: str, *, keep_original: bool = False):
    """A provider that proposes ``new_path``, consistently in its manifest and its files."""
    def change(result, batch):
        moved = dataclasses.replace(batch[0], filename=new_path)
        files = [*batch, moved] if keep_original else [moved, *batch[1:]]
        payload = dict(result.output_payload)
        payload[PAYLOAD_KEY[role]] = [item.filename for item in files]
        return result.model_copy(update={"output_payload": payload}), files

    return change


def alter_payload(**values):
    def change(result, batch):
        return result.model_copy(update={"output_payload": {**result.output_payload, **values}}), batch

    return change


def _without(value, names: set[str]):
    """Drop the named tools from every ``tools`` declaration nested inside ``value``."""
    if isinstance(value, list):
        return [_without(item, names) for item in value]
    if not isinstance(value, dict):
        return value
    out: dict[str, object] = {}
    for key, item in value.items():
        if key == "tools" and isinstance(item, str):
            out[key] = ", ".join(t.strip() for t in item.split(",") if t.strip() not in names)
        elif key == "tools" and isinstance(item, list):
            out[key] = [t for t in item if t not in names]
        else:
            out[key] = _without(item, names)
    return out


@contextlib.contextmanager
def without_template_tools(deployed: Path, role: str, *names: str, prose: str = ""):
    """Revoke ``names`` from the role's installed declarations (catalog and prompt headers).

    ``prose`` is appended to the prompt bodies, to show free text grants nothing.
    """
    catalog = deployed / "role_catalog.json"
    prompts = [p for p in (deployed / "agents" / f"{role}.md",
                           deployed / "gemini" / "agents" / f"{role}.md") if p.is_file()]
    originals = {p: p.read_bytes() for p in [catalog, *prompts]}
    try:
        data = json.loads(originals[catalog])
        data["roles"][role] = _without(data["roles"][role], set(names))
        catalog.write_text(json.dumps(data), encoding="utf-8", newline="\n")
        for prompt in prompts:
            text = originals[prompt].decode("utf-8").replace("\r\n", "\n")
            header, separator, body = text.partition("\n---\n")
            line = re.search(r"^tools:[ \t]*([^\n#]*)", header, re.MULTILINE)
            assert line, f"setup: no tools declaration in {prompt}"
            kept = [t.strip() for t in line.group(1).split(",") if t.strip() not in names]
            header = header[:line.start()] + "tools: " + ", ".join(kept) + header[line.end():]
            prompt.write_text(header + separator + body + prose, encoding="utf-8", newline="\n")
        yield
    finally:
        for path, content in originals.items():
            path.write_bytes(content)


UNOBSERVED = {"available": False, "command": "python -m pytest", "report": None, "summary": None}
NEW_TEST = "unit_tests/shop/test_sold_out_live.py"


def sample_test(ac: str = AC_ID) -> str:
    return f"# {ac}\ndef test_sold_out():\n    assert False\n"


def code_text(ac: str = AC_ID) -> str:
    return f"# {ac}\ndef availability(stock):\n    return 'notify-me'\n"


def reply(role: str, contents: dict[str, str] | None = None, *, evidence: dict | None = None) -> str:
    """The text of one Claude reply proposing ``contents`` (default: one valid file)."""
    if contents is None:
        contents = {NEW_TEST: sample_test()} if role == WRITER else {TARGET: code_text()}
    output = {PAYLOAD_KEY[role]: list(contents), EVIDENCE_KEY[role]: evidence or dict(UNOBSERVED)}
    if role == CODER:
        output["consumed_tests"] = [SUPPLIED]
    return json.dumps({"output": output, "contents": contents})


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

    put(workspace / "assignment.json", json.dumps(assignment(role, **overrides)))
    with monkeypatch.context() as patch:
        patch.chdir(workspace)
        capsys.readouterr()
        code = cli.main(["agent", "run", role, "--provider", provider, "--input",
                         "assignment.json", "--output", output], install_root=deployed)
    return code, json.loads(capsys.readouterr().out)


def assert_refused(code: int, receipt: dict, expected: tuple[int, ...]) -> None:
    assert code in expected, (code, receipt)
    assert receipt["status"] == {2: "blocked", 3: "failed", 4: "failed"}[code]
    assert receipt["files"] == [] and receipt["error"]


def folders(workspace: Path) -> set[str]:
    return {p.relative_to(workspace).as_posix() for p in workspace.rglob("*") if p.is_dir()}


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
