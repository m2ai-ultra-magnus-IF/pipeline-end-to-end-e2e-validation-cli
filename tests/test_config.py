"""Tests for pipeline configuration parser."""
import pytest
import tempfile
from pathlib import Path
from unittest.mock import patch
from src.config import PipelineConfig


# Phase 3 feature tests

def test_webhook_url_config(tmp_path):
    """Test that webhook_url is parsed correctly."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  webhook_url: http://example.com/webhook
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/health
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert data.webhook_url == "http://example.com/webhook"
    assert data.webhook_auth is None


def test_webhook_with_auth_config(tmp_path):
    """Test that webhook_auth is parsed correctly."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  webhook_url: http://example.com/webhook
  webhook_auth: my-secret-token
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/health
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert data.webhook_url == "http://example.com/webhook"
    assert data.webhook_auth == "my-secret-token"


def test_stage_retry_config(tmp_path):
    """Test that stage retry configuration is parsed."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/api
      max_retries: 3
      retry_delay: 2.5
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert data.stages[0].max_retries == 3
    assert data.stages[0].retry_delay == 2.5


def test_stage_retry_defaults(tmp_path):
    """Test that retry config defaults are correct."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/api
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert data.stages[0].max_retries == 0
    assert data.stages[0].retry_delay == 1.0


def test_stage_bearer_auth(tmp_path):
    """Test that Bearer authentication is parsed."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/api
      auth:
        type: bearer
        credentials:
          token: my-secret-token
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert data.stages[0].auth_type == "bearer"
    assert data.stages[0].auth_credentials["token"] == "my-secret-token"


def test_stage_basic_auth(tmp_path):
    """Test that Basic authentication is parsed."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/api
      auth:
        type: basic
        credentials:
          username: admin
          password: secret123
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert data.stages[0].auth_type == "basic"
    assert data.stages[0].auth_credentials["username"] == "admin"
    assert data.stages[0].auth_credentials["password"] == "secret123"


def test_stage_api_key_auth(tmp_path):
    """Test that API key authentication is parsed."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/api
      auth:
        type: api_key
        credentials:
          header_name: X-API-Key
          api_key: abc123xyz
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert data.stages[0].auth_type == "api_key"
    assert data.stages[0].auth_credentials["header_name"] == "X-API-Key"
    assert data.stages[0].auth_credentials["api_key"] == "abc123xyz"


def test_stage_auth_defaults(tmp_path):
    """Test that auth defaults to none."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/api
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert data.stages[0].auth_type == "none"
    assert data.stages[0].auth_credentials == {}


def test_invalid_auth_type(tmp_path):
    """Test that invalid auth type raises error."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/api
      auth:
        type: oauth2
        credentials: {}
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="auth type must be one of"):
        config.load()


def test_bearer_auth_missing_token(tmp_path):
    """Test that bearer auth without token raises error."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/api
      auth:
        type: bearer
        credentials: {}
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="bearer auth requires 'token'"):
        config.load()


def test_basic_auth_missing_credentials(tmp_path):
    """Test that basic auth without username/password raises error."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/api
      auth:
        type: basic
        credentials:
          username: admin
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="basic auth requires 'username' and 'password'"):
        config.load()


def test_api_key_auth_missing_fields(tmp_path):
    """Test that api_key auth without required fields raises error."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/api
      auth:
        type: api_key
        credentials:
          api_key: abc123
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="api_key auth requires 'header_name' and 'api_key'"):
        config.load()


def test_invalid_max_retries(tmp_path):
    """Test that negative max_retries raises error."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/api
      max_retries: -1
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="max_retries must be a non-negative integer"):
        config.load()


def test_invalid_retry_delay(tmp_path):
    """Test that negative retry_delay raises error."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/api
      retry_delay: -1.0
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="retry_delay must be a non-negative number"):
        config.load()


@pytest.fixture
def simple_config(tmp_path):
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  description: A test pipeline
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/health
      timeout: 30
      success_criteria:
        status_code: 200
