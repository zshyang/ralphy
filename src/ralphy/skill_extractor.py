"""Skill extraction agent — runs after every iteration, reads only new lines."""

from __future__ import annotations

import logging
import re
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)

# Regex to extract SKILL_START ... SKILL_END blocks
_SKILL_BLOCK_RE = re.compile(
    r"SKILL_START\s*\n(.*?)SKILL_END",
    re.DOTALL,
)


def parse_skill_blocks(output: str) -> list[dict[str, str]]:
    """Parse SKILL_START/SKILL_END blocks from kiro-cli output.

    Each block must have ``name:`` and ``description:`` lines in the
    frontmatter (before the ``---`` separator), followed by a markdown body.

    Returns:
        A list of dicts with keys ``name``, ``description``, and ``body``.
    """
    skills: list[dict[str, str]] = []
    for match in _SKILL_BLOCK_RE.finditer(output):
        block = match.group(1).strip()
        # Split on first "---" line to separate frontmatter from body
        parts = re.split(r"^---\s*$", block, maxsplit=1, flags=re.MULTILINE)
        if len(parts) < 2:
            continue

        frontmatter, body = parts[0].strip(), parts[1].strip()

        name_match = re.search(r"^name:\s*(.+)$", frontmatter, re.MULTILINE)
        desc_match = re.search(r"^description:\s*(.+)$", frontmatter, re.MULTILINE)

        if not name_match or not desc_match:
            continue

        name = name_match.group(1).strip()
        description = desc_match.group(1).strip()

        if not name or not body:
            continue

        skills.append(
            {
                "name": name,
                "description": description,
                "body": body,
            }
        )
    return skills


def write_skill(skills_dir: Path, skill: dict[str, str]) -> Path:
    """Write a single skill to ``.kiro/skills/<name>/SKILL.md``.

    The SKILL.md file has YAML frontmatter with ``name`` and ``description``
    fields, followed by the markdown body.

    Returns:
        The path to the created SKILL.md file.
    """
    skill_folder = skills_dir / skill["name"]
    skill_folder.mkdir(parents=True, exist_ok=True)

    content = (
        f"---\n"
        f"name: {skill['name']}\n"
        f"description: {skill['description']}\n"
        f"---\n\n"
        f"{skill['body']}\n"
    )

    skill_path = skill_folder / "SKILL.md"
    skill_path.write_text(content, encoding="utf-8")
    return skill_path


class SkillExtractor:
    """Agent 4 — extracts reusable skills from new context lines each iteration.

    Tracks a line offset so it only feeds new content since the last extraction
    to the agent backend. Resets the offset when context.md is summarized (truncated).

    Args:
        context_path: Path to the session's ``context.md``.
        workspace_root: Project root containing the skills dotdir.
        backend_cmd: The full command list from ``AgentBackend.build_command()``.
        skills_dotdir: The dot-directory name for skills (``".claude"`` or ``".kiro"``).
    """

    def __init__(
        self,
        context_path: Path,
        workspace_root: Path,
        backend_cmd: list[str] | None = None,
        skills_dotdir: str = ".claude",
    ) -> None:
        self.context_path = context_path
        self.workspace_root = workspace_root
        self.backend_cmd = backend_cmd or ["claude", "-p", "--dangerously-skip-permissions"]
        self.skills_dotdir = skills_dotdir
        self._line_offset: int = 0

    def reset_line_counter(self) -> None:
        """Reset the line offset to 0 (called after summarization)."""
        self._line_offset = 0

    def read_new_lines(self) -> list[str]:
        """Read lines from context.md starting after the last offset."""
        if not self.context_path.is_file():
            return []
        try:
            all_lines = self.context_path.read_text(encoding="utf-8").splitlines(
                keepends=True
            )
        except OSError:
            return []

        new_lines = all_lines[self._line_offset :]
        self._line_offset = len(all_lines)
        return new_lines

    def run(self) -> bool:
        """Extract skills from new context lines since last call.

        Reads only the new lines added since the last extraction,
        feeds them to kiro-cli with the skill_extractor system prompt,
        parses SKILL_START/SKILL_END blocks from the output, and writes
        each skill to ``.kiro/skills/<name>/SKILL.md``.

        Returns:
            ``True`` on success (at least one skill written), ``False`` otherwise.
        """
        from ralphy.agents import load_system_prompt

        new_lines = self.read_new_lines()
        if not new_lines:
            return False

        new_content = "".join(new_lines).strip()
        if not new_content:
            return False

        system_prompt = load_system_prompt("skill_extractor.md")
        prompt = (
            f"{system_prompt}\n\n"
            "--- NEW CONTEXT LINES ---\n"
            "Extract reusable skills from failures, retries, and workarounds "
            "in the following new context.\n\n"
            f"{new_content}"
        )

        cmd = self.backend_cmd
        try:
            result = subprocess.run(
                cmd,
                input=prompt,
                capture_output=True,
                text=True,
                timeout=300,
            )
            if result.returncode != 0:
                logger.warning(
                    "Skill extraction kiro-cli exited with code %d", result.returncode
                )
                return False

            output = result.stdout.strip()
            if not output:
                return False

            skills = parse_skill_blocks(output)
            if not skills:
                return False

            skills_dir = self.workspace_root / self.skills_dotdir / "skills"
            skills_dir.mkdir(parents=True, exist_ok=True)

            for skill in skills:
                write_skill(skills_dir, skill)

            return True

        except (subprocess.TimeoutExpired, OSError) as exc:
            logger.warning("Skill extraction error: %s", exc)
            return False
