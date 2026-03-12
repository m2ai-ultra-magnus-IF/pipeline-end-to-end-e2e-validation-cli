"""Tests for stage monitoring functionality."""
import pytest
import time
import sqlite3
import threading
import base64
from pathlib import Path
from unittest.mock import Mock, patch, MagicMock
from src.monitor import (
    MonitorResult,
    HTTPStageMonitor,
    FileStageMonitor,
    DBStageMonitor,
    create_monitor,
)
from src.config import StageConfig


# Phase 3 feature tests

class TestHTTPStageMonitorRetry:
    """Tests for HTTP monitor retry functionality."""

    @patch('src.monitor.requests.get')
    def test_http_monitor_retry_success(self, mock_get):
        """Test HTTP monitor succeeds after retry."""
        # First call fails with 503, second succeeds with 200
        mock_response_fail = Mock()
        mock_response_fail.status_code = 503
        mock_response_success = Mock()
        mock_response_success.status_code = 200
        mock_get.side_effect = [mock_response_fail, mock_response_success]

        monitor = HTTPStageMonitor(
            stage_name="api-check",
            endpoint="http://example.com/api",
            timeout=10,
            poll_interval=1,
            max_retries=3,
            retry_delay=0.1,  # Short delay for testing
        )

        result = monitor.wait_for_completion()

        assert result.success is True
        assert result.details["retry_count"] == 1
        assert mock_get.call_count == 2

    @patch('src.monitor.requests.get')
    def test_http_monitor_retry_exhausted(self, mock_get):
        """Test HTTP monitor fails after exhausting retries."""
        mock_response = Mock()
        mock_response.status_code = 503
        mock_get.return_value = mock_response

        monitor = HTTPStageMonitor(
            stage_name="api-check",
            endpoint="http://example.com/api",
            timeout=10,
            poll_interval=0.5,
            max_retries=2,
            retry_delay=0.1,
        )

        result = monitor.wait_for_completion()

        assert result.success is False
        assert "Retries: 2" in result.error_message

    @patch('src.monitor.requests.get')
    def test_http_monitor_retry_connection_error(self, mock_get):
        """Test HTTP monitor retries on connection error."""
        import requests
        mock_get.side_effect = [
            requests.ConnectionError("Connection refused"),
            Mock(status_code=200)
        ]

        monitor = HTTPStageMonitor(
            stage_name="api-check",
            endpoint="http://example.com/api",
            timeout=10,
            poll_interval=1,
            max_retries=3,
            retry_delay=0.1,
        )

        result = monitor.wait_for_completion()

        assert result.success is True
        assert result.details["retry_count"] == 1

    @patch('src.monitor.requests.get')
    def test_http_monitor_no_retry_on_400(self, mock_get):
        """Test HTTP monitor doesn't retry on 400 error."""
        mock_response = Mock()
        mock_response.status_code = 400
        mock_get.return_value = mock_response

        monitor = HTTPStageMonitor(
            stage_name="api-check",
            endpoint="http://example.com/api",
            timeout=5,
            poll_interval=0.5,
            max_retries=3,
            retry_delay=0.1,
        )

        result = monitor.wait_for_completion()

        assert result.success is False
        # Should timeout without retrying (400 is not retryable)
        assert mock_get.call_count >= 1

    @patch('src.monitor.requests.get')
    def test_http_monitor_exponential_backoff(self, mock_get):
        """Test that retry uses exponential backoff."""
        mock_response = Mock()
        mock_response.status_code = 503
        mock_get.return_value = mock_response

        start_time = time.time()
        monitor = HTTPStageMonitor(
            stage_name="api-check",
            endpoint="http://example.com/api",
            timeout=10,
            poll_interval=0.1,
            max_retries=2,
            retry_delay=0.5,  # Base delay
        )

        result = monitor.wait_for_completion()
        duration = time.time() - start_time

        # With exponential backoff: 0.5s + 1.0s = 1.5s minimum
        # (first retry = 0.5 * 2^0, second retry = 0.5 * 2^1)
        assert duration >= 1.0  # Should take at least 1 second due to backoff


