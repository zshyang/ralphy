"""Comprehensive tests for new design features:
1. Agent backend abstraction (claude default, kiro-cli alternative)
2. Base branch support (--start-from)
3. Archive directory restructure (history/ + iterations/)
"""

from pathlib import Path
from unittest.mock import patch, MagicMock
import subprocess

import click
import pytest
import yaml

from ralphy.config import RalphyConfig, load_config
from ralphy.session import SessionEntry, Session, load_index, save_index


# ============================================================================
# Feature 1: Agent Backend Abstraction
# ============================================================================


class TestAgentBackendConfig:
    """Test agent_backend config loading and defaults."""

    def test_default_backend_is_claude(self, tmp_path: Path) -> None:
        """Config defaults to claude backend."""
        ralph_dir = tmp_path / ".ralphy"
        ralph_dir.mkdir()
        cfg = load_config(tmp_path)
        assert cfg.agent_backend.name == "claude"

    def test_default_claude_flags(self, tmp_path: Path) -> None:
        """Claude flags default to -p --dangerously-skip-permissions."""
        ralph_dir = tmp_path / ".ralphy"
        ralph_dir.mkdir()
        cfg = load_config(tmp_path)
        assert cfg.agent_backend.claude.flags == "-p --dangerously-skip-permissions"

    def test_default_kiro_flags(self, tmp_path: Path) -> None:
        """Kiro-cli flags default to --trust-all-tools --no-interactive."""
        ralph_dir = tmp_path / ".ralphy"
        ralph_dir.mkdir()
        cfg = load_config(tmp_path)
        assert cfg.agent_backend.kiro_cli.flags == "--trust-all-tools --no-interactive"

    def test_config_file_selects_kiro(self, tmp_path: Path) -> None:
        """Config file can select kiro-cli backend."""
        ralph_dir = tmp_path / ".ralphy"
        ralph_dir.mkdir()
        data = {"agent_backend": {"name": "kiro-cli"}}
        (ralph_dir / "config.yaml").write_text(yaml.dump(data))
        cfg = load_config(tmp_path)
        assert cfg.agent_backend.name == "kiro-cli"

    def test_config_file_custom_claude_flags(self, tmp_path: Path) -> None:
        """Config file can override claude flags."""
        ralph_dir = tmp_path / ".ralphy"
        ralph_dir.mkdir()
        data = {"agent_backend": {"claude": {"flags": "-p --custom-flag"}}}
        (ralph_dir / "config.yaml").write_text(yaml.dump(data))
        cfg = load_config(tmp_path)
        assert cfg.agent_backend.claude.flags == "-p --custom-flag"

    def test_partial_backend_config_preserves_defaults(self, tmp_path: Path) -> None:
        """Partial agent_backend config preserves other defaults."""
        ralph_dir = tmp_path / ".ralphy"
        ralph_dir.mkdir()
        data = {"agent_backend": {"name": "kiro-cli"}}
        (ralph_dir / "config.yaml").write_text(yaml.dump(data))
        cfg = load_config(tmp_path)
        # kiro flags should still have defaults
        assert cfg.agent_backend.kiro_cli.flags == "--trust-all-tools --no-interactive"
        # claude flags should still have defaults
        assert cfg.agent_backend.claude.flags == "-p --dangerously-skip-permissions"


