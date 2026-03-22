"""Ralphy CLI — entry point for the ralphy command."""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import click

from ralphy.agents import run_loop
from ralphy.backend import get_backend_from_config
from ralphy.config import load_config
from ralphy.git import check_git_available, create_branch, checkout_branch
from ralphy.promote import run_promote
from ralphy.session import (
    Session,
    SessionAlreadyRunningError,
    SessionEntry,
    SessionResult,
    load_index,
    resolve_session,
    save_index,
)
from ralphy.signals import SignalHandler
from ralphy.workspace import find_workspace_root, init_workspace


def _complete_session_name(
    ctx: click.Context,
    param: click.Parameter,
    incomplete: str,
) -> list[click.shell_completion.CompletionItem]:
    """Shell completion for session names.

    Lists existing session directories under ``.ralphy/sessions/``,
    strips the ``session_`` prefix, and returns matching completions.
    """
    from click.shell_completion import CompletionItem

    workspace_root = find_workspace_root()
    if workspace_root is None:
        return []

    sessions_dir = workspace_root / ".ralphy" / "sessions"
    if not sessions_dir.is_dir():
        return []

    names: list[CompletionItem] = []
    for entry in sorted(sessions_dir.iterdir()):
        if entry.is_dir() and entry.name.startswith("session_"):
            name = entry.name[len("session_") :]
            if name and name.startswith(incomplete):
                names.append(CompletionItem(name))
    return names


@click.group()
def main():
    """Ralphy — orchestrate autonomous multi-agent workflows with kiro-cli."""


@main.command()
@click.argument("session_name", shell_complete=_complete_session_name)
@click.option(
    "--max-iterations", default=None, type=int, help="Maximum agent loop iterations."
)
@click.option(
    "--start-from",
    default=None,
    type=str,
    help="Base branch to fork from (default: main). Ignored on resume.",
)
@click.option(
    "--no-monitor", is_flag=True, default=False, help="Disable the monitor agent."
)
def run(session_name: str, max_iterations: int | None, start_from: str | None, no_monitor: bool):
    """Start or resume a session."""
    # 1. Find or create workspace root
    workspace_root = find_workspace_root()
    if workspace_root is None:
        workspace_root = init_workspace(Path.cwd())
        click.echo("Initialized new .ralphy/ workspace in current directory.")

    # 2. Resolve session (scaffolding doesn't need kiro-cli or git)
    try:
        result = resolve_session(session_name, workspace_root)
    except SessionAlreadyRunningError as exc:
        click.echo(f"Error: {exc}", err=True)
        sys.exit(1)

    if isinstance(result, SessionResult):
        if result.action == "created":
            click.echo(result.message)
            sys.exit(0)
        if result.action == "unfilled":
            click.echo(result.message)
            sys.exit(0)

    # 3. Load config with CLI overrides
    config = load_config(
        workspace_root,
        max_iterations=max_iterations,
        no_monitor=no_monitor,
    )

    # 4. Check external tools (only needed for actual agent loop)
    backend = get_backend_from_config(config)
    backend.check_available()
    check_git_available()

    # At this point result is a Session
    session: Session = result  # type: ignore[assignment]

    index_path = workspace_root / ".ralphy" / "sessions" / "index.yaml"
    branch_name = f"ralphy/{session_name}"

    # 5/6. Git branch handling + index registration
    base_branch = start_from or config.base_branch
    if not session.resume:
        # New session: create branch from base and register in index
        create_branch(branch_name, workspace_root, base_branch=base_branch)
        index = load_index(index_path)
        index[session_name] = SessionEntry(
            status="running",
            created_at=datetime.now().isoformat(timespec="seconds"),
            last_run_at=datetime.now().isoformat(timespec="seconds"),
            iteration_count=0,
            branch=branch_name,
            base_branch=base_branch,
        )
        save_index(index_path, index)
    else:
        # Resume: checkout existing branch
        checkout_branch(branch_name, workspace_root)

    # 7. Install signal handler
    handler = SignalHandler(
        session_name=session_name,
        index_path=index_path,
    )
    handler.install()

    # 8. Run the agent loop
    outcome = run_loop(session, config, workspace_root)

    # 9. Print result
    if outcome == "completed":
        click.echo(f"Session '{session_name}' completed.")
    else:
        click.echo(f"Session '{session_name}' paused (max iterations reached).")


@main.command()
def promote():
    """Promote workspace skills to global scope."""
    workspace_root = find_workspace_root()
    if workspace_root is None:
        click.echo(
            "Error: No .ralphy/ workspace found. Run from inside a project.", err=True
        )
        sys.exit(1)

    run_promote(workspace_root)
