"""Tests for ralphy.promote — read_skills."""

from pathlib import Path

import pytest

from ralphy.promote import read_skills


class TestReadSkills:
    """Verify reading skills from a skills directory."""

    def test_reads_flat_md_files(self, tmp_path: Path) -> None:
        (tmp_path / "skill_a.md").write_text("Skill A content", encoding="utf-8")
        (tmp_path / "skill_b.md").write_text("Skill B content", encoding="utf-8")

        result = read_skills(tmp_path)

        assert len(result) == 2
        assert result["skill_a"] == "Skill A content"
        assert result["skill_b"] == "Skill B content"

    def test_reads_subdirectory_skills(self, tmp_path: Path) -> None:
        skill_dir = tmp_path / "fix-port-conflict"
        skill_dir.mkdir()
        (skill_dir / "SKILL.md").write_text("Port fix content", encoding="utf-8")

        result = read_skills(tmp_path)

        assert len(result) == 1
        assert result["fix-port-conflict"] == "Port fix content"

    def test_reads_both_flat_and_subdirectory(self, tmp_path: Path) -> None:
        (tmp_path / "flat_skill.md").write_text("flat", encoding="utf-8")
        skill_dir = tmp_path / "subdir-skill"
        skill_dir.mkdir()
        (skill_dir / "SKILL.md").write_text("subdir", encoding="utf-8")

        result = read_skills(tmp_path)

        assert len(result) == 2
        assert result["flat_skill"] == "flat"
        assert result["subdir-skill"] == "subdir"

    def test_ignores_non_md_files(self, tmp_path: Path) -> None:
        (tmp_path / "skill.md").write_text("content", encoding="utf-8")
        (tmp_path / "notes.txt").write_text("ignored", encoding="utf-8")
        (tmp_path / "data.json").write_text("{}", encoding="utf-8")

        result = read_skills(tmp_path)

        assert len(result) == 1
        assert "skill" in result

    def test_ignores_subdirs_without_skill_md(self, tmp_path: Path) -> None:
        subdir = tmp_path / "no-skill"
        subdir.mkdir()
        (subdir / "README.md").write_text("not a skill", encoding="utf-8")

        result = read_skills(tmp_path)
        assert result == {}

    def test_empty_directory(self, tmp_path: Path) -> None:
        result = read_skills(tmp_path)
        assert result == {}

    def test_missing_directory(self, tmp_path: Path) -> None:
        result = read_skills(tmp_path / "nonexistent")
        assert result == {}
