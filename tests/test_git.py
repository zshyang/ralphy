"""Tests for ralphy.git — git branch management."""

from pathlib import Path
from unittest.mock import patch, MagicMock
import subprocess

import click
import pytest

from ralphy.git import check_git_available, create_branch, checkout_branch


class TestCheckGitAvailable:
    """Verify check_git_available raises when git is missing."""

    @patch("ralphy.git.shutil.which", return_value=None)
    def test_raises_when_git_missing(self, _mock: MagicMock) -> None:
        with pytest.raises(click.ClickException, match="git is not found"):
            check_git_available()

    @patch("ralphy.git.shutil.which", return_value="/usr/bin/git")
    def test_no_error_when_git_present(self, _mock: MagicMock) -> None:
        check_git_available()  # should not raise


class TestCreateBranch:
    """Verify create_branch delegates to git and handles errors."""

    @patch("ralphy.git.subprocess.run")
    def test_calls_git_checkout_b(self, mock_run: MagicMock, tmp_path: Path) -> None:
        create_branch("ralphy/my_session", tmp_path)
        mock_run.assert_called_once_with(
            ["git", "checkout", "-b", "ralphy/my_session", "main"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=True,
        )

    @patch("ralphy.git.subprocess.run")
    def test_raises_on_branch_already_exists(
        self, mock_run: MagicMock, tmp_path: Path
    ) -> None:
        mock_run.side_effect = subprocess.CalledProcessError(
            128, "git", stderr="fatal: A branch named 'ralphy/x' already exists."
        )
        with pytest.raises(click.ClickException, match="already exists"):
            create_branch("ralphy/x", tmp_path)

    @patch("ralphy.git.subprocess.run")
    def test_raises_on_not_a_git_repo(
        self, mock_run: MagicMock, tmp_path: Path
    ) -> None:
        mock_run.side_effect = subprocess.CalledProcessError(
            128, "git", stderr="fatal: not a git repository"
        )
        with pytest.raises(click.ClickException, match="not a git repository"):
            create_branch("ralphy/x", tmp_path)

    @patch("ralphy.git.subprocess.run")
    def test_raises_generic_error(self, mock_run: MagicMock, tmp_path: Path) -> None:
        mock_run.side_effect = subprocess.CalledProcessError(
            1, "git", stderr="some other error"
        )
        with pytest.raises(click.ClickException, match="Failed to create branch"):
            create_branch("ralphy/x", tmp_path)


class TestCheckoutBranch:
    """Verify checkout_branch delegates to git and handles errors."""

    @patch("ralphy.git.subprocess.run")
    def test_calls_git_checkout(self, mock_run: MagicMock, tmp_path: Path) -> None:
        checkout_branch("ralphy/my_session", tmp_path)
        mock_run.assert_called_once_with(
            ["git", "checkout", "ralphy/my_session"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=True,
        )

    @patch("ralphy.git.subprocess.run")
    def test_raises_on_not_a_git_repo(
        self, mock_run: MagicMock, tmp_path: Path
    ) -> None:
        mock_run.side_effect = subprocess.CalledProcessError(
            128, "git", stderr="fatal: not a git repository"
        )
        with pytest.raises(click.ClickException, match="not a git repository"):
            checkout_branch("ralphy/x", tmp_path)

    @patch("ralphy.git.subprocess.run")
    def test_raises_generic_checkout_error(
        self, mock_run: MagicMock, tmp_path: Path
    ) -> None:
        mock_run.side_effect = subprocess.CalledProcessError(
            1, "git", stderr="error: pathspec 'ralphy/x' did not match"
        )
        with pytest.raises(click.ClickException, match="Failed to checkout branch"):
            checkout_branch("ralphy/x", tmp_path)