""")
    return str(config_file)


def test_load_simple_config(simple_config):
    config = PipelineConfig(simple_config)
    data = config.load()
    assert data.name == "test-pipeline"
    assert len(data.stages) == 1
    assert data.stages[0].name == "stage-1"
    assert data.stages[0].stage_type == "http"


def test_load_missing_file():
    config = PipelineConfig("/nonexistent/path.yml")
    with pytest.raises(FileNotFoundError):
        config.load()


def test_load_invalid_config(tmp_path):
    bad_config = tmp_path / "bad.yml"
    bad_config.write_text("not_a_pipeline: true")
    config = PipelineConfig(str(bad_config))
    with pytest.raises(ValueError):
        config.load()


def test_stage_timeout_default(tmp_path):
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: s1
      type: http
      endpoint: http://localhost/test
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert data.stages[0].timeout == 60  # default


def test_http_stage_missing_endpoint(tmp_path):
    """Test that HTTP stage without endpoint raises ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: s1
      type: http
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="endpoint"):
        config.load()


def test_file_stage_missing_watch_path(tmp_path):
    """Test that file stage without watch_path raises ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: s1
      type: file
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="watch_path"):
        config.load()


def test_invalid_timeout(tmp_path):
    """Test that invalid timeout raises ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: s1
      type: http
      endpoint: http://localhost/test
      timeout: -5
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="timeout must be a positive number"):
        config.load()


def test_invalid_poll_interval(tmp_path):
    """Test that invalid poll_interval raises ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: s1
      type: http
      endpoint: http://localhost/test
      poll_interval: 0
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="poll_interval must be a positive number"):
        config.load()


def test_invalid_stage_type(tmp_path):
    """Test that invalid stage type raises ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: s1
      type: invalid_type
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="Stage type must be one of"):
        config.load()


def test_pipeline_with_no_stages(tmp_path):
    """Test that pipeline with no stages is valid."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: empty-pipeline
  description: Pipeline with no stages
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert data.name == "empty-pipeline"
    assert len(data.stages) == 0
    assert data.description == "Pipeline with no stages"


def test_stage_with_headers(tmp_path):
    """Test that HTTP stage with headers is parsed correctly."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: api-call
      type: http
      endpoint: http://localhost:8080/api
      headers:
        Content-Type: application/json
        Authorization: Bearer token123
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert len(data.stages) == 1
    assert data.stages[0].headers["Content-Type"] == "application/json"
    assert data.stages[0].headers["Authorization"] == "Bearer token123"


def test_stage_with_file_pattern(tmp_path):
    """Test that file stage with file_pattern is parsed correctly."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: file-watcher
      type: file
      watch_path: /tmp/output
      file_pattern: "*.json"
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert len(data.stages) == 1
    assert data.stages[0].file_pattern == "*.json"
    assert data.stages[0].watch_path == "/tmp/output"


def test_global_timeout_default(tmp_path):
    """Test that global_timeout defaults to 300."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: s1
      type: http
      endpoint: http://localhost/test
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert data.global_timeout == 300


def test_global_timeout_custom(tmp_path):
    """Test that custom global_timeout is respected."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  global_timeout: 600
  stages:
    - name: s1
      type: http
      endpoint: http://localhost/test
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert data.global_timeout == 600


def test_multiple_stages(tmp_path):
    """Test that multiple stages are parsed correctly."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: multi-stage
  description: Pipeline with multiple stages
  stages:
    - name: http-stage
      type: http
      endpoint: http://localhost:8080/api
      method: POST
      timeout: 30
    - name: file-stage
      type: file
      watch_path: /tmp/output
      file_pattern: "*.done"
      timeout: 60
    - name: another-http
      type: http
      endpoint: http://localhost:9090/status
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert data.name == "multi-stage"
    assert len(data.stages) == 3
    assert data.stages[0].name == "http-stage"
    assert data.stages[0].stage_type == "http"
    assert data.stages[0].method == "POST"
    assert data.stages[0].timeout == 30
    assert data.stages[1].name == "file-stage"
    assert data.stages[1].stage_type == "file"
    assert data.stages[1].timeout == 60
    assert data.stages[2].name == "another-http"


