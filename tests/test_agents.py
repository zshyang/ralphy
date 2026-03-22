"""Tests for ralphy.agents — prompt assembly, completion detection, and run loop."""

from pathlib import Path
from unittest.mock import patch, MagicMock
import subprocess

import click
import pytest

from ralphy.agents import (
    assemble_prompt,
    check_completion,
    check_kiro_cli_available,
    load_system_prompt,
    run_loop,
    spawn_worker,
    wait_for_worker,
)
from ralphy.config import RalphyConfig, KiroCliConfig
from ralphy.session import Session, SessionEntry, load_index, save_index


# ---------------------------------------------------------------------------
# load_system_prompt
# ---------------------------------------------------------------------------


class TestLoadSystemPrompt:
    """Verify bundled prompt loading."""

    def test_loads_rules_prompt(self) -> None:
        content = load_system_prompt("rules.md")
        assert "tasks.md" in content

    def test_raises_on_missing_prompt(self) -> None:
        with pytest.raises(FileNotFoundError, match="System prompt not found"):
            load_system_prompt("nonexistent.md")


# ---------------------------------------------------------------------------
# assemble_prompt
# ---------------------------------------------------------------------------


class TestAssemblePrompt:
    """Verify prompt assembly includes all components."""

    def test_contains_all_content(self) -> None:
        result = assemble_prompt(
            system_prompt="SYS",
            prompt_md="PROMPT_CONTENT",
            tasks_md="TASKS_CONTENT",
            context_md="CTX_CONTENT",
        )
        assert "SYS" in result
        assert "PROMPT_CONTENT" in result
        assert "TASKS_CONTENT" in result
        assert "CTX_CONTENT" in result

    def test_section_order(self) -> None:
        result = assemble_prompt("SYS_RULES", "MY_PROMPT", "MY_TASKS", "MY_CONTEXT")
        idx_ctx = result.index("MY_CONTEXT")
        idx_prompt = result.index("MY_PROMPT")
        idx_tasks = result.index("MY_TASKS")
        idx_rules = result.index("SYS_RULES")
        assert idx_ctx < idx_prompt < idx_tasks < idx_rules

    def test_empty_components(self) -> None:
        result = assemble_prompt("", "", "", "")
        assert "Context" in result
        assert "Tasks" in result
        assert "Memory" in result

    def test_multiline_content_preserved(self) -> None:
        multi = "line1\nline2\nline3"
        result = assemble_prompt(multi, "", "", "")
        assert "line1\nline2\nline3" in result

    def test_includes_file_paths(self) -> None:
        result = assemble_prompt(
            "SYS",
            "P",
            "T",
            "C",
            prompt_path="/path/to/prompt.md",
            tasks_path="/path/to/tasks.md",
        )
        assert "/path/to/prompt.md" in result
        assert "/path/to/tasks.md" in result
        assert "do NOT modify this file" in result
        assert "update status in this file" in result


# ---------------------------------------------------------------------------
# check_kiro_cli_available
# ---------------------------------------------------------------------------


class TestCheckKiroCliAvailable:

    @patch("ralphy.agents.shutil.which", return_value=None)
    def test_raises_when_missing(self, _mock: MagicMock) -> None:
        with pytest.raises(click.ClickException, match="kiro-cli is not found"):
            check_kiro_cli_available()

    @patch("ralphy.agents.shutil.which", return_value="/usr/bin/kiro-cli")
    def test_no_error_when_present(self, _mock: MagicMock) -> None:
        check_kiro_cli_available()


# ---------------------------------------------------------------------------
# check_completion
# ---------------------------------------------------------------------------


