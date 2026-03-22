"""Tests for ralphy.session — index.yaml load/save, SessionEntry dataclass."""

from pathlib import Path

import yaml
import pytest

from ralphy.session import SessionEntry, load_index, save_index


class TestSessionEntry:
    """Verify SessionEntry defaults."""

    def test_defaults(self) -> None:
        entry = SessionEntry()
        assert entry.status == "paused"
        assert entry.created_at == ""
        assert entry.last_run_at == ""
        assert entry.iteration_count == 0
        assert entry.branch == ""
        assert entry.summary_count == 0

    def test_custom_values(self) -> None:
        entry = SessionEntry(
            status="running",
            created_at="2026-01-01T00:00:00",
            last_run_at="2026-01-02T00:00:00",
            iteration_count=5,
            branch="ralphy/my_session",
            summary_count=2,
        )
        assert entry.status == "running"
        assert entry.iteration_count == 5
        assert entry.branch == "ralphy/my_session"


class TestLoadIndex:
    """Test load_index with various file states."""

    def test_missing_file_returns_empty(self, tmp_path: Path) -> None:
        result = load_index(tmp_path / "index.yaml")
        assert result == {}

    def test_empty_file_returns_empty(self, tmp_path: Path) -> None:
        index_path = tmp_path / "index.yaml"
        index_path.write_text("")
        assert load_index(index_path) == {}

    def test_yaml_without_sessions_key_returns_empty(self, tmp_path: Path) -> None:
        index_path = tmp_path / "index.yaml"
        index_path.write_text(yaml.dump({"other": "data"}))
        assert load_index(index_path) == {}

    def test_loads_single_session(self, tmp_path: Path) -> None:
        index_path = tmp_path / "index.yaml"
        data = {
            "sessions": {
                "my_plan": {
                    "status": "running",
                    "created_at": "2026-03-18T14:30:22",
                    "last_run_at": "2026-03-18T16:04:55",
                    "iteration_count": 7,
                    "branch": "ralphy/my_plan",
                    "summary_count": 1,
                }
            }
        }
        index_path.write_text(yaml.dump(data))

        result = load_index(index_path)
        assert "my_plan" in result
        entry = result["my_plan"]
        assert entry.status == "running"
        assert entry.iteration_count == 7
        assert entry.branch == "ralphy/my_plan"

    def test_loads_multiple_sessions(self, tmp_path: Path) -> None:
        index_path = tmp_path / "index.yaml"
        data = {
            "sessions": {
                "a": {"status": "paused", "branch": "ralphy/a", "iteration_count": 3},
                "b": {
                    "status": "completed",
                    "branch": "ralphy/b",
                    "iteration_count": 10,
                },
            }
        }
        index_path.write_text(yaml.dump(data))

        result = load_index(index_path)
        assert len(result) == 2
        assert result["a"].status == "paused"
        assert result["b"].status == "completed"

    def test_ignores_unknown_keys(self, tmp_path: Path) -> None:
        index_path = tmp_path / "index.yaml"
        data = {
            "sessions": {
                "s1": {"status": "paused", "branch": "ralphy/s1", "unknown_field": 42}
            }
        }
        index_path.write_text(yaml.dump(data))

        result = load_index(index_path)
        assert result["s1"].status == "paused"

    def test_sessions_value_not_dict_returns_empty(self, tmp_path: Path) -> None:
        index_path = tmp_path / "index.yaml"
        index_path.write_text(yaml.dump({"sessions": "not_a_dict"}))
        assert load_index(index_path) == {}