class TestAgentBackendAbstraction:
    """Test the AgentBackend abstraction for command construction."""

    def test_claude_backend_command(self) -> None:
        """Claude backend produces correct command."""
        from ralphy.backend import get_backend
        backend = get_backend("claude", "-p --dangerously-skip-permissions")
        cmd = backend.build_command()
        assert cmd[0] == "claude"
        assert "-p" in cmd
        assert "--dangerously-skip-permissions" in cmd

    def test_kiro_backend_command(self) -> None:
        """Kiro-cli backend produces correct command."""
        from ralphy.backend import get_backend
        backend = get_backend("kiro-cli", "--trust-all-tools --no-interactive")
        cmd = backend.build_command()
        assert cmd[0] == "kiro-cli"
        assert "chat" in cmd
        assert "--trust-all-tools" in cmd

    def test_unknown_backend_raises(self) -> None:
        """Unknown backend name raises ValueError."""
        from ralphy.backend import get_backend
        with pytest.raises(ValueError, match="Unknown agent backend"):
            get_backend("unknown-tool", "")

    @patch("ralphy.backend.shutil.which", return_value=None)
    def test_claude_not_on_path(self, _mock: MagicMock) -> None:
        """Raises when claude is not on PATH."""
        from ralphy.backend import get_backend
        backend = get_backend("claude", "-p")
        with pytest.raises(click.ClickException, match="claude"):
            backend.check_available()

    @patch("ralphy.backend.shutil.which", return_value="/usr/bin/claude")
    def test_claude_on_path(self, _mock: MagicMock) -> None:
        """No error when claude is on PATH."""
        from ralphy.backend import get_backend
        backend = get_backend("claude", "-p")
        backend.check_available()  # should not raise

    @patch("ralphy.backend.shutil.which", return_value=None)
    def test_kiro_not_on_path(self, _mock: MagicMock) -> None:
        """Raises when kiro-cli is not on PATH."""
        from ralphy.backend import get_backend
        backend = get_backend("kiro-cli", "")
        with pytest.raises(click.ClickException, match="kiro-cli"):
            backend.check_available()

    def test_backend_from_config(self, tmp_path: Path) -> None:
        """get_backend_from_config returns correct backend based on config."""
        from ralphy.backend import get_backend_from_config
        cfg = RalphyConfig()  # defaults to claude
        backend = get_backend_from_config(cfg)
        cmd = backend.build_command()
        assert cmd[0] == "claude"


# ============================================================================
# Feature 2: Base Branch Support (--start-from)
# ============================================================================


class TestBaseBranchConfig:
    """Test base_branch config loading and defaults."""

    def test_default_base_branch_is_main(self, tmp_path: Path) -> None:
        """Config defaults to main base branch."""
        ralph_dir = tmp_path / ".ralphy"
        ralph_dir.mkdir()
        cfg = load_config(tmp_path)
        assert cfg.base_branch == "main"

    def test_config_file_overrides_base_branch(self, tmp_path: Path) -> None:
        """Config file can override base_branch."""
        ralph_dir = tmp_path / ".ralphy"
        ralph_dir.mkdir()
        data = {"base_branch": "develop"}
        (ralph_dir / "config.yaml").write_text(yaml.dump(data))
        cfg = load_config(tmp_path)
        assert cfg.base_branch == "develop"


