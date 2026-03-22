"""Tests for ralphy.config — config loading, defaults, merging, CLI overrides."""

from pathlib import Path

import yaml
import pytest

from ralphy.config import (
    RalphyConfig,
    MonitorConfig,
    SummarizationConfig,
    KiroCliConfig,
    load_config,
    _merge_nested,
)


class TestDefaults:
    """Verify default values match the spec."""

    def test_default_max_iterations(self) -> None:
        cfg = RalphyConfig()
        assert cfg.max_iterations == 50

    def test_default_monitor(self) -> None:
        cfg = RalphyConfig()
        assert cfg.monitor.enabled is True
        assert cfg.monitor.interval_seconds == 5

    def test_default_summarization(self) -> None:
        cfg = RalphyConfig()
        assert cfg.summarization.threshold_lines == 3000
        assert cfg.summarization.keep_recent_lines == 100

    def test_default_completion_signal(self) -> None:
        cfg = RalphyConfig()
        assert cfg.completion_signal == "<promise>COMPLETE</promise>"

    def test_default_kiro_cli_flags(self) -> None:
        cfg = RalphyConfig()
        assert cfg.kiro_cli.flags == "--trust-all-tools --no-interactive"


class TestLoadConfig:
    """Test load_config with various file/override combinations."""

    def test_no_config_file_returns_defaults(self, tmp_path: Path) -> None:
        ralph_dir = tmp_path / ".ralphy"
        ralph_dir.mkdir()
        cfg = load_config(tmp_path)
        assert cfg.max_iterations == 50
        assert cfg.monitor.enabled is True

    def test_partial_config_merges_with_defaults(self, tmp_path: Path) -> None:
        ralph_dir = tmp_path / ".ralphy"
        ralph_dir.mkdir()
        config_path = ralph_dir / "config.yaml"
        config_path.write_text(yaml.dump({"max_iterations": 10}))

        cfg = load_config(tmp_path)
        assert cfg.max_iterations == 10
        # Other defaults preserved
        assert cfg.monitor.enabled is True
        assert cfg.summarization.threshold_lines == 3000

    def test_nested_partial_override(self, tmp_path: Path) -> None:
        ralph_dir = tmp_path / ".ralphy"
        ralph_dir.mkdir()
        config_path = ralph_dir / "config.yaml"
        config_path.write_text(yaml.dump({"monitor": {"interval_seconds": 15}}))

        cfg = load_config(tmp_path)
        assert cfg.monitor.interval_seconds == 15
        assert cfg.monitor.enabled is True  # default preserved

    def test_cli_max_iterations_overrides_file(self, tmp_path: Path) -> None:
        ralph_dir = tmp_path / ".ralphy"
        ralph_dir.mkdir()
        config_path = ralph_dir / "config.yaml"
        config_path.write_text(yaml.dump({"max_iterations": 10}))

        cfg = load_config(tmp_path, max_iterations=99)
        assert cfg.max_iterations == 99

    def test_cli_no_monitor_overrides_config(self, tmp_path: Path) -> None:
        ralph_dir = tmp_path / ".ralphy"
        ralph_dir.mkdir()
        config_path = ralph_dir / "config.yaml"
        config_path.write_text(yaml.dump({"monitor": {"enabled": True}}))

        cfg = load_config(tmp_path, no_monitor=True)
        assert cfg.monitor.enabled is False

    def test_empty_yaml_file_returns_defaults(self, tmp_path: Path) -> None:
        ralph_dir = tmp_path / ".ralphy"
        ralph_dir.mkdir()
        (ralph_dir / "config.yaml").write_text("")

        cfg = load_config(tmp_path)
        assert cfg.max_iterations == 50

    def test_full_config_override(self, tmp_path: Path) -> None:
        ralph_dir = tmp_path / ".ralphy"
        ralph_dir.mkdir()
        data = {
            "max_iterations": 5,
            "completion_signal": "DONE",
            "monitor": {"enabled": False, "interval_seconds": 30},
            "summarization": {"threshold_lines": 500, "keep_recent_lines": 20},
            "kiro_cli": {"flags": "--custom"},
        }
        (ralph_dir / "config.yaml").write_text(yaml.dump(data))

        cfg = load_config(tmp_path)
        assert cfg.max_iterations == 5
        assert cfg.completion_signal == "DONE"
        assert cfg.monitor.enabled is False
        assert cfg.monitor.interval_seconds == 30
        assert cfg.summarization.threshold_lines == 500
        assert cfg.summarization.keep_recent_lines == 20
        assert cfg.kiro_cli.flags == "--custom"


class TestMergeNested:
    """Unit tests for the recursive merge helper."""

    def test_override_scalar(self) -> None:
        assert _merge_nested({"a": 1}, {"a": 2}) == {"a": 2}

    def test_keep_default_when_missing(self) -> None:
        assert _merge_nested({"a": 1, "b": 2}, {"a": 9}) == {"a": 9, "b": 2}

    def test_deep_merge(self) -> None:
        defaults = {"x": {"y": 1, "z": 2}}
        overrides = {"x": {"y": 99}}
        assert _merge_nested(defaults, overrides) == {"x": {"y": 99, "z": 2}}
