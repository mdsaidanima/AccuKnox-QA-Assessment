"""Tests for scripts/system_health_monitor.py.

Mocked unit tests verify threshold logic, alerting, error handling, CLI exit
codes, continuous loop control, and log formatting deterministically.

Integration tests (marked with `@pytest.mark.integration`) run against the real
host operating system via `psutil`.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import psutil
import pytest

from scripts import system_health_monitor as shm


def _make_metrics(
    cpu: float = 25.0,
    memory: float = 40.0,
    disk: float = 50.0,
    process_count: int = 120,
    disk_path: str = "/",
) -> shm.SystemMetrics:
    """Helper to build a deterministic SystemMetrics snapshot."""
    return shm.SystemMetrics(
        timestamp="2026-12-31T05:30:00+00:00",
        hostname="test-host",
        os_name="Linux",
        cpu_percent=cpu,
        memory_percent=memory,
        memory_used_mb=2048.0,
        memory_total_mb=5120.0,
        disk_path=disk_path,
        disk_percent=disk,
        disk_used_gb=50.0,
        disk_total_gb=100.0,
        process_count=process_count,
        top_processes=[{"pid": 1, "name": "systemd", "memory_percent": 1.25}],
    )


class TestThresholdValidation:
    """Unit tests for threshold validation rules."""

    def test_valid_default_thresholds(self) -> None:
        shm.validate_thresholds(shm.ThresholdConfig())

    @pytest.mark.parametrize("bad_value", [-0.1, -10.0, 100.1, 150.0])
    def test_invalid_cpu_threshold_raises(self, bad_value: float) -> None:
        with pytest.raises(ValueError, match="cpu_threshold"):
            shm.validate_thresholds(shm.ThresholdConfig(cpu_threshold=bad_value))

    @pytest.mark.parametrize("bad_value", [-1.0, 101.0])
    def test_invalid_memory_threshold_raises(self, bad_value: float) -> None:
        with pytest.raises(ValueError, match="memory_threshold"):
            shm.validate_thresholds(shm.ThresholdConfig(memory_threshold=bad_value))

    @pytest.mark.parametrize("bad_value", [-5.0, 120.0])
    def test_invalid_disk_threshold_raises(self, bad_value: float) -> None:
        with pytest.raises(ValueError, match="disk_threshold"):
            shm.validate_thresholds(shm.ThresholdConfig(disk_threshold=bad_value))

    @pytest.mark.parametrize("bad_count", [0, -1, -100])
    def test_invalid_max_processes_raises(self, bad_count: int) -> None:
        with pytest.raises(ValueError, match="max_processes"):
            shm.validate_thresholds(shm.ThresholdConfig(max_processes=bad_count))


class TestEvaluateThresholds:
    """Unit tests for alert evaluation logic (positive, negative, boundary)."""

    def test_all_metrics_below_threshold_no_alerts(self) -> None:
        metrics = _make_metrics(cpu=30.0, memory=50.0, disk=60.0, process_count=100)
        alerts = shm.evaluate_thresholds(metrics, shm.ThresholdConfig())
        assert alerts == []

    def test_exact_boundary_80_percent_does_not_alert(self) -> None:
        """Alerts trigger only when strictly greater than the threshold."""
        metrics = _make_metrics(cpu=80.0, memory=80.0, disk=80.0, process_count=100)
        config = shm.ThresholdConfig(
            cpu_threshold=80.0,
            memory_threshold=80.0,
            disk_threshold=80.0,
            max_processes=100,
        )
        alerts = shm.evaluate_thresholds(metrics, config)
        assert alerts == []

    def test_just_above_boundary_triggers_all_alerts(self) -> None:
        metrics = _make_metrics(cpu=80.1, memory=80.5, disk=81.0, process_count=101)
        config = shm.ThresholdConfig(
            cpu_threshold=80.0,
            memory_threshold=80.0,
            disk_threshold=80.0,
            max_processes=100,
        )
        alerts = shm.evaluate_thresholds(metrics, config)
        assert len(alerts) == 4
        alert_metrics = {alert.metric for alert in alerts}
        assert "CPU" in alert_metrics
        assert "Memory" in alert_metrics
        assert "Disk (/)" in alert_metrics
        assert "Processes" in alert_metrics

    def test_single_metric_exceeds_custom_threshold(self) -> None:
        metrics = _make_metrics(cpu=50.0, memory=92.3, disk=40.0)
        config = shm.ThresholdConfig(memory_threshold=90.0)
        alerts = shm.evaluate_thresholds(metrics, config)
        assert len(alerts) == 1
        assert alerts[0].metric == "Memory"
        assert "92.30%" in alerts[0].message


class TestCollectMetricsMocked:
    """Mocked unit tests for metric collection and error resilience."""

    @patch("scripts.system_health_monitor.os.path.exists", return_value=True)
    @patch("scripts.system_health_monitor.psutil.cpu_percent", return_value=42.5)
    @patch("scripts.system_health_monitor.psutil.virtual_memory")
    @patch("scripts.system_health_monitor.psutil.disk_usage")
    @patch("scripts.system_health_monitor.psutil.pids", return_value=[1, 2, 3, 4])
    @patch("scripts.system_health_monitor.collect_top_processes", return_value=[])
    def test_collect_metrics_values(
        self,
        _mock_top: MagicMock,
        _mock_pids: MagicMock,
        mock_disk: MagicMock,
        mock_vm: MagicMock,
        _mock_cpu: MagicMock,
        _mock_exists: MagicMock,
    ) -> None:
        mock_vm.return_value = SimpleNamespace(
            percent=61.2,
            used=4 * 1024 * 1024 * 1024,
            total=8 * 1024 * 1024 * 1024,
        )
        mock_disk.return_value = SimpleNamespace(
            percent=73.4,
            used=73 * 1024 * 1024 * 1024,
            total=100 * 1024 * 1024 * 1024,
        )

        metrics = shm.collect_metrics(disk_path="/", cpu_interval=0.0, top_n=0)
        assert metrics.cpu_percent == 42.5
        assert metrics.memory_percent == 61.2
        assert metrics.disk_percent == 73.4
        assert metrics.process_count == 4
        assert metrics.disk_path == "/"

    def test_collect_metrics_invalid_disk_path_raises(self) -> None:
        with pytest.raises(FileNotFoundError, match="Disk path does not exist"):
            shm.collect_metrics(disk_path="/nonexistent_mount_point_xyz_123")

    @patch("scripts.system_health_monitor.psutil.process_iter")
    def test_collect_top_processes_skips_inaccessible_processes(
        self, mock_proc_iter: MagicMock
    ) -> None:
        good_proc = MagicMock()
        good_proc.info = {"pid": 100, "name": "python", "memory_percent": 3.5}

        denied_proc = MagicMock()
        type(denied_proc).info = property(
            lambda _self: (_ for _ in ()).throw(psutil.AccessDenied(pid=200))
        )

        gone_proc = MagicMock()
        type(gone_proc).info = property(
            lambda _self: (_ for _ in ()).throw(psutil.NoSuchProcess(pid=300))
        )

        mock_proc_iter.return_value = [denied_proc, good_proc, gone_proc]
        result = shm.collect_top_processes(limit=5)
        assert result == [{"pid": 100, "name": "python", "memory_percent": 3.5}]


class TestCLIAndLoggingMocked:
    """Mocked unit tests for CLI behavior, exit codes, loops, and logs."""

    @patch("scripts.system_health_monitor.collect_metrics")
    def test_main_healthy_writes_log_file_and_returns_zero(
        self, mock_collect: MagicMock, tmp_path: Path
    ) -> None:
        log_file = tmp_path / "health.log"
        mock_collect.return_value = _make_metrics(cpu=20.0, memory=30.0, disk=40.0)

        exit_code = shm.main(["--log-file", str(log_file), "--cpu-interval", "0"])

        assert exit_code == shm.EXIT_HEALTHY
        assert log_file.exists()
        contents = log_file.read_text(encoding="utf-8")
        assert "CPU=20.00%" in contents
        assert "Status: OK" in contents

    @patch("scripts.system_health_monitor.collect_metrics")
    def test_main_alert_returns_exit_code_one(
        self, mock_collect: MagicMock, tmp_path: Path
    ) -> None:
        log_file = tmp_path / "alert.log"
        mock_collect.return_value = _make_metrics(cpu=95.0, memory=30.0, disk=40.0)

        exit_code = shm.main(
            ["--cpu-threshold", "80", "--log-file", str(log_file), "--cpu-interval", "0"]
        )

        assert exit_code == shm.EXIT_ALERT
        contents = log_file.read_text(encoding="utf-8")
        assert "ALERT: CPU usage is 95.00%" in contents

    @patch("scripts.system_health_monitor.collect_metrics")
    def test_main_json_output(
        self, mock_collect: MagicMock, capsys: pytest.CaptureFixture[str]
    ) -> None:
        mock_collect.return_value = _make_metrics(cpu=85.0, memory=30.0, disk=40.0)

        exit_code = shm.main(["--no-log-file", "--json", "--cpu-interval", "0"])

        assert exit_code == shm.EXIT_ALERT
        stdout = capsys.readouterr().out
        payload = json.loads(stdout)
        assert payload["status"] == "ALERT"
        assert payload["metrics"]["cpu_percent"] == 85.0

    @patch("time.sleep")
    @patch("scripts.system_health_monitor.collect_metrics")
    def test_main_continuous_mode_respects_iterations(
        self, mock_collect: MagicMock, mock_sleep: MagicMock
    ) -> None:
        mock_collect.return_value = _make_metrics(cpu=10.0, memory=20.0, disk=30.0)

        exit_code = shm.main(
            ["--no-log-file", "--interval", "5", "--iterations", "3", "--cpu-interval", "0"]
        )

        assert exit_code == shm.EXIT_HEALTHY
        assert mock_collect.call_count == 3
        assert mock_sleep.call_count == 2

    @patch("scripts.system_health_monitor.collect_metrics")
    def test_main_handles_permission_error_gracefully(
        self, mock_collect: MagicMock
    ) -> None:
        mock_collect.side_effect = PermissionError("access denied")

        exit_code = shm.main(["--no-log-file", "--cpu-interval", "0"])
        assert exit_code == shm.EXIT_ERROR

    def test_main_rejects_invalid_threshold_arg(self) -> None:
        exit_code = shm.main(["--no-log-file", "--cpu-threshold", "150"])
        assert exit_code == shm.EXIT_ERROR

    def test_main_rejects_negative_interval(self) -> None:
        exit_code = shm.main(["--no-log-file", "--interval", "-5"])
        assert exit_code == shm.EXIT_ERROR

    def test_setup_logger_creates_parent_directory(self, tmp_path: Path) -> None:
        nested_log = tmp_path / "nested" / "dir" / "monitor.log"
        logger = shm.setup_logger(str(nested_log))
        logger.info("Test entry")
        assert nested_log.exists()
        assert "Test entry" in nested_log.read_text(encoding="utf-8")
        # Close handlers cleanly for Windows file locking
        for handler in list(logger.handlers):
            handler.close()
            logger.removeHandler(handler)


@pytest.mark.integration
class TestSystemHealthIntegration:
    """Real OS integration tests using live psutil data (no mocking)."""

    def test_collect_real_system_metrics(self) -> None:
        metrics = shm.collect_metrics(cpu_interval=0.1, top_n=3)
        assert 0.0 <= metrics.cpu_percent <= 100.0
        assert 0.0 <= metrics.memory_percent <= 100.0
        assert metrics.memory_total_mb > 0
        assert 0.0 <= metrics.disk_percent <= 100.0
        assert metrics.disk_total_gb > 0
        assert metrics.process_count > 0
        assert len(metrics.top_processes) <= 3

    def test_cli_real_single_execution_with_log(self, tmp_path: Path) -> None:
        log_file = tmp_path / "integration_sys.log"
        # Use 100% thresholds so the test checks execution without failing on host load
        exit_code = shm.main(
            [
                "--cpu-threshold", "100",
                "--memory-threshold", "100",
                "--disk-threshold", "100",
                "--cpu-interval", "0.1",
                "--log-file", str(log_file),
            ]
        )
        assert exit_code == shm.EXIT_HEALTHY
        log_text = log_file.read_text(encoding="utf-8")
        assert "CPU=" in log_text
        assert "Memory=" in log_text
        assert "Disk[" in log_text
        assert "Processes=" in log_text
