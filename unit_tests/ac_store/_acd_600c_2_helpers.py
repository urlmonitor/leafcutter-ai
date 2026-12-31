"""
MODULE: unit_tests/ac_store/_acd_600c_2_helpers.py
GOAL: Fixture families and process runners for the ACD-600c-2 and -2-i roll-up tests.

Not a test file (no test_ prefix), so pytest never collects it. Every store is a
temp project with its own pytest.ini; fixture covers tags are assembled from
parts so the repo's own tag scan never reads a fixture id here.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _acd_600c_1_helpers as base  # noqa: E402

GOAL = "BO-9500"
MID = "BO-9500a"
SIB = "BO-9500b"
LOW = "BO-9500a-1"
FIN = "BO-9500a-2"
DEEP = "BO-9500a-1-i"
DEEP_SIB = "BO-9500a-1-ii"
OTHER = "BO-9600"
BYSTANDER = "BO-9900"
LEAVES = [DEEP, DEEP_SIB, FIN, SIB]


def project(root: Path) -> base.Store:
    """An empty temp project with its own pytest.ini."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    return base.Store(root)


def family(root: Path, *, low: str = "done", fin: str = "done") -> base.Store:
    """BO-9500 over BO-9500a (two leaves) and the done leaf BO-9500b."""
    store = project(root)
    store.record(GOAL, level="L0", work_status="todo", covered_by=[MID, SIB])
    store.record(MID, level="L1", work_status="todo", covered_by=[LOW, FIN])
    store.record(SIB, level="L1")
    store.record(LOW, work_status=low)
    store.record(FIN, work_status=fin)
    for leaf in (LOW, FIN, SIB):
        store.cover(leaf)
    return store


def _logged(ac_id: str, log: Path) -> str:
    """Source of one passing test that appends its own id to *log*."""
    name = "test_" + ac_id.lower().replace("-", "_")
    tag = "# " + "covers: " + ac_id
    return (
        f"def {name}():\n    {tag}\n"
        f"    with open({str(log)!r}, 'a', encoding='utf-8') as fh:\n"
        f"        fh.write({ac_id!r} + '\\n')\n\n\n"
    )


def deep_family(root: Path, *, second: bool = False) -> tuple[base.Store, Path]:
    """Four levels under BO-9500 plus a bystander; return the store and the run log.

    BO-9500a-1 is an L2 parent, so it is waived from a test of its own and is
    proven by its children. With *second*, the family BO-9600 is added.
    """
    store = project(root / "proj")
    log = root / "executed.log"
    log.write_text("", encoding="utf-8")
    store.record(GOAL, level="L0", work_status="todo", covered_by=[MID, SIB])
    store.record(MID, level="L1", work_status="todo", covered_by=[LOW, FIN])
    store.record(
        LOW, work_status="todo", covered_by=[DEEP, DEEP_SIB],
        test_required=False, test_rationale="proven by its children",
    )
    store.record(DEEP, level="L3")
    store.record(DEEP_SIB, level="L3")
    store.record(FIN)
    store.record(SIB, level="L1")
    files = {"test_shared.py": [DEEP, FIN], "test_deep_sib.py": [DEEP_SIB], "test_sib.py": [SIB]}
    if second:
        kids = [OTHER + "a", OTHER + "b"]
        store.record(OTHER, level="L0", work_status="todo", covered_by=kids)
        for kid in kids:
            store.record(kid, level="L1")
            files[f"test_other_{kid[-1]}.py"] = [kid]
    for name, ids in files.items():
        (store.test_root / name).write_text("".join(_logged(i, log) for i in ids), encoding="utf-8")
    aside_ac, aside_tests = store.ac_root / "zz_bystander", store.test_root / "zz_bystander"
    aside_ac.mkdir()
    aside_tests.mkdir()
    record = store.record(BYSTANDER, level="L1")
    record.replace(aside_ac / record.name)
    (aside_tests / "test_bystander.py").write_text(_logged(BYSTANDER, log), encoding="utf-8")
    return store, log


def executed(log: Path) -> list[str]:
    """The ids of the fixture tests that ran, one entry per execution."""
    return log.read_text(encoding="utf-8").split()