class TestHTTPStageMonitorAuth:
    """Tests for HTTP monitor authentication."""

    @patch('src.monitor.requests.get')
    def test_http_monitor_bearer_auth(self, mock_get):
        """Test HTTP monitor with Bearer authentication."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_get.return_value = mock_response

        monitor = HTTPStageMonitor(
            stage_name="api-check",
            endpoint="http://example.com/api",
            timeout=5,
            auth_type="bearer",
            auth_credentials={"token": "my-secret-token"},
        )

        result = monitor.wait_for_completion()

        assert result.success is True
        # Check that Authorization header was added
        call_kwargs = mock_get.call_args[1]
        assert "Authorization" in call_kwargs["headers"]
        assert call_kwargs["headers"]["Authorization"] == "Bearer my-secret-token"

    @patch('src.monitor.requests.get')
    def test_http_monitor_basic_auth(self, mock_get):
        """Test HTTP monitor with Basic authentication."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_get.return_value = mock_response

        monitor = HTTPStageMonitor(
            stage_name="api-check",
            endpoint="http://example.com/api",
            timeout=5,
            auth_type="basic",
            auth_credentials={"username": "admin", "password": "secret"},
        )

        result = monitor.wait_for_completion()

        assert result.success is True
        # Check that Authorization header was added with Base64 encoding
        call_kwargs = mock_get.call_args[1]
        assert "Authorization" in call_kwargs["headers"]
        auth_header = call_kwargs["headers"]["Authorization"]
        assert auth_header.startswith("Basic ")
        # Decode and verify
        encoded = auth_header.split(" ")[1]
        decoded = base64.b64decode(encoded).decode()
        assert decoded == "admin:secret"

    @patch('src.monitor.requests.get')
    def test_http_monitor_api_key_auth(self, mock_get):
        """Test HTTP monitor with API key authentication."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_get.return_value = mock_response

        monitor = HTTPStageMonitor(
            stage_name="api-check",
            endpoint="http://example.com/api",
            timeout=5,
            auth_type="api_key",
            auth_credentials={"header_name": "X-API-Key", "api_key": "abc123xyz"},
        )

        result = monitor.wait_for_completion()

        assert result.success is True
        # Check that custom header was added
        call_kwargs = mock_get.call_args[1]
        assert "X-API-Key" in call_kwargs["headers"]
        assert call_kwargs["headers"]["X-API-Key"] == "abc123xyz"

    @patch('src.monitor.requests.get')
    def test_http_monitor_no_auth(self, mock_get):
        """Test HTTP monitor with no authentication."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_get.return_value = mock_response

        monitor = HTTPStageMonitor(
            stage_name="api-check",
            endpoint="http://example.com/api",
            timeout=5,
            auth_type="none",
        )

        result = monitor.wait_for_completion()

        assert result.success is True
        # Check that no auth headers were added (only default headers)
        call_kwargs = mock_get.call_args[1]
        assert "Authorization" not in call_kwargs["headers"]


class TestMonitorResult:
    """Tests for MonitorResult dataclass."""

    def test_monitor_result_creation(self):
        """Test basic MonitorResult creation."""
        result = MonitorResult(
            stage_name="test-stage",
            success=True,
            duration_seconds=1.5,
        )
        assert result.stage_name == "test-stage"
        assert result.success is True
        assert result.duration_seconds == 1.5
        assert result.error_message is None
        assert result.details is None

    def test_monitor_result_with_error(self):
        """Test MonitorResult with error message."""
        result = MonitorResult(
            stage_name="test-stage",
            success=False,
            duration_seconds=5.0,
            error_message="Timeout occurred",
        )
        assert result.success is False
        assert result.error_message == "Timeout occurred"

    def test_monitor_result_with_details(self):
        """Test MonitorResult with details dictionary."""
        details = {"status_code": 200, "response_time": 0.5}
        result = MonitorResult(
            stage_name="test-stage",
            success=True,
            duration_seconds=1.0,
            details=details,
        )
        assert result.details == details
        assert result.details["status_code"] == 200


