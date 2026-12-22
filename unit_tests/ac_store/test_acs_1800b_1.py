"""
MODULE: unit_tests/ac_store/test_acs_1800b_1.py
GOAL: Red tests for ACS-1800b-1 - a write that fails part-way leaves the original
    record byte for byte and no debris (atomic replace in _ac_record_guard).

Fixture: frozen real record ACS-200e, LF and CRLF.  Faults reach the real command
only through the test-owned seam runner (ac_record_seam_runner.py) or real OS
limits (chmod, RLIMIT_FSIZE); nothing is mocked in the production path.
"""
from __future__ import annotations

import json
import os
import re
import resource
import signal
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_1800b_support import (  # noqa: E402
    NAMES, listing, run_cli, run_seamed, start_seamed, wait_for_marker,
)
from _ac_record_parity import AC_STORE_TESTS, REPO_ROOT, _pytest, collected_count  # noqa: E402
from _ac_record_support import SCRIPTS_AC_STORE, load, one_record  # noqa: E402

REQUEST = ("set-field", "--id", "ACS-200e", "--field", "work_status", "--value-json", '"in_progress"')
EACCES = {"seam": "create_temp_copy", "kind": "eacces"}
EFBIG = {"seam": "write_all", "kind": "efbig_prefix"}
RENAME = {"seam": "replace_record", "kind": "oserror"}
BO_ORIGINALS = {
    "test_bo2400e_3_durable_write": REPO_ROOT / "unit_tests" / "build_orchestration" / "test_bo2400e_3_durable_write.py",
    "test_bo2400e_3_i_unwritable_store": REPO_ROOT / "unit_tests" / "build_orchestration" / "test_bo2400e_3_i_unwritable_store.py",
}


def _rlimit_child(limit: int):
    def prepare():
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))
    return prepare


def _unwritable_runs(tmp_path, name):
    """Yield (label, process, answer) for each way the directory cannot take a new file."""
    from _ac_record_support import answer_of
    path, raw = one_record(tmp_path, "ACS-200e", name)
    proc = run_seamed(tmp_path, [EACCES], *REQUEST)
    yield "seam", proc, answer_of(proc)
    if os.geteuid() != 0:
        path.parent.chmod(0o555)
        try:
            real = run_cli(tmp_path, *REQUEST)
            yield "chmod", real, answer_of(real)
        finally:
            path.parent.chmod(0o755)


@pytest.mark.parametrize("name", NAMES)
def test_cli_reports_failed_write_naming_the_cause_in_an_unwritable_directory(tmp_path, name):
    # covers: ACS-1800b-1
    # angle: reachability
    """AC-1: failed_write, reason names the permission cause, exit status 4."""
    for label, proc, answer in _unwritable_runs(tmp_path, name):
        assert answer["outcome"] == "failed_write", (label, answer)
        assert "permission" in answer["reason"].lower(), (label, answer)
        assert proc.returncode == 4, (label, proc.returncode)


@pytest.mark.parametrize("name", NAMES)
def test_partial_write_under_rlimit_fsize_reports_failed_write_with_the_os_cause(tmp_path, name):
    # covers: ACS-1800b-1
    # angle: failure
    """AC-1: real RLIMIT_FSIZE, injected EFBIG prefix write and a failed rename all answer failed_write."""
    import subprocess

    from _ac_record_support import _env, answer_of
    path, raw = one_record(tmp_path, "ACS-200e", name)
    real = subprocess.run([sys.executable, str(SCRIPTS_AC_STORE / "ac_record.py"), *REQUEST], cwd=str(tmp_path),
                          capture_output=True, text=True, timeout=60, check=False, env=_env(),
                          preexec_fn=_rlimit_child(1024))
    answer = answer_of(real)
    assert answer["outcome"] == "failed_write", answer
    assert "size" in answer["reason"].lower() or "too large" in answer["reason"].lower(), answer

    injected = run_seamed(tmp_path, [EFBIG], *REQUEST)
    answer = answer_of(injected)
    assert answer["outcome"] == "failed_write", answer
    assert "size" in answer["reason"].lower() or "too large" in answer["reason"].lower(), answer

    renamed = run_seamed(tmp_path, [RENAME], *REQUEST)
    assert answer_of(renamed)["outcome"] == "failed_write", renamed.stdout
    assert path.read_bytes() == raw


