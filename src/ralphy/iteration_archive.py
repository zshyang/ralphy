"""Per-iteration output and summary archiving."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)


def count_context_lines(context_path: Path) -> int:
    """Count the number of lines in *context_path*.

    Returns 0 if the file is missing or empty.
    """
    if not context_path.is_file():
        return 0
    try:
        content = context_path.read_text(encoding="utf-8")
    except OSError:
        return 0
    if not content:
        return 0
    return len(content.splitlines())


def save_iteration_output(
    session_dir: Path,
    context_path: Path,
    iteration_num: int,
    start_offset: int,
) -> Path:
    """Extract new lines from context and save as iteration output.

    Reads *context_path*, takes lines from *start_offset* to end,
    and writes them to ``archive/iterations/iteration_<N>_output.md``.

    Args:
        session_dir: The session directory.
        context_path: Path to ``_context.md``.
        iteration_num: The 1-based iteration number.
        start_offset: Line index where this iteration's output begins.

    Returns:
        Path to the created output file.
    """
    iterations_dir = session_dir / "archive" / "iterations"
    iterations_dir.mkdir(parents=True, exist_ok=True)

    if context_path.is_file():
        all_lines = context_path.read_text(encoding="utf-8").splitlines(keepends=True)
        new_lines = all_lines[start_offset:]
    else:
        new_lines = []

    output_path = iterations_dir / f"iteration_{iteration_num:03d}_output.md"
    output_path.write_text("".join(new_lines), encoding="utf-8")
    return output_path


def save_iteration_summary(
    session_dir: Path,
    iteration_num: int,
    iteration_output: str,
    backend: object,
) -> bool:
    """Generate an LLM summary of the iteration and save it.

    Non-fatal: returns False on any failure, logs a warning.

    Args:
        session_dir: The session directory.
        iteration_num: The 1-based iteration number.
        iteration_output: The raw output text from this iteration.
        backend: An :class:`AgentBackend` instance.

    Returns:
        True on success, False on failure.
    """
    iterations_dir = session_dir / "archive" / "iterations"
    iterations_dir.mkdir(parents=True, exist_ok=True)

    prompt = (
        "Summarize what happened in this iteration in 2-3 sentences. "
        "Focus on what was accomplished, what failed, and what's next.\n\n"
        "--- ITERATION OUTPUT ---\n"
        f"{iteration_output}"
    )

    cmd = backend.build_command()  # type: ignore[attr-defined]
    try:
        result = subprocess.run(
            cmd,
            input=prompt,
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode != 0:
            logger.warning(
                "Iteration summary generation exited with code %d", result.returncode
            )
            return False

        summary = result.stdout.strip()
        if not summary:
            logger.warning("Iteration summary generation returned empty output")
            return False

        summary_path = iterations_dir / f"iteration_{iteration_num:03d}_summary.md"
        summary_path.write_text(summary, encoding="utf-8")
        return True

    except (subprocess.TimeoutExpired, OSError) as exc:
        logger.warning("Iteration summary generation error: %s", exc)
        return False
