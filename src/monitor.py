"""Stage monitor for tracking workload progression through pipeline stages.

This module provides monitoring capabilities for different types of pipeline stages:
- HTTPStageMonitor: Polls HTTP endpoints until success criteria are met
- FileStageMonitor: Watches filesystem for file creation/modification
- DBStageMonitor: Queries database until expected values appear

Each monitor implements wait_for_completion() which returns a MonitorResult
indicating success/failure and timing information.
"""
import time
import threading
import logging
import sqlite3
import base64
from pathlib import Path
from typing import Optional, Callable, Any
from dataclasses import dataclass

import requests

logger = logging.getLogger(__name__)

__all__ = [
    'MonitorResult',
    'HTTPStageMonitor',
    'FileStageMonitor',
    'DBStageMonitor',
    'create_monitor',
]


@dataclass
class MonitorResult:
    """Result of monitoring a pipeline stage.

    Attributes:
        stage_name: Name of the monitored stage
        success: Whether the stage completed successfully
        duration_seconds: Time taken for the stage to complete
        error_message: Description of any error that occurred
        details: Additional metadata about the monitoring result
    """
    stage_name: str
    success: bool
    duration_seconds: float
    error_message: Optional[str] = None
    details: Optional[dict] = None


class HTTPStageMonitor:
    """Monitors a pipeline stage by polling an HTTP endpoint.

    Supports both GET and POST requests with configurable success criteria.
    Can include workload_id in requests for tracking purposes.

    Attributes:
        stage_name: Name of the stage being monitored
        endpoint: URL to poll
        timeout: Maximum seconds to wait for success
        poll_interval: Seconds between polling attempts
        success_criteria: Dictionary defining success (e.g., {"status_code": 200})
        method: HTTP method to use (GET or POST)
        headers: Optional HTTP headers to include in requests
        body: Optional request body for POST requests
        max_retries: Maximum number of retry attempts for transient failures
        retry_delay: Initial delay in seconds between retries (exponential backoff)
        auth_type: Authentication type - 'none', 'bearer', 'basic', or 'api_key'
        auth_credentials: Authentication credentials dictionary
    """

    def __init__(self, stage_name: str, endpoint: str,
                 timeout: int = 60, poll_interval: int = 2,
                 success_criteria: dict = None, method: str = "GET",
                 headers: dict = None, body: str = None,
                 max_retries: int = 0, retry_delay: float = 1.0,
                 auth_type: str = "none", auth_credentials: dict = None):
        self.stage_name = stage_name
        self.endpoint = endpoint
        self.timeout = timeout
        self.poll_interval = poll_interval
        self.success_criteria = success_criteria or {}
        self.method = method.upper()
        self.headers = headers or {}
        self.body = body
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.auth_type = auth_type
        self.auth_credentials = auth_credentials or {}

        # Validate HTTP method at init time (fail fast)
        if self.method not in ["GET", "POST"]:
            raise ValueError(f"Unsupported HTTP method: {self.method}")

    def _apply_authentication(self, headers: dict) -> dict:
        """Apply authentication headers based on auth_type.

        Args:
            headers: Existing headers dictionary

        Returns:
            Updated headers dictionary with authentication
        """
        if self.auth_type == "none":
            return headers

        if self.auth_type == "bearer":
            token = self.auth_credentials.get("token", "")
            headers["Authorization"] = f"Bearer {token}"
        elif self.auth_type == "basic":
            username = self.auth_credentials.get("username", "")
            password = self.auth_credentials.get("password", "")
            credentials = f"{username}:{password}"
            encoded = base64.b64encode(credentials.encode()).decode()
            headers["Authorization"] = f"Basic {encoded}"
        elif self.auth_type == "api_key":
            header_name = self.auth_credentials.get("header_name", "X-API-Key")
            api_key = self.auth_credentials.get("api_key", "")
            headers[header_name] = api_key

        return headers

    def _is_retryable_error(self, status_code: int, exception: Exception = None) -> bool:
        """Determine if an error is transient and should be retried.

        Args:
            status_code: HTTP status code (0 if exception occurred)
            exception: Exception that occurred, if any

        Returns:
            True if error is retryable, False otherwise
        """
        # Network errors are retryable
        if exception:
            if isinstance(exception, (requests.ConnectionError, requests.Timeout)):
                return True
            return False

        # Specific HTTP error codes that are typically transient
        retryable_codes = [500, 502, 503, 504, 429]  # Server errors and rate limiting
        return status_code in retryable_codes

    def wait_for_completion(self, workload_id: str = None) -> MonitorResult:
        """Poll endpoint until success criteria met or timeout.

        Args:
            workload_id: Optional workload identifier to include in requests

        Returns:
            MonitorResult: Success/failure status and timing information
        """
        start_time = time.time()
        last_error = None
        retry_count = 0

        logger.info(f"Starting HTTP monitor for '{self.stage_name}' ({self.method} {self.endpoint})")

        while time.time() - start_time < self.timeout:
            try:
                # Prepare request parameters
                request_kwargs = {
                    "timeout": 10,
                    "headers": self.headers.copy() if self.headers else {}
                }

                # Apply authentication
                request_kwargs["headers"] = self._apply_authentication(request_kwargs["headers"])

                # Add workload_id to request if provided
                if workload_id:
                    if self.method == "GET":
                        # Add as query parameter for GET requests
                        params = {"workload_id": workload_id}
                        request_kwargs["params"] = params
                    elif self.method == "POST":
                        # Add to body for POST requests
                        if self.body:
                            request_kwargs["data"] = self.body
                        else:
                            request_kwargs["json"] = {"workload_id": workload_id}

                # Make HTTP request
                if self.method == "GET":
                    response = requests.get(self.endpoint, **request_kwargs)
                elif self.method == "POST":
                    response = requests.post(self.endpoint, **request_kwargs)

                duration = time.time() - start_time

                # Check success criteria
                expected_status = self.success_criteria.get("status_code", 200)
                if response.status_code == expected_status:
                    logger.info(f"HTTP monitor for '{self.stage_name}' succeeded (status={response.status_code})")
                    return MonitorResult(
                        stage_name=self.stage_name,
                        success=True,
                        duration_seconds=duration,
                        details={
                            "status_code": response.status_code,
                            "method": self.method,
                            "retry_count": retry_count,
                        },
                    )

                # Check if we should retry
                if self._is_retryable_error(response.status_code) and retry_count < self.max_retries:
                    retry_count += 1
                    backoff_delay = self.retry_delay * (2 ** (retry_count - 1))  # Exponential backoff
                    logger.warning(
                        f"HTTP monitor for '{self.stage_name}' got retryable error (status={response.status_code}). "
                        f"Retry {retry_count}/{self.max_retries} after {backoff_delay:.1f}s"
                    )
                    time.sleep(backoff_delay)
                    continue

                last_error = f"Status {response.status_code}, expected {expected_status}"
                logger.debug(f"HTTP poll attempt failed: {last_error}")

            except requests.RequestException as e:
                # Check if we should retry for network errors
                if self._is_retryable_error(0, e) and retry_count < self.max_retries:
                    retry_count += 1
                    backoff_delay = self.retry_delay * (2 ** (retry_count - 1))  # Exponential backoff
                    logger.warning(
                        f"HTTP monitor for '{self.stage_name}' got retryable exception: {str(e)}. "
                        f"Retry {retry_count}/{self.max_retries} after {backoff_delay:.1f}s"
                    )
                    time.sleep(backoff_delay)
                    continue

                last_error = f"Request failed: {str(e)}"
                logger.debug(f"HTTP request exception: {last_error}")

            time.sleep(self.poll_interval)

        duration = time.time() - start_time
        logger.error(f"HTTP monitor for '{self.stage_name}' timed out after {self.timeout}s")
        return MonitorResult(
            stage_name=self.stage_name,
            success=False,
            duration_seconds=duration,
            error_message=f"Timeout after {self.timeout}s. Last error: {last_error}. Retries: {retry_count}",
        )


