"""Tests for ralphy.signals — SignalHandler registration."""

import signal
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from ralphy.signals import SignalHandler
from ralphy.session import SessionEntry, save_index, load_index


class TestSignalHandlerRegistration:
    """Verify signal handler installs correctly."""

    def test_install_registers_handlers(self) -> None:
        handler = SignalHandler()

        with patch("ralphy.signals.signal.signal") as mock_signal:
            handler.install()

            calls = {c.args[0] for c in mock_signal.call_args_list}
            assert signal.SIGINT in calls
            assert signal.SIGTERM in calls

    def test_handler_kills_worker(self) -> None:
        mock_proc = MagicMock()
        handler = SignalHandler(worker_proc=mock_proc)

        with pytest.raises(SystemExit):
            handler._handle(signal.SIGINT, None)

        mock_proc.terminate.assert_called_once()

    def test_handler_stops_monitor(self) -> None:
        mock_monitor = MagicMock()
        handler = SignalHandler(monitor_agent=mock_monitor)

        with pytest.raises(SystemExit):
            handler._handle(signal.SIGINT, None)

        mock_monitor.stop.assert_called_once()

    def test_handler_sets_paused_status(self, tmp_path: Path) -> None:
        index_path = tmp_path / "index.yaml"
        save_index(
            index_path,
            {"my_sess": SessionEntry(status="running", branch="ralphy/my_sess")},
        )

        handler = SignalHandler(
            session_name="my_sess",
            index_path=index_path,
        )

        with pytest.raises(SystemExit):
            handler._handle(signal.SIGTERM, None)

        index = load_index(index_path)
        assert index["my_sess"].status == "paused"
