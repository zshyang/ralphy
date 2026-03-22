"""Git branch management for Ralphy sessions."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import click


def check_git_available() -> None:
    """Raise :class:`click.ClickException` if ``git`` is not on PATH."""
    if shutil.which("git") is None:
        raise click.ClickException(
            "git is not found on PATH. Git is required for branch management."
        )


def create_branch(branch_name: str, cwd: Path, base_branch: str = "main") -> None:
    """Create and checkout a new git branch from a base branch.

    Args:
        branch_name: Name of the branch to create (e.g. ``ralphy/my_session``).
        cwd: Working directory — must be inside a git repository.
        base_branch: The branch to fork from (default: ``"main"``).

    Raises:
        click.ClickException: If the branch already exists or the directory
            is not a git repository.
    """
    try:
        subprocess.run(
            ["git", "checkout", "-b", branch_name, base_branch],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=True,
        )
    except subprocess.CalledProcessError as exc:
        stderr = exc.stderr.strip()
        if "already exists" in stderr:
            raise click.ClickException(
                f"Git branch '{branch_name}' already exists."
            ) from exc
        if "not a git repository" in stderr.lower():
            raise click.ClickException(f"'{cwd}' is not a git repository.") from exc
        raise click.ClickException(f"Failed to create branch: {stderr}") from exc


def checkout_branch(branch_name: str, cwd: Path) -> None:
    """Checkout an existing git branch.

    Args:
        branch_name: Name of the branch to checkout.
        cwd: Working directory — must be inside a git repository.

    Raises:
        click.ClickException: If the branch does not exist or the directory
            is not a git repository.
    """
    try:
        subprocess.run(
            ["git", "checkout", branch_name],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=True,
        )
    except subprocess.CalledProcessError as exc:
        stderr = exc.stderr.strip()
        if "not a git repository" in stderr.lower():
            raise click.ClickException(f"'{cwd}' is not a git repository.") from exc
        raise click.ClickException(
            f"Failed to checkout branch '{branch_name}': {stderr}"
        ) from exc