def test_empty_pipeline_name(tmp_path):
    """Test that empty pipeline name raises ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: ""
  stages:
    - name: s1
      type: http
      endpoint: http://localhost/test
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="name.*must be a non-empty string"):
        config.load()


def test_whitespace_pipeline_name(tmp_path):
    """Test that whitespace-only pipeline name raises ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: "   "
  stages:
    - name: s1
      type: http
      endpoint: http://localhost/test
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="name.*must be a non-empty string"):
        config.load()


def test_empty_stage_name(tmp_path):
    """Test that empty stage name raises ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: ""
      type: http
      endpoint: http://localhost/test
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="name.*must be a non-empty string"):
        config.load()


def test_whitespace_stage_name(tmp_path):
    """Test that whitespace-only stage name raises ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: "  "
      type: http
      endpoint: http://localhost/test
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="name.*must be a non-empty string"):
        config.load()


def test_invalid_global_timeout(tmp_path):
    """Test that invalid global_timeout raises ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  global_timeout: -100
  stages:
    - name: s1
      type: http
      endpoint: http://localhost/test
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="global_timeout.*must be a positive number"):
        config.load()


def test_invalid_http_method(tmp_path):
    """Test that invalid HTTP method raises ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: s1
      type: http
      endpoint: http://localhost/test
      method: DELETE
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="method must be one of"):
        config.load()


def test_post_method_with_body(tmp_path):
    """Test that POST method with body is parsed correctly."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: api-post
      type: http
      endpoint: http://localhost/api
      method: POST
      body: '{"key": "value"}'
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert data.stages[0].method == "POST"
    assert data.stages[0].body == '{"key": "value"}'


def test_invalid_headers_type(tmp_path):
    """Test that non-dict headers raise ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: s1
      type: http
      endpoint: http://localhost/test
      headers: "not a dict"
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="headers must be a dictionary"):
        config.load()


def test_method_case_insensitive(tmp_path):
    """Test that HTTP method is normalized to uppercase."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: s1
      type: http
      endpoint: http://localhost/test
      method: get
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert data.stages[0].method == "GET"


def test_pipeline_name_trimmed(tmp_path):
    """Test that pipeline name with leading/trailing whitespace is trimmed."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: "  test-pipeline  "
  stages:
    - name: s1
      type: http
      endpoint: http://localhost/test
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert data.name == "test-pipeline"


def test_stage_name_trimmed(tmp_path):
    """Test that stage name with leading/trailing whitespace is trimmed."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: "  stage-1  "
      type: http
      endpoint: http://localhost/test
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert data.stages[0].name == "stage-1"


# Security Tests

def test_path_traversal_in_watch_path(tmp_path):
    """Test that path traversal sequences in watch_path raise ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: file-stage
      type: file
      watch_path: /tmp/../../etc/passwd
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="invalid sequence"):
        config.load()


def test_path_traversal_relative_in_watch_path(tmp_path):
    """Test that relative path traversal in watch_path raises ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: file-stage
      type: file
      watch_path: ../../sensitive/data
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="invalid sequence"):
        config.load()


def test_endpoint_file_scheme_rejected(tmp_path):
    """Test that file:// scheme in endpoint raises ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: http-stage
      type: http
      endpoint: file:///etc/passwd
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="must use http:// or https://"):
        config.load()


def test_endpoint_gopher_scheme_rejected(tmp_path):
    """Test that gopher:// scheme in endpoint raises ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: http-stage
      type: http
      endpoint: gopher://internal-server/data
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="must use http:// or https://"):
        config.load()


def test_endpoint_ftp_scheme_rejected(tmp_path):
    """Test that ftp:// scheme in endpoint raises ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: http-stage
      type: http
      endpoint: ftp://server/file.txt
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="must use http:// or https://"):
        config.load()


