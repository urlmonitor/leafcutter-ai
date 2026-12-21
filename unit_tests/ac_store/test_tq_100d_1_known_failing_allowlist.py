"""Red tests for TQ-100d-1 and its edge cases (-i, -ii, -iii).

The known-failing-tests allowlist is consumed by a pytest plugin,
``scripts.ac_store.known_failing_tests``, loaded with ``-p`` and pointed at an
allowlist with ``--known-failing-allowlist``.  Every test here runs a REAL
pytest in a subprocess against a throw-away project, so the plugin's verdict
(exit code and report lines) is what is asserted, never a helper's return value.

Allowlist shape (written with yaml.safe_dump, never hand-typed):
    entries: [{test: <pytest node id>, ticket_ref: <str>, expiry: <ISO date>}]
Implement scripts/ac_store/known_failing_tests.py (plugin) and
config/known_failing_tests.yaml (default allowlist, registered in pytest.ini
addopts) to turn these green.
"""

from __future__ import annotations

import datetime
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
PLUGIN = "scripts.ac_store.known_failing_tests"
SAMPLE = "test_sample.py"
FUTURE = "2999-01-01"
PAST = "2000-01-01"

SAMPLE_BODY = textwrap.dedent(
    """
    def test_listed_failing():
        assert False, "listed failure"

    def test_other_failing():
        assert False, "unlisted failure"

    def test_now_passing():
        assert True

    def test_plain_passing():
        assert True
    """
)


def _nid(name: str) -> str:
    return f"{SAMPLE}::{name}"


def _entry(name: str, **over) -> dict:
    entry = {"test": _nid(name), "ticket_ref": "TQ-999", "expiry": FUTURE}
    entry.update(over)
    return entry


def _run(tmp: Path, entries, *, raw: str | None = None, ini: Path | None = None, extra=(),
         body: str = SAMPLE_BODY):
    """Run a real pytest over ``body`` with the allowlist; return CompletedProcess."""
    (tmp / SAMPLE).write_text(body, encoding="utf-8")
    ini = ini or (tmp / "pytest.ini")
    if not ini.exists():
        ini.write_text("[pytest]\n", encoding="utf-8")
    allow = tmp / "allow.yaml"
    if raw is not None:
        allow.write_text(raw, encoding="utf-8")
    else:
        allow.write_text(yaml.safe_dump({"entries": entries}), encoding="utf-8")
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO)
    env.pop("PYTEST_ADDOPTS", None)
    cmd = [sys.executable, "-m", "pytest", "-c", str(ini), "--rootdir", str(tmp),
           "-p", "no:cacheprovider", "-q", "-rfE", "--known-failing-allowlist", str(allow),
           *extra]
    if ini == tmp / "pytest.ini":
        cmd[3:3] = ["-p", PLUGIN]
    cmd.append(SAMPLE)
    return subprocess.run(cmd, cwd=tmp, env=env, capture_output=True, text=True, timeout=120)


def _out(proc) -> str:
    return proc.stdout + proc.stderr


def _failed_lines(proc) -> list[str]:
    return [ln for ln in _out(proc).splitlines() if ln.startswith(("FAILED", "ERROR"))]


def _only_failing(tmp: Path, entries, **kw):
    """Run with the two failing tests deselected down to the listed one."""
    return _run(tmp, entries, extra=("--deselect", _nid("test_other_failing"), *kw.get("extra", ())))


class TestTq100d1Exemption:
    def test_tq_100d_1_valid_entry_exempts_failing_test_and_run_passes(self, tmp_path):
        # covers: TQ-100d-1
        # angle: reachability
        """AC TQ-100d-1: a valid unexpired entry lets the run report a pass."""
        proc = _only_failing(tmp_path, [_entry("test_listed_failing")])
        assert proc.returncode == 0, _out(proc)
        assert not _failed_lines(proc), _out(proc)

    def test_tq_100d_1_only_matching_entry_is_exempted(self, tmp_path):
        # covers: TQ-100d-1
        # angle: criterion
        """AC TQ-100d-1: every other failing test is still treated normally."""
        proc = _run(tmp_path, [_entry("test_listed_failing")])
        failed = _failed_lines(proc)
        assert proc.returncode != 0, _out(proc)
        assert any(_nid("test_other_failing") in ln for ln in failed), _out(proc)
        assert not any(_nid("test_listed_failing") in ln for ln in failed), _out(proc)

    def test_tq_100d_1_match_is_exact_not_prefix(self, tmp_path):
        # covers: TQ-100d-1
        # angle: discrimination
        # must_catch: a prefix/substring matcher exempting test_listed_failing_two
        """AC TQ-100d-1: entry matching is by exact test id, not substring."""
        (tmp_path / "x").mkdir()
        entries = [_entry("test_listed_fail")]  # strict prefix of test_listed_failing
        proc = _only_failing(tmp_path, entries)
        assert proc.returncode != 0, _out(proc)
        assert any(_nid("test_listed_failing") in ln for ln in _failed_lines(proc)), _out(proc)

    def test_tq_100d_1_unreadable_allowlist_exempts_nothing(self, tmp_path):
        # covers: TQ-100d-1
        # angle: failure
        """AC TQ-100d-1: malformed allowlist is fail-safe strict and logged."""
        proc = _only_failing(tmp_path, None, raw="entries: [unclosed\n  - {")
        assert proc.returncode != 0, _out(proc)
        assert any(_nid("test_listed_failing") in ln for ln in _failed_lines(proc)), _out(proc)
        assert "warning" in _out(proc).lower(), _out(proc)

    def test_tq_100d_1_shipped_default_allowlist_is_a_real_clean_file(self):
        # covers: TQ-100d-1
        # angle: real_artifact
        """AC TQ-100d-1: config/known_failing_tests.yaml exists and loads."""
        path = REPO / "config" / "known_failing_tests.yaml"
        assert path.is_file(), f"{path} missing"
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert isinstance(data, dict) and isinstance(data.get("entries"), list), data


