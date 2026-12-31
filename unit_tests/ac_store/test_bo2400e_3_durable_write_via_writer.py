"""
MODULE: unit_tests/ac_store/test_bo2400e_3_durable_write_via_writer.py
GOAL: unit_tests/build_orchestration/test_bo2400e_3_durable_write.py (BO-2400e-3: an
    interrupted update never destroys the work record it was updating) pointed at the
    AC-record writer, as ACS-1800a-2's notes define it: the subject calls
    (``_update_ac_work_status`` and ``claim_build_set``) become
    ``ac_record.set_field(id, "work_status", value)``; same classes, same test names,
    same 5 tests, no assertion deleted, loosened or skipped.

Allowed adaptations used here (ACS-1800a-2 notes):
  (1) the fault: the original capped RLIMIT_FSIZE to 0, which only worked because the
      process died on the signal (SIGXFSZ) or the old code raised.  The writer answers a
      failed write instead of raising, so the child ignores SIGXFSZ (the write then fails
      with a real EFBIG) and the limit is 1024 bytes, below the size of every record
      used, so the call counter's own log line can still be appended in the child.  The
      write still fails part-way against a real file, deterministically.
  (3) the induced failure was read from the child's exit status; it is read from the
      writer's answer (``outcome == "failed_write"``), sent back over a pipe (a pipe is
      not subject to the file-size limit).
Every post-condition of the original (byte identity, non-empty, parses as YAML, no
partial record seen by a reader, deployed layout imports) is kept as written.  The
records are the original's own real BO-2400e-3 files, placed in a temporary store the
writer finds by id (working directory moved into it).

The deployed-layout test is kept unchanged: it asserts the deployed fast_lane exposes
its durable write entry point.  Deploying the writer modules is ACS-1800c-3's work, so
a probe of the deployed writer cannot belong to this record.
"""

from __future__ import annotations

import multiprocessing
import os
import re
import resource
import signal
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

import yaml

# ---------------------------------------------------------------------------
# Repo path wiring
# ---------------------------------------------------------------------------

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT / "scripts" / "ac_store"))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling _via_writer_done_proof helper

import ac_record  # noqa: E402
from _via_writer_done_proof import make_proof_tree  # noqa: E402

_AC_STORE_DIR = (
    _REPO_ROOT
    / "docs"
    / "acceptance-criteria"
    / "build-orchestration"
    / "BO-2400-fast-lane-build"
)

# Real, PO-reviewed AC YAML files belonging to this very ticket.
_AC_FIXTURE_SOURCE = _AC_STORE_DIR / "BO-2400e-3.yaml"
_AC_FIXTURE_SOURCE_2 = _AC_STORE_DIR / "BO-2400e-3-i.yaml"

_FSIZE_LIMIT = 1024

_WORK_STATUS_LINE_RE = re.compile(r"^work_status:.*$", re.MULTILINE)


def _rewrite_to_todo_precondition(source: Path) -> str:
    """Real fixture bytes with the column-0 work_status line rewritten to todo (exactly one line)."""
    real_text = source.read_text(encoding="utf-8")
    match = _WORK_STATUS_LINE_RE.search(real_text)
    if match is None:
        msg = (
            f"Test setup sanity check: expected to find a column-0 "
            f"'work_status:' line in the real {source.name} fixture to "
            "rewrite to the todo precondition."
        )
        raise AssertionError(msg)
    return real_text[: match.start()] + "work_status: todo" + real_text[match.end() :]


def _store_in(root: Path) -> Path:
    """Create the store directory the writer finds from a working directory inside *root*."""
    store = root / "docs" / "acceptance-criteria" / "build-orchestration"
    store.mkdir(parents=True)
    return store


def _writes_under_limit(conn, ac_ids: list[str], new_status: str) -> None:
    """Run in a forked child: real OS file-size limit, then every change through the writer."""
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (_FSIZE_LIMIT, _FSIZE_LIMIT))
    conn.send([ac_record.set_field(ac_id, "work_status", new_status) for ac_id in ac_ids])
    conn.close()