def test_endpoint_no_scheme_rejected(tmp_path):
    """Test that endpoint without scheme raises ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: http-stage
      type: http
      endpoint: localhost:8080/api
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="must use http:// or https://"):
        config.load()


def test_endpoint_http_scheme_accepted(tmp_path):
    """Test that http:// scheme in endpoint is accepted."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: http-stage
      type: http
      endpoint: http://localhost:8080/api
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert data.stages[0].endpoint == "http://localhost:8080/api"


def test_endpoint_https_scheme_accepted(tmp_path):
    """Test that https:// scheme in endpoint is accepted."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: http-stage
      type: http
      endpoint: https://api.example.com/endpoint
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert data.stages[0].endpoint == "https://api.example.com/endpoint"


def test_header_with_newline_in_value_rejected(tmp_path):
    """Test that header value with \\r\\n raises ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: http-stage
      type: http
      endpoint: http://localhost/api
      headers:
        X-Custom: "value\\r\\nX-Injected: malicious"
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="header value contains invalid characters"):
        config.load()


def test_header_with_cr_in_value_rejected(tmp_path):
    """Test that header value with \\r raises ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: http-stage
      type: http
      endpoint: http://localhost/api
      headers:
        Authorization: "Bearer token\\rmalicious"
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="header value contains invalid characters"):
        config.load()


def test_header_with_lf_in_value_rejected(tmp_path):
    """Test that header value with \\n raises ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: http-stage
      type: http
      endpoint: http://localhost/api
      headers:
        Content-Type: "application/json\\nX-Injected: bad"
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="header value contains invalid characters"):
        config.load()


def test_header_with_newline_in_name_rejected(tmp_path):
    """Test that header name with \\n raises ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: http-stage
      type: http
      endpoint: http://localhost/api
      headers:
        "X-Bad\\nName": "value"
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="header name contains invalid characters"):
        config.load()


def test_duplicate_stage_names_rejected(tmp_path):
    """Test that duplicate stage names raise ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/api
    - name: stage-1
      type: http
      endpoint: http://localhost:8081/api
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="Duplicate stage name.*stage-1"):
        config.load()


def test_duplicate_stage_names_case_sensitive(tmp_path):
    """Test that stage names are case-sensitive (Stage-1 != stage-1)."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: Stage-1
      type: http
      endpoint: http://localhost:8080/api
    - name: stage-1
      type: http
      endpoint: http://localhost:8081/api
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert len(data.stages) == 2
    assert data.stages[0].name == "Stage-1"
    assert data.stages[1].name == "stage-1"


def test_watch_path_with_null_byte_rejected(tmp_path):
    """Test that watch_path with null byte raises ValueError."""
    from unittest.mock import mock_open

    config_file = tmp_path / "pipeline.yml"
    config = PipelineConfig(str(config_file))

    # Mock yaml.safe_load to return data with null byte in watch_path
    import yaml
    with patch.object(Path, 'exists', return_value=True), \
         patch.object(Path, 'stat') as mock_stat, \
         patch('builtins.open', mock_open(read_data="")), \
         patch.object(yaml, 'safe_load') as mock_yaml:
        mock_stat.return_value.st_size = 100
        mock_yaml.return_value = {
            'pipeline': {
                'name': 'test',
                'stages': [{
                    'name': 'file-stage',
                    'type': 'file',
                    'watch_path': '/tmp/output\x00/etc/passwd'
                }]
            }
        }
        with pytest.raises(ValueError, match="invalid sequence"):
            config.load()


def test_endpoint_uppercase_scheme_accepted(tmp_path):
    """Test that endpoint with uppercase HTTP scheme is accepted (case-insensitive)."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: http-stage
      type: http
      endpoint: HTTP://localhost:8080/api
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert data.stages[0].endpoint == "HTTP://localhost:8080/api"