class TestBaseBranchGit:
    """Test git branch creation from a base branch."""

    @patch("ralphy.git.subprocess.run")
    def test_create_branch_from_default_main(
        self, mock_run: MagicMock, tmp_path: Path
    ) -> None:
        """Branch is created from main by default."""
        from ralphy.git import create_branch
        create_branch("ralphy/my_session", tmp_path, base_branch="main")
        mock_run.assert_called_once_with(
            ["git", "checkout", "-b", "ralphy/my_session", "main"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=True,
        )

    @patch("ralphy.git.subprocess.run")
    def test_create_branch_from_custom_base(
        self, mock_run: MagicMock, tmp_path: Path
    ) -> None:
        """Branch is created from custom base via --start-from."""
        from ralphy.git import create_branch
        create_branch("ralphy/feature_x", tmp_path, base_branch="develop")
        mock_run.assert_called_once_with(
            ["git", "checkout", "-b", "ralphy/feature_x", "develop"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=True,
        )

    @patch("ralphy.git.subprocess.run")
    def test_create_branch_without_base_uses_main(
        self, mock_run: MagicMock, tmp_path: Path
    ) -> None:
        """Without base_branch param, defaults to main."""
        from ralphy.git import create_branch
        create_branch("ralphy/test", tmp_path)
        call_args = mock_run.call_args[0][0]
        assert call_args == ["git", "checkout", "-b", "ralphy/test", "main"]


class TestBaseBranchIndex:
    """Test base_branch recording in index.yaml."""

    def test_session_entry_has_base_branch(self) -> None:
        """SessionEntry includes base_branch field."""
        entry = SessionEntry(base_branch="develop")
        assert entry.base_branch == "develop"

    def test_session_entry_default_base_branch_empty(self) -> None:
        """SessionEntry defaults base_branch to empty string."""
        entry = SessionEntry()
        assert entry.base_branch == ""

    def test_base_branch_roundtrip(self, tmp_path: Path) -> None:
        """base_branch is preserved through save/load cycle."""
        index_path = tmp_path / "index.yaml"
        sessions = {
            "s1": SessionEntry(
                status="running",
                branch="ralphy/s1",
                base_branch="develop",
            )
        }
        save_index(index_path, sessions)
        loaded = load_index(index_path)
        assert loaded["s1"].base_branch == "develop"

    def test_start_from_ignored_on_resume(self, tmp_path: Path) -> None:
        """--start-from has no effect when resuming (session already has branch)."""
        # Setup a filled session in paused state
        sessions_dir = tmp_path / ".ralphy" / "sessions"
        sessions_dir.mkdir(parents=True)
        sd = sessions_dir / "session_existing"
        sd.mkdir()
        (sd / "prompt.md").write_text("prompt", encoding="utf-8")
        (sd / "tasks.md").write_text("tasks", encoding="utf-8")
        (sd / "_context.md").write_text("", encoding="utf-8")

        index_path = sessions_dir / "index.yaml"
        save_index(index_path, {
            "existing": SessionEntry(
                status="paused",
                branch="ralphy/existing",
                base_branch="main",
                iteration_count=5,
            )
        })

        from ralphy.session import resolve_session
        result = resolve_session("existing", tmp_path)
        assert isinstance(result, Session)
        assert result.resume is True
        # The base_branch stays "main" regardless of any --start-from
        assert result.entry.base_branch == "main"


# ============================================================================
# Feature 3: Archive Directory Restructure
# ============================================================================


class TestArchiveHistorySubfolder:
    """Test that context archives go to archive/history/."""

    @patch("ralphy.summarizer.subprocess.run")
    def test_summarizer_archives_to_history_subfolder(
        self, mock_run: MagicMock, tmp_path: Path
    ) -> None:
        """run_summarizer puts archive in archive/history/."""
        from ralphy.summarizer import run_summarizer

        # Setup session
        session_dir = tmp_path / "session"
        session_dir.mkdir()
        context_path = session_dir / "_context.md"
        content = "line\n" * 200
        context_path.write_text(content, encoding="utf-8")

        session = Session(
            name="test",
            session_dir=session_dir,
            plan_path=session_dir / "prompt.md",
            tasks_path=session_dir / "tasks.md",
            context_path=context_path,
        )
        (session_dir / "prompt.md").write_text("p", encoding="utf-8")
        (session_dir / "tasks.md").write_text("t", encoding="utf-8")

        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="Summary of context.",
        )

        cfg = RalphyConfig()
        result = run_summarizer(session, cfg, tmp_path)

        assert result is True
        history_dir = session_dir / "archive" / "history"
        assert history_dir.is_dir()
        history_files = list(history_dir.glob("history_*.md"))
        assert len(history_files) == 1
        # Verify full content was archived
        archived = history_files[0].read_text(encoding="utf-8")
        assert archived == content


class TestPerIterationArchiving:
    """Test per-iteration output and summary archiving."""

    def test_iteration_output_saved(self, tmp_path: Path) -> None:
        """After an iteration, output is saved to archive/iterations/."""
        from ralphy.iteration_archive import save_iteration_output

        session_dir = tmp_path / "session"
        session_dir.mkdir()
        context_path = session_dir / "_context.md"
        # Simulate: 10 lines existed before, 5 new lines added
        all_lines = [f"old line {i}\n" for i in range(10)]
        all_lines += [f"new line {i}\n" for i in range(5)]
        context_path.write_text("".join(all_lines), encoding="utf-8")

        save_iteration_output(session_dir, context_path, iteration_num=1, start_offset=10)

        output_file = session_dir / "archive" / "iterations" / "iteration_001_output.md"
        assert output_file.is_file()
        content = output_file.read_text(encoding="utf-8")
        assert "new line 0" in content
        assert "new line 4" in content
        assert "old line" not in content

    def test_iteration_output_first_iteration(self, tmp_path: Path) -> None:
        """First iteration (offset=0) captures all lines."""
        from ralphy.iteration_archive import save_iteration_output

        session_dir = tmp_path / "session"
        session_dir.mkdir()
        context_path = session_dir / "_context.md"
        context_path.write_text("line1\nline2\nline3\n", encoding="utf-8")

        save_iteration_output(session_dir, context_path, iteration_num=1, start_offset=0)

        output_file = session_dir / "archive" / "iterations" / "iteration_001_output.md"
        content = output_file.read_text(encoding="utf-8")
        assert "line1" in content
        assert "line3" in content

    def test_iteration_output_empty_when_no_new_lines(self, tmp_path: Path) -> None:
        """If no new lines were added, output file is empty."""
        from ralphy.iteration_archive import save_iteration_output

        session_dir = tmp_path / "session"
        session_dir.mkdir()
        context_path = session_dir / "_context.md"
        context_path.write_text("old line\n", encoding="utf-8")

        save_iteration_output(session_dir, context_path, iteration_num=3, start_offset=1)

        output_file = session_dir / "archive" / "iterations" / "iteration_003_output.md"
        assert output_file.is_file()
        assert output_file.read_text(encoding="utf-8") == ""

    def test_iteration_output_creates_dirs(self, tmp_path: Path) -> None:
        """archive/iterations/ is auto-created."""
        from ralphy.iteration_archive import save_iteration_output

        session_dir = tmp_path / "session"
        session_dir.mkdir()
        context_path = session_dir / "_context.md"
        context_path.write_text("line\n", encoding="utf-8")

        save_iteration_output(session_dir, context_path, iteration_num=1, start_offset=0)

        assert (session_dir / "archive" / "iterations").is_dir()

    def test_iteration_numbering(self, tmp_path: Path) -> None:
        """Iteration numbers are zero-padded to 3 digits."""
        from ralphy.iteration_archive import save_iteration_output

        session_dir = tmp_path / "session"
        session_dir.mkdir()
        context_path = session_dir / "_context.md"
        context_path.write_text("line\n", encoding="utf-8")

        save_iteration_output(session_dir, context_path, iteration_num=42, start_offset=0)

        output_file = session_dir / "archive" / "iterations" / "iteration_042_output.md"
        assert output_file.is_file()

    def test_multiple_iterations_dont_overwrite(self, tmp_path: Path) -> None:
        """Each iteration gets its own file."""
        from ralphy.iteration_archive import save_iteration_output

        session_dir = tmp_path / "session"
        session_dir.mkdir()
        context_path = session_dir / "_context.md"
        context_path.write_text("iter1 output\n", encoding="utf-8")

        save_iteration_output(session_dir, context_path, iteration_num=1, start_offset=0)

        context_path.write_text("iter1 output\niter2 output\n", encoding="utf-8")
        save_iteration_output(session_dir, context_path, iteration_num=2, start_offset=1)

        iter_dir = session_dir / "archive" / "iterations"
        assert (iter_dir / "iteration_001_output.md").is_file()
        assert (iter_dir / "iteration_002_output.md").is_file()
        assert "iter1" in (iter_dir / "iteration_001_output.md").read_text()
        assert "iter2" in (iter_dir / "iteration_002_output.md").read_text()


class TestIterationSummary:
    """Test per-iteration LLM summary generation."""

    @patch("ralphy.iteration_archive.subprocess.run")
    def test_iteration_summary_saved(
        self, mock_run: MagicMock, tmp_path: Path
    ) -> None:
        """LLM summary is saved to archive/iterations/."""
        from ralphy.iteration_archive import save_iteration_summary

        session_dir = tmp_path / "session"
        (session_dir / "archive" / "iterations").mkdir(parents=True)
        iteration_output = "Did some work on task 1.\nCompleted file X."

        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="Worked on task 1 and completed file X.",
        )

        from ralphy.backend import get_backend
        backend = get_backend("claude", "-p --dangerously-skip-permissions")

        result = save_iteration_summary(
            session_dir, iteration_num=1, iteration_output=iteration_output, backend=backend
        )

        assert result is True
        summary_file = session_dir / "archive" / "iterations" / "iteration_001_summary.md"
        assert summary_file.is_file()
        assert "task 1" in summary_file.read_text(encoding="utf-8").lower()

    @patch("ralphy.iteration_archive.subprocess.run")
    def test_iteration_summary_nonfatal_on_failure(
        self, mock_run: MagicMock, tmp_path: Path
    ) -> None:
        """Summary generation failure is non-fatal."""
        from ralphy.iteration_archive import save_iteration_summary

        session_dir = tmp_path / "session"
        (session_dir / "archive" / "iterations").mkdir(parents=True)

        mock_run.return_value = MagicMock(returncode=1, stdout="")

        from ralphy.backend import get_backend
        backend = get_backend("claude", "-p")

        result = save_iteration_summary(
            session_dir, iteration_num=1, iteration_output="some work", backend=backend
        )

        assert result is False
        # Summary file should NOT exist
        summary_file = session_dir / "archive" / "iterations" / "iteration_001_summary.md"
        assert not summary_file.exists()

    @patch("ralphy.iteration_archive.subprocess.run")
    def test_iteration_summary_nonfatal_on_timeout(
        self, mock_run: MagicMock, tmp_path: Path
    ) -> None:
        """Timeout during summary generation is non-fatal."""
        from ralphy.iteration_archive import save_iteration_summary

        session_dir = tmp_path / "session"
        (session_dir / "archive" / "iterations").mkdir(parents=True)

        mock_run.side_effect = subprocess.TimeoutExpired(cmd="claude", timeout=120)

        from ralphy.backend import get_backend
        backend = get_backend("claude", "-p")

        result = save_iteration_summary(
            session_dir, iteration_num=1, iteration_output="some work", backend=backend
        )

        assert result is False

    @patch("ralphy.iteration_archive.subprocess.run")
    def test_iteration_summary_empty_output_returns_false(
        self, mock_run: MagicMock, tmp_path: Path
    ) -> None:
        """Empty LLM output treated as failure."""
        from ralphy.iteration_archive import save_iteration_summary

        session_dir = tmp_path / "session"
        (session_dir / "archive" / "iterations").mkdir(parents=True)

        mock_run.return_value = MagicMock(returncode=0, stdout="   ")

        from ralphy.backend import get_backend
        backend = get_backend("claude", "-p")

        result = save_iteration_summary(
            session_dir, iteration_num=1, iteration_output="work", backend=backend
        )

        assert result is False