class TestTq100d1Registration:
    def test_tq_100d_1_repo_pytest_ini_wires_the_plugin_into_a_real_run(self, tmp_path):
        # covers: TQ-100d-1
        # angle: reachability
        """AC TQ-100d-1: the repository's own pytest.ini loads the plugin, so a
        run that never passes -p still honours the allowlist."""
        proc = _only_failing(tmp_path, [_entry("test_listed_failing")], ini=REPO / "pytest.ini")
        assert proc.returncode == 0, _out(proc)


class TestTq100d1iExpiry:
    def test_tq_100d_1_i_expired_entry_is_flagged_and_fails_the_check(self, tmp_path):
        # covers: TQ-100d-1-i
        # angle: criterion
        """AC TQ-100d-1-i: names the entry, its test and the passed expiry."""
        proc = _run(tmp_path, [_entry("test_plain_passing", expiry=PAST)],
                    extra=("--deselect", _nid("test_listed_failing"),
                           "--deselect", _nid("test_other_failing")))
        text = _out(proc)
        assert proc.returncode != 0, text
        flag = [ln for ln in text.splitlines() if _nid("test_plain_passing") in ln and PAST in ln]
        assert flag and any("expired" in ln.lower() for ln in flag), text

    def test_tq_100d_1_i_expired_entry_no_longer_exempts_its_test(self, tmp_path):
        # covers: TQ-100d-1-i
        # angle: reachability
        """AC TQ-100d-1-i: the test reverts to normal enforcement."""
        proc = _only_failing(tmp_path, [_entry("test_listed_failing", expiry=PAST)])
        assert proc.returncode != 0, _out(proc)
        assert any(_nid("test_listed_failing") in ln for ln in _failed_lines(proc)), _out(proc)

    def test_tq_100d_1_i_expiry_today_is_still_valid(self, tmp_path):
        # covers: TQ-100d-1-i
        # angle: boundary
        """AC TQ-100d-1-i: only an expiry EARLIER than today is expired."""
        today = datetime.date.today().isoformat()
        proc = _only_failing(tmp_path, [_entry("test_listed_failing", expiry=today)])
        assert proc.returncode == 0, _out(proc)


class TestTq100d1iiStale:
    def test_tq_100d_1_ii_now_passing_entry_is_a_hard_violation(self, tmp_path):
        # covers: TQ-100d-1-ii
        # angle: criterion
        """AC TQ-100d-1-ii: flag names entry+test and says to remove it."""
        entries = [_entry("test_now_passing"), _entry("test_listed_failing")]
        proc = _only_failing(tmp_path, entries)
        text = _out(proc)
        assert proc.returncode != 0, text
        stale = [ln for ln in text.splitlines() if "remove" in ln.lower()]
        assert any(_nid("test_now_passing") in ln for ln in stale), text
        # control: the still-failing allowlisted test is NOT called stale
        assert not any(_nid("test_listed_failing") in ln for ln in stale), text

    def test_tq_100d_1_ii_stale_entry_alone_fails_the_run(self, tmp_path):
        # covers: TQ-100d-1-ii
        # angle: reachability
        """AC TQ-100d-1-ii: every real test passes, yet the run is non-zero."""
        proc = _run(tmp_path, [_entry("test_plain_passing")],
                    extra=("--deselect", _nid("test_listed_failing"),
                           "--deselect", _nid("test_other_failing")))
        text = _out(proc)
        assert proc.returncode != 0, text
        assert "2 passed" in text and not _failed_lines(proc), text
        assert any(_nid("test_plain_passing") in ln and "remove" in ln.lower()
                   for ln in text.splitlines()), text


    def test_tq_100d_1_ii_stale_entry_is_flagged_under_xdist(self, tmp_path):
        # covers: TQ-100d-1-ii
        # angle: reachability
        # must_catch: stale detection that only sees in-process results, so the xdist controller never flags it
        """AC TQ-100d-1-ii: with ``-n 2`` a now-passing allowlisted test is still
        flagged for removal and fails the run; the non-xdist control does too."""
        deselect = ("--deselect", _nid("test_listed_failing"),
                    "--deselect", _nid("test_other_failing"))
        entries = [_entry("test_now_passing")]
        control = _run(tmp_path, entries, extra=deselect)
        assert control.returncode != 0, _out(control)
        assert any(_nid("test_now_passing") in ln and "remove" in ln.lower()
                   for ln in _out(control).splitlines()), _out(control)
        proc = _run(tmp_path, entries, extra=(*deselect, "-n", "2"))
        text = _out(proc)
        assert "passed" in text and not _failed_lines(proc), text  # xdist really ran, tests passed
        assert proc.returncode != 0, text
        assert any(_nid("test_now_passing") in ln and "remove" in ln.lower()
                   for ln in text.splitlines()), text