class FileStageMonitor:
    """Monitors a pipeline stage by watching for file creation.

    Polls a directory for new files matching a pattern. Captures the initial
    state before monitoring to avoid false positives from pre-existing files.

    Attributes:
        stage_name: Name of the stage being monitored
        watch_path: Directory path to monitor
        file_pattern: Glob pattern for matching files (e.g., "*.txt", "*")
        timeout: Maximum seconds to wait for file appearance
        poll_interval: Seconds between filesystem checks
    """

    def __init__(self, stage_name: str, watch_path: str,
                 file_pattern: str = "*", timeout: int = 60,
                 poll_interval: int = 2):
        self.stage_name = stage_name
        self.watch_path = Path(watch_path)
        self.file_pattern = file_pattern
        self.timeout = timeout
        self.poll_interval = poll_interval

    def wait_for_completion(self, workload_id: str = None) -> MonitorResult:
        """Poll filesystem until expected file appears or timeout.

        Args:
            workload_id: Optional workload identifier (not used for file monitoring)

        Returns:
            MonitorResult: Success/failure status and timing information
        """
        start_time = time.time()
        self.watch_path.mkdir(parents=True, exist_ok=True)

        logger.info(f"Starting file monitor for '{self.stage_name}' (watching {self.watch_path}/{self.file_pattern})")

        # Capture initial file set BEFORE starting the polling loop
        # This prevents race conditions where files are created during initialization
        initial_files = set(self.watch_path.glob(self.file_pattern))
        logger.debug(f"Initial file count: {len(initial_files)}")

        while time.time() - start_time < self.timeout:
            current_files = set(self.watch_path.glob(self.file_pattern))
            new_files = current_files - initial_files

            if new_files:
                duration = time.time() - start_time
                logger.info(f"File monitor for '{self.stage_name}' succeeded ({len(new_files)} new file(s))")
                return MonitorResult(
                    stage_name=self.stage_name,
                    success=True,
                    duration_seconds=duration,
                    details={"new_files": [str(f) for f in new_files]},
                )

            logger.debug(f"File poll attempt: {len(current_files)} files, waiting for new files...")
            time.sleep(self.poll_interval)

        duration = time.time() - start_time
        logger.error(f"File monitor for '{self.stage_name}' timed out after {self.timeout}s")
        return MonitorResult(
            stage_name=self.stage_name,
            success=False,
            duration_seconds=duration,
            error_message=f"Timeout: no files matching '{self.file_pattern}' appeared in {self.timeout}s",
        )


