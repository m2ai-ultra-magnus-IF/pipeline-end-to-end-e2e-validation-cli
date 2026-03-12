"""Pipeline configuration parser."""
import os
import re
import yaml
import logging
from pathlib import Path
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any
from urllib.parse import urlparse
from .url_validator import validate_url_ssrf

logger = logging.getLogger(__name__)


@dataclass
class StageConfig:
    """Configuration for a single pipeline stage.

    Attributes:
        name: Unique identifier for this stage
        stage_type: Type of stage ('http', 'file', or 'db')
        timeout: Maximum seconds to wait for stage completion (default: 60)
        poll_interval: Seconds between polling attempts (default: 2)
        endpoint: URL endpoint for HTTP stages
        method: HTTP method - GET or POST (default: GET)
        headers: HTTP headers as key-value pairs
        body: HTTP request body for POST requests
        watch_path: Directory path to monitor for file stages
        file_pattern: Glob pattern for file matching (default: *)
        success_criteria: Criteria for determining stage success
        max_retries: Maximum number of retry attempts for transient failures (default: 0)
        retry_delay: Initial delay in seconds between retries (default: 1)
        auth_type: Authentication type - 'none', 'bearer', 'basic', or 'api_key' (default: 'none')
        auth_credentials: Authentication credentials dictionary
    """
    name: str
    stage_type: str  # 'http', 'file', 'db'
    timeout: int = 60
    poll_interval: int = 2
    # HTTP-specific
    endpoint: Optional[str] = None
    method: str = "GET"
    headers: Dict[str, str] = field(default_factory=dict)
    body: Optional[str] = None
    # File-specific
    watch_path: Optional[str] = None
    file_pattern: str = "*"
    # Success criteria
    success_criteria: Dict[str, Any] = field(default_factory=dict)
    # Retry logic
    max_retries: int = 0
    retry_delay: float = 1.0
    # Authentication
    auth_type: str = "none"
    auth_credentials: Dict[str, str] = field(default_factory=dict)


@dataclass
class PipelineConfigData:
    """Holds parsed pipeline configuration.

    Attributes:
        name: Pipeline identifier
        description: Human-readable pipeline description
        stages: List of stage configurations
        global_timeout: Maximum seconds for entire pipeline run (default: 300)
        webhook_url: Optional webhook URL for failure notifications
        webhook_auth: Optional authentication for webhook (Bearer token or Basic auth)
        webhook_auth_type: Authentication type for webhook - 'auto', 'bearer', 'basic', or 'none' (default: 'auto')
    """
    name: str
    description: str = ""
    stages: List[StageConfig] = field(default_factory=list)
    global_timeout: int = 300
    webhook_url: Optional[str] = None
    webhook_auth: Optional[str] = None
    webhook_auth_type: str = "auto"


