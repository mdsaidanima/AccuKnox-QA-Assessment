"""Tests for scripts/application_health_checker.py.

Mocked unit tests validate URL parsing, status evaluation, retries, timeout /
connection / SSL error handling, exit codes, and log formatting.

Integration tests (marked with `@pytest.mark.integration`) spin up a real
in-process HTTPServer on `127.0.0.1` with an ephemeral port to verify genuine
HTTP requests, error status handling, and connection refusal behavior.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests

from scripts import application_health_checker as ahc


class TestURLValidation:
    """Unit tests for URL validation and edge cases."""

    @pytest.mark.parametrize(
        "valid_url",
        [
            "http://localhost:4499",
            "https://wisecow.local/",
            "http://127.0.0.1:8080/health?check=1",
        ],
    )
    def test_valid_urls_pass(self, valid_url: str) -> None:
        assert ahc.validate_url(valid_url) == valid_url

    @pytest.mark.parametrize(
        "invalid_url",
        [
            "",
            "   ",
            "localhost:4499",
            "ftp://example.com/file",
            "http://",
            "https:///path",
            "http://example .com",
            "not-a-url",
        ],
    )
    def test_invalid_urls_raise_value_error(self, invalid_url: str) -> None:
        with pytest.raises(ValueError):
            ahc.validate_url(invalid_url)


class TestCheckApplicationMocked:
    """Mocked unit tests for HTTP status handling, retries, and exceptions."""

    @patch("scripts.application_health_checker.requests.get")
    def test_http_200_reports_up(self, mock_get: MagicMock) -> None:
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_get.return_value = mock_response

        result = ahc.check_application("http://example.com", timeout=3.0, retries=2)
        assert result.status == "UP"
        assert result.http_status_code == 200
        assert result.attempts == 1
        assert result.response_time_ms is not None
        assert result.response_time_ms >= 0
        mock_get.assert_called_once()

    @pytest.mark.parametrize("status_code", [200, 201, 204, 301, 302, 399])
    @patch("scripts.application_health_checker.requests.get")
    def test_2xx_and_3xx_default_healthy(
        self, mock_get: MagicMock, status_code: int
    ) -> None:
        mock_response = MagicMock()
        mock_response.status_code = status_code
        mock_get.return_value = mock_response

        result = ahc.check_application("http://example.com", retries=1)
        assert result.status == "UP"
        assert result.http_status_code == status_code

    @pytest.mark.parametrize("status_code", [400, 401, 403, 404, 500, 502, 503])
    @patch("scripts.application_health_checker.requests.get")
    def test_4xx_and_5xx_report_down(
        self, mock_get: MagicMock, status_code: int
    ) -> None:
        mock_response = MagicMock()
        mock_response.status_code = status_code
        mock_get.return_value = mock_response

        result = ahc.check_application("http://example.com", retries=1, retry_delay=0)
        assert result.status == "DOWN"
        assert result.http_status_code == status_code
        assert str(status_code) in result.reason

    @patch("scripts.application_health_checker.requests.get")
    def test_expected_status_exact_match(self, mock_get: MagicMock) -> None:
        mock_response = MagicMock()
        mock_response.status_code = 204
        mock_get.return_value = mock_response

        result = ahc.check_application(
            "http://example.com", retries=1, expected_status=200
        )
        assert result.status == "DOWN"
        assert "expected status 200" in result.reason

    @patch("scripts.application_health_checker.requests.get")
    def test_connection_error_retries_and_reports_down(
        self, mock_get: MagicMock
    ) -> None:
        mock_get.side_effect = requests.exceptions.ConnectionError("refused")

        result = ahc.check_application("http://example.com", retries=3, retry_delay=0)
        assert result.status == "DOWN"
        assert result.http_status_code is None
        assert result.attempts == 3
        assert "Connection failed" in result.reason
        assert mock_get.call_count == 3

    @patch("scripts.application_health_checker.requests.get")
    def test_timeout_reports_down(self, mock_get: MagicMock) -> None:
        mock_get.side_effect = requests.exceptions.Timeout("timed out")

        result = ahc.check_application(
            "http://example.com", timeout=2.5, retries=2, retry_delay=0
        )
        assert result.status == "DOWN"
        assert result.attempts == 2
        assert "timed out after 2.50s" in result.reason

    @patch("scripts.application_health_checker.requests.get")
    def test_ssl_error_reports_down(self, mock_get: MagicMock) -> None:
        mock_get.side_effect = requests.exceptions.SSLError("self-signed cert")

        result = ahc.check_application("https://wisecow.local", retries=1, retry_delay=0)
        assert result.status == "DOWN"
        assert "SSL/TLS verification failed" in result.reason

    @patch("scripts.application_health_checker.requests.get")
    def test_retry_recovers_on_third_attempt(self, mock_get: MagicMock) -> None:
        ok_response = MagicMock()
        ok_response.status_code = 200
        mock_get.side_effect = [
            requests.exceptions.Timeout("first timeout"),
            requests.exceptions.ConnectionError("transient reset"),
            ok_response,
        ]

        result = ahc.check_application("http://example.com", retries=3, retry_delay=0)
        assert result.status == "UP"
        assert result.attempts == 3
        assert mock_get.call_count == 3

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"timeout": 0},
            {"timeout": -1},
            {"retries": 0},
            {"retry_delay": -0.5},
        ],
    )
    def test_invalid_numeric_parameters_raise(self, kwargs: dict) -> None:
        with pytest.raises(ValueError):
            ahc.check_application("http://example.com", **kwargs)


class TestCLIMocked:
    """Mocked unit tests for CLI exit codes, JSON output, and logging."""

    @patch("scripts.application_health_checker.requests.get")
    def test_main_up_returns_zero_and_writes_log(
        self, mock_get: MagicMock, tmp_path: Path
    ) -> None:
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_get.return_value = mock_response
        log_file = tmp_path / "app.log"

        exit_code = ahc.main(["http://localhost:4499", "--log-file", str(log_file)])
        assert exit_code == ahc.EXIT_UP
        text = log_file.read_text(encoding="utf-8")
        assert "STATUS=UP" in text
        assert "HTTP=200" in text

    @patch("scripts.application_health_checker.requests.get")
    def test_main_down_returns_one(self, mock_get: MagicMock) -> None:
        mock_response = MagicMock()
        mock_response.status_code = 503
        mock_get.return_value = mock_response

        exit_code = ahc.main(
            ["http://localhost:4499", "--retries", "1", "--no-log-file"]
        )
        assert exit_code == ahc.EXIT_DOWN

    def test_main_invalid_url_returns_two(self) -> None:
        exit_code = ahc.main(["not-a-valid-url", "--no-log-file"])
        assert exit_code == ahc.EXIT_INVALID_INPUT

    def test_main_invalid_expected_status_returns_two(self) -> None:
        exit_code = ahc.main(
            ["http://localhost:4499", "--expected-status", "999", "--no-log-file"]
        )
        assert exit_code == ahc.EXIT_INVALID_INPUT

    @patch("scripts.application_health_checker.requests.get")
    def test_main_json_output_contains_fields(
        self, mock_get: MagicMock, capsys: pytest.CaptureFixture[str]
    ) -> None:
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_get.return_value = mock_response

        exit_code = ahc.main(["http://localhost:4499", "--json", "--no-log-file"])
        assert exit_code == ahc.EXIT_UP
        stdout = capsys.readouterr().out
        data = json.loads(stdout)
        assert data["status"] == "UP"
        assert data["http_status_code"] == 200
        assert "response_time_ms" in data
        assert "timestamp" in data


class _LocalTestHandler(BaseHTTPRequestHandler):
    """Minimal local HTTP handler for integration testing."""

    def do_GET(self) -> None:
        if self.path == "/error":
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b"Internal error")
        elif self.path == "/slow":
            import time

            time.sleep(0.5)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Too slow")
        else:
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<pre>Test Cow Says Hi</pre>")

    def log_message(self, format: str, *args: object) -> None:
        # Silence test server stdout noise
        return


@pytest.mark.integration
class TestApplicationHealthIntegration:
    """Real localhost HTTPServer integration tests (no mocking)."""

    @pytest.fixture(autouse=True)
    def bypass_proxy_for_loopback(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Ensure proxied environments (CI/corporate/sandbox) hit localhost directly
        monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
        monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")

    @pytest.fixture
    def local_server(self):
        server = HTTPServer(("127.0.0.1", 0), _LocalTestHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{port}"
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_real_http_200_is_up(self, local_server: str) -> None:
        result = ahc.check_application(local_server, timeout=3.0, retries=1)
        assert result.status == "UP"
        assert result.http_status_code == 200
        assert result.response_time_ms is not None

    def test_real_http_500_is_down(self, local_server: str) -> None:
        result = ahc.check_application(
            f"{local_server}/error", timeout=3.0, retries=1, retry_delay=0
        )
        assert result.status == "DOWN"
        assert result.http_status_code == 500

    def test_real_timeout_is_down(self, local_server: str) -> None:
        result = ahc.check_application(
            f"{local_server}/slow", timeout=0.1, retries=1, retry_delay=0
        )
        assert result.status == "DOWN"
        assert result.http_status_code is None
        assert "timed out" in result.reason

    def test_real_closed_port_connection_failure(self) -> None:
        # Bind an ephemeral port, then close it so connection is guaranteed refused.
        # Use a 5.0s timeout because Windows TCP loopback refusal takes ~2s.
        temp_server = HTTPServer(("127.0.0.1", 0), _LocalTestHandler)
        closed_port = temp_server.server_address[1]
        temp_server.server_close()

        result = ahc.check_application(
            f"http://127.0.0.1:{closed_port}", timeout=5.0, retries=1, retry_delay=0
        )
        assert result.status == "DOWN"
        assert result.http_status_code is None
        assert "Connection failed" in result.reason
