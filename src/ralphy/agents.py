"""Agent spawning, prompt assembly, and the main run loop."""

from __future__ import annotations

import shutil
import subprocess
import threading
from pathlib import Path

import click

from ralphy.config import RalphyConfig
from ralphy.session import Session, SessionEntry, load_index, save_index


# ---------------------------------------------------------------------------
# Prompt loading & assembly (Task 6.1)
# ---------------------------------------------------------------------------


def load_system_prompt(name: str) -> str:
    """Read a bundled system prompt from the ``prompts/`` package directory.

    Args:
        name: Filename without directory, e.g. ``"agent.md"``.

    Returns:
        The file contents as a string.

    Raises:
        FileNotFoundError: If the prompt file does not exist.
    """
    prompts_dir = Path(__file__).parent / "prompts"
    prompt_path = prompts_dir / name
    if not prompt_path.is_file():
        raise FileNotFoundError(f"System prompt not found: {prompt_path}")
    return prompt_path.read_text(encoding="utf-8")


def assemble_prompt(
    system_prompt: str,
    prompt_md: str,
    tasks_md: str,
    context_md: str,
    *,
    prompt_path: str | None = None,
    tasks_path: str | None = None,
) -> str:
    """Assemble the full prompt as one flat document.

    Structure follows the proven pattern: system rules first, then context
    (prompt.md), then tasks (tasks.md), then living memory (context.md).
    File paths are included in section headers so the agent knows where
    to write updates.

    Args:
        system_prompt: The bundled agent system prompt (includes rules).
        prompt_md: Contents of the session's ``prompt.md``.
        tasks_md: Contents of the session's ``tasks.md``.
        context_md: Contents of the session's ``_context.md``.
        prompt_path: Optional filesystem path to prompt.md.
        tasks_path: Optional filesystem path to tasks.md.

    Returns:
        A single string ready to be passed to kiro-cli.
    """
    prompt_header = (
        f"## Context (from prompt.md: {prompt_path} — reference info, do NOT modify this file)"
        if prompt_path
        else "## Context (from prompt.md — reference info, do NOT modify this file)"
    )
    tasks_header = (
        f"## Tasks (from tasks.md: {tasks_path} — work through these, update status in this file)"
        if tasks_path
        else "## Tasks (from tasks.md — work through these, update status in this file)"
    )

    parts = [
        "## Memory (from previous iterations — check this to avoid repeating work)",
        "",
        context_md,
        "",
        prompt_header,
        "",
        prompt_md,
        "",
        tasks_header,
        "",
        tasks_md,
        "",
        "## Rules",
        "",
        system_prompt,
    ]
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# kiro-cli availability & worker spawning (Task 6.3)
# ---------------------------------------------------------------------------


def check_kiro_cli_available() -> None:
    """Raise :class:`click.ClickException` if ``kiro-cli`` is not on PATH."""
    if shutil.which("kiro-cli") is None:
        raise click.ClickException(
            "kiro-cli is not found on PATH. "
            "Install it with: npm install -g @anthropic/kiro-cli"
        )


def spawn_worker(
    prompt: str,
    context_path: Path,
    backend_cmd: list[str],
) -> subprocess.Popen:
    """Spawn an agent worker process.

    The prompt is piped via stdin to avoid shell argument length limits.
    The worker's stdout/stderr are piped so the caller can tee them to
    *context_path* in real-time via :func:`wait_for_worker`.

    Args:
        prompt: The fully assembled prompt string.
        context_path: Path to ``_context.md`` — output is appended here.
        backend_cmd: The full command list from ``AgentBackend.build_command()``.

    Returns:
        The running :class:`subprocess.Popen` handle.
    """
    cmd = backend_cmd
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    # Write prompt to stdin and close it so kiro-cli reads it
    if proc.stdin is not None:
        proc.stdin.write(prompt)
        proc.stdin.close()
    return proc


def wait_for_worker(proc: subprocess.Popen, context_path: Path) -> str:
    """Wait for the worker process, tee-ing output to *context_path*.

    Each line from the process is appended to *context_path* in real-time
    **and** collected in memory so the full output can be returned.

    Args:
        proc: A running :class:`subprocess.Popen` with ``stdout=PIPE``.
        context_path: File to append output lines to.

    Returns:
        The complete captured output as a string.
    """
    lines: list[str] = []
    with open(context_path, "a", encoding="utf-8") as fh:
        for line in proc.stdout:  # type: ignore[union-attr]
            fh.write(line)
            fh.flush()
            lines.append(line)
    proc.wait()
    return "".join(lines)


# ---------------------------------------------------------------------------
# Completion detection (Task 6.4)
# ---------------------------------------------------------------------------


def check_completion(tasks_path: Path, signal: str) -> bool:
    """Check whether the session is complete.

    Checks two conditions (either one triggers completion):
    1. The configured completion signal string is present in tasks.md
    2. All checkbox items in the Status section are checked off (no ``- [ ]`` remaining)

    Args:
        tasks_path: Path to the session's ``tasks.md``.
        signal: The completion signal string to search for.

    Returns:
        ``True`` if the session appears complete, ``False`` otherwise.
    """
    if not tasks_path.is_file():
        return False
    content = tasks_path.read_text(encoding="utf-8")

    # Check 1: explicit completion signal
    if signal in content:
        return True

    # Check 2: all checkboxes in Status section are checked
    # Find the Status section
    status_idx = content.find("## Status")
    if status_idx == -1:
        return False

    status_section = content[status_idx:]
    unchecked = status_section.count("- [ ]")
    checked = status_section.count("- [x]") + status_section.count("- [X]")

    # Complete if there are checked items and no unchecked items
    return checked > 0 and unchecked == 0