class PipelineConfig:
    """Reads and validates YAML pipeline configuration files.

    This class parses YAML configuration files defining pipeline stages and
    validates that all required fields are present and correctly formatted.

    Example:
        config = PipelineConfig("config/pipeline.yml")
        data = config.load()
        print(f"Pipeline: {data.name}")
        for stage in data.stages:
            print(f"  - {stage.name} ({stage.stage_type})")
    """

    def __init__(self, config_path: str):
        """Initialize with path to YAML configuration file.

        Args:
            config_path: Path to YAML configuration file
        """
        self.config_path = Path(config_path)
        self._data: Optional[PipelineConfigData] = None

    @staticmethod
    def _resolve_env_var(value: str, context: str = "") -> str:
        """Resolve environment variable references in configuration values.

        Supports ${ENV:VARIABLE_NAME} syntax for referencing environment variables.

        Args:
            value: Value that may contain environment variable reference
            context: Context string for error messages (e.g., "webhook_auth")

        Returns:
            Resolved value (either the env var value or the original string)

        Raises:
            ValueError: If env var syntax is used but variable is not set
        """
        if not isinstance(value, str):
            return value

        # Match ${ENV:VARIABLE_NAME}
        env_pattern = re.compile(r'^\$\{ENV:([A-Z_][A-Z0-9_]*)\}$', re.IGNORECASE)
        match = env_pattern.match(value)

        if match:
            var_name = match.group(1)
            env_value = os.environ.get(var_name)
            if env_value is None:
                raise ValueError(
                    f"Environment variable '{var_name}' referenced in {context} is not set. "
                    f"Please set {var_name} before running the pipeline."
                )
            return env_value

        # Not an env var reference, return as-is
        return value

    def load(self) -> PipelineConfigData:
        """Load and parse the YAML configuration file.

        Returns:
            PipelineConfigData: Parsed and validated configuration data

        Raises:
            FileNotFoundError: If config file doesn't exist
            ValueError: If config is invalid or missing required fields
        """
        if not self.config_path.exists():
            raise FileNotFoundError(f"Config file not found: {self.config_path}")

        # Check file size to prevent YAML bomb attacks (max 1MB)
        file_size = self.config_path.stat().st_size
        if file_size > 1024 * 1024:  # 1MB limit
            raise ValueError(f"Config file too large: {file_size} bytes (max 1MB)")

        with open(self.config_path) as f:
            raw = yaml.safe_load(f)

        if not raw or "pipeline" not in raw:
            raise ValueError("Config must have a 'pipeline' key")

        pipeline_data = raw["pipeline"]

        # Validate pipeline name
        if "name" not in pipeline_data:
            raise ValueError("Pipeline config must have a 'name' field")

        pipeline_name = pipeline_data["name"]
        if not isinstance(pipeline_name, str) or not pipeline_name.strip():
            raise ValueError("Pipeline 'name' must be a non-empty string")

        # Validate global_timeout if provided
        global_timeout = pipeline_data.get("global_timeout", 300)
        if not isinstance(global_timeout, (int, float)) or global_timeout <= 0:
            raise ValueError("Pipeline 'global_timeout' must be a positive number")

        # Parse webhook configuration (optional)
        webhook_url = pipeline_data.get("webhook_url")
        webhook_auth = pipeline_data.get("webhook_auth")
        webhook_auth_type = pipeline_data.get("webhook_auth_type", "auto")

        if webhook_url and not isinstance(webhook_url, str):
            raise ValueError("Pipeline 'webhook_url' must be a string")

        # Validate webhook URL for SSRF protection
        if webhook_url:
            valid, error_msg = validate_url_ssrf(webhook_url)
            if not valid:
                raise ValueError(f"Invalid webhook_url: {error_msg}")

        if webhook_auth and not isinstance(webhook_auth, str):
            raise ValueError("Pipeline 'webhook_auth' must be a string")

        # Resolve environment variables in webhook_auth
        if webhook_auth:
            webhook_auth = self._resolve_env_var(webhook_auth, context="webhook_auth")
            # Warn if credentials look like hardcoded values (not env var refs)
            raw_auth = pipeline_data.get("webhook_auth", "")
            if not raw_auth.startswith("${ENV:"):
                logger.warning(
                    "webhook_auth appears to contain a hardcoded credential. "
                    "Consider using ${ENV:VARIABLE_NAME} syntax to reference environment variables."
                )

        # Validate webhook_auth_type
        if webhook_auth_type:
            if not isinstance(webhook_auth_type, str):
                raise ValueError("Pipeline 'webhook_auth_type' must be a string")
            valid_auth_types = ["auto", "bearer", "basic", "none"]
            if webhook_auth_type not in valid_auth_types:
                raise ValueError(
                    f"Pipeline 'webhook_auth_type' must be one of {valid_auth_types}, got: {webhook_auth_type}"
                )

        # Parse stages
        stages = []
        stage_names = set()
        for stage_raw in pipeline_data.get("stages", []):
            stage = self._parse_stage(stage_raw)
            # Check for duplicate stage names
            if stage.name in stage_names:
                raise ValueError(f"Duplicate stage name '{stage.name}' found. Stage names must be unique.")
            stage_names.add(stage.name)
            stages.append(stage)

        self._data = PipelineConfigData(
            name=pipeline_name.strip(),
            description=pipeline_data.get("description", ""),
            stages=stages,
            global_timeout=int(global_timeout),
            webhook_url=webhook_url,
            webhook_auth=webhook_auth,
            webhook_auth_type=webhook_auth_type,
        )
        return self._data

    def _parse_stage(self, raw: Dict[str, Any]) -> StageConfig:
        """Parse and validate a single stage configuration.

        Args:
            raw: Raw stage configuration dictionary from YAML

        Returns:
            StageConfig: Validated stage configuration

        Raises:
            ValueError: If stage configuration is invalid
        """
        # Validate required fields
        if "name" not in raw:
            raise ValueError("Each stage must have a 'name'")

        stage_name = raw["name"]
        if not isinstance(stage_name, str) or not stage_name.strip():
            raise ValueError("Stage 'name' must be a non-empty string")

        if "type" not in raw:
            raise ValueError(f"Stage '{stage_name}' must have a 'type'")

        # Validate stage type
        valid_types = ["http", "file", "db"]
        if raw["type"] not in valid_types:
            raise ValueError(f"Stage type must be one of {valid_types}")

        # Validate timeout
        timeout = raw.get("timeout", 60)
        if not isinstance(timeout, (int, float)) or timeout <= 0:
            raise ValueError(f"Stage '{stage_name}' timeout must be a positive number")

        # Validate poll_interval
        poll_interval = raw.get("poll_interval", 2)
        if not isinstance(poll_interval, (int, float)) or poll_interval <= 0:
            raise ValueError(f"Stage '{stage_name}' poll_interval must be a positive number")

        # Validate HTTP method if provided
        method = raw.get("method", "GET").upper()
        valid_methods = ["GET", "POST"]
        if method not in valid_methods:
            raise ValueError(f"Stage '{stage_name}' method must be one of {valid_methods}")

        # Validate stage-specific requirements
        if raw["type"] == "http":
            if not raw.get("endpoint"):
                raise ValueError(f"HTTP stage '{stage_name}' requires an 'endpoint' field")

            # Validate endpoint URL scheme (SSRF protection)
            endpoint = raw.get("endpoint")
            if endpoint:
                parsed_url = urlparse(endpoint)
                # Case-insensitive scheme check
                if not parsed_url.scheme or parsed_url.scheme.lower() not in ["http", "https"]:
                    raise ValueError(
                        f"HTTP stage '{stage_name}' endpoint must use http:// or https:// scheme. "
                        f"Got: {parsed_url.scheme or 'no scheme'}"
                    )

            # Validate headers if provided
            headers = raw.get("headers", {})
            if not isinstance(headers, dict):
                raise ValueError(f"HTTP stage '{stage_name}' headers must be a dictionary")

            # Validate header names and values for HTTP injection protection
            for header_name, header_value in headers.items():
                if not isinstance(header_name, str) or not isinstance(header_value, str):
                    raise ValueError(f"HTTP stage '{stage_name}' header names and values must be strings")
                if "\r" in header_name or "\n" in header_name or "\x00" in header_name:
                    raise ValueError(
                        f"HTTP stage '{stage_name}' header name contains invalid characters (\\r, \\n, or null byte): {header_name}"
                    )
                if "\r" in header_value or "\n" in header_value or "\x00" in header_value:
                    raise ValueError(
                        f"HTTP stage '{stage_name}' header value contains invalid characters (\\r, \\n, or null byte) for header: {header_name}"
                    )

        if raw["type"] == "file":
            if not raw.get("watch_path"):
                raise ValueError(f"File stage '{stage_name}' requires a 'watch_path' field")

            # Validate watch_path for path traversal (security)
            # Note: This is parsed from YAML config files (not HTTP input), so checking for literal ".."
            # is sufficient. URL-encoded traversal sequences are not a realistic attack vector in YAML.
            watch_path = raw.get("watch_path")
            if watch_path and (".." in watch_path or "\x00" in watch_path):
                raise ValueError(
                    f"File stage '{stage_name}' watch_path contains invalid sequence. "
                    "Path traversal sequences (..) and null bytes are not allowed."
                )

        if raw["type"] == "db":
            # For db stages, we require success_criteria with db_path, query, and expected_value
            success_criteria = raw.get("success_criteria", {})
            if not isinstance(success_criteria, dict):
                raise ValueError(f"DB stage '{stage_name}' requires success_criteria to be a dictionary")

            if not success_criteria.get("db_path"):
                raise ValueError(f"DB stage '{stage_name}' requires success_criteria with 'db_path'")

            if not success_criteria.get("query"):
                raise ValueError(f"DB stage '{stage_name}' requires success_criteria with 'query'")

            if "expected_value" not in success_criteria:
                raise ValueError(f"DB stage '{stage_name}' requires success_criteria with 'expected_value'")

        # Parse retry configuration
        max_retries = raw.get("max_retries", 0)
        if not isinstance(max_retries, int) or max_retries < 0:
            raise ValueError(f"Stage '{stage_name}' max_retries must be a non-negative integer")

        retry_delay = raw.get("retry_delay", 1.0)
        if not isinstance(retry_delay, (int, float)) or retry_delay < 0:
            raise ValueError(f"Stage '{stage_name}' retry_delay must be a non-negative number")

        # Parse authentication configuration
        auth_config = raw.get("auth", {})
        if not isinstance(auth_config, dict):
            raise ValueError(f"Stage '{stage_name}' auth must be a dictionary")

        auth_type = auth_config.get("type", "none")
        valid_auth_types = ["none", "bearer", "basic", "api_key"]
        if auth_type not in valid_auth_types:
            raise ValueError(f"Stage '{stage_name}' auth type must be one of {valid_auth_types}")

        auth_credentials = auth_config.get("credentials", {})
        if not isinstance(auth_credentials, dict):
            raise ValueError(f"Stage '{stage_name}' auth credentials must be a dictionary")

        # Validate auth credentials based on auth_type
        if auth_type == "bearer" and "token" not in auth_credentials:
            raise ValueError(f"Stage '{stage_name}' bearer auth requires 'token' in credentials")
        elif auth_type == "basic":
            if "username" not in auth_credentials or "password" not in auth_credentials:
                raise ValueError(f"Stage '{stage_name}' basic auth requires 'username' and 'password' in credentials")
        elif auth_type == "api_key":
            if "header_name" not in auth_credentials or "api_key" not in auth_credentials:
                raise ValueError(f"Stage '{stage_name}' api_key auth requires 'header_name' and 'api_key' in credentials")

        # Resolve environment variables in credentials and warn about hardcoded values
        resolved_credentials = {}
        for key, value in auth_credentials.items():
            if isinstance(value, str):
                resolved_value = self._resolve_env_var(value, context=f"stage '{stage_name}' auth.credentials.{key}")
                resolved_credentials[key] = resolved_value
                # Warn if credential looks hardcoded (not an env var reference)
                if not value.startswith("${ENV:") and key in ["token", "password", "api_key"]:
                    logger.warning(
                        f"Stage '{stage_name}' auth credential '{key}' appears to be hardcoded. "
                        f"Consider using ${{ENV:VARIABLE_NAME}} syntax to reference environment variables."
                    )
            else:
                resolved_credentials[key] = value

        return StageConfig(
            name=stage_name.strip(),
            stage_type=raw["type"],
            timeout=int(timeout),
            poll_interval=int(poll_interval),
            endpoint=raw.get("endpoint"),
            method=method,
            headers=raw.get("headers", {}),
            body=raw.get("body"),
            watch_path=raw.get("watch_path"),
            file_pattern=raw.get("file_pattern", "*"),
            success_criteria=raw.get("success_criteria", {}),
            max_retries=max_retries,
            retry_delay=float(retry_delay),
            auth_type=auth_type,
            auth_credentials=resolved_credentials,
        )

    @property
    def name(self) -> str:
        """Get pipeline name.

        Returns:
            str: Pipeline name

        Raises:
            RuntimeError: If config hasn't been loaded yet
        """
        if not self._data:
            raise RuntimeError("Config not loaded. Call load() first.")
        return self._data.name

    @property
    def stages(self) -> List[StageConfig]:
        """Get list of pipeline stages.

        Returns:
            List[StageConfig]: List of stage configurations

        Raises:
            RuntimeError: If config hasn't been loaded yet
        """
        if not self._data:
            raise RuntimeError("Config not loaded. Call load() first.")
        return self._data.stages

    @property
    def data(self) -> PipelineConfigData:
        """Get complete pipeline configuration data.

        Returns:
            PipelineConfigData: Complete configuration

        Raises:
            RuntimeError: If config hasn't been loaded yet
        """
        if not self._data:
            raise RuntimeError("Config not loaded. Call load() first.")
        return self._data
