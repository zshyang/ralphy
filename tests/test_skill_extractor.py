"""Tests for ralphy.skill_extractor — SkillExtractor incremental line reading."""

from pathlib import Path
from unittest.mock import patch, MagicMock
import subprocess

import pytest

from ralphy.skill_extractor import SkillExtractor


class TestReadNewLines:
    """Verify incremental line reading from context.md."""

    def test_reads_all_lines_on_first_call(self, tmp_path: Path) -> None:
        ctx = tmp_path / "_context.md"
        ctx.write_text("line1\nline2\nline3\n", encoding="utf-8")

        ext = SkillExtractor(ctx, tmp_path)
        lines = ext.read_new_lines()

        assert len(lines) == 3

    def test_reads_only_new_lines_on_subsequent_call(self, tmp_path: Path) -> None:
        ctx = tmp_path / "_context.md"
        ctx.write_text("line1\nline2\n", encoding="utf-8")

        ext = SkillExtractor(ctx, tmp_path)
        first = ext.read_new_lines()
        assert len(first) == 2

        with open(ctx, "a", encoding="utf-8") as f:
            f.write("line3\nline4\n")

        second = ext.read_new_lines()
        assert len(second) == 2
        assert "line3\n" in second
        assert "line4\n" in second

    def test_returns_empty_when_no_new_lines(self, tmp_path: Path) -> None:
        ctx = tmp_path / "_context.md"
        ctx.write_text("line1\n", encoding="utf-8")

        ext = SkillExtractor(ctx, tmp_path)
        ext.read_new_lines()

        result = ext.read_new_lines()
        assert result == []

    def test_returns_empty_for_missing_file(self, tmp_path: Path) -> None:
        ext = SkillExtractor(tmp_path / "nope.md", tmp_path)
        assert ext.read_new_lines() == []

    def test_reset_line_counter(self, tmp_path: Path) -> None:
        ctx = tmp_path / "_context.md"
        ctx.write_text("line1\nline2\nline3\n", encoding="utf-8")

        ext = SkillExtractor(ctx, tmp_path)
        ext.read_new_lines()
        assert ext._line_offset == 3

        ext.reset_line_counter()
        assert ext._line_offset == 0

        lines = ext.read_new_lines()
        assert len(lines) == 3


