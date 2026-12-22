"""
MODULE: unit_tests/ac_store/_ac_record_call_counter.py
GOAL: Pytest plugin (loaded with ``-p``) that counts calls to ac_record.set_field
    so the parity runs of ACS-1800a-2 / -4 / -5 can prove the writer was really
    called by each adapted regression test.

One line per call is appended to the file named by the AC_RECORD_CALL_LOG
environment variable.  Importing ac_record at configure time is deliberate: when
the writer module does not exist the run fails outright.
"""
from __future__ import annotations

import functools
import os


def pytest_configure(config) -> None:
    """Wrap ac_record.set_field with a call counter."""
    import ac_record

    original = ac_record.set_field
    log_path = os.environ["AC_RECORD_CALL_LOG"]

    @functools.wraps(original)
    def counted(*args, **kwargs):
        with open(log_path, "a", encoding="utf-8") as handle:
            handle.write("set_field\n")
        return original(*args, **kwargs)

    ac_record.set_field = counted
