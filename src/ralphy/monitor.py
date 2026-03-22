"""Monitor agent — background thread for incremental context watching."""

from __future__ import annotations

import logging
import shutil
import subprocess
import threading
import time
from pathlib import Path

logger = logging.getLogger(__name__)


class MonitorAgent:
    """Agent 2 — reads new context.md lines and feeds them to the agent backend.

    Runs in a background daemon thread.  All exceptions inside the loop are
    caught and logged so that Agent 1 is never affected.

    Args:
        context_path: Path to the session's ``context.md``.
        monitor_log_path: Path to ``monitor.log`` for writing observations.
        interval_seconds: Seconds between check cycles.
        backend_cmd: The full command list from ``AgentBackend.build_command()``.
    """

    def __init__(
        self,
        context_path: Path,
        monitor_log_path: Path,
        interval_seconds: int = 5,
        backend_cmd: list[str] | None = None,
    ) -> None:
        self.context_path = context_path
        self.monitor_log_path = monitor_log_path
        self.interval_seconds = interval_seconds
        self.backend_cmd = backend_cmd or ["claude", "-p", "--dangerously-skip-permissions"]

        self._line_offset: int = 0
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Start the monitor background thread."""
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Signal the thread to stop and wait for it to finish."""
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=10)
            self._thread = None

    def reset_line_counter(self) -> None:
        """Reset the line offset to 0 (called after summarization)."""
        self._line_offset = 0

    # ------------------------------------------------------------------
    # Internal loop
    # ------------------------------------------------------------------

    def _read_new_lines(self) -> list[str]:
        """Read lines from *context_path* starting after the last offset."""
        if not self.context_path.is_file():
            return []
        try:
            all_lines = self.context_path.read_text(encoding="utf-8").splitlines(
                keepends=True
            )
        except OSError:
            return []

        new_lines = all_lines[self._line_offset :]
        self._line_offset = len(all_lines)
        return new_lines

    def _feed_to_backend(self, new_text: str) -> str:
        """Spawn the agent backend with the monitor system prompt and new text.

        Returns the backend output (observations), filtered to only keep
        lines that start with ``- [`` (observation bullets). All other output
        (tool execution logs, timing info, etc.) is discarded.
        """
        from ralphy.agents import load_system_prompt

        system_prompt = load_system_prompt("monitor.md")
        prompt = f"{system_prompt}\n\n--- NEW CONTEXT LINES ---\n{new_text}"

        cmd = self.backend_cmd
        result = subprocess.run(
            cmd,
            input=prompt,
            capture_output=True,
            text=True,
            timeout=120,
        )
        raw = result.stdout
        filtered = "\n".join(
            line for line in raw.splitlines() if line.startswith("- [")
        )
        return filtered

    def _loop(self) -> None:
        """Background loop: read new lines, feed to kiro-cli, write observations."""
        while not self._stop_event.is_set():
            try:
                new_lines = self._read_new_lines()
                if new_lines:
                    new_text = "".join(new_lines)
                    observations = self._feed_to_backend(new_text)
                    if observations.strip():
                        with open(self.monitor_log_path, "a", encoding="utf-8") as fh:
                            fh.write(observations)
                            fh.write("\n")
            except Exception:
                logger.exception("Monitor agent error (non-fatal)")

            # Sleep in small increments so stop() is responsive
            for _ in range(self.interval_seconds * 10):
                if self._stop_event.is_set():
                    return
                time.sleep(0.1)
