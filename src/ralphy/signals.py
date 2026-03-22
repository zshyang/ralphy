"""Signal handling for graceful shutdown (SIGINT, SIGTERM)."""

from __future__ import annotations

import logging
import os
import signal
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ralphy.monitor import MonitorAgent

from ralphy.session import SessionEntry, load_index, save_index

logger = logging.getLogger(__name__)


class SignalHandler:
    """Installs SIGINT/SIGTERM handlers for graceful shutdown.

    On signal receipt the handler will:
      1. Kill the worker subprocess (if any).
      2. Stop the monitor agent thread (if any).
      3. Set the session status to ``paused`` in ``index.yaml``.
      4. Exit cleanly.

    Args:
        worker_proc: The running worker :class:`subprocess.Popen` (may be ``None``).
        monitor_agent: The :class:`MonitorAgent` instance (may be ``None``).
        session_name: Name of the active session.
        index_path: Path to ``index.yaml``.
    """

    def __init__(
        self,
        worker_proc: subprocess.Popen | None = None,
        monitor_agent: "MonitorAgent | None" = None,
        session_name: str = "",
        index_path: Path | None = None,
    ) -> None:
        self.worker_proc = worker_proc
        self.monitor_agent = monitor_agent
        self.session_name = session_name
        self.index_path = index_path

    def install(self) -> None:
        """Register the handler for SIGINT and SIGTERM."""
        signal.signal(signal.SIGINT, self._handle)
        signal.signal(signal.SIGTERM, self._handle)

    def _handle(self, signum: int, frame: object) -> None:
        """Graceful shutdown handler."""
        sig_name = signal.Signals(signum).name
        logger.info("Received %s — shutting down gracefully.", sig_name)

        # 1. Kill worker subprocess
        if self.worker_proc is not None:
            try:
                self.worker_proc.terminate()
                self.worker_proc.wait(timeout=5)
            except Exception:
                try:
                    self.worker_proc.kill()
                except Exception:
                    pass

        # 2. Stop monitor agent
        if self.monitor_agent is not None:
            try:
                self.monitor_agent.stop()
            except Exception:
                pass

        # 3. Set session status to paused
        if self.index_path is not None and self.session_name:
            try:
                index = load_index(self.index_path)
                if self.session_name in index:
                    index[self.session_name].status = "paused"
                    save_index(self.index_path, index)
            except Exception:
                logger.exception("Failed to update index on shutdown")

        # 4. Exit cleanly
        sys.exit(0)
