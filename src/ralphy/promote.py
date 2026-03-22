"""Skill promotion from workspace to global scope."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Read skills (Task 12.1)
# ---------------------------------------------------------------------------


def read_skills(directory: Path) -> dict[str, str]:
    """Read all SKILL.md files from *directory* subdirectories.

    Skills are stored as ``<directory>/<skill-name>/SKILL.md``.
    Also supports flat ``.md`` files directly in the directory for
    backward compatibility.

    Args:
        directory: Path to a skills directory (e.g. ``.kiro/skills/``).

    Returns:
        Dict mapping skill name → file content.  Returns empty dict if the
        directory does not exist or contains no skills.
    """
    if not directory.is_dir():
        return {}
    skills: dict[str, str] = {}
    for p in sorted(directory.iterdir()):
        if p.is_dir():
            skill_md = p / "SKILL.md"
            if skill_md.is_file():
                skills[p.name] = skill_md.read_text(encoding="utf-8")
        elif p.is_file() and p.suffix == ".md":
            skills[p.stem] = p.read_text(encoding="utf-8")
    return skills


# ---------------------------------------------------------------------------
# Merge proposal (Task 12.2)
# ---------------------------------------------------------------------------


def propose_merge(
    workspace_skills: dict[str, str],
    global_skills: dict[str, str],
    backend_cmd: list[str],
) -> str:
    """Feed both skill sets to the agent backend and return the proposed merge text.

    Args:
        workspace_skills: ``{filename: content}`` from workspace ``.kiro/skills/``.
        global_skills: ``{filename: content}`` from global ``~/.kiro/skills/``.
        backend_cmd: The full command list from ``AgentBackend.build_command()``.

    Returns:
        The proposed merge text from the agent backend.

    Raises:
        RuntimeError: If the backend fails to produce output.
    """
    ws_section = _format_skills("WORKSPACE SKILLS", workspace_skills)
    gl_section = _format_skills("GLOBAL SKILLS", global_skills)

    prompt = (
        "You are a skill promotion assistant.\n"
        "Compare the workspace skills with the global skills.\n"
        "Detect duplicates and conflicts, then propose a merged set of skills.\n"
        "Output the merged skills as markdown.\n\n"
        f"{ws_section}\n\n{gl_section}"
    )

    cmd = backend_cmd
    result = subprocess.run(
        cmd,
        input=prompt,
        capture_output=True,
        text=True,
        timeout=300,
    )
    output = result.stdout.strip()
    if not output:
        raise RuntimeError("kiro-cli returned empty output for merge proposal")
    return output


def _format_skills(label: str, skills: dict[str, str]) -> str:
    """Format a skills dict into a labelled text block."""
    if not skills:
        return f"--- {label} ---\n(none)"
    parts = [f"--- {label} ---"]
    for name, content in skills.items():
        parts.append(f"\n### {name}\n{content}")
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Interactive promotion flow (Task 12.3)
# ---------------------------------------------------------------------------


def run_promote(workspace_root: Path) -> None:
    """Run the full skill promotion flow.

    1. Read workspace and global skills.
    2. Exit if no workspace skills.
    3. Generate merge proposal via kiro-cli.
    4. Write draft, enter review loop (accept / revise / reject).

    Args:
        workspace_root: Project root containing ``.kiro/``.
    """
    # Build backend to determine skills directory and command
    from ralphy.config import load_config
    from ralphy.backend import get_backend_from_config

    config = load_config(workspace_root)
    backend = get_backend_from_config(config)
    dotdir = backend.skills_dotdir

    ws_skills_dir = workspace_root / dotdir / "skills"
    global_skills_dir = Path.home() / dotdir / "skills"

    workspace_skills = read_skills(ws_skills_dir)
    if not workspace_skills:
        print(f"No workspace skills found in {dotdir}/skills/ — nothing to promote.")
        return

    global_skills = read_skills(global_skills_dir)
    backend_cmd = backend.build_command()

    draft_path = workspace_root / ".ralphy" / "promotion_draft.md"
    draft_path.parent.mkdir(parents=True, exist_ok=True)

    # Generate initial proposal
    print("Generating merge proposal…")
    proposal = propose_merge(workspace_skills, global_skills, backend_cmd)
    draft_path.write_text(proposal, encoding="utf-8")
    print(f"Draft written to: {draft_path}")

    # Review loop
    while True:
        action = (
            input("Review the draft. Enter [a]ccept / [r]evise / re[j]ect: ")
            .strip()
            .lower()
        )

        if action in ("a", "accept"):
            # Write merged skills to global dir
            global_skills_dir.mkdir(parents=True, exist_ok=True)
            merged_path = global_skills_dir / "promoted_skills.md"
            merged_path.write_text(proposal, encoding="utf-8")
            draft_path.unlink(missing_ok=True)
            print(f"Skills promoted to {merged_path}")
            return

        elif action in ("r", "revise"):
            feedback = input("Enter revision feedback: ").strip()
            if not feedback:
                print("No feedback provided, try again.")
                continue
            print("Regenerating proposal with feedback…")
            revision_prompt = (
                "You are a skill promotion assistant.\n"
                f"Previous proposal:\n{proposal}\n\n"
                f"User feedback:\n{feedback}\n\n"
                "Generate a revised merged skill set."
            )
            cmd = backend_cmd
            result = subprocess.run(
                cmd, input=revision_prompt, capture_output=True, text=True, timeout=300
            )
            new_proposal = result.stdout.strip()
            if new_proposal:
                proposal = new_proposal
                draft_path.write_text(proposal, encoding="utf-8")
                print(f"Revised draft written to: {draft_path}")
            else:
                print("Revision failed — keeping previous draft.")

        elif action in ("j", "reject"):
            draft_path.unlink(missing_ok=True)
            print("Promotion rejected. Draft deleted.")
            return

        else:
            print("Invalid choice. Enter 'a', 'r', or 'j'.")