@pytest.mark.parametrize("name", NAMES)
def test_record_is_byte_identical_after_each_write_fault(tmp_path, name):
    # covers: ACS-1800b-1
    # angle: discrimination
    """AC-1: bytes unchanged after the unwritable-directory and RLIMIT_FSIZE faults.

    Wrong versions caught: revert the fix; truncate the record in place with a write-mode
    open before writing; skip the fsync and write straight into the record path.
    """
    import subprocess

    from _ac_record_support import _env, answer_of
    path, raw = one_record(tmp_path, "ACS-200e", name)
    for _label, _proc, answer in _unwritable_runs(tmp_path, name):
        assert answer["outcome"] == "failed_write", answer
        assert path.read_bytes() == raw
    real = subprocess.run([sys.executable, str(SCRIPTS_AC_STORE / "ac_record.py"), *REQUEST], cwd=str(tmp_path),
                          capture_output=True, text=True, timeout=60, check=False, env=_env(),
                          preexec_fn=_rlimit_child(1024))
    assert answer_of(real)["outcome"] == "failed_write"
    assert path.read_bytes() == raw
    _assert_swap_time_fault_leaves_old_or_complete_new(tmp_path, name, path, raw)


def _assert_swap_time_fault_leaves_old_or_complete_new(tmp_path, name, path, raw):
    """A size limit that bites only at the swap step: a rename is immune, an in-place write is not.

    The child is paused at before_swap (the temporary copy is already written), then its
    RLIMIT_FSIZE is lowered from outside (CPython ignores SIGXFSZ, so a write over the
    limit fails with EFBIG).  The record must be the old bytes or the complete new record.
    """
    from _ac_record_support import answer_of
    assert len(raw) > 1024, "the fixture must be larger than the limit for the fault to bite"
    marker, release = tmp_path / "swap.marker", tmp_path / "swap.release"
    hook = {"seam": "stage_hook", "kind": "block", "stage": "before_swap",
            "marker": str(marker), "release": str(release)}
    proc = start_seamed(tmp_path, [hook], *REQUEST)
    wait_for_marker(proc, marker)
    resource.prlimit(proc.pid, resource.RLIMIT_FSIZE, (1024, 1024))
    release.write_text("go", encoding="utf-8")
    out, err = proc.communicate(timeout=60)
    answer = json.loads(out.strip().splitlines()[-1])
    after = path.read_bytes()
    complete_new = False
    if after != raw:
        try:
            loaded = load(after)
        except (yaml.YAMLError, UnicodeDecodeError):
            loaded = None  # a truncated record does not load: neither old nor complete new
        complete_new = isinstance(loaded, dict) and loaded.get("id") == "ACS-200e" \
            and loaded.get("work_status") == "in_progress"
    assert after == raw or complete_new, (answer, err[-400:], len(after), len(raw))
    if answer["outcome"] == "landed":
        assert complete_new, answer
    else:
        assert after == raw, answer
    assert listing(path.parent) == [path.name], listing(path.parent)
    assert answer_of(run_cli(tmp_path, *REQUEST))["outcome"] in {"landed", "already_set"}


