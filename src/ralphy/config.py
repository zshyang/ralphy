"""Configuration loading and defaults for Ralphy."""

from __future__ import annotations

from dataclasses import dataclass, field, fields, asdict
from pathlib import Path
from typing import Any

import yaml


@dataclass
class MonitorConfig:
    """Monitor agent configuration."""

    enabled: bool = True
    interval_seconds: int = 5


@dataclass
class SummarizationConfig:
    """Summarization configuration."""

    threshold_lines: int = 3000
    keep_recent_lines: int = 100


@dataclass
class KiroCliConfig:
    """kiro-cli configuration."""

    flags: str = "--trust-all-tools --no-interactive"


@dataclass
class ClaudeConfig:
    """Claude Code configuration."""

    flags: str = "-p --dangerously-skip-permissions"


@dataclass
class AgentBackendConfig:
    """Agent backend configuration."""

    name: str = "claude"
    claude: ClaudeConfig = field(default_factory=ClaudeConfig)
    kiro_cli: KiroCliConfig = field(default_factory=KiroCliConfig)


@dataclass
class RalphyConfig:
    """Top-level Ralphy configuration with sensible defaults."""

    max_iterations: int = 50
    completion_signal: str = "<promise>COMPLETE</promise>"
    base_branch: str = "main"
    monitor: MonitorConfig = field(default_factory=MonitorConfig)
    summarization: SummarizationConfig = field(default_factory=SummarizationConfig)
    kiro_cli: KiroCliConfig = field(default_factory=KiroCliConfig)
    agent_backend: AgentBackendConfig = field(default_factory=AgentBackendConfig)


def _merge_nested(
    defaults: dict[str, Any], overrides: dict[str, Any]
) -> dict[str, Any]:
    """Recursively merge overrides into defaults, keeping defaults for missing keys."""
    merged: dict[str, Any] = dict(defaults)
    for key, value in overrides.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = _merge_nested(merged[key], value)
        else:
            merged[key] = value
    return merged


def _dict_to_config(data: dict[str, Any]) -> RalphyConfig:
    """Build a RalphyConfig from a flat/nested dict."""
    monitor = MonitorConfig(**data.get("monitor", {}))
    summarization = SummarizationConfig(**data.get("summarization", {}))
    kiro_cli = KiroCliConfig(**data.get("kiro_cli", {}))

    # Agent backend config
    ab_data = data.get("agent_backend", {})
    claude_cfg = ClaudeConfig(**ab_data.get("claude", {}))
    kiro_cli_ab = KiroCliConfig(**ab_data.get("kiro_cli", {}))
    agent_backend = AgentBackendConfig(
        name=ab_data.get("name", AgentBackendConfig.name),
        claude=claude_cfg,
        kiro_cli=kiro_cli_ab,
    )

    return RalphyConfig(
        max_iterations=data.get("max_iterations", RalphyConfig.max_iterations),
        completion_signal=data.get("completion_signal", RalphyConfig.completion_signal),
        base_branch=data.get("base_branch", RalphyConfig.base_branch),
        monitor=monitor,
        summarization=summarization,
        kiro_cli=kiro_cli,
        agent_backend=agent_backend,
    )


def load_config(
    workspace_root: Path,
    *,
    max_iterations: int | None = None,
    no_monitor: bool = False,
) -> RalphyConfig:
    """Load config from .ralphy/config.yaml, merge with defaults, apply CLI overrides.

    Args:
        workspace_root: Path to the project root containing .ralphy/.
        max_iterations: CLI override for max_iterations (None = use config/default).
        no_monitor: CLI flag to disable the monitor agent.

    Returns:
        Fully resolved RalphyConfig.
    """
    config_path = workspace_root / ".ralphy" / "config.yaml"

    defaults = asdict(RalphyConfig())

    if config_path.is_file():
        raw = config_path.read_text(encoding="utf-8")
        file_data = yaml.safe_load(raw) or {}
    else:
        file_data = {}

    merged = _merge_nested(defaults, file_data)
    config = _dict_to_config(merged)

    # CLI overrides take highest priority
    if max_iterations is not None:
        config.max_iterations = max_iterations
    if no_monitor:
        config.monitor.enabled = False

    return config