class TestContextLineOffset:
    """Test line counting for iteration offset tracking."""

    def test_count_lines_of_empty_file(self, tmp_path: Path) -> None:
        """Empty file has 0 lines."""
        from ralphy.iteration_archive import count_context_lines

        ctx = tmp_path / "_context.md"
        ctx.write_text("", encoding="utf-8")
        assert count_context_lines(ctx) == 0

    def test_count_lines_of_nonempty_file(self, tmp_path: Path) -> None:
        """Correctly counts lines."""
        from ralphy.iteration_archive import count_context_lines

        ctx = tmp_path / "_context.md"
        ctx.write_text("a\nb\nc\n", encoding="utf-8")
        assert count_context_lines(ctx) == 3

    def test_count_lines_of_missing_file(self, tmp_path: Path) -> None:
        """Missing file has 0 lines."""
        from ralphy.iteration_archive import count_context_lines

        assert count_context_lines(tmp_path / "nope.md") == 0

    def test_count_lines_no_trailing_newline(self, tmp_path: Path) -> None:
        """File without trailing newline still counts last line."""
        from ralphy.iteration_archive import count_context_lines

        ctx = tmp_path / "_context.md"
        ctx.write_text("a\nb\nc", encoding="utf-8")
        assert count_context_lines(ctx) == 3