@pytest.mark.parametrize("name", NAMES)
def test_directory_holds_exactly_its_earlier_files_after_each_fault(tmp_path, name):
    # covers: ACS-1800b-1
    # angle: criterion
    """AC-1: the sorted directory listing (dotfiles included) is the same after both faults."""
    import subprocess

    from _ac_record_support import _env, answer_of
    path, _raw = one_record(tmp_path, "ACS-200e", name)
    before = listing(path.parent)
    for _label, _proc, answer in _unwritable_runs(tmp_path, name):
        assert answer["outcome"] == "failed_write", answer
        assert listing(path.parent) == before
    real = subprocess.run([sys.executable, str(SCRIPTS_AC_STORE / "ac_record.py"), *REQUEST], cwd=str(tmp_path),
                          capture_output=True, text=True, timeout=60, check=False, env=_env(),
                          preexec_fn=_rlimit_child(1024))
    assert answer_of(real)["outcome"] == "failed_write"
    assert listing(path.parent) == before
    injected = run_seamed(tmp_path, [EFBIG], *REQUEST)
    assert answer_of(injected)["outcome"] == "failed_write"
    assert listing(path.parent) == before


@pytest.mark.parametrize("name", NAMES)
def test_no_open_file_handle_remains_after_a_failed_write(tmp_path, name):
    # covers: ACS-1800b-1
    # angle: criterion
    """AC-1: in a forked child under RLIMIT_FSIZE the open descriptors before and after are the same."""
    path, _raw = one_record(tmp_path, "ACS-200e", name)
    read_fd, write_fd = os.pipe()
    pid = os.fork()
    if pid == 0:  # child: never returns into pytest
        code = 1
        try:
            os.close(read_fd)
            sys.path.insert(0, str(SCRIPTS_AC_STORE))
            os.chdir(tmp_path)
            import ac_record

            def fds():
                out = {}
                for entry in os.listdir("/proc/self/fd"):
                    try:
                        out[entry] = os.readlink(f"/proc/self/fd/{entry}")
                    except OSError:
                        continue
                return out

            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (1024, 1024))
            before = fds()
            answer = ac_record.set_field("ACS-200e", "work_status", "in_progress")
            after = fds()
            os.write(write_fd, json.dumps({"answer": answer, "before": before, "after": after}).encode())
            code = 0
        finally:
            os._exit(code)
    os.close(write_fd)
    chunks = []
    while True:
        chunk = os.read(read_fd, 65536)
        if not chunk:
            break
        chunks.append(chunk)
    os.close(read_fd)
    os.waitpid(pid, 0)
    report = json.loads(b"".join(chunks).decode())
    assert report["answer"]["outcome"] == "failed_write", report["answer"]
    assert report["after"] == report["before"], "a descriptor leaked across the failed write"
    assert not re.search(r"acceptance-criteria", " ".join(report["after"].values())), "a handle on the store remains"
    assert path.exists()


@pytest.mark.parametrize("stem", sorted(BO_ORIGINALS))
def test_bo2400e_3_regression_files_run_against_the_writer(tmp_path, stem):
    # covers: ACS-1800b-1
    # angle: criterion
    """AC-1: the adapted BO-2400e-3 regression copy collects the same tests, passes, none skipped, writer called."""
    adapted = AC_STORE_TESTS / f"{stem}_via_writer.py"
    assert BO_ORIGINALS[stem].exists()
    assert adapted.exists(), f"no adapted copy {adapted.name}: the regression file is not pointed at the writer"
    expected = collected_count(BO_ORIGINALS[stem])
    assert collected_count(adapted) == expected
    log = tmp_path / f"{stem}.calls"
    proc = _pytest(["-q", "-rsxX", "-p", "_ac_record_call_counter", str(adapted)], {"AC_RECORD_CALL_LOG": str(log)})
    tail = proc.stdout[-1500:] + proc.stderr[-500:]
    assert proc.returncode == 0, tail
    assert re.search(rf"\b{expected} passed", proc.stdout), tail
    for word in ("skipped", "xfailed", "xpassed", "deselected", "error"):
        assert word not in proc.stdout.splitlines()[-1], tail
    assert log.exists() and log.read_text(encoding="utf-8").count("set_field") >= expected
