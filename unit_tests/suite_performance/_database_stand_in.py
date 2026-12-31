"""Stand-ins for the live lane's database (TQ-600a-13-xxi / -xxii / -xxv). Not a test: underscore-named.

MODULE: _database_stand_in
GOAL: A local TCP server with two behaviours (``Listener``) and an address nothing listens on (``closed_address``).
BUSINESS CONTEXT: The live-lane tests show how the lane reacts to a database that is up, gone, or healthy only once.
ARCHITECTURE: Test support only; the tests import both names through ``_live_lane_harness``.
"""

from __future__ import annotations

import select
import socket
import threading
import time

REFUSE_AFTER = 0.5  # seconds between the probe arriving and the ``probe_only`` listener closing


class Listener:
    """A local TCP stand-in for the lane's database. ``mode``: ``accept`` (every connection is held open) or
    ``probe_only`` (the first connection is made and no later one ever is).

    ``probe_only`` must not depend on when this thread runs: a listener that accepts the probe and closes afterwards
    lets the next connection in first, and a busy machine then holds it open long enough to be judged alive. So it
    listens with room for one connection and never accepts. The kernel completes the probe, which fills that room, and
    lets no later attempt through; closing the listener then refuses the client's retry."""

    def __init__(self, mode: str = "accept") -> None:
        self.mode, self.connections = mode, 0
        self._held: list[socket.socket] = []
        self._sock = socket.socket()
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(0 if mode == "probe_only" else 8)  # 0: one connection nobody has accepted
        self.port = self._sock.getsockname()[1]
        self.address = f"127.0.0.1:{self.port}"
        target = self._serve_probe_only if mode == "probe_only" else self._serve
        self._thread = threading.Thread(target=target, daemon=True)

    def _serve(self) -> None:
        while True:
            try:
                conn, _addr = self._sock.accept()
            except OSError:
                return
            self.connections += 1
            self._held.append(conn)

    def _serve_probe_only(self) -> None:
        try:
            select.select([self._sock], [], [])  # returns once the probe is queued; it stays unaccepted
        except (OSError, ValueError):
            return  # closed by __exit__ before anything connected
        self.connections += 1
        time.sleep(REFUSE_AFTER)  # lets the probe's connect() return before closing resets it
        self._sock.close()

    def __enter__(self) -> Listener:
        """Start serving."""
        self._thread.start()
        return self

    def __exit__(self, *_exc) -> None:
        """Close every held connection and the listener."""
        for conn in self._held:
            conn.close()
        try:
            self._sock.close()
        except OSError:
            return


def closed_address() -> str:
    """``host:port`` of a local port nothing listens on."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return f"127.0.0.1:{sock.getsockname()[1]}"

# DECISION HISTORY
# ================================================================================
# - 2026-12-28 06:30 [python-coder]: ``probe_only`` never accepts, so no later connection depends on this thread's
#   timing; the old accept-then-close let one in first on a busy machine. (#TICKETLESS reason=flaky-test-repair)