def test_endpoint_mixed_case_scheme_accepted(tmp_path):
    """Test that endpoint with mixed case HTTPS scheme is accepted."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: http-stage
      type: http
      endpoint: HttpS://api.example.com/endpoint
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert data.stages[0].endpoint == "HttpS://api.example.com/endpoint"


def test_header_value_with_null_byte_rejected(tmp_path):
    """Test that header value with null byte raises ValueError."""
    from unittest.mock import mock_open

    config_file = tmp_path / "pipeline.yml"
    config = PipelineConfig(str(config_file))

    # Mock yaml.safe_load to return data with null byte in header value
    import yaml
    with patch.object(Path, 'exists', return_value=True), \
         patch.object(Path, 'stat') as mock_stat, \
         patch('builtins.open', mock_open(read_data="")), \
         patch.object(yaml, 'safe_load') as mock_yaml:
        mock_stat.return_value.st_size = 100
        mock_yaml.return_value = {
            'pipeline': {
                'name': 'test',
                'stages': [{
                    'name': 'http-stage',
                    'type': 'http',
                    'endpoint': 'http://localhost/api',
                    'headers': {
                        'Authorization': 'Bearer token\x00malicious'
                    }
                }]
            }
        }
        with pytest.raises(ValueError, match="header value contains invalid characters"):
            config.load()


def test_header_name_with_null_byte_rejected(tmp_path):
    """Test that header name with null byte raises ValueError."""
    from unittest.mock import mock_open

    config_file = tmp_path / "pipeline.yml"
    config = PipelineConfig(str(config_file))

    # Mock yaml.safe_load to return data with null byte in header name
    import yaml
    with patch.object(Path, 'exists', return_value=True), \
         patch.object(Path, 'stat') as mock_stat, \
         patch('builtins.open', mock_open(read_data="")), \
         patch.object(yaml, 'safe_load') as mock_yaml:
        mock_stat.return_value.st_size = 100
        mock_yaml.return_value = {
            'pipeline': {
                'name': 'test',
                'stages': [{
                    'name': 'http-stage',
                    'type': 'http',
                    'endpoint': 'http://localhost/api',
                    'headers': {
                        'X-Bad\x00Name': 'value'
                    }
                }]
            }
        }
        with pytest.raises(ValueError, match="header name contains invalid characters"):
            config.load()


def test_config_file_too_large_rejected(tmp_path):
    """Test that config file larger than 1MB raises ValueError."""
    from unittest.mock import patch

    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test
  stages:
    - name: s1
      type: http
      endpoint: http://localhost/test
""")

    config = PipelineConfig(str(config_file))

    # Mock the stat() method to return a large file size
    with patch.object(Path, 'stat') as mock_stat:
        mock_stat.return_value.st_size = 2 * 1024 * 1024  # 2MB
        with pytest.raises(ValueError, match="Config file too large.*max 1MB"):
            config.load()


# Security tests for webhook URL SSRF protection

def test_webhook_url_rejects_localhost(tmp_path):
    """Test that webhook_url with localhost raises ValueError (SSRF protection)."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  webhook_url: http://localhost/webhook
  stages:
    - name: stage-1
      type: http
      endpoint: http://example.com/health
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="loopback"):
        config.load()


def test_webhook_url_rejects_127_0_0_1(tmp_path):
    """Test that webhook_url with 127.0.0.1 raises ValueError (SSRF protection)."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  webhook_url: http://127.0.0.1/webhook
  stages:
    - name: stage-1
      type: http
      endpoint: http://example.com/health
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="loopback"):
        config.load()


def test_webhook_url_rejects_private_ip(tmp_path):
    """Test that webhook_url with private IP raises ValueError (SSRF protection)."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  webhook_url: http://192.168.1.1/webhook
  stages:
    - name: stage-1
      type: http
      endpoint: http://example.com/health
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="private"):
        config.load()


def test_webhook_url_rejects_link_local(tmp_path):
    """Test that webhook_url with link-local address raises ValueError (SSRF protection)."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  webhook_url: http://169.254.169.254/webhook
  stages:
    - name: stage-1
      type: http
      endpoint: http://example.com/health
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="link-local"):
        config.load()