class TestCheckCompletion:
    """Verify completion detection in tasks.md."""

    def test_signal_present(self, tmp_path: Path) -> None:
        tasks = tmp_path / "tasks.md"
        tasks.write_text(
            "## Status\n- [x] Task 1\n<promise>COMPLETE</promise>\n",
            encoding="utf-8",
        )
        assert check_completion(tasks, "<promise>COMPLETE</promise>") is True

    def test_signal_absent_unchecked_tasks(self, tmp_path: Path) -> None:
        tasks = tmp_path / "tasks.md"
        tasks.write_text("## Status\n- [ ] Task 1\n", encoding="utf-8")
        assert check_completion(tasks, "<promise>COMPLETE</promise>") is False

    def test_missing_file_returns_false(self, tmp_path: Path) -> None:
        assert (
            check_completion(tmp_path / "nope.md", "<promise>COMPLETE</promise>")
            is False
        )

    def test_custom_signal(self, tmp_path: Path) -> None:
        tasks = tmp_path / "tasks.md"
        tasks.write_text("DONE_CUSTOM_SIGNAL", encoding="utf-8")
        assert check_completion(tasks, "DONE_CUSTOM_SIGNAL") is True

    def test_partial_signal_no_match(self, tmp_path: Path) -> None:
        tasks = tmp_path / "tasks.md"
        tasks.write_text(
            "## Status\n- [ ] Task 1\n<promise>COMPLE</promise>", encoding="utf-8"
        )
        assert check_completion(tasks, "<promise>COMPLETE</promise>") is False

    def test_empty_file(self, tmp_path: Path) -> None:
        tasks = tmp_path / "tasks.md"
        tasks.write_text("", encoding="utf-8")
        assert check_completion(tasks, "<promise>COMPLETE</promise>") is False

    def test_signal_embedded_in_text(self, tmp_path: Path) -> None:
        tasks = tmp_path / "tasks.md"
        tasks.write_text(
            "Some text before <promise>COMPLETE</promise> and after",
            encoding="utf-8",
        )
        assert check_completion(tasks, "<promise>COMPLETE</promise>") is True

    def test_all_checkboxes_checked_no_signal(self, tmp_path: Path) -> None:
        """Complete when all tasks checked even without explicit signal."""
        tasks = tmp_path / "tasks.md"
        tasks.write_text(
            "## Status\n- [x] Task 1\n- [x] Task 2\n- [x] Task 3\n",
            encoding="utf-8",
        )
        assert check_completion(tasks, "<promise>COMPLETE</promise>") is True

    def test_some_unchecked_not_complete(self, tmp_path: Path) -> None:
        tasks = tmp_path / "tasks.md"
        tasks.write_text(
            "## Status\n- [x] Task 1\n- [ ] Task 2\n- [x] Task 3\n",
            encoding="utf-8",
        )
        assert check_completion(tasks, "<promise>COMPLETE</promise>") is False

    def test_no_status_section_not_complete(self, tmp_path: Path) -> None:
        tasks = tmp_path / "tasks.md"
        tasks.write_text("## Tasks\n1. Do something\n", encoding="utf-8")
        assert check_completion(tasks, "<promise>COMPLETE</promise>") is False

    def test_uppercase_X_counts_as_checked(self, tmp_path: Path) -> None:
        tasks = tmp_path / "tasks.md"
        tasks.write_text(
            "## Status\n- [X] Task 1\n- [x] Task 2\n",
            encoding="utf-8",
        )
        assert check_completion(tasks, "<promise>COMPLETE</promise>") is True


# ---------------------------------------------------------------------------
# run_loop
# ---------------------------------------------------------------------------


def _make_session(root: Path, name: str = "test_sess") -> Session:
    """Helper to create a minimal session on disk."""
    sessions_dir = root / ".ralphy" / "sessions"
    sessions_dir.mkdir(parents=True, exist_ok=True)
    sd = sessions_dir / f"session_{name}"
    sd.mkdir(exist_ok=True)

    prompt = sd / "prompt.md"
    tasks = sd / "tasks.md"
    context = sd / "_context.md"
    prompt.write_text("my prompt", encoding="utf-8")
    tasks.write_text("## Tasks\n- [ ] Task 1\n", encoding="utf-8")
    context.write_text("", encoding="utf-8")

    # Seed index with a valid entry
    index_path = sessions_dir / "index.yaml"
    save_index(
        index_path,
        {
            name: SessionEntry(
                status="running", branch=f"ralphy/{name}", iteration_count=0
            )
        },
    )

    return Session(
        name=name,
        session_dir=sd,
        plan_path=prompt,
        tasks_path=tasks,
        context_path=context,
        resume=False,
        entry=SessionEntry(
            status="running", branch=f"ralphy/{name}", iteration_count=0
        ),
    )