class TestRun:
    """Verify the run() method calls backend and writes skills."""

    @patch("ralphy.skill_extractor.subprocess.run")
    def test_writes_skills_on_success(
        self, mock_run: MagicMock, tmp_path: Path
    ) -> None:
        ctx = tmp_path / "_context.md"
        ctx.write_text("Some context with patterns\n", encoding="utf-8")

        mock_run.return_value = MagicMock(
            returncode=0,
            stdout=(
                "SKILL_START\n"
                "name: test-skill\n"
                "description: Use when testing\n"
                "---\n"
                "## Instructions\n\nDo the thing.\n"
                "SKILL_END\n"
            ),
        )

        ext = SkillExtractor(
            ctx, tmp_path,
            backend_cmd=["claude", "-p"],
            skills_dotdir=".claude",
        )
        result = ext.run()

        assert result is True
        skill_dir = tmp_path / ".claude" / "skills" / "test-skill"
        assert skill_dir.is_dir()
        skill_file = skill_dir / "SKILL.md"
        assert skill_file.is_file()
        content = skill_file.read_text(encoding="utf-8")
        assert "name: test-skill" in content
        assert "description: Use when testing" in content
        assert "Do the thing." in content

    @patch("ralphy.skill_extractor.subprocess.run")
    def test_writes_skills_to_kiro_dir(
        self, mock_run: MagicMock, tmp_path: Path
    ) -> None:
        """When using kiro-cli backend, skills go to .kiro/skills/."""
        ctx = tmp_path / "_context.md"
        ctx.write_text("Some context\n", encoding="utf-8")

        mock_run.return_value = MagicMock(
            returncode=0,
            stdout=(
                "SKILL_START\nname: s1\ndescription: d1\n---\nbody\nSKILL_END\n"
            ),
        )

        ext = SkillExtractor(
            ctx, tmp_path,
            backend_cmd=["kiro-cli", "chat"],
            skills_dotdir=".kiro",
        )
        result = ext.run()
        assert result is True
        assert (tmp_path / ".kiro" / "skills" / "s1" / "SKILL.md").is_file()

    @patch("ralphy.skill_extractor.subprocess.run")
    def test_returns_false_on_nonzero_exit(
        self, mock_run: MagicMock, tmp_path: Path
    ) -> None:
        ctx = tmp_path / "_context.md"
        ctx.write_text("Some context\n", encoding="utf-8")

        mock_run.return_value = MagicMock(returncode=1, stdout="")

        ext = SkillExtractor(ctx, tmp_path)
        assert ext.run() is False

    @patch("ralphy.skill_extractor.subprocess.run")
    def test_returns_false_on_empty_output(
        self, mock_run: MagicMock, tmp_path: Path
    ) -> None:
        ctx = tmp_path / "_context.md"
        ctx.write_text("Some context\n", encoding="utf-8")

        mock_run.return_value = MagicMock(returncode=0, stdout="   ")

        ext = SkillExtractor(ctx, tmp_path)
        assert ext.run() is False

    def test_returns_false_on_missing_context(self, tmp_path: Path) -> None:
        ext = SkillExtractor(tmp_path / "nope.md", tmp_path)
        assert ext.run() is False

    def test_returns_false_on_empty_context(self, tmp_path: Path) -> None:
        ctx = tmp_path / "_context.md"
        ctx.write_text("", encoding="utf-8")

        ext = SkillExtractor(ctx, tmp_path)
        assert ext.run() is False

    @patch("ralphy.skill_extractor.subprocess.run")
    def test_returns_false_on_timeout(
        self, mock_run: MagicMock, tmp_path: Path
    ) -> None:
        ctx = tmp_path / "_context.md"
        ctx.write_text("Some context\n", encoding="utf-8")

        mock_run.side_effect = subprocess.TimeoutExpired(cmd="claude", timeout=300)

        ext = SkillExtractor(ctx, tmp_path)
        assert ext.run() is False

    @patch("ralphy.skill_extractor.subprocess.run")
    def test_only_feeds_new_lines(self, mock_run: MagicMock, tmp_path: Path) -> None:
        ctx = tmp_path / "_context.md"
        ctx.write_text("old line 1\nold line 2\n", encoding="utf-8")

        mock_run.return_value = MagicMock(
            returncode=0,
            stdout=("SKILL_START\nname: s1\ndescription: d1\n---\nbody1\nSKILL_END\n"),
        )

        ext = SkillExtractor(ctx, tmp_path, backend_cmd=["claude", "-p"])
        ext.run()  # reads old lines

        # Append new lines
        with open(ctx, "a", encoding="utf-8") as f:
            f.write("new line 3\nnew line 4\n")

        mock_run.return_value = MagicMock(
            returncode=0,
            stdout=("SKILL_START\nname: s2\ndescription: d2\n---\nbody2\nSKILL_END\n"),
        )
        ext.run()  # should only read new lines

        # Check the second call's prompt is piped via input kwarg
        second_call = mock_run.call_args_list[1]
        if "input" in second_call.kwargs:
            prompt_text = second_call.kwargs["input"]
        else:
            cmd = second_call[0][0]
            prompt_text = cmd[-1]
        assert "new line 3" in prompt_text
        assert "new line 4" in prompt_text
        assert "old line 1" not in prompt_text

    @patch("ralphy.skill_extractor.subprocess.run")
    def test_uses_skill_extractor_prompt(
        self, mock_run: MagicMock, tmp_path: Path
    ) -> None:
        ctx = tmp_path / "_context.md"
        ctx.write_text("Some context\n", encoding="utf-8")

        mock_run.return_value = MagicMock(returncode=0, stdout="skill output")

        ext = SkillExtractor(ctx, tmp_path, backend_cmd=["claude", "-p"])
        ext.run()

        call_args = mock_run.call_args
        if "input" in call_args.kwargs:
            prompt_text = call_args.kwargs["input"]
        else:
            cmd = call_args[0][0]
            prompt_text = cmd[-1]
        assert "Skill Extractor" in prompt_text
        assert "NEW CONTEXT LINES" in prompt_text
