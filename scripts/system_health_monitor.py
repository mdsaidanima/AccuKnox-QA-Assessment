#!/usr/bin/env python3
"""System Health Monitoring Script.

Monitors CPU utilization, memory utilization, disk usage, and running process
count against configurable thresholds (default 80% for utilization metrics).
Generates clear console alerts and timestamped log entries.

Designed primarily for Linux hosts, while remaining runnable cross-platform
(using `psutil`) so unit tests and basic local checks can execute on Windows too.

Exit codes:
    0: All monitored metrics are within configured thresholds.
    1: One or more thresholds were exceeded (alert condition).
    2: Invalid arguments or fatal monitoring error.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import platform
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional, Sequence

import psutil

DEFAULT_THRESHOLD = 80.0
DEFAULT_LOG_FILE = "logs/system_health.log"
EXIT_HEALTHY = 0
EXIT_ALERT = 1
EXIT_ERROR = 2


@dataclass
class SystemMetrics:
    """Snapshot of collected system health metrics."""

    timestamp: str
    hostname: str
    os_name: str
    cpu_percent: float
    memory_percent: float
    memory_used_mb: float
    memory_total_mb: float
    disk_path: str
    disk_percent: float
    disk_used_gb: float
    disk_total_gb: float
    process_count: int
    top_processes: List[dict]


@dataclass
class ThresholdConfig:
    """Configurable alert thresholds."""

    cpu_threshold: float = DEFAULT_THRESHOLD
    memory_threshold: float = DEFAULT_THRESHOLD
    disk_threshold: float = DEFAULT_THRESHOLD
    max_processes: Optional[int] = None


@dataclass
class Alert:
    """Represents a threshold violation alert."""

    metric: str
    value: float
    threshold: float
    unit: str
    message: str


def default_disk_path() -> str:
    """Return the root filesystem path for the current OS (`/` on Linux)."""
    return os.path.abspath(os.sep)


def setup_logger(
    log_file: Optional[str],
    use_stderr: bool = False,
) -> logging.Logger:
    """Configure a dedicated logger with timestamped console and file output."""
    logger = logging.getLogger("system_health_monitor")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    logger.propagate = False

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    console_handler = logging.StreamHandler(sys.stderr if use_stderr else sys.stdout)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    if log_file:
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_path, encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    return logger


def validate_thresholds(config: ThresholdConfig) -> None:
    """Validate that utilization thresholds are between 0 and 100 inclusive."""
    for name, value in (
        ("cpu_threshold", config.cpu_threshold),
        ("memory_threshold", config.memory_threshold),
        ("disk_threshold", config.disk_threshold),
    ):
        if not (0.0 <= value <= 100.0):
            raise ValueError(f"{name} must be between 0 and 100, got {value}.")

    if config.max_processes is not None and config.max_processes <= 0:
        raise ValueError(
            f"max_processes must be a positive integer, got {config.max_processes}."
        )


def collect_top_processes(limit: int = 5) -> List[dict]:
    """Return the top processes sorted by memory percentage descending."""
    if limit <= 0:
        return []

    processes: List[dict] = []
    for proc in psutil.process_iter(attrs=["pid", "name", "memory_percent"]):
        try:
            info = proc.info
            mem_pct = info.get("memory_percent") or 0.0
            processes.append(
                {
                    "pid": info.get("pid"),
                    "name": info.get("name") or "unknown",
                    "memory_percent": round(float(mem_pct), 2),
                }
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            # Processes can exit or deny inspection between iteration and access.
            continue

    processes.sort(key=lambda item: item["memory_percent"], reverse=True)
    return processes[:limit]


def collect_metrics(
    disk_path: Optional[str] = None,
    cpu_interval: float = 1.0,
    top_n: int = 5,
) -> SystemMetrics:
    """Collect CPU, memory, disk, and process metrics from the system."""
    target_disk = disk_path or default_disk_path()
    if not os.path.exists(target_disk):
        raise FileNotFoundError(f"Disk path does not exist: {target_disk}")

    cpu_pct = float(psutil.cpu_percent(interval=cpu_interval))
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage(target_disk)
    pids = psutil.pids()

    return SystemMetrics(
        timestamp=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        hostname=platform.node() or "unknown-host",
        os_name=platform.system(),
        cpu_percent=round(cpu_pct, 2),
        memory_percent=round(float(vm.percent), 2),
        memory_used_mb=round(vm.used / (1024 * 1024), 2),
        memory_total_mb=round(vm.total / (1024 * 1024), 2),
        disk_path=target_disk,
        disk_percent=round(float(disk.percent), 2),
        disk_used_gb=round(disk.used / (1024 * 1024 * 1024), 2),
        disk_total_gb=round(disk.total / (1024 * 1024 * 1024), 2),
        process_count=len(pids),
        top_processes=collect_top_processes(limit=top_n),
    )


def evaluate_thresholds(
    metrics: SystemMetrics,
    config: ThresholdConfig,
) -> List[Alert]:
    """Compare collected metrics against configured thresholds.

    Triggers an alert when a metric is strictly greater than its threshold.
    """
    alerts: List[Alert] = []

    checks = [
        ("CPU", metrics.cpu_percent, config.cpu_threshold, "%"),
        ("Memory", metrics.memory_percent, config.memory_threshold, "%"),
        (f"Disk ({metrics.disk_path})", metrics.disk_percent, config.disk_threshold, "%"),
    ]
    for label, value, threshold, unit in checks:
        if value > threshold:
            alerts.append(
                Alert(
                    metric=label,
                    value=value,
                    threshold=threshold,
                    unit=unit,
                    message=(
                        f"ALERT: {label} usage is {value:.2f}{unit}, "
                        f"exceeding threshold of {threshold:.2f}{unit}."
                    ),
                )
            )

    if config.max_processes is not None and metrics.process_count > config.max_processes:
        alerts.append(
            Alert(
                metric="Processes",
                value=float(metrics.process_count),
                threshold=float(config.max_processes),
                unit="",
                message=(
                    f"ALERT: Running process count is {metrics.process_count}, "
                    f"exceeding threshold of {config.max_processes}."
                ),
            )
        )

    return alerts


def log_report(
    logger: logging.Logger,
    metrics: SystemMetrics,
    alerts: List[Alert],
    config: ThresholdConfig,
    as_json: bool = False,
) -> None:
    """Emit a structured monitoring report and any triggered alerts."""
    if as_json:
        payload = {
            "metrics": asdict(metrics),
            "thresholds": asdict(config),
            "alerts": [asdict(alert) for alert in alerts],
            "status": "ALERT" if alerts else "OK",
        }
        print(json.dumps(payload, indent=2))
        if alerts:
            for alert in alerts:
                logger.warning(alert.message)
        else:
            logger.info("System health check OK (host=%s).", metrics.hostname)
        return

    logger.info(
        "Host=%s (%s) | CPU=%.2f%% (limit %.2f%%) | Memory=%.2f%% "
        "(%.1f/%.1f MB, limit %.2f%%) | Disk[%s]=%.2f%% "
        "(%.2f/%.2f GB, limit %.2f%%) | Processes=%d",
        metrics.hostname,
        metrics.os_name,
        metrics.cpu_percent,
        config.cpu_threshold,
        metrics.memory_percent,
        metrics.memory_used_mb,
        metrics.memory_total_mb,
        config.memory_threshold,
        metrics.disk_path,
        metrics.disk_percent,
        metrics.disk_used_gb,
        metrics.disk_total_gb,
        config.disk_threshold,
        metrics.process_count,
    )

    if metrics.top_processes:
        top_summary = ", ".join(
            f"{p['name']}(pid={p['pid']}, mem={p['memory_percent']:.2f}%)"
            for p in metrics.top_processes
        )
        logger.info("Top processes by memory: %s", top_summary)

    if alerts:
        for alert in alerts:
            logger.warning(alert.message)
    else:
        logger.info("Status: OK - All monitored metrics are within thresholds.")


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line argument parser."""
    parser = argparse.ArgumentParser(
        description="Monitor system CPU, memory, disk usage, and running processes.",
    )
    parser.add_argument(
        "--cpu-threshold",
        type=float,
        default=DEFAULT_THRESHOLD,
        help=f"CPU utilization alert threshold %% (default: {DEFAULT_THRESHOLD}).",
    )
    parser.add_argument(
        "--memory-threshold",
        type=float,
        default=DEFAULT_THRESHOLD,
        help=f"Memory utilization alert threshold %% (default: {DEFAULT_THRESHOLD}).",
    )
    parser.add_argument(
        "--disk-threshold",
        type=float,
        default=DEFAULT_THRESHOLD,
        help=f"Disk utilization alert threshold %% (default: {DEFAULT_THRESHOLD}).",
    )
    parser.add_argument(
        "--max-processes",
        type=int,
        default=None,
        help="Optional maximum allowed running process count.",
    )
    parser.add_argument(
        "--disk-path",
        type=str,
        default=None,
        help="Filesystem path to check (default: '/' on Linux, system root on Windows).",
    )
    parser.add_argument(
        "--cpu-interval",
        type=float,
        default=1.0,
        help="Seconds to sample CPU utilization (default: 1.0).",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=0.0,
        help="Repeat interval in seconds for continuous monitoring (0 = single run).",
    )
    parser.add_argument(
        "--iterations",
        type=int,
        default=0,
        help="Max checks in continuous mode (0 = run until Ctrl+C).",
    )
    parser.add_argument(
        "--top-processes",
        type=int,
        default=5,
        help="Number of top memory-consuming processes to display (default: 5).",
    )
    parser.add_argument(
        "--log-file",
        type=str,
        default=DEFAULT_LOG_FILE,
        help=f"Path to log file (default: {DEFAULT_LOG_FILE}).",
    )
    parser.add_argument(
        "--no-log-file",
        action="store_true",
        help="Disable writing logs to a file.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print structured JSON snapshot to stdout.",
    )
    return parser