# ---------------------------------------------------------------------------
# Main run loop (Task 6.6)
# ---------------------------------------------------------------------------


def run_loop(
    session: Session,
    config: RalphyConfig,
    workspace_root: Path,
) -> str:
    """Execute the agent loop for a session.

    Each iteration:
      1. Read prompt.md, tasks.md, context.md
      2. Assemble the full prompt
      3. Start monitor agent (if enabled)
      4. Spawn the worker agent
      5. Wait for the worker, tee-ing output to context.md
      6. Stop monitor agent
      7. Check for the completion signal in tasks.md
      8. Check whether context.md exceeds the summarization threshold
      9. Update iteration_count in index.yaml

    Args:
        session: A resolved :class:`Session` ready for the loop.
        config: The fully resolved :class:`RalphyConfig`.
        workspace_root: Project root containing ``.ralphy/``.

    Returns:
        ``"completed"`` if the completion signal was detected, or
        ``"paused"`` if max iterations were reached.
    """
    from ralphy.backend import get_backend_from_config
    from ralphy.iteration_archive import count_context_lines, save_iteration_output, save_iteration_summary
    from ralphy.monitor import MonitorAgent
    from ralphy.skill_extractor import SkillExtractor
    from ralphy.summarizer import should_summarize, run_summarizer

    index_path = workspace_root / ".ralphy" / "sessions" / "index.yaml"
    system_prompt = load_system_prompt("rules.md")

    start_iteration = 0
    if session.entry is not None:
        start_iteration = session.entry.iteration_count

    # Create agent backend (used by monitor, skill extractor, worker, and summaries)
    backend = get_backend_from_config(config)

    # Create monitor agent (shared across iterations so line counter persists)
    monitor: MonitorAgent | None = None
    if config.monitor.enabled:
        monitor = MonitorAgent(
            context_path=session.context_path,
            monitor_log_path=session.session_dir / "monitor.log",
            interval_seconds=config.monitor.interval_seconds,
            backend_cmd=backend.build_command(),
        )

    # Create skill extractor (shared across iterations so line counter persists)
    skill_extractor = SkillExtractor(
        context_path=session.context_path,
        workspace_root=workspace_root,
        backend_cmd=backend.build_command(),
        skills_dotdir=backend.skills_dotdir,
    )

    for i in range(config.max_iterations):
        iteration_num = start_iteration + i + 1

        # --- read session files fresh each iteration ---
        prompt_md = session.plan_path.read_text(encoding="utf-8")
        tasks_md = session.tasks_path.read_text(encoding="utf-8")
        context_md = (
            session.context_path.read_text(encoding="utf-8")
            if session.context_path.is_file()
            else ""
        )

        # --- record context line offset before iteration ---
        iteration_start_offset = count_context_lines(session.context_path)

        # --- assemble & spawn ---
        full_prompt = assemble_prompt(
            system_prompt,
            prompt_md,
            tasks_md,
            context_md,
            prompt_path=str(session.plan_path),
            tasks_path=str(session.tasks_path),
        )

        # Start monitor before worker
        if monitor is not None:
            monitor.start()

        proc = spawn_worker(full_prompt, session.context_path, backend.build_command())
        wait_for_worker(proc, session.context_path)

        # Stop monitor after worker finishes
        if monitor is not None:
            monitor.stop()

        # --- per-iteration archiving ---
        output_path = save_iteration_output(
            session.session_dir, session.context_path, iteration_num, iteration_start_offset
        )
        iteration_output = output_path.read_text(encoding="utf-8")
        if iteration_output.strip():
            save_iteration_summary(
                session.session_dir, iteration_num, iteration_output, backend
            )

        # --- skill extraction (Agent 4) — runs every iteration, reads only new lines ---
        skill_extractor.run()

        # --- completion check ---
        if check_completion(session.tasks_path, config.completion_signal):
            _update_iteration_count(
                index_path, session.name, iteration_num, status="completed"
            )
            return "completed"

        # --- summarization threshold check ---
        if should_summarize(session.context_path, config.summarization.threshold_lines):
            success = run_summarizer(session, config, workspace_root)
            if success:
                # Reset monitor and skill extractor line counters after summarization
                if monitor is not None:
                    monitor.reset_line_counter()
                skill_extractor.reset_line_counter()

        # --- update index ---
        _update_iteration_count(
            index_path, session.name, iteration_num, status="running"
        )

    # Max iterations reached
    _update_iteration_count(
        index_path,
        session.name,
        start_iteration + config.max_iterations,
        status="paused",
    )
    return "paused"


def _update_iteration_count(
    index_path: Path,
    session_name: str,
    iteration_count: int,
    *,
    status: str,
) -> None:
    """Helper to update a session's iteration_count and status in index.yaml."""
    from datetime import datetime

    index = load_index(index_path)
    if session_name not in index:
        index[session_name] = SessionEntry()
    entry = index[session_name]
    entry.iteration_count = iteration_count
    entry.status = status
    entry.last_run_at = datetime.now().isoformat(timespec="seconds")
    save_index(index_path, index)