def _fake_popen(*args, **kwargs):
    """Return a mock Popen whose stdout yields no lines."""
    mock_proc = MagicMock()
    mock_proc.stdout = iter([])
    mock_proc.wait.return_value = 0
    return mock_proc


class TestRunLoop:
    """Verify the main agent loop logic."""

    @patch("ralphy.agents.spawn_worker", side_effect=_fake_popen)
    @patch("ralphy.agents.wait_for_worker", return_value="")
    def test_pauses_at_max_iterations(
        self, _wait: MagicMock, _spawn: MagicMock, tmp_path: Path
    ) -> None:
        session = _make_session(tmp_path)
        config = RalphyConfig(max_iterations=3)

        result = run_loop(session, config, tmp_path)

        assert result == "paused"
        index = load_index(tmp_path / ".ralphy" / "sessions" / "index.yaml")
        assert index[session.name].iteration_count == 3
        assert index[session.name].status == "paused"

    @patch("ralphy.agents.spawn_worker", side_effect=_fake_popen)
    @patch("ralphy.agents.wait_for_worker", return_value="")
    def test_completes_on_signal(
        self, _wait: MagicMock, _spawn: MagicMock, tmp_path: Path
    ) -> None:
        session = _make_session(tmp_path)
        config = RalphyConfig(max_iterations=10)

        # After the first iteration, inject the completion signal
        original_wait = _wait.side_effect

        def inject_signal(*a, **kw):
            session.tasks_path.write_text(
                "## Status\n- [x] Task 1\n<promise>COMPLETE</promise>\n",
                encoding="utf-8",
            )
            return ""

        _wait.side_effect = inject_signal

        result = run_loop(session, config, tmp_path)

        assert result == "completed"
        index = load_index(tmp_path / ".ralphy" / "sessions" / "index.yaml")
        assert index[session.name].status == "completed"
        assert index[session.name].iteration_count == 1

    @patch("ralphy.agents.spawn_worker", side_effect=_fake_popen)
    @patch("ralphy.agents.wait_for_worker", return_value="")
    def test_iteration_count_increments(
        self, _wait: MagicMock, _spawn: MagicMock, tmp_path: Path
    ) -> None:
        session = _make_session(tmp_path)
        config = RalphyConfig(max_iterations=5)

        run_loop(session, config, tmp_path)

        index = load_index(tmp_path / ".ralphy" / "sessions" / "index.yaml")
        assert index[session.name].iteration_count == 5

    @patch("ralphy.agents.spawn_worker", side_effect=_fake_popen)
    @patch("ralphy.agents.wait_for_worker", return_value="")
    def test_resumes_from_existing_count(
        self, _wait: MagicMock, _spawn: MagicMock, tmp_path: Path
    ) -> None:
        session = _make_session(tmp_path)
        # Simulate a resumed session that already ran 7 iterations
        session.entry = SessionEntry(
            status="paused", branch="ralphy/test_sess", iteration_count=7
        )
        session.resume = True
        config = RalphyConfig(max_iterations=3)

        run_loop(session, config, tmp_path)

        index = load_index(tmp_path / ".ralphy" / "sessions" / "index.yaml")
        # 7 existing + 3 new = 10
        assert index[session.name].iteration_count == 10

    @patch("ralphy.agents.spawn_worker", side_effect=_fake_popen)
    @patch("ralphy.agents.wait_for_worker", return_value="")
    def test_reads_prompt_each_iteration(
        self, _wait: MagicMock, mock_spawn: MagicMock, tmp_path: Path
    ) -> None:
        session = _make_session(tmp_path)
        config = RalphyConfig(max_iterations=2)

        run_loop(session, config, tmp_path)

        # spawn_worker called twice (once per iteration)
        assert mock_spawn.call_count == 2
