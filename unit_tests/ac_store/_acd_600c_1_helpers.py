"""
MODULE: unit_tests/ac_store/_acd_600c_1_helpers.py
GOAL: Shared fixture store and process runners for the ACD-600c-1 roll-up tests.

Not a test file (no test_ prefix), so pytest never collects it. Records are
written with yaml.safe_dump; covering tests are real files. The covers tag is
assembled from parts so the repo's own tag scan never reads a fixture id here.
Every roll-up run is a real subprocess of close_finished_parents.py, directly or
through a driver that wraps mark_ac_done.mark_ac_done before running it.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
AC_STORE_SRC = REPO_ROOT / "scripts" / "ac_store"
COMMAND = AC_STORE_SRC / "close_finished_parents.py"
WRITER = AC_STORE_SRC / "mark_ac_done.py"
GROUP = "test-component"
P = "BO-9500a"
K1 = "BO-9500a-1"
K2 = "BO-9500a-2"

_RECORDER = """\
import json, runpy, sys
from pathlib import Path

src, command, log = sys.argv[1], sys.argv[2], Path(sys.argv[3])
sys.argv = [command, *sys.argv[4:]]
sys.path.insert(0, src)
import mark_ac_done

_real = mark_ac_done.mark_ac_done


def _record(*args, **kwargs):
    ac_id = args[0] if args else kwargs.get("ac_id")
    test_root = kwargs.get("test_root")
    with log.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"ac_id": ac_id, "test_root": str(test_root) if test_root else None}) + "\\n")
    __BODY__


mark_ac_done.mark_ac_done = _record
runpy.run_path(command, run_name="__main__")
"""

_PASS_THROUGH = "return _real(*args, **kwargs)"

_FAKE_ZERO = """ac_root = Path(args[1] if len(args) > 1 else kwargs["ac_root"])
    record = next(ac_root.rglob(f"{ac_id}.yaml"))
    lines = record.read_bytes().split(b"\\n")
    lines = [b"work_status: in_progress" if ln.startswith(b"work_status:") else ln for ln in lines]
    record.write_bytes(b"\\n".join(lines))
    print(f"marked {ac_id} work_status=in_progress")
    return 0"""


class Store:
    """A synthetic AC store plus test tree under *root*."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.ac_root = root / "docs" / "acceptance-criteria"
        self.test_root = root / "tests"
        (self.ac_root / GROUP).mkdir(parents=True, exist_ok=True)
        self.test_root.mkdir(parents=True, exist_ok=True)

    def path(self, ac_id: str) -> Path:
        return self.ac_root / GROUP / f"{ac_id}.yaml"

    def record(
        self,
        ac_id: str,
        *,
        level: str | None = "L2",
        work_status: str | None = "done",
        status: str = "active",
        covered_by: list[str] | None = None,
        **extra: object,
    ) -> Path:
        """Write one record; a ``None`` level or work_status omits the key."""
        data: dict = {
            "id": ac_id,
            "title": f"Roll-up fixture {ac_id}",
            "component": "ac-driven-dev",
            "status": status,
            "readiness": "approved",
            "priority": "medium",
            "depends_on": [],
            "covered_by": covered_by or [],
            "implemented_by": [],
            "superseded_by": None,
        }
        if level is not None:
            data["level"] = level
        if work_status is not None:
            data["work_status"] = work_status
        data.update(extra)
        path = self.path(ac_id)
        path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        return path

    def cover(self, ac_id: str, *, passing: bool = True) -> None:
        """Write a real test tagged for *ac_id*."""
        slug = re.sub(r"\W", "_", ac_id).lower()
        tag = "# " + "covers: " + ac_id
        (self.test_root / f"test_{slug}.py").write_text(
            f"def test_{slug}():\n    {tag}\n    assert {passing}\n", encoding="utf-8"
        )

    def finished(self, *, parent_work_status: str | None = None, parent_covered: bool = False) -> None:
        """L1 parent over two done children, each with a passing test."""
        self.record(P, level="L1", work_status=parent_work_status, covered_by=[K1, K2])
        for kid in (K1, K2):
            self.record(kid)
            self.cover(kid)
        if parent_covered:
            self.cover(P)

    def read(self, ac_id: str) -> dict:
        return yaml.safe_load(self.path(ac_id).read_text(encoding="utf-8"))

    def snapshot(self) -> dict[str, bytes]:
        return {p.name: p.read_bytes() for p in sorted(self.ac_root.rglob("*.yaml"))}


def run(argv: list, cwd: Path) -> subprocess.CompletedProcess:
    """Run *argv* in a fresh process; a non-zero exit is returned, not raised."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "HOOK_"))}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [str(a) for a in argv],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=240,
    )


def rollup_args(store: Store, parent: str) -> list:
    return ["--ac-root", store.ac_root, "--test-root", store.test_root, "--parent", parent]


def answer_of(proc: subprocess.CompletedProcess) -> dict:
    """The one JSON object on stdout of a judged run."""
    assert proc.returncode == 0, f"exit {proc.returncode}: {proc.stdout!r} {proc.stderr!r}"
    answer = json.loads(proc.stdout)
    assert isinstance(answer, dict), f"stdout is not one JSON object: {proc.stdout!r}"
    return answer


def rollup(store: Store, parent: str = P, *, command: Path = COMMAND) -> dict:
    return answer_of(run([sys.executable, command, *rollup_args(store, parent)], store.root))


def recorded_rollup(store: Store, parent: str = P, *, fake_zero: bool = False) -> tuple[dict, list[dict]]:
    """Run the command with the writer wrapped (or faked); return answer and calls."""
    driver = store.root / "recorder_driver.py"
    body = _FAKE_ZERO if fake_zero else _PASS_THROUGH
    driver.write_text(_RECORDER.replace("__BODY__", body), encoding="utf-8")
    log = store.root / "writer_calls.jsonl"
    log.write_text("", encoding="utf-8")
    proc = run(
        [sys.executable, driver, AC_STORE_SRC, COMMAND, log, *rollup_args(store, parent)],
        store.root,
    )
    calls = [json.loads(ln) for ln in log.read_text(encoding="utf-8").splitlines()]
    return answer_of(proc), calls


def writer_refusal_line(store: Store, ac_id: str) -> str:
    """The REFUSED line mark_ac_done.py itself prints on stderr for *ac_id*."""
    proc = run(
        [sys.executable, WRITER, "--ac", ac_id, "--ac-root", store.ac_root,
         "--test-root", store.test_root],
        store.root,
    )
    lines = [ln.strip() for ln in proc.stderr.splitlines() if ln.startswith("REFUSED:")]
    assert proc.returncode == 3 and lines, f"writer did not refuse: {proc.returncode} {proc.stderr!r}"
    return lines[0]


def not_closed(answer: dict, parent: str = P) -> dict:
    """The one not_closed entry, with nothing reported closed."""
    assert answer["closed"] == [], answer
    assert [e["id"] for e in answer["not_closed"]] == [parent], answer
    return answer["not_closed"][0]


def closed(answer: dict, parent: str = P) -> dict:
    """The one closed entry, with nothing reported left open."""
    assert answer["not_closed"] == [], answer
    assert [e["id"] for e in answer["closed"]] == [parent], answer
    return answer["closed"][0]


def child_ids(entry: dict) -> list[str]:
    return [c["id"] for c in entry["children"]]