class DBStageMonitor:
    """Monitors a pipeline stage by querying a SQLite database.

    Polls a database with a query until the result matches the expected value.
    Useful for stages that write results directly to a database.

    Attributes:
        stage_name: Name of the stage being monitored
        db_path: Path to SQLite database file
        query: SQL query to execute (should return a single value)
        expected_value: Value to compare against query result
        timeout: Maximum seconds to wait for expected value
        poll_interval: Seconds between database queries
    """

    def __init__(self, stage_name: str, db_path: str, query: str,
                 expected_value: Any, timeout: int = 60,
                 poll_interval: int = 2):
        self.stage_name = stage_name
        self.db_path = db_path
        self.query = query
        self.expected_value = expected_value
        self.timeout = timeout
        self.poll_interval = poll_interval

        # Validate query for SQL injection protection (fail fast)
        self._validate_query(query)

    def _validate_query(self, query: str) -> None:
        """Validate SQL query to prevent SQL injection.

        Args:
            query: SQL query to validate

        Raises:
            ValueError: If query is invalid or potentially unsafe
        """
        if not query or not query.strip():
            raise ValueError("Query cannot be empty")

        query_stripped = query.strip()
        query_upper = query_stripped.upper()

        # Only allow SELECT queries
        if not query_upper.startswith("SELECT"):
            raise ValueError("Only SELECT queries are allowed")

        # Reject queries with semicolons (prevents multiple statements)
        if ";" in query:
            raise ValueError("Queries with semicolons are not allowed")

    def wait_for_completion(self, workload_id: str = None) -> MonitorResult:
        """Poll database until query result matches expected value or timeout.

        Args:
            workload_id: Optional workload identifier (not used for DB monitoring)

        Returns:
            MonitorResult: Success/failure status and timing information
        """
        start_time = time.time()
        last_error = None
        last_value = None

        logger.info(f"Starting DB monitor for '{self.stage_name}' (expecting {self.expected_value})")

        while time.time() - start_time < self.timeout:
            try:
                # Use read-only connection and context manager
                with sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True) as conn:
                    cursor = conn.cursor()
                    cursor.execute(self.query)
                    result = cursor.fetchone()

                    if result:
                        last_value = result[0]
                        if last_value == self.expected_value:
                            duration = time.time() - start_time
                            logger.info(f"DB monitor for '{self.stage_name}' succeeded (value={last_value})")
                            return MonitorResult(
                                stage_name=self.stage_name,
                                success=True,
                                duration_seconds=duration,
                                details={
                                    "query_result": last_value,
                                    "expected_value": self.expected_value,
                                },
                            )
                        logger.debug(f"DB poll: got {last_value}, expected {self.expected_value}")
                    else:
                        last_error = "Query returned no results"
                        logger.debug(f"DB poll: {last_error}")

            except sqlite3.Error as e:
                last_error = f"Database error: {str(e)}"
                logger.debug(f"DB query exception: {last_error}")

            time.sleep(self.poll_interval)

        duration = time.time() - start_time
        error_msg = f"Timeout after {self.timeout}s. "
        if last_value is not None:
            error_msg += f"Last value: {last_value}, expected: {self.expected_value}"
        elif last_error:
            error_msg += f"Last error: {last_error}"
        else:
            error_msg += "No results returned"

        logger.error(f"DB monitor for '{self.stage_name}' timed out")
        return MonitorResult(
            stage_name=self.stage_name,
            success=False,
            duration_seconds=duration,
            error_message=error_msg,
        )


