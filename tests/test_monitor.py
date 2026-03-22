"""Tests for ralphy.monitor — MonitorAgent incremental line reading."""

from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from ralphy.monitor import MonitorAgent


class TestMonitorLineReading:
    """Verify incremental line reading from context.md."""

    def test_reads_all_lines_on_first_call(self, tmp_path: Path) -> None:
        ctx = tmp_path / "_context.md"
        ctx.write_text("line1\nline2\nline3\n", encoding="utf-8")

        agent = MonitorAgent(ctx, tmp_path / "monitor.log")
        lines = agent._read_new_lines()

        assert len(lines) == 3
        assert "line1\n" in lines
        assert "line3\n" in lines

    def test_reads_only_new_lines_on_subsequent_call(self, tmp_path: Path) -> None:
        ctx = tmp_path / "_context.md"
        ctx.write_text("line1\nline2\n", encoding="utf-8")

        agent = MonitorAgent(ctx, tmp_path / "monitor.log")
        first = agent._read_new_lines()
        assert len(first) == 2

        # Append more lines
        with open(ctx, "a", encoding="utf-8") as f:
            f.write("line3\nline4\n")

        second = agent._read_new_lines()
        assert len(second) == 2
        assert "line3\n" in second
        assert "line4\n" in second

    def test_returns_empty_when_no_new_lines(self, tmp_path: Path) -> None:
        ctx = tmp_path / "_context.md"
        ctx.write_text("line1\n", encoding="utf-8")

        agent = MonitorAgent(ctx, tmp_path / "monitor.log")
        agent._read_new_lines()

        # No new content
        result = agent._read_new_lines()
        assert result == []

    def test_returns_empty_for_missing_file(self, tmp_path: Path) -> None:
        agent = MonitorAgent(tmp_path / "nope.md", tmp_path / "monitor.log")
        assert agent._read_new_lines() == []

    def test_reset_line_counter(self, tmp_path: Path) -> None:
        ctx = tmp_path / "_context.md"
        ctx.write_text("line1\nline2\nline3\n", encoding="utf-8")

        agent = MonitorAgent(ctx, tmp_path / "monitor.log")
        agent._read_new_lines()
        assert agent._line_offset == 3

        agent.reset_line_counter()
        assert agent._line_offset == 0

        # After reset, reads all lines again
        lines = agent._read_new_lines()
        assert len(lines) == 3

    def test_start_stop(self, tmp_path: Path) -> None:
        """Verify start/stop lifecycle doesn't crash."""
        ctx = tmp_path / "_context.md"
        ctx.write_text("", encoding="utf-8")

        agent = MonitorAgent(ctx, tmp_path / "monitor.log", interval_seconds=1)

        # Patch _feed_to_backend so we don't actually call the agent backend
        with patch.object(agent, "_feed_to_backend", return_value="obs"):
            agent.start()
            assert agent._thread is not None
            assert agent._thread.is_alive()

            agent.stop()
            assert agent._thread is None
