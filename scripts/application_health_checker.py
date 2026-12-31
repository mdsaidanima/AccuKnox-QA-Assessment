#!/usr/bin/env python3
"""Application Health Checker Script.

Checks the availability of an HTTP/HTTPS application URL, measures response
time, supports configurable timeout and retries, writes formatted logs, and
exits with a meaningful status code.

Exit codes:
    0: Application is UP (healthy HTTP response received).
    1: Application is DOWN (HTTP error, timeout, connection failure, or SSL error).
    2: Invalid URL or invalid command-line arguments.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Sequence
from urllib.parse import urlparse

import requests

DEFAULT_TIMEOUT = 5.0
DEFAULT_RETRIES = 3
DEFAULT_RETRY_DELAY = 1.0
DEFAULT_LOG_FILE = "logs/application_health.log"

EXIT_UP = 0
EXIT_DOWN = 1
EXIT_INVALID_INPUT = 2


@dataclass
class HealthCheckResult:
    """Structured result of checking an application URL."""

    url: str
    status: str  # "UP" or "DOWN"
    http_status_code: Optional[int]
    response_time_ms: Optional[float]
    timestamp: str
    attempts: int
    reason: str


def validate_url(url: str) -> str:
    """Validate that the supplied URL is a well-formed HTTP/HTTPS URL."""
    cleaned = (url or "").strip()
    if not cleaned:
        raise ValueError("URL must not be empty.")

    if any(ch.isspace() for ch in cleaned):
        raise ValueError(f"URL must not contain whitespace: '{cleaned}'.")

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError(
            f"Invalid URL scheme '{parsed.scheme}'. Only 'http' and 'https' are supported."
        )
    if not parsed.netloc or not parsed.hostname:
        raise ValueError(f"URL is missing a valid hostname: '{cleaned}'.")

    return cleaned


def setup_logger(
    log_file: Optional[str],
    use_stderr: bool = False,
) -> logging.Logger:
    """Configure a dedicated logger with timestamped console and file output."""
    logger = logging.getLogger("application_health_checker")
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


def is_healthy_status(
    status_code: int,
    expected_status: Optional[int] = None,
) -> bool:
    """Return True if the HTTP status code indicates a healthy application."""
    if expected_status is not None:
        return status_code == expected_status
    return 200 <= status_code < 400


def check_application(
    url: str,
    timeout: float = DEFAULT_TIMEOUT,
    retries: int = DEFAULT_RETRIES,
    retry_delay: float = DEFAULT_RETRY_DELAY,
    verify_ssl: bool = True,
    expected_status: Optional[int] = None,
    logger: Optional[logging.Logger] = None,
) -> HealthCheckResult:
    """Check whether the application at `url` is UP or DOWN with retries."""
    validated_url = validate_url(url)
    if timeout <= 0:
        raise ValueError(f"timeout must be > 0, got {timeout}.")
    if retries < 1:
        raise ValueError(f"retries must be >= 1, got {retries}.")
    if retry_delay < 0:
        raise ValueError(f"retry_delay must be >= 0, got {retry_delay}.")

    last_status_code: Optional[int] = None
    last_response_time_ms: Optional[float] = None
    last_reason = "No response received"

    for attempt in range(1, retries + 1):
        timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        start = time.perf_counter()

        try:
            response = requests.get(
                validated_url,
                timeout=timeout,
                verify=verify_ssl,
                allow_redirects=True,
                headers={"User-Agent": "AccuKnox-HealthChecker/1.0"},
            )
            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
            last_status_code = response.status_code
            last_response_time_ms = elapsed_ms

            if is_healthy_status(response.status_code, expected_status):
                return HealthCheckResult(
                    url=validated_url,
                    status="UP",
                    http_status_code=response.status_code,
                    response_time_ms=elapsed_ms,
                    timestamp=timestamp,
                    attempts=attempt,
                    reason=f"Healthy HTTP status {response.status_code}",
                )

            if expected_status is not None:
                last_reason = (
                    f"HTTP status {response.status_code} did not match "
                    f"expected status {expected_status}"
                )
            else:
                last_reason = f"Unhealthy HTTP status {response.status_code}"

        except requests.exceptions.Timeout:
            last_response_time_ms = round((time.perf_counter() - start) * 1000.0, 2)
            last_status_code = None
            last_reason = f"Request timed out after {timeout:.2f}s"

        except requests.exceptions.SSLError as exc:
            last_response_time_ms = round((time.perf_counter() - start) * 1000.0, 2)
            last_status_code = None
            last_reason = f"SSL/TLS verification failed: {exc}"

        except requests.exceptions.ConnectionError as exc:
            last_response_time_ms = round((time.perf_counter() - start) * 1000.0, 2)
            last_status_code = None
            last_reason = f"Connection failed: {exc}"

        except requests.exceptions.InvalidURL as exc:
            raise ValueError(f"Invalid URL '{validated_url}': {exc}") from exc

        except requests.exceptions.RequestException as exc:
            last_response_time_ms = round((time.perf_counter() - start) * 1000.0, 2)
            last_status_code = None
            last_reason = f"Request error: {exc}"

        if logger:
            logger.warning(
                "Attempt %d/%d failed for %s: %s",
                attempt,
                retries,
                validated_url,
                last_reason,
            )

        if attempt < retries and retry_delay > 0:
            time.sleep(retry_delay)

    return HealthCheckResult(
        url=validated_url,
        status="DOWN",
        http_status_code=last_status_code,
        response_time_ms=last_response_time_ms,
        timestamp=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        attempts=retries,
        reason=last_reason,
    )


def log_result(
    logger: logging.Logger,
    result: HealthCheckResult,
    as_json: bool = False,
) -> None:
    """Log the final health check result in text or JSON format."""
    if as_json:
        print(json.dumps(asdict(result), indent=2))
    status_display = (
        str(result.http_status_code) if result.http_status_code is not None else "N/A"
    )
    time_display = (
        f"{result.response_time_ms:.2f} ms"
        if result.response_time_ms is not None
        else "N/A"
    )
    message = (
        f"URL={result.url} | STATUS={result.status} | HTTP={status_display} | "
        f"RESPONSE_TIME={time_display} | ATTEMPTS={result.attempts} | "
        f"TIMESTAMP={result.timestamp} | REASON={result.reason}"
    )
    if result.status == "UP":
        logger.info(message)
    else:
        logger.error(message)


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line argument parser."""
    parser = argparse.ArgumentParser(
        description="Check if an HTTP/HTTPS application URL is UP or DOWN.",
    )
    parser.add_argument(
        "url",
        type=str,
        help="Target application URL (e.g., http://localhost:4499).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help=f"Request timeout in seconds (default: {DEFAULT_TIMEOUT}).",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=DEFAULT_RETRIES,
        help=f"Total number of attempts before marking DOWN (default: {DEFAULT_RETRIES}).",
    )
    parser.add_argument(
        "--retry-delay",
        type=float,
        default=DEFAULT_RETRY_DELAY,
        help=f"Delay in seconds between retries (default: {DEFAULT_RETRY_DELAY}).",
    )
    parser.add_argument(
        "--expected-status",
        type=int,
        default=None,
        help="Require an exact HTTP status code (default: any 2xx or 3xx).",
    )
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="Disable TLS certificate verification (for local self-signed certs only).",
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
        help="Print structured JSON result to stdout.",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entry point."""
    parser = build_parser()
    args = parser.parse_args(argv)

    log_file = None if args.no_log_file else args.log_file
    try:
        logger = setup_logger(log_file, use_stderr=args.json)
    except OSError as exc:
        print(f"Error: Failed to initialize log file '{log_file}': {exc}", file=sys.stderr)
        return EXIT_INVALID_INPUT

    if args.expected_status is not None and not (100 <= args.expected_status <= 599):
        logger.error("Invalid --expected-status value: %s (must be 100-599).", args.expected_status)
        return EXIT_INVALID_INPUT

    if args.insecure:
        logger.warning(
            "TLS certificate verification is DISABLED (--insecure). "
            "Use only for local self-signed certificates."
        )

    try:
        result = check_application(
            url=args.url,
            timeout=args.timeout,
            retries=args.retries,
            retry_delay=args.retry_delay,
            verify_ssl=not args.insecure,
            expected_status=args.expected_status,
            logger=logger,
        )
    except ValueError as exc:
        logger.error("Invalid input: %s", exc)
        return EXIT_INVALID_INPUT

    log_result(logger, result, as_json=args.json)
    return EXIT_UP if result.status == "UP" else EXIT_DOWN


if __name__ == "__main__":
    sys.exit(main())