SETUP_BODY = textwrap.dedent(
    """
    import pytest

    @pytest.fixture
    def broken_setup():
        raise RuntimeError("setup boom")

    @pytest.fixture
    def broken_teardown():
        yield
        raise RuntimeError("teardown boom")

    def test_setup_error(broken_setup):
        assert True

    def test_teardown_error(broken_teardown):
        assert True
    """
)


class TestTq100d1CallPhaseOnly:
    def test_tq_100d_1_setup_error_of_allowlisted_test_is_not_exempted(self, tmp_path):
        # covers: TQ-100d-1
        # angle: discrimination
        # must_catch: an exemption that converts any failed phase (setup) into a skip
        """AC TQ-100d-1: only the named test's own (call) failure is exempt; a
        fixture that raises in setup still fails the run and is reported."""
        proc = _run(tmp_path, [_entry("test_setup_error")], body=SETUP_BODY,
                    extra=("--deselect", _nid("test_teardown_error")))
        text = _out(proc)
        assert proc.returncode != 0, text
        assert any(_nid("test_setup_error") in ln for ln in _failed_lines(proc)), text
        assert "setup boom" in text, text

    def test_tq_100d_1_teardown_error_of_allowlisted_test_is_not_exempted(self, tmp_path):
        # covers: TQ-100d-1
        # angle: discrimination
        # must_catch: an exemption that converts any failed phase (teardown) into a skip
        """AC TQ-100d-1: a teardown error of an allowlisted test still fails the run."""
        proc = _run(tmp_path, [_entry("test_teardown_error")], body=SETUP_BODY,
                    extra=("--deselect", _nid("test_setup_error")))
        text = _out(proc)
        assert proc.returncode != 0, text
        assert any(_nid("test_teardown_error") in ln for ln in _failed_lines(proc)), text
        assert "teardown boom" in text, text


class TestTq100d1iiiRequiredFields:
    def test_tq_100d_1_iii_missing_field_is_rejected_by_name_and_never_exempts(self, tmp_path):
        # covers: TQ-100d-1-iii
        # angle: criterion
        """AC TQ-100d-1-iii: message names the entry and the missing field."""
        for missing in ("ticket_ref", "expiry"):
            entry = _entry("test_listed_failing")
            del entry[missing]
            proc = _only_failing(tmp_path, [entry])
            text = _out(proc)
            assert proc.returncode != 0, f"{missing}: {text}"
            named = [ln for ln in text.splitlines()
                     if _nid("test_listed_failing") in ln and missing in ln]
            assert named, f"{missing}: {text}"
            assert any(_nid("test_listed_failing") in ln for ln in _failed_lines(proc)), text

    def test_tq_100d_1_iii_entry_missing_both_fields_names_both(self, tmp_path):
        # covers: TQ-100d-1-iii
        # angle: boundary
        """AC TQ-100d-1-iii: lacking both fields names both."""
        entry = {"test": _nid("test_listed_failing")}
        proc = _only_failing(tmp_path, [entry])
        text = _out(proc)
        assert proc.returncode != 0, text
        assert any("ticket_ref" in ln and "expiry" in ln for ln in text.splitlines()), text

    def test_tq_100d_1_iii_unparseable_expiry_counts_as_missing(self, tmp_path):
        # covers: TQ-100d-1-iii
        # angle: failure
        """AC TQ-100d-1-iii: a present but non-ISO expiry is rejected."""
        proc = _only_failing(tmp_path, [_entry("test_listed_failing", expiry="next tuesday")])
        text = _out(proc)
        assert proc.returncode != 0, text
        assert any(_nid("test_listed_failing") in ln and "expiry" in ln
                   for ln in text.splitlines()), text
        assert any(_nid("test_listed_failing") in ln for ln in _failed_lines(proc)), text