def create_monitor(stage_config) -> "HTTPStageMonitor | FileStageMonitor | DBStageMonitor":
    """Factory function to create the appropriate monitor for a stage.

    Args:
        stage_config: StageConfig object with stage configuration

    Returns:
        Monitor instance (HTTPStageMonitor, FileStageMonitor, or DBStageMonitor)

    Raises:
        ValueError: If stage_type is not supported
    """
    if stage_config.stage_type == "http":
        return HTTPStageMonitor(
            stage_name=stage_config.name,
            endpoint=stage_config.endpoint,
            timeout=stage_config.timeout,
            poll_interval=stage_config.poll_interval,
            success_criteria=stage_config.success_criteria,
            method=stage_config.method,
            headers=stage_config.headers,
            body=stage_config.body,
            max_retries=stage_config.max_retries,
            retry_delay=stage_config.retry_delay,
            auth_type=stage_config.auth_type,
            auth_credentials=stage_config.auth_credentials,
        )
    elif stage_config.stage_type == "file":
        return FileStageMonitor(
            stage_name=stage_config.name,
            watch_path=stage_config.watch_path,
            file_pattern=stage_config.file_pattern,
            timeout=stage_config.timeout,
            poll_interval=stage_config.poll_interval,
        )
    elif stage_config.stage_type == "db":
        # For db type, we expect success_criteria to contain db_path, query, and expected_value
        db_path = stage_config.success_criteria.get("db_path")
        query = stage_config.success_criteria.get("query")
        expected_value = stage_config.success_criteria.get("expected_value")

        if not all([db_path, query, expected_value is not None]):
            raise ValueError(
                f"DB stage '{stage_config.name}' requires success_criteria with "
                "'db_path', 'query', and 'expected_value'"
            )

        return DBStageMonitor(
            stage_name=stage_config.name,
            db_path=db_path,
            query=query,
            expected_value=expected_value,
            timeout=stage_config.timeout,
            poll_interval=stage_config.poll_interval,
        )
    else:
        raise ValueError(f"Unsupported stage type: {stage_config.stage_type}")
