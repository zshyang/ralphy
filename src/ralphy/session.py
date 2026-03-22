"""Session resolution and lifecycle management."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml


@dataclass
class SessionEntry:
    """A single session record in index.yaml."""

    status: str = "paused"
    created_at: str = ""
    last_run_at: str = ""
    iteration_count: int = 0
    branch: str = ""
    base_branch: str = ""
    summary_count: int = 0


def _entry_from_dict(data: dict[str, Any]) -> SessionEntry:
    """Build a SessionEntry from a raw dict, ignoring unknown keys."""
    known = {f.name for f in SessionEntry.__dataclass_fields__.values()}
    filtered = {k: v for k, v in data.items() if k in known}
    return SessionEntry(**filtered)


def load_index(path: Path) -> dict[str, SessionEntry]:
    """Load the session index from a YAML file.

    Args:
        path: Path to index.yaml.

    Returns:
        Dict mapping session name → SessionEntry.
        Returns empty dict if the file is missing or empty.
    """
    if not path.is_file():
        return {}

    raw = path.read_text(encoding="utf-8")
    data = yaml.safe_load(raw)

    if not data or "sessions" not in data:
        return {}

    sessions_raw: dict[str, Any] = data["sessions"]
    if not isinstance(sessions_raw, dict):
        return {}

    return {
        name: _entry_from_dict(vals)
        for name, vals in sessions_raw.items()
        if isinstance(vals, dict)
    }


def save_index(path: Path, sessions: dict[str, SessionEntry]) -> None:
    """Write the session index to a YAML file.

    Args:
        path: Path to index.yaml.
        sessions: Dict mapping session name → SessionEntry.

    Raises:
        ValueError: If duplicate session names are detected (dict keys are
            inherently unique, but this guards against programmatic misuse
            where the same name could be inserted twice via mutation).
    """
    # Validate uniqueness of branch names across sessions
    branches: list[str] = []
    for name, entry in sessions.items():
        if entry.branch in branches:
            raise ValueError(
                f"Duplicate branch '{entry.branch}' — each session must have a unique branch"
            )
        if entry.branch:
            branches.append(entry.branch)

    payload: dict[str, Any] = {
        "sessions": {name: asdict(entry) for name, entry in sessions.items()}
    }

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.dump(payload, default_flow_style=False, sort_keys=False), encoding="utf-8"
    )


@dataclass
class SessionResult:
    """Outcome of resolve_session() — tells the caller what to do next."""

    action: str  # "created" | "unfilled" | "ready"
    message: str = ""


@dataclass
class Session:
    """Resolved session ready for the agent loop (or resume)."""

    name: str
    session_dir: Path
    plan_path: Path  # prompt.md
    tasks_path: Path  # tasks.md
    context_path: Path  # context.md
    resume: bool = False
    entry: SessionEntry | None = None


def rebuild_index(workspace_root: Path) -> dict[str, SessionEntry]:
    """Rebuild the session index by scanning session directories on disk.

    Scans ``.ralphy/sessions/`` for directories matching ``session_*`` and
    creates an :class:`SessionEntry` with ``status="paused"`` for each one.

    This is used to recover from a corrupted or missing ``index.yaml``.

    Args:
        workspace_root: Project root containing ``.ralphy/``.

    Returns:
        Dict mapping session name → SessionEntry for every discovered session.
    """
    sessions_dir = workspace_root / ".ralphy" / "sessions"
    if not sessions_dir.is_dir():
        return {}

    index: dict[str, SessionEntry] = {}
    for entry_path in sorted(sessions_dir.iterdir()):
        if entry_path.is_dir() and entry_path.name.startswith("session_"):
            session_name = entry_path.name[len("session_") :]
            if session_name:
                index[session_name] = SessionEntry(
                    status="paused",
                    branch=f"ralphy/{session_name}",
                )
    return index


class SessionAlreadyRunningError(Exception):
    """Raised when a session with status 'running' is resolved."""


def resolve_session(
    session_name: str,
    workspace_root: Path,
) -> Session | SessionResult:
    """Resolve a session by name, following the full session resolution flow.

    1. If the session directory does not exist → create it with empty files,
       return ``SessionResult(action="created")``.
    2. If ``prompt.md`` or ``tasks.md`` is empty (zero bytes) →
       return ``SessionResult(action="unfilled")``.
    3. Load ``index.yaml``:
       - status ``running`` → raise ``SessionAlreadyRunningError``
       - status ``paused`` or ``completed`` → return ``Session(resume=True)``
       - not in index → return ``Session(resume=False)``

    Args:
        session_name: The human-readable session name (no ``session_`` prefix).
        workspace_root: Path to the project root containing ``.ralphy/``.

    Returns:
        A ``Session`` (ready to run/resume) or a ``SessionResult`` (caller
        should print the message and exit).

    Raises:
        SessionAlreadyRunningError: If the session is already running.
    """
    sessions_dir = workspace_root / ".ralphy" / "sessions"
    sessions_dir.mkdir(parents=True, exist_ok=True)

    # Ensure index.yaml always exists
    index_path = sessions_dir / "index.yaml"
    if not index_path.exists():
        index_path.write_text("", encoding="utf-8")

    # Ensure skills directory exists for skill extraction
    # Default to .claude/ (claude backend is default); actual dir
    # is created by the agent loop based on configured backend
    skills_dir = workspace_root / ".claude" / "skills"
    skills_dir.mkdir(parents=True, exist_ok=True)

    session_dir = sessions_dir / f"session_{session_name}"

    prompt_path = session_dir / "prompt.md"
    tasks_path = session_dir / "tasks.md"
    context_path = session_dir / "_context.md"

    # --- Step 1: scaffold if missing ---
    if not session_dir.is_dir():
        session_dir.mkdir(parents=True, exist_ok=True)
        prompt_path.write_text("", encoding="utf-8")
        tasks_path.write_text("", encoding="utf-8")
        context_path.write_text("", encoding="utf-8")
        return SessionResult(
            action="created",
            message=("Session created. Edit prompt.md and tasks.md, then run again."),
        )

    # --- Step 2: check for unfilled files ---
    if prompt_path.stat().st_size == 0 or tasks_path.stat().st_size == 0:
        return SessionResult(
            action="unfilled",
            message="Fill in prompt.md and tasks.md first, then run again.",
        )

    # --- Step 3: consult index.yaml ---
    index_path = sessions_dir / "index.yaml"
    index = load_index(index_path)

    if session_name in index:
        entry = index[session_name]
        if entry.status == "running":
            raise SessionAlreadyRunningError(
                f"Session '{session_name}' is already running."
            )
        # paused or completed → resume
        return Session(
            name=session_name,
            session_dir=session_dir,
            plan_path=prompt_path,
            tasks_path=tasks_path,
            context_path=context_path,
            resume=True,
            entry=entry,
        )

    # Not in index → new session (caller will register)
    return Session(
        name=session_name,
        session_dir=session_dir,
        plan_path=prompt_path,
        tasks_path=tasks_path,
        context_path=context_path,
        resume=False,
        entry=None,
    )