def command_args(store: base.Store, from_ids: str, *extra: str) -> list:
    return ["--ac-root", store.ac_root, "--test-root", store.test_root, "--from", from_ids, *extra]


def climb(store: base.Store, from_ids: str, *extra: str, command: Path = base.COMMAND) -> dict:
    """Run the command and return its one JSON object."""
    argv = [sys.executable, command, *command_args(store, from_ids, *extra)]
    return base.answer_of(base.run(argv, store.root))


def ids(entries: list[dict]) -> list[str]:
    return [e["id"] for e in entries]


def files_of(store: base.Store) -> dict[str, bytes]:
    """Every file under the AC root, temp files included."""
    return {
        p.relative_to(store.ac_root).as_posix(): p.read_bytes()
        for p in sorted(store.ac_root.rglob("*"))
        if p.is_file()
    }


def drive(store: base.Store, source: str, *args: object) -> object:
    """Run a driver script with the package's ac_store on sys.path; parse its last line."""
    driver = store.root / "driver.py"
    driver.write_text(
        "import json, sys\nfrom pathlib import Path\nsys.path.insert(0, sys.argv[1])\n" + source,
        encoding="utf-8",
    )
    proc = base.run([sys.executable, driver, base.AC_STORE_SRC, *args], store.root)
    assert proc.returncode == 0, f"driver failed: {proc.stdout!r} {proc.stderr!r}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


_AUDIT = """\
import json, os, runpy, sys
from pathlib import Path

src, command, spec_path, out = sys.argv[1:5]
spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
events = []
recording = [False]


def hook(event, args):
    if not recording[0] or event not in ("open", "os.scandir", "os.listdir"):
        return
    target = args[0]
    if isinstance(target, int) or target is None:
        return
    if event == "open":
        mode = args[1]
        if not isinstance(mode, str) or set(mode) & set("wax+"):
            return
    events.append((event, os.fsdecode(target)))


def norm(path):
    return os.path.normcase(os.path.realpath(path))


def count(path, opened):
    wanted = norm(path)
    return sum(1 for e, p in events if (e == "open") is opened and norm(p) == wanted)


sys.addaudithook(hook)
recording[0] = True
list(Path(spec["ac_root"]).rglob("*.yaml"))
baseline = {"store": count(spec["store_dir"], False)}
events.clear()
for pattern in ("*.py", "*.ts", "*.tsx"):
    list(Path(spec["test_root"]).rglob(pattern))
baseline["tests"] = count(spec["test_dir"], False)
events.clear()

sys.path.insert(0, src)
sys.argv = [command, *sys.argv[5:]]
code = 0
try:
    runpy.run_path(command, run_name="__main__")
except SystemExit as exc:
    code = exc.code
recording[0] = False
Path(out).write_text(json.dumps({
    "baseline": baseline,
    "record_opens": count(spec["record"], True),
    "test_opens": count(spec["test_file"], True),
    "listings": {"store": count(spec["store_dir"], False), "tests": count(spec["test_dir"], False)},
}), encoding="utf-8")
sys.exit(code)
"""


def audited_climb(store: base.Store, from_ids: str) -> tuple[dict, dict]:
    """Run the real command under an audit hook; return its answer and the read counts."""
    work = store.root.parent
    spec = {
        "ac_root": str(store.ac_root),
        "test_root": str(store.test_root),
        "store_dir": str(store.ac_root / "zz_bystander"),
        "test_dir": str(store.test_root / "zz_bystander"),
        "record": str(store.ac_root / "zz_bystander" / f"{BYSTANDER}.yaml"),
        "test_file": str(store.test_root / "zz_bystander" / "test_bystander.py"),
    }
    (work / "audit_driver.py").write_text(_AUDIT, encoding="utf-8")
    (work / "audit_spec.json").write_text(json.dumps(spec), encoding="utf-8")
    out = work / "audit_counts.json"
    argv = [
        sys.executable, work / "audit_driver.py", base.AC_STORE_SRC, base.COMMAND,
        work / "audit_spec.json", out, *command_args(store, from_ids),
    ]
    answer = base.answer_of(base.run(argv, store.root))
    return answer, json.loads(out.read_text(encoding="utf-8"))