def _run_induced_failure(ac_ids: list[str], new_status: str) -> list[dict]:
    """Run the writer in a real child process under the limit; return its answers."""
    ctx = multiprocessing.get_context("fork")
    receiver, sender = ctx.Pipe(duplex=False)
    proc = ctx.Process(target=_writes_under_limit, args=(sender, ac_ids, new_status))
    proc.start()
    sender.close()
    answers = receiver.recv() if receiver.poll(30) else None
    proc.join(timeout=15)
    assert answers is not None, f"the child sent no answer (exit code {proc.exitcode})"
    return answers


class _InStoreCase(unittest.TestCase):
    """Base: a temporary store, with the working directory inside it."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp_path = _store_in(Path(self._tmp.name))
        previous = os.getcwd()
        os.chdir(self._tmp.name)
        self.addCleanup(os.chdir, previous)


# ---------------------------------------------------------------------------
# Core durability contract: survives a write that fails partway
# ---------------------------------------------------------------------------


class TestRecordSurvivesInterruptedWrite(_InStoreCase):
    """BO-2400e-3: a write that fails partway through must never destroy the
    record it was updating.
    """

    def setUp(self) -> None:
        super().setUp()
        self.fixture_path = self.tmp_path / "BO-2400e-3.yaml"
        todo_text = _rewrite_to_todo_precondition(_AC_FIXTURE_SOURCE)
        self.fixture_path.write_text(todo_text, encoding="utf-8")
        self.original_bytes = self.fixture_path.read_bytes()
        self.assertGreater(len(self.original_bytes), _FSIZE_LIMIT, "fixture must exceed the size limit")

    def test_record_survives_a_write_that_fails_partway(self) -> None:
        # covers: BO-2400e-3
        # angle: criterion
        """After a real, OS-enforced write failure partway through, the file
        on disk must still contain exactly its pre-update content --
        byte-identical, not merely "close enough" or "still valid YAML".
        """
        # in_progress, not done: the subject is the write mechanics, and a done request is gated on
        # a done proof that cannot run under the child's file-size limit (ACS-1800e).
        (answer,) = _run_induced_failure(["BO-2400e-3"], "in_progress")
        self.assertEqual(
            answer["outcome"],
            "failed_write",
            "Test setup sanity check: the induced file-size-limit write "
            "failure must actually be reported by the writer as a failed "
            f"write, otherwise no real failure was induced. Answer: {answer}",
        )

        after = self.fixture_path.read_bytes()
        self.assertEqual(
            after,
            self.original_bytes,
            "A write that fails partway through must leave the record "
            "byte-identical to its pre-update content (BO-2400e-3). Got a "
            f"{len(after)}-byte file; expected {len(self.original_bytes)} "
            "bytes of untouched original content.",
        )

    def test_record_is_never_zero_length_after_a_failed_update(self) -> None:
        # covers: BO-2400e-3
        # angle: criterion
        """The record's size on disk must be greater than zero after a
        failed update, and it must still parse as YAML.
        """
        (answer,) = _run_induced_failure(["BO-2400e-3"], "in_progress")  # write mechanics, not done (ACS-1800e)
        self.assertEqual(answer["outcome"], "failed_write", answer)

        size = self.fixture_path.stat().st_size
        self.assertGreater(
            size,
            0,
            "The record must never be left at zero length after a failed "
            "update (BO-2400e-3) -- got a zero-byte file, the exact "
            "data-loss failure mode this AC exists to prevent.",
        )
        try:
            data = yaml.safe_load(self.fixture_path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            self.fail(
                "The record must still parse as valid YAML after a failed "
                f"update (BO-2400e-3). Parse error: {exc}"
            )
        self.assertIsInstance(
            data,
            dict,
            "The record must parse back to a dict after a failed update.",
        )


# ---------------------------------------------------------------------------
# Concurrent-reader contract
# ---------------------------------------------------------------------------


class TestConcurrentReaderNeverSeesPartialRecord(_InStoreCase):
    """BO-2400e-3: a reader racing an in-flight (successful, uninterrupted)
    update must always see either the whole old content or the whole new
    content -- never a half-written mixture.
    """

    _PADDING_LINES = 20_000

    def setUp(self) -> None:
        super().setUp()
        self.fixture_path = self.tmp_path / "BO-2400e-3-i.yaml"
        # the racing write is a real done write: it needs a passing tagged test in a git work tree (ACS-1800e)
        make_proof_tree(self.tmp_path.parents[2], ["BO-2400e-3-i"])
        # one line rewritten to todo so the writer's change to done is a real write, not already_set
        text = _rewrite_to_todo_precondition(_AC_FIXTURE_SOURCE_2)
        lines = text.splitlines(keepends=True)
        header_index = next(
            i for i, line in enumerate(lines) if line.startswith("notes: |")
        )
        padding = [
            f"  padding line {n} injected only to make a single write take "
            "measurable wall-clock time, widening the window for a real "
            "concurrent reader to race it (BO-2400e-3 test setup).\n"
            for n in range(self._PADDING_LINES)
        ]
        padded = "".join(lines[: header_index + 1] + padding + lines[header_index + 1 :])
        self.fixture_path.write_text(padded, encoding="utf-8")

    def test_concurrent_reader_never_sees_a_partial_record(self) -> None:
        # covers: BO-2400e-3
        # angle: criterion
        """A real background thread repeatedly reads the file on disk while
        a real write runs in the foreground. Every read must either fully
        parse as YAML or be skipped as a transient I/O race -- it must never
        observe a zero-length file or an unparsable truncated document while
        the write it is racing is the one under test.
        """
        problems: list[str] = []
        stop = threading.Event()

        def _reader() -> None:
            while not stop.is_set():
                try:
                    data = self.fixture_path.read_bytes()
                except OSError:
                    continue
                if len(data) == 0:
                    problems.append("observed a zero-length record mid-update")
                    continue
                try:
                    yaml.safe_load(data)
                except yaml.YAMLError as exc:
                    problems.append(f"observed an unparsable partial record: {exc}")

        reader_thread = threading.Thread(target=_reader, daemon=True)
        reader_thread.start()
        try:
            answer = ac_record.set_field("BO-2400e-3-i", "work_status", "done")
        finally:
            stop.set()
            reader_thread.join(timeout=10)

        self.assertEqual(answer["outcome"], "landed", answer)
        self.assertEqual(
            problems,
            [],
            "A concurrent reader must never observe a partial or empty "
            f"record (BO-2400e-3). Observed {len(problems)} problem(s), "
            f"first few: {problems[:5]}",
        )


# ---------------------------------------------------------------------------
# Production entry point (reachability) contract
# ---------------------------------------------------------------------------


class TestInterruptionDuringRealRunLeavesEveryRecordReadable(_InStoreCase):
    """BO-2400e-3: PRODUCTION ENTRY POINT test. Drives the claim -- both
    records flipped through the writer -- over a temp store of several
    requirements with a real, OS-enforced write failure induced for the whole
    run, then reads every record back and asserts all parse and none is empty.
    """

    def setUp(self) -> None:
        super().setUp()
        self.ac_ids = ["BO-2400e-3", "BO-2400e-3-i"]
        self.record_paths: dict[str, Path] = {}
        sources = {
            "BO-2400e-3": _AC_FIXTURE_SOURCE,
            "BO-2400e-3-i": _AC_FIXTURE_SOURCE_2,
        }
        for ac_id, source in sources.items():
            todo_text = _rewrite_to_todo_precondition(source)
            path = self.tmp_path / f"{ac_id}.yaml"
            path.write_text(todo_text, encoding="utf-8")
            self.record_paths[ac_id] = path
        self.originals = {
            ac_id: path.read_bytes() for ac_id, path in self.record_paths.items()
        }

    def test_interruption_during_a_real_run_leaves_every_record_readable(self) -> None:
        # covers: BO-2400e-3
        # angle: reachability
        """After a real, OS-enforced write failure strikes the claim run,
        every AC record in the temp store must still parse as YAML and be
        nonempty.
        """
        answers = _run_induced_failure(self.ac_ids, "in_progress")
        self.assertEqual([a["outcome"] for a in answers], ["failed_write"] * 2, answers)

        failures = []
        for ac_id, path in self.record_paths.items():
            data = path.read_bytes()
            if len(data) == 0:
                failures.append(f"{ac_id}: record is empty after interruption")
                continue
            try:
                yaml.safe_load(data)
            except yaml.YAMLError as exc:
                failures.append(f"{ac_id}: record does not parse: {exc}")

        self.assertEqual(
            failures,
            [],
            "Every AC record must remain readable after a claim run hit a "
            f"real write failure (BO-2400e-3). Failures: {failures}",
        )


# ---------------------------------------------------------------------------
# Deployed-layout contract
# ---------------------------------------------------------------------------


class TestDurableWriterPresentInDeployedLayout(unittest.TestCase):
    """BO-2400e-3 (it-po deployed-angle test): after a real build into a temp
    target dir, the deployed fast_lane.py must import cleanly and expose the
    durable write entry point.  Unchanged from the original; see the module
    docstring for why it is not pointed at the writer.
    """

    def test_durable_writer_is_present_in_the_deployed_layout(self) -> None:
        # covers: BO-2400e-3
        # angle: deployed
        """Build into a fresh temp target dir, then import fast_lane from
        the DEPLOYED location in a fresh subprocess and confirm
        _update_ac_work_status resolves without ModuleNotFoundError.
        """
        scripts_dir = _REPO_ROOT / "scripts"
        if str(scripts_dir) not in sys.path:
            sys.path.insert(0, str(scripts_dir))
        try:
            import build_phases  # noqa: PLC0415
        except ImportError as exc:
            self.fail(f"Cannot import scripts/build_phases.py: {exc}")

        with tempfile.TemporaryDirectory() as tmp:
            output_root = Path(tmp) / "consumer" / ".leafcutter"
            output_root.mkdir(parents=True, exist_ok=True)
            build_phases.build_ac_store(output_root, config={}, dry_run=False, force=True)
            build_phases.build_build_orchestration_scripts(
                output_root, config={}, dry_run=False, force=True
            )

            deployed_fast_lane_dir = output_root / "scripts" / "build_orchestration"
            deployed_ac_store_dir = output_root / "scripts" / "ac_store"
            deployed_release_dir = output_root / "scripts" / "release"

            probe = (
                "import sys; "
                f"sys.path.insert(0, {str(deployed_release_dir)!r}); "
                f"sys.path.insert(0, {str(deployed_ac_store_dir)!r}); "
                f"sys.path.insert(0, {str(deployed_fast_lane_dir)!r}); "
                "import fast_lane; "
                "assert hasattr(fast_lane, '_update_ac_work_status'), "
                "'deployed fast_lane.py has no _update_ac_work_status'; "
                "print('DEPLOYED_IMPORT_OK')"
            )
            result = subprocess.run(
                [sys.executable, "-c", probe],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(
                result.returncode,
                0,
                "Importing the deployed fast_lane.py (and its durable write "
                f"entry point) must succeed in a fresh subprocess (BO-2400e-3). "
                f"stdout={result.stdout!r} stderr={result.stderr!r}",
            )
            self.assertIn(
                "DEPLOYED_IMPORT_OK",
                result.stdout,
                f"Deployed import probe did not print the expected marker. "
                f"stdout={result.stdout!r} stderr={result.stderr!r}",
            )


if __name__ == "__main__":
    unittest.main()
