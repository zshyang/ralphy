"""Tests for ralphy.workspace — find_workspace_root and init_workspace."""

from pathlib import Path

import pytest

from ralphy.workspace import find_workspace_root, init_workspace


class TestFindWorkspaceRoot:
    """Test find_workspace_root() walking up to find .ralphy/."""

    def test_finds_ralph_in_current_dir(self, tmp_path: Path) -> None:
        (tmp_path / ".ralphy").mkdir()
        assert find_workspace_root(tmp_path) == tmp_path

    def test_finds_ralph_in_parent(self, tmp_path: Path) -> None:
        (tmp_path / ".ralphy").mkdir()
        child = tmp_path / "a" / "b"
        child.mkdir(parents=True)
        assert find_workspace_root(child) == tmp_path

    def test_finds_ralph_in_grandparent(self, tmp_path: Path) -> None:
        (tmp_path / ".ralphy").mkdir()
        deep = tmp_path / "a" / "b" / "c"
        deep.mkdir(parents=True)
        assert find_workspace_root(deep) == tmp_path

    def test_returns_none_when_not_found(self, tmp_path: Path) -> None:
        # tmp_path has no .ralphy/ anywhere up to root
        child = tmp_path / "no_ralph_here"
        child.mkdir()
        result = find_workspace_root(child)
        # Should be None unless the real filesystem has .ralphy/ above tmp_path
        # We can only assert it didn't return child or tmp_path
        assert result is None or result not in (child, tmp_path)

    def test_finds_nearest_ancestor(self, tmp_path: Path) -> None:
        """When .ralphy/ exists at multiple levels, return the nearest one."""
        (tmp_path / ".ralphy").mkdir()
        inner = tmp_path / "sub"
        inner.mkdir()
        (inner / ".ralphy").mkdir()

        assert find_workspace_root(inner) == inner

    def test_resolves_symlinks(self, tmp_path: Path) -> None:
        real_dir = tmp_path / "real"
        real_dir.mkdir()
        (real_dir / ".ralphy").mkdir()

        link = tmp_path / "link"
        link.symlink_to(real_dir)

        result = find_workspace_root(link)
        assert result == real_dir.resolve()


class TestInitWorkspace:
    """Test init_workspace() creates the expected structure."""

    def test_creates_ralph_dir(self, tmp_path: Path) -> None:
        init_workspace(tmp_path)
        assert (tmp_path / ".ralphy").is_dir()

    def test_creates_sessions_dir(self, tmp_path: Path) -> None:
        init_workspace(tmp_path)
        assert (tmp_path / ".ralphy" / "sessions").is_dir()

    def test_creates_empty_index_yaml(self, tmp_path: Path) -> None:
        init_workspace(tmp_path)
        index = tmp_path / ".ralphy" / "sessions" / "index.yaml"
        assert index.is_file()
        assert index.read_text(encoding="utf-8") == ""

    def test_idempotent(self, tmp_path: Path) -> None:
        """Calling init_workspace twice should not fail or overwrite."""
        init_workspace(tmp_path)
        # Write something to index.yaml
        index = tmp_path / ".ralphy" / "sessions" / "index.yaml"
        index.write_text("sessions: {}", encoding="utf-8")

        # Second call should not overwrite
        init_workspace(tmp_path)
        assert index.read_text(encoding="utf-8") == "sessions: {}"

    def test_returns_root(self, tmp_path: Path) -> None:
        result = init_workspace(tmp_path)
        assert result == tmp_path