class TestRunLoopIntegrationWithNewFeatures:
    """Integration tests verifying per-iteration archiving in the run loop."""

    def _make_session(self, root: Path, name: str = "test") -> Session:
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

        # Also create .claude/skills/ (default backend)
        (root / ".claude" / "skills").mkdir(parents=True, exist_ok=True)

        index_path = sessions_dir / "index.yaml"
        save_index(
            index_path,
            {name: SessionEntry(status="running", branch=f"ralphy/{name}", iteration_count=0)},
        )

        return Session(
            name=name,
            session_dir=sd,
            plan_path=prompt,
            tasks_path=tasks,
            context_path=context,
            resume=False,
            entry=SessionEntry(status="running", branch=f"ralphy/{name}", iteration_count=0),
        )

    @patch("ralphy.agents.spawn_worker")
    @patch("ralphy.agents.wait_for_worker")
    def test_run_loop_creates_iteration_output_files(
        self, mock_wait: MagicMock, mock_spawn: MagicMock, tmp_path: Path
    ) -> None:
        """Run loop creates iteration output files after each iteration."""
        from ralphy.agents import run_loop

        session = self._make_session(tmp_path)
        config = RalphyConfig(max_iterations=3)

        # Simulate worker appending lines to context
        call_count = [0]
        def fake_wait(proc, ctx_path):
            call_count[0] += 1
            with open(ctx_path, "a", encoding="utf-8") as f:
                f.write(f"iteration {call_count[0]} output line 1\n")
                f.write(f"iteration {call_count[0]} output line 2\n")
            return ""

        mock_spawn.return_value = MagicMock(stdout=iter([]), wait=MagicMock(return_value=0))
        mock_wait.side_effect = fake_wait

        run_loop(session, config, tmp_path)

        iter_dir = session.session_dir / "archive" / "iterations"
        assert iter_dir.is_dir()
        for i in range(1, 4):
            output_file = iter_dir / f"iteration_{i:03d}_output.md"
            assert output_file.is_file(), f"Missing iteration_{i:03d}_output.md"
            content = output_file.read_text(encoding="utf-8")
            assert f"iteration {i} output" in content
