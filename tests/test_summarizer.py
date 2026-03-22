"""Tests for ralphy.summarizer — threshold check and summarization."""

from pathlib import Path

import pytest

from ralphy.summarizer import should_summarize


class TestShouldSummarize:
    """Verify summarization threshold trigger."""

    def test_below_threshold(self, tmp_path: Path) -> None:
        ctx = tmp_path / "_context.md"
        ctx.write_text("line\n" * 10, encoding="utf-8")
        assert should_summarize(ctx, threshold_lines=100) is False

    def test_at_threshold(self, tmp_path: Path) -> None:
        ctx = tmp_path / "_context.md"
        ctx.write_text("line\n" * 100, encoding="utf-8")
        assert should_summarize(ctx, threshold_lines=100) is False

    def test_above_threshold(self, tmp_path: Path) -> None:
        ctx = tmp_path / "_context.md"
        ctx.write_text("line\n" * 101, encoding="utf-8")
        assert should_summarize(ctx, threshold_lines=100) is True

    def test_missing_file(self, tmp_path: Path) -> None:
        assert should_summarize(tmp_path / "nope.md", threshold_lines=10) is False

    def test_empty_file(self, tmp_path: Path) -> None:
        ctx = tmp_path / "_context.md"
        ctx.write_text("", encoding="utf-8")
        assert should_summarize(ctx, threshold_lines=0) is False

    def test_threshold_zero_with_content(self, tmp_path: Path) -> None:
        ctx = tmp_path / "_context.md"
        ctx.write_text("one line\n", encoding="utf-8")
        assert should_summarize(ctx, threshold_lines=0) is True
