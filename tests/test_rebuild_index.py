"""Tests for ralphy.session.rebuild_index — index reconstruction from disk."""

from pathlib import Path

import pytest

from ralphy.session import rebuild_index, SessionEntry


class TestRebuildIndex:
    """Verify index rebuild from session directories on disk."""

    def _make_sessions_dir(self, root: Path) -> Path:
        sessions_dir = root / ".ralphy" / "sessions"
        sessions_dir.mkdir(parents=True, exist_ok=True)
        return sessions_dir

    def test_discovers_session_dirs(self, tmp_path: Path) -> None:
        sd = self._make_sessions_dir(tmp_path)
        (sd / "session_alpha").mkdir()
        (sd / "session_beta").mkdir()

        result = rebuild_index(tmp_path)

        assert len(result) == 2
        assert "alpha" in result
        assert "beta" in result

    def test_entries_have_paused_status(self, tmp_path: Path) -> None:
        sd = self._make_sessions_dir(tmp_path)
        (sd / "session_myplan").mkdir()

        result = rebuild_index(tmp_path)

        assert result["myplan"].status == "paused"
        assert result["myplan"].branch == "ralphy/myplan"

    def test_ignores_non_session_dirs(self, tmp_path: Path) -> None:
        sd = self._make_sessions_dir(tmp_path)
        (sd / "session_valid").mkdir()
        (sd / "index.yaml").write_text("", encoding="utf-8")
        (sd / "random_dir").mkdir()

        result = rebuild_index(tmp_path)

        assert len(result) == 1
        assert "valid" in result

    def test_empty_sessions_dir(self, tmp_path: Path) -> None:
        self._make_sessions_dir(tmp_path)
        result = rebuild_index(tmp_path)
        assert result == {}

    def test_missing_ralph_dir(self, tmp_path: Path) -> None:
        result = rebuild_index(tmp_path)
        assert result == {}

    def test_every_dir_has_entry(self, tmp_path: Path) -> None:
        sd = self._make_sessions_dir(tmp_path)
        names = ["a", "b", "c", "d"]
        for n in names:
            (sd / f"session_{n}").mkdir()

        result = rebuild_index(tmp_path)

        assert set(result.keys()) == set(names)
        for n in names:
            assert isinstance(result[n], SessionEntry)
