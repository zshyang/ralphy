"""Agent backend abstraction — factory for claude vs kiro-cli."""

from __future__ import annotations

import shutil
from dataclasses import dataclass

import click


@dataclass
class AgentBackend:
    """Encapsulates how to invoke an agent backend CLI."""

    name: str
    flags: str

    @property
    def skills_dotdir(self) -> str:
        """Return the dot-directory name for skills storage.

        Claude Code uses ``.claude/skills/``, kiro-cli uses ``.kiro/skills/``.
        """
        return ".claude" if self.name == "claude" else ".kiro"

    def build_command(self) -> list[str]:
        """Build the command list for subprocess invocation."""
        if self.name == "claude":
            return ["claude"] + self.flags.split()
        elif self.name == "kiro-cli":
            return ["kiro-cli", "chat"] + self.flags.split()
        else:
            raise ValueError(f"Unknown agent backend: {self.name}")

    def check_available(self) -> None:
        """Raise ClickException if the backend binary is not on PATH."""
        binary = self.name if self.name == "claude" else "kiro-cli"
        if shutil.which(binary) is None:
            if self.name == "claude":
                raise click.ClickException(
                    "claude is not found on PATH. "
                    "Install Claude Code: https://docs.anthropic.com/en/docs/claude-code"
                )
            else:
                raise click.ClickException(
                    "kiro-cli is not found on PATH. "
                    "Install it with: npm install -g @anthropic/kiro-cli"
                )


def get_backend(name: str, flags: str) -> AgentBackend:
    """Create an AgentBackend for the given name.

    Args:
        name: ``"claude"`` or ``"kiro-cli"``.
        flags: CLI flags string.

    Returns:
        An :class:`AgentBackend` instance.

    Raises:
        ValueError: If *name* is not a recognized backend.
    """
    if name not in ("claude", "kiro-cli"):
        raise ValueError(f"Unknown agent backend: {name!r}")
    return AgentBackend(name=name, flags=flags)


def get_backend_from_config(config: object) -> AgentBackend:
    """Create an AgentBackend from a RalphyConfig.

    Args:
        config: A :class:`RalphyConfig` instance.

    Returns:
        An :class:`AgentBackend` using the configured backend name and flags.
    """
    backend_cfg = config.agent_backend  # type: ignore[attr-defined]
    name = backend_cfg.name
    if name == "claude":
        flags = backend_cfg.claude.flags
    else:
        flags = backend_cfg.kiro_cli.flags
    return get_backend(name, flags)