class TestSaveIndex:
    """Test save_index writes correct YAML and enforces uniqueness."""

    def test_roundtrip(self, tmp_path: Path) -> None:
        index_path = tmp_path / "sessions" / "index.yaml"
        sessions = {
            "plan_a": SessionEntry(
                status="running",
                created_at="2026-01-01T00:00:00",
                branch="ralphy/plan_a",
                iteration_count=3,
            ),
        }
        save_index(index_path, sessions)
        loaded = load_index(index_path)

        assert "plan_a" in loaded
        assert loaded["plan_a"].status == "running"
        assert loaded["plan_a"].iteration_count == 3
        assert loaded["plan_a"].branch == "ralphy/plan_a"

    def test_creates_parent_dirs(self, tmp_path: Path) -> None:
        deep_path = tmp_path / "a" / "b" / "index.yaml"
        save_index(deep_path, {})
        assert deep_path.is_file()

    def test_empty_sessions_writes_valid_yaml(self, tmp_path: Path) -> None:
        index_path = tmp_path / "index.yaml"
        save_index(index_path, {})
        loaded = load_index(index_path)
        assert loaded == {}

    def test_duplicate_branch_raises(self, tmp_path: Path) -> None:
        index_path = tmp_path / "index.yaml"
        sessions = {
            "a": SessionEntry(branch="ralphy/shared"),
            "b": SessionEntry(branch="ralphy/shared"),
        }
        with pytest.raises(ValueError, match="Duplicate branch"):
            save_index(index_path, sessions)

    def test_multiple_sessions_roundtrip(self, tmp_path: Path) -> None:
        index_path = tmp_path / "index.yaml"
        sessions = {
            "x": SessionEntry(status="paused", branch="ralphy/x", iteration_count=1),
            "y": SessionEntry(status="completed", branch="ralphy/y", summary_count=5),
        }
        save_index(index_path, sessions)
        loaded = load_index(index_path)

        assert len(loaded) == 2
        assert loaded["x"].status == "paused"
        assert loaded["y"].summary_count == 5


from ralphy.session import (
    Session,
    SessionResult,
    SessionAlreadyRunningError,
    resolve_session,
)


class TestResolveSessionCreatesNew:
    """When session dir does not exist, resolve_session scaffolds it."""

    def test_creates_session_dir(self, tmp_path: Path) -> None:
        root = tmp_path
        (root / ".ralphy" / "sessions").mkdir(parents=True)
        result = resolve_session("my_plan", root)

        assert isinstance(result, SessionResult)
        assert result.action == "created"
        session_dir = root / ".ralphy" / "sessions" / "session_my_plan"
        assert session_dir.is_dir()

    def test_creates_empty_prompt_md(self, tmp_path: Path) -> None:
        root = tmp_path
        (root / ".ralphy" / "sessions").mkdir(parents=True)
        resolve_session("x", root)

        prompt = root / ".ralphy" / "sessions" / "session_x" / "prompt.md"
        assert prompt.is_file()
        assert prompt.stat().st_size == 0

    def test_creates_empty_tasks_md(self, tmp_path: Path) -> None:
        root = tmp_path
        (root / ".ralphy" / "sessions").mkdir(parents=True)
        resolve_session("x", root)

        tasks = root / ".ralphy" / "sessions" / "session_x" / "tasks.md"
        assert tasks.is_file()
        assert tasks.stat().st_size == 0

    def test_creates_empty_context_md(self, tmp_path: Path) -> None:
        root = tmp_path
        (root / ".ralphy" / "sessions").mkdir(parents=True)
        resolve_session("x", root)

        ctx = root / ".ralphy" / "sessions" / "session_x" / "_context.md"
        assert ctx.is_file()
        assert ctx.stat().st_size == 0

    def test_message_asks_user_to_edit(self, tmp_path: Path) -> None:
        root = tmp_path
        (root / ".ralphy" / "sessions").mkdir(parents=True)
        result = resolve_session("abc", root)

        assert isinstance(result, SessionResult)
        assert "Edit prompt.md and tasks.md" in result.message


class TestResolveSessionUnfilled:
    """When session dir exists but files are empty, return unfilled."""

    def _make_session_dir(self, root: Path, name: str) -> Path:
        sd = root / ".ralphy" / "sessions" / f"session_{name}"
        sd.mkdir(parents=True)
        return sd

    def test_empty_prompt_returns_unfilled(self, tmp_path: Path) -> None:
        root = tmp_path
        (root / ".ralphy" / "sessions").mkdir(parents=True)
        sd = self._make_session_dir(root, "s1")
        (sd / "prompt.md").write_text("", encoding="utf-8")
        (sd / "tasks.md").write_text("some tasks", encoding="utf-8")
        (sd / "_context.md").write_text("", encoding="utf-8")

        result = resolve_session("s1", root)
        assert isinstance(result, SessionResult)
        assert result.action == "unfilled"

    def test_empty_tasks_returns_unfilled(self, tmp_path: Path) -> None:
        root = tmp_path
        (root / ".ralphy" / "sessions").mkdir(parents=True)
        sd = self._make_session_dir(root, "s2")
        (sd / "prompt.md").write_text("some prompt", encoding="utf-8")
        (sd / "tasks.md").write_text("", encoding="utf-8")
        (sd / "_context.md").write_text("", encoding="utf-8")

        result = resolve_session("s2", root)
        assert isinstance(result, SessionResult)
        assert result.action == "unfilled"

    def test_both_empty_returns_unfilled(self, tmp_path: Path) -> None:
        root = tmp_path
        (root / ".ralphy" / "sessions").mkdir(parents=True)
        sd = self._make_session_dir(root, "s3")
        (sd / "prompt.md").write_text("", encoding="utf-8")
        (sd / "tasks.md").write_text("", encoding="utf-8")
        (sd / "_context.md").write_text("", encoding="utf-8")

        result = resolve_session("s3", root)
        assert isinstance(result, SessionResult)
        assert result.action == "unfilled"

    def test_unfilled_message(self, tmp_path: Path) -> None:
        root = tmp_path
        (root / ".ralphy" / "sessions").mkdir(parents=True)
        sd = self._make_session_dir(root, "s4")
        (sd / "prompt.md").write_text("", encoding="utf-8")
        (sd / "tasks.md").write_text("content", encoding="utf-8")
        (sd / "_context.md").write_text("", encoding="utf-8")

        result = resolve_session("s4", root)
        assert "Fill in prompt.md and tasks.md" in result.message