def test_webhook_url_rejects_invalid_scheme(tmp_path):
    """Test that webhook_url with non-http/https scheme raises ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  webhook_url: file:///etc/passwd
  stages:
    - name: stage-1
      type: http
      endpoint: http://example.com/health
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="scheme"):
        config.load()


def test_webhook_auth_type_auto(tmp_path):
    """Test that webhook_auth_type defaults to auto."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  webhook_url: http://example.com/webhook
  webhook_auth: my-token
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/health
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert data.webhook_auth_type == "auto"


def test_webhook_auth_type_bearer(tmp_path):
    """Test that webhook_auth_type bearer is parsed correctly."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  webhook_url: http://example.com/webhook
  webhook_auth: my-token
  webhook_auth_type: bearer
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/health
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert data.webhook_auth_type == "bearer"


def test_webhook_auth_type_basic(tmp_path):
    """Test that webhook_auth_type basic is parsed correctly."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  webhook_url: http://example.com/webhook
  webhook_auth: user:password
  webhook_auth_type: basic
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/health
""")
    config = PipelineConfig(str(config_file))
    data = config.load()
    assert data.webhook_auth_type == "basic"


def test_webhook_auth_type_invalid(tmp_path):
    """Test that invalid webhook_auth_type raises ValueError."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  webhook_url: http://example.com/webhook
  webhook_auth: my-token
  webhook_auth_type: oauth2
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/health
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="webhook_auth_type.*must be one of"):
        config.load()


# Environment variable resolution tests

def test_webhook_auth_env_var_resolution(tmp_path):
    """Test that webhook_auth resolves environment variables."""
    import os
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  webhook_url: http://example.com/webhook
  webhook_auth: ${ENV:TEST_WEBHOOK_TOKEN}
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/health
""")

    # Set env var
    os.environ['TEST_WEBHOOK_TOKEN'] = 'secret-token-123'
    try:
        config = PipelineConfig(str(config_file))
        data = config.load()
        assert data.webhook_auth == 'secret-token-123'
    finally:
        # Clean up
        del os.environ['TEST_WEBHOOK_TOKEN']


def test_webhook_auth_env_var_missing(tmp_path):
    """Test that missing env var raises clear error."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  webhook_url: http://example.com/webhook
  webhook_auth: ${ENV:MISSING_WEBHOOK_TOKEN}
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/health
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="Environment variable.*MISSING_WEBHOOK_TOKEN.*not set"):
        config.load()


def test_stage_auth_credential_env_var_resolution(tmp_path):
    """Test that stage auth credentials resolve environment variables."""
    import os
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/api
      auth:
        type: bearer
        credentials:
          token: ${ENV:TEST_API_TOKEN}
""")

    # Set env var
    os.environ['TEST_API_TOKEN'] = 'my-api-token-456'
    try:
        config = PipelineConfig(str(config_file))
        data = config.load()
        assert data.stages[0].auth_credentials['token'] == 'my-api-token-456'
    finally:
        # Clean up
        del os.environ['TEST_API_TOKEN']


def test_stage_auth_credential_env_var_missing(tmp_path):
    """Test that missing env var in stage auth raises clear error."""
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/api
      auth:
        type: bearer
        credentials:
          token: ${ENV:MISSING_API_TOKEN}
""")
    config = PipelineConfig(str(config_file))
    with pytest.raises(ValueError, match="Environment variable.*MISSING_API_TOKEN.*not set"):
        config.load()


def test_basic_auth_password_env_var_resolution(tmp_path):
    """Test that Basic auth password resolves environment variables."""
    import os
    config_file = tmp_path / "pipeline.yml"
    config_file.write_text("""
pipeline:
  name: test-pipeline
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/api
      auth:
        type: basic
        credentials:
          username: admin
          password: ${ENV:TEST_PASSWORD}
""")

    # Set env var
    os.environ['TEST_PASSWORD'] = 'secure-password-789'
    try:
        config = PipelineConfig(str(config_file))
        data = config.load()
        assert data.stages[0].auth_credentials['username'] == 'admin'
        assert data.stages[0].auth_credentials['password'] == 'secure-password-789'
    finally:
        # Clean up
        del os.environ['TEST_PASSWORD']
