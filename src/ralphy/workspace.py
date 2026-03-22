"""Workspace discovery — find .ralphy/ root by walking up from cwd."""

from __future__ import annotations

from pathlib import Path


def find_workspace_root(start: Path | None = None) -> Path | None:
    """Walk up from *start* (default: cwd) looking for a `.ralphy/` directory.

    Returns the directory that **contains** `.ralphy/`, or ``None`` if the
    filesystem root is reached without finding one.
    """
    current = (start or Path.cwd()).resolve()

    while True:
        if (current / ".ralphy").is_dir():
            return current
        parent = current.parent
        if parent == current:
            # Reached filesystem root
            return None
        current = parent


def init_workspace(root: Path) -> Path:
    """Create the default `.ralphy/` workspace structure at *root*.

    Creates:
        - ``<root>/.ralphy/``
        - ``<root>/.ralphy/sessions/``
        - ``<root>/.ralphy/sessions/index.yaml`` (empty file)

    Returns the *root* path for convenience.
    """
    ralph_dir = root / ".ralphy"
    ralph_dir.mkdir(parents=True, exist_ok=True)

    sessions_dir = ralph_dir / "sessions"
    sessions_dir.mkdir(exist_ok=True)

    index_path = sessions_dir / "index.yaml"
    if not index_path.exists():
        index_path.write_text("", encoding="utf-8")

    # Create skills directory for the configured backend
    # Default to .claude/ (claude backend is default)
    skills_dir = root / ".claude" / "skills"
    skills_dir.mkdir(parents=True, exist_ok=True)

    return root