def run_once(
    config: ThresholdConfig,
    logger: logging.Logger,
    disk_path: Optional[str] = None,
    cpu_interval: float = 1.0,
    top_n: int = 5,
    as_json: bool = False,
) -> List[Alert]:
    """Execute one monitoring cycle and return any alerts detected."""
    metrics = collect_metrics(
        disk_path=disk_path,
        cpu_interval=cpu_interval,
        top_n=top_n,
    )
    alerts = evaluate_thresholds(metrics, config)
    log_report(logger, metrics, alerts, config, as_json=as_json)
    return alerts


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entry point."""
    import time

    parser = build_parser()
    args = parser.parse_args(argv)

    if args.interval < 0:
        print("Error: --interval must be >= 0.", file=sys.stderr)
        return EXIT_ERROR
    if args.iterations < 0:
        print("Error: --iterations must be >= 0.", file=sys.stderr)
        return EXIT_ERROR
    if args.cpu_interval < 0:
        print("Error: --cpu-interval must be >= 0.", file=sys.stderr)
        return EXIT_ERROR

    config = ThresholdConfig(
        cpu_threshold=args.cpu_threshold,
        memory_threshold=args.memory_threshold,
        disk_threshold=args.disk_threshold,
        max_processes=args.max_processes,
    )
    try:
        validate_thresholds(config)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_ERROR

    log_file = None if args.no_log_file else args.log_file
    try:
        logger = setup_logger(log_file, use_stderr=args.json)
    except OSError as exc:
        print(f"Error: Failed to initialize log file '{log_file}': {exc}", file=sys.stderr)
        return EXIT_ERROR

    if platform.system() != "Linux":
        logger.info(
            "Running on %s (psutil cross-platform mode). Primary target is Linux.",
            platform.system(),
        )

    any_alert = False
    completed = 0

    try:
        while True:
            alerts = run_once(
                config=config,
                logger=logger,
                disk_path=args.disk_path,
                cpu_interval=args.cpu_interval,
                top_n=args.top_processes,
                as_json=args.json,
            )
            if alerts:
                any_alert = True

            completed += 1
            if args.interval == 0:
                break
            if args.iterations > 0 and completed >= args.iterations:
                break

            logger.info("Sleeping %.1f second(s) before next check...", args.interval)
            time.sleep(args.interval)
    except KeyboardInterrupt:
        logger.info("Continuous monitoring stopped by user (KeyboardInterrupt).")
    except (FileNotFoundError, PermissionError, OSError, psutil.Error) as exc:
        logger.error("Monitoring failed: %s", exc)
        return EXIT_ERROR

    return EXIT_ALERT if any_alert else EXIT_HEALTHY


if __name__ == "__main__":
    sys.exit(main())