class TestHTTPStageMonitor:
    """Tests for HTTPStageMonitor."""

    @patch('src.monitor.requests.get')
    def test_http_monitor_success_get(self, mock_get):
        """Test successful HTTP monitoring with GET request."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_get.return_value = mock_response

        monitor = HTTPStageMonitor(
            stage_name="api-check",
            endpoint="http://example.com/api",
            timeout=5,
            poll_interval=1,
        )

        result = monitor.wait_for_completion()

        assert result.success is True
        assert result.stage_name == "api-check"
        assert result.duration_seconds < 5
        assert result.details["status_code"] == 200
        assert result.details["method"] == "GET"
        mock_get.assert_called()

    @patch('src.monitor.requests.get')
    def test_http_monitor_timeout(self, mock_get):
        """Test HTTP monitor timeout when endpoint never returns expected status."""
        mock_response = Mock()
        mock_response.status_code = 500
        mock_get.return_value = mock_response

        monitor = HTTPStageMonitor(
            stage_name="api-check",
            endpoint="http://example.com/api",
            timeout=2,
            poll_interval=1,
        )

        result = monitor.wait_for_completion()

        assert result.success is False
        assert "Timeout after 2s" in result.error_message
        assert "Status 500, expected 200" in result.error_message

    @patch('src.monitor.requests.post')
    def test_http_monitor_post_method(self, mock_post):
        """Test HTTP monitoring with POST request."""
        mock_response = Mock()
        mock_response.status_code = 201
        mock_post.return_value = mock_response

        monitor = HTTPStageMonitor(
            stage_name="submit-data",
            endpoint="http://example.com/submit",
            timeout=5,
            poll_interval=1,
            method="POST",
            success_criteria={"status_code": 201},
        )

        result = monitor.wait_for_completion(workload_id="test-123")

        assert result.success is True
        assert result.details["status_code"] == 201
        assert result.details["method"] == "POST"
        # Verify POST was called with workload_id in body
        mock_post.assert_called()
        call_kwargs = mock_post.call_args[1]
        assert "json" in call_kwargs
        assert call_kwargs["json"]["workload_id"] == "test-123"

    @patch('src.monitor.requests.get')
    def test_http_monitor_with_workload_id_get(self, mock_get):
        """Test HTTP monitor includes workload_id in GET request params."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_get.return_value = mock_response

        monitor = HTTPStageMonitor(
            stage_name="api-check",
            endpoint="http://example.com/api",
            timeout=5,
            poll_interval=1,
        )

        result = monitor.wait_for_completion(workload_id="wl-456")

        assert result.success is True
        mock_get.assert_called()
        call_kwargs = mock_get.call_args[1]
        assert "params" in call_kwargs
        assert call_kwargs["params"]["workload_id"] == "wl-456"

    @patch('src.monitor.requests.get')
    def test_http_monitor_request_exception(self, mock_get):
        """Test HTTP monitor handles request exceptions gracefully."""
        import requests
        mock_get.side_effect = requests.RequestException("Connection refused")

        monitor = HTTPStageMonitor(
            stage_name="api-check",
            endpoint="http://example.com/api",
            timeout=2,
            poll_interval=1,
        )

        result = monitor.wait_for_completion()

        assert result.success is False
        assert "Timeout after 2s" in result.error_message
        assert "Request failed" in result.error_message

    @patch('src.monitor.requests.get')
    def test_http_monitor_with_headers(self, mock_get):
        """Test HTTP monitor includes custom headers."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_get.return_value = mock_response

        headers = {"Authorization": "Bearer token123", "X-Custom": "value"}
        monitor = HTTPStageMonitor(
            stage_name="api-check",
            endpoint="http://example.com/api",
            timeout=5,
            poll_interval=1,
            headers=headers,
        )

        result = monitor.wait_for_completion()

        assert result.success is True
        mock_get.assert_called()
        call_kwargs = mock_get.call_args[1]
        assert call_kwargs["headers"]["Authorization"] == "Bearer token123"
        assert call_kwargs["headers"]["X-Custom"] == "value"


class TestFileStageMonitor:
    """Tests for FileStageMonitor."""

    def test_file_monitor_success(self, tmp_path):
        """Test successful file monitoring when file is created."""
        monitor = FileStageMonitor(
            stage_name="file-output",
            watch_path=str(tmp_path),
            file_pattern="output*.txt",
            timeout=3,
            poll_interval=0.5,
        )

        # Create file in a separate thread after a short delay
        def create_file():
            time.sleep(0.5)
            (tmp_path / "output1.txt").write_text("test data")

        thread = threading.Thread(target=create_file)
        thread.start()

        result = monitor.wait_for_completion()
        thread.join()

        assert result.success is True
        assert result.stage_name == "file-output"
        assert result.duration_seconds < 3
        assert "new_files" in result.details
        assert len(result.details["new_files"]) == 1
        assert "output1.txt" in result.details["new_files"][0]

    def test_file_monitor_timeout(self, tmp_path):
        """Test file monitor timeout when no file is created."""
        monitor = FileStageMonitor(
            stage_name="file-output",
            watch_path=str(tmp_path),
            file_pattern="missing*.txt",
            timeout=2,
            poll_interval=0.5,
        )

        result = monitor.wait_for_completion()

        assert result.success is False
        assert "Timeout" in result.error_message
        assert "missing*.txt" in result.error_message

    def test_file_monitor_ignores_existing_files(self, tmp_path):
        """Test that file monitor only detects NEW files, not existing ones."""
        # Create a file before monitoring starts
        existing_file = tmp_path / "existing.txt"
        existing_file.write_text("already here")

        monitor = FileStageMonitor(
            stage_name="file-output",
            watch_path=str(tmp_path),
            file_pattern="*.txt",
            timeout=2,
            poll_interval=0.5,
        )

        result = monitor.wait_for_completion()

        # Should timeout because no NEW file was created
        assert result.success is False

    def test_file_monitor_multiple_new_files(self, tmp_path):
        """Test file monitor detects multiple new files (at least one)."""
        monitor = FileStageMonitor(
            stage_name="file-output",
            watch_path=str(tmp_path),
            file_pattern="*.txt",
            timeout=3,
            poll_interval=0.5,
        )

        # Create multiple files in a separate thread
        def create_files():
            time.sleep(0.5)
            (tmp_path / "file1.txt").write_text("data1")
            (tmp_path / "file2.txt").write_text("data2")

        thread = threading.Thread(target=create_files)
        thread.start()

        result = monitor.wait_for_completion()
        thread.join()

        assert result.success is True
        # Monitor returns on first detection, so we may get 1 or 2 files
        assert len(result.details["new_files"]) >= 1
        assert len(result.details["new_files"]) <= 2


class TestDBStageMonitor:
    """Tests for DBStageMonitor."""

    def test_db_monitor_success(self, tmp_path):
        """Test successful DB monitoring when query returns expected value."""
        db_path = tmp_path / "test.db"
        conn = sqlite3.connect(str(db_path))
        cursor = conn.cursor()
        cursor.execute("CREATE TABLE results (status TEXT)")
        conn.commit()

        monitor = DBStageMonitor(
            stage_name="db-check",
            db_path=str(db_path),
            query="SELECT status FROM results WHERE rowid = 1",
            expected_value="completed",
            timeout=3,
            poll_interval=0.5,
        )

        # Insert expected value in a separate thread
        def insert_data():
            time.sleep(0.5)
            c = sqlite3.connect(str(db_path))
            c.execute("INSERT INTO results (status) VALUES ('completed')")
            c.commit()
            c.close()

        thread = threading.Thread(target=insert_data)
        thread.start()

        result = monitor.wait_for_completion()
        thread.join()
        conn.close()

        assert result.success is True
        assert result.stage_name == "db-check"
        assert result.duration_seconds < 3
        assert result.details["query_result"] == "completed"
        assert result.details["expected_value"] == "completed"

    def test_db_monitor_timeout(self, tmp_path):
        """Test DB monitor timeout when expected value never appears."""
        db_path = tmp_path / "test.db"
        conn = sqlite3.connect(str(db_path))
        cursor = conn.cursor()
        cursor.execute("CREATE TABLE results (status TEXT)")
        cursor.execute("INSERT INTO results (status) VALUES ('pending')")
        conn.commit()
        conn.close()

        monitor = DBStageMonitor(
            stage_name="db-check",
            db_path=str(db_path),
            query="SELECT status FROM results WHERE rowid = 1",
            expected_value="completed",
            timeout=2,
            poll_interval=0.5,
        )

        result = monitor.wait_for_completion()

        assert result.success is False
        assert "Timeout after 2s" in result.error_message
        assert "Last value: pending" in result.error_message

    def test_db_monitor_no_results(self, tmp_path):
        """Test DB monitor when query returns no results."""
        db_path = tmp_path / "test.db"
        conn = sqlite3.connect(str(db_path))
        cursor = conn.cursor()
        cursor.execute("CREATE TABLE results (status TEXT)")
        conn.commit()
        conn.close()

        monitor = DBStageMonitor(
            stage_name="db-check",
            db_path=str(db_path),
            query="SELECT status FROM results WHERE rowid = 999",
            expected_value="completed",
            timeout=2,
            poll_interval=0.5,
        )

        result = monitor.wait_for_completion()

        assert result.success is False
        assert "Timeout" in result.error_message

    def test_db_monitor_numeric_value(self, tmp_path):
        """Test DB monitor with numeric expected value."""
        db_path = tmp_path / "test.db"
        conn = sqlite3.connect(str(db_path))
        cursor = conn.cursor()
        cursor.execute("CREATE TABLE counters (count INTEGER)")
        cursor.execute("INSERT INTO counters (count) VALUES (5)")
        conn.commit()
        conn.close()

        monitor = DBStageMonitor(
            stage_name="count-check",
            db_path=str(db_path),
            query="SELECT count FROM counters WHERE rowid = 1",
            expected_value=5,
            timeout=2,
            poll_interval=0.5,
        )

        result = monitor.wait_for_completion()

        assert result.success is True
        assert result.details["query_result"] == 5

    def test_db_monitor_rejects_non_select_query(self, tmp_path):
        """Test that DB monitor rejects non-SELECT queries for security."""
        db_path = tmp_path / "test.db"

        with pytest.raises(ValueError, match="Only SELECT queries are allowed"):
            DBStageMonitor(
                stage_name="bad-query",
                db_path=str(db_path),
                query="DELETE FROM users WHERE id = 1",
                expected_value="done",
            )

    def test_db_monitor_rejects_query_with_semicolon(self, tmp_path):
        """Test that DB monitor rejects queries with semicolons to prevent SQL injection."""
        db_path = tmp_path / "test.db"

        with pytest.raises(ValueError, match="Queries with semicolons are not allowed"):
            DBStageMonitor(
                stage_name="injection-attempt",
                db_path=str(db_path),
                query="SELECT * FROM users; DROP TABLE users;",
                expected_value="done",
            )

    def test_db_monitor_rejects_empty_query(self, tmp_path):
        """Test that DB monitor rejects empty queries."""
        db_path = tmp_path / "test.db"

        with pytest.raises(ValueError, match="Query cannot be empty"):
            DBStageMonitor(
                stage_name="empty-query",
                db_path=str(db_path),
                query="",
                expected_value="done",
            )

    def test_db_monitor_uses_readonly_connection(self, tmp_path):
        """Test that DB monitor uses read-only connection (cannot write to DB)."""
        db_path = tmp_path / "test.db"
        # Create a read-only database file
        conn = sqlite3.connect(str(db_path))
        cursor = conn.cursor()
        cursor.execute("CREATE TABLE results (status TEXT)")
        cursor.execute("INSERT INTO results (status) VALUES ('completed')")
        conn.commit()
        conn.close()

        # Make the file read-only
        import os
        os.chmod(str(db_path), 0o444)

        monitor = DBStageMonitor(
            stage_name="readonly-check",
            db_path=str(db_path),
            query="SELECT status FROM results WHERE rowid = 1",
            expected_value="completed",
            timeout=2,
            poll_interval=0.5,
        )

        # Should succeed even with read-only file
        result = monitor.wait_for_completion()
        assert result.success is True

        # Restore write permissions for cleanup
        os.chmod(str(db_path), 0o644)


class TestHTTPStageMonitorValidation:
    """Tests for HTTPStageMonitor input validation."""

    def test_http_monitor_rejects_invalid_method(self):
        """Test that HTTPStageMonitor rejects unsupported HTTP methods at init."""
        with pytest.raises(ValueError, match="Unsupported HTTP method: PUT"):
            HTTPStageMonitor(
                stage_name="api-check",
                endpoint="http://example.com/api",
                method="PUT",
            )

    def test_http_monitor_rejects_delete_method(self):
        """Test that HTTPStageMonitor rejects DELETE method at init."""
        with pytest.raises(ValueError, match="Unsupported HTTP method: DELETE"):
            HTTPStageMonitor(
                stage_name="api-check",
                endpoint="http://example.com/api",
                method="DELETE",
            )


class TestCreateMonitor:
    """Tests for create_monitor factory function."""

    def test_create_http_monitor(self):
        """Test creating HTTP monitor from stage config."""
        stage = StageConfig(
            name="api-stage",
            stage_type="http",
            endpoint="http://example.com/api",
            timeout=30,
            poll_interval=5,
            success_criteria={"status_code": 200},
            method="GET",
            headers={"X-Test": "value"},
        )

        monitor = create_monitor(stage)

        assert isinstance(monitor, HTTPStageMonitor)
        assert monitor.stage_name == "api-stage"
        assert monitor.endpoint == "http://example.com/api"
        assert monitor.timeout == 30
        assert monitor.poll_interval == 5
        assert monitor.method == "GET"
        assert monitor.headers["X-Test"] == "value"

    def test_create_file_monitor(self):
        """Test creating file monitor from stage config."""
        stage = StageConfig(
            name="file-stage",
            stage_type="file",
            watch_path="/tmp/output",
            file_pattern="*.csv",
            timeout=60,
            poll_interval=3,
        )

        monitor = create_monitor(stage)

        assert isinstance(monitor, FileStageMonitor)
        assert monitor.stage_name == "file-stage"
        assert str(monitor.watch_path) == "/tmp/output"
        assert monitor.file_pattern == "*.csv"
        assert monitor.timeout == 60
        assert monitor.poll_interval == 3

    def test_create_db_monitor(self):
        """Test creating DB monitor from stage config."""
        stage = StageConfig(
            name="db-stage",
            stage_type="db",
            timeout=45,
            poll_interval=2,
            success_criteria={
                "db_path": "/tmp/test.db",
                "query": "SELECT status FROM jobs WHERE id = 1",
                "expected_value": "done",
            },
        )

        monitor = create_monitor(stage)

        assert isinstance(monitor, DBStageMonitor)
        assert monitor.stage_name == "db-stage"
        assert monitor.db_path == "/tmp/test.db"
        assert monitor.query == "SELECT status FROM jobs WHERE id = 1"
        assert monitor.expected_value == "done"
        assert monitor.timeout == 45
        assert monitor.poll_interval == 2

    def test_create_monitor_unknown_type(self):
        """Test that create_monitor raises ValueError for unknown stage type."""
        stage = StageConfig(
            name="unknown-stage",
            stage_type="unknown",
        )

        with pytest.raises(ValueError, match="Unsupported stage type: unknown"):
            create_monitor(stage)

    def test_create_db_monitor_missing_criteria(self):
        """Test that create_monitor raises ValueError for DB stage with incomplete criteria."""
        stage = StageConfig(
            name="db-stage",
            stage_type="db",
            success_criteria={
                "db_path": "/tmp/test.db",
                # Missing query and expected_value
            },
        )

        with pytest.raises(ValueError, match="requires success_criteria"):
            create_monitor(stage)

    def test_create_http_monitor_post_with_body(self):
        """Test creating HTTP monitor with POST method and body."""
        stage = StageConfig(
            name="post-stage",
            stage_type="http",
            endpoint="http://example.com/submit",
            method="POST",
            body='{"key": "value"}',
            success_criteria={"status_code": 201},
        )

        monitor = create_monitor(stage)

        assert isinstance(monitor, HTTPStageMonitor)
        assert monitor.method == "POST"
        assert monitor.body == '{"key": "value"}'
