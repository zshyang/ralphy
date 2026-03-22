"""Context summarization."""

from __future__ import annotations

import logging
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from ralphy.config import RalphyConfig
from ralphy.session import Session


logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Threshold check (Task 9.1)
# ---------------------------------------------------------------------------


def should_summarize(context_path: Path, threshold_lines: int) -> bool:
    """Return ``True`` if *context_path* exceeds *threshold_lines*.

    Args:
        context_path: Path to the session's ``context.md``.
        threshold_lines: Line count threshold that triggers summarization.

    Returns:
        ``True`` if the file exists and its line count exceeds the threshold.
    """
    if not context_path.is_file():
        return False
    try:
        content = context_path.read_text(encoding="utf-8")
    except OSError:
        return False
    line_count = len(content.splitlines())
    return line_count > threshold_lines


# ---------------------------------------------------------------------------
# Summarizer (Task 9.3)
# ---------------------------------------------------------------------------


def run_summarizer(
    session: Session,
    config: RalphyConfig,
    workspace_root: Path,
) -> bool:
    """Archive context, generate summary via LLM, write new context.md.

    Steps:
      1. Copy ``context.md`` → ``archive/history_<timestamp>.md``
      2. Spawn kiro-cli with summarizer prompt + archived content → summary
      3. Write new ``context.md`` = summary + last N raw lines from archive
      4. Retry once on LLM failure; restore from archive on second failure

    Args:
        session: The current session.
        config: Ralphy configuration.
        workspace_root: Project root containing ``.ralphy/``.

    Returns:
        ``True`` on success, ``False`` on failure (context restored from archive).
    """
    from ralphy.agents import load_system_prompt

    context_path = session.context_path
    history_dir = session.session_dir / "archive" / "history"
    history_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y-%m-%dT%H%M%S")
    archive_path = history_dir / f"history_{timestamp}.md"

    # Step 1: archive current context
    shutil.copy2(context_path, archive_path)
    archived_content = archive_path.read_text(encoding="utf-8")

    # Step 2: generate summary via agent backend (with one retry)
    from ralphy.backend import get_backend_from_config

    system_prompt = load_system_prompt("summarizer.md")
    backend_cmd = get_backend_from_config(config).build_command()
    summary_text = _call_summarizer_llm(
        system_prompt, archived_content, backend_cmd
    )

    if summary_text is None:
        logger.warning("Summarizer failed, retrying once…")
        summary_text = _call_summarizer_llm(
            system_prompt, archived_content, backend_cmd
        )

    if summary_text is None:
        logger.error("Summarizer failed on retry — restoring context from archive.")
        shutil.copy2(archive_path, context_path)
        return False

    # Step 3: write new context.md = summary + last N raw lines
    keep = config.summarization.keep_recent_lines
    all_lines = archived_content.splitlines(keepends=True)
    recent_lines = all_lines[-keep:] if len(all_lines) > keep else all_lines
    recent_text = "".join(recent_lines)

    new_content = (
        summary_text.rstrip("\n") + "\n\n--- RECENT RAW LINES ---\n" + recent_text
    )
    context_path.write_text(new_content, encoding="utf-8")

    return True


def _call_summarizer_llm(
    system_prompt: str,
    archived_content: str,
    backend_cmd: list[str],
) -> str | None:
    """Call agent backend to generate a summary. Returns text or None on failure."""
    prompt = f"{system_prompt}\n\n--- ARCHIVED CONTEXT ---\n{archived_content}"
    cmd = backend_cmd
    try:
        result = subprocess.run(
            cmd,
            input=prompt,
            capture_output=True,
            text=True,
            timeout=300,
        )
        if result.returncode != 0:
            logger.warning("kiro-cli summarizer exited with code %d", result.returncode)
            return None
        output = result.stdout.strip()
        return output if output else None
    except (subprocess.TimeoutExpired, OSError) as exc:
        logger.warning("kiro-cli summarizer error: %s", exc)
        return None