class TestResolveSessionIndex:
    """When files are filled, consult index.yaml for status."""

    def _setup_filled_session(self, root: Path, name: str) -> Path:
        sessions_dir = root / ".ralphy" / "sessions"
        sessions_dir.mkdir(parents=True, exist_ok=True)
        sd = sessions_dir / f"session_{name}"
        sd.mkdir(parents=True, exist_ok=True)
        (sd / "prompt.md").write_text("my prompt", encoding="utf-8")
        (sd / "tasks.md").write_text("my tasks", encoding="utf-8")
        (sd / "_context.md").write_text("", encoding="utf-8")
        return sd

    def test_running_raises_error(self, tmp_path: Path) -> None:
        root = tmp_path
        self._setup_filled_session(root, "run_sess")
        index_path = root / ".ralphy" / "sessions" / "index.yaml"
        sessions = {
            "run_sess": SessionEntry(status="running", branch="ralphy/run_sess")
        }
        save_index(index_path, sessions)

        with pytest.raises(SessionAlreadyRunningError):
            resolve_session("run_sess", root)

    def test_paused_returns_resume_true(self, tmp_path: Path) -> None:
        root = tmp_path
        self._setup_filled_session(root, "paused_sess")
        index_path = root / ".ralphy" / "sessions" / "index.yaml"
        sessions = {
            "paused_sess": SessionEntry(
                status="paused", branch="ralphy/paused_sess", iteration_count=5
            )
        }
        save_index(index_path, sessions)

        result = resolve_session("paused_sess", root)
        assert isinstance(result, Session)
        assert result.resume is True
        assert result.entry is not None
        assert result.entry.status == "paused"
        assert result.entry.iteration_count == 5

    def test_completed_returns_resume_true(self, tmp_path: Path) -> None:
        root = tmp_path
        self._setup_filled_session(root, "done_sess")
        index_path = root / ".ralphy" / "sessions" / "index.yaml"
        sessions = {
            "done_sess": SessionEntry(
                status="completed", branch="ralphy/done_sess", iteration_count=10
            )
        }
        save_index(index_path, sessions)

        result = resolve_session("done_sess", root)
        assert isinstance(result, Session)
        assert result.resume is True
        assert result.entry.status == "completed"

    def test_not_in_index_returns_resume_false(self, tmp_path: Path) -> None:
        root = tmp_path
        self._setup_filled_session(root, "new_sess")
        # Empty or no index
        index_path = root / ".ralphy" / "sessions" / "index.yaml"
        index_path.write_text("", encoding="utf-8")

        result = resolve_session("new_sess", root)
        assert isinstance(result, Session)
        assert result.resume is False
        assert result.entry is None

    def test_session_paths_are_correct(self, tmp_path: Path) -> None:
        root = tmp_path
        self._setup_filled_session(root, "paths_test")
        index_path = root / ".ralphy" / "sessions" / "index.yaml"
        index_path.write_text("", encoding="utf-8")

        result = resolve_session("paths_test", root)
        assert isinstance(result, Session)
        assert result.name == "paths_test"
        expected_dir = root / ".ralphy" / "sessions" / "session_paths_test"
        assert result.session_dir == expected_dir
        assert result.plan_path == expected_dir / "prompt.md"
        assert result.tasks_path == expected_dir / "tasks.md"
        assert result.context_path == expected_dir / "_context.md"
