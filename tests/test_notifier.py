"""Tests for webhook notifier."""
import pytest
from unittest.mock import Mock, patch
from src.notifier import Notifier


def test_notifier_no_webhook():
    """Test notifier with no webhook configured."""
    notifier = Notifier()
    run_data = {"id": 1, "status": "failed"}
    result = notifier.send_notification(run_data)
    assert result is False


def test_notifier_passed_status():
    """Test notifier doesn't send for passed status."""
    notifier = Notifier(webhook_url="http://example.com/webhook")
    run_data = {"id": 1, "status": "passed"}
    result = notifier.send_notification(run_data)
    assert result is False


@patch('src.notifier.requests.post')
def test_notifier_failed_status(mock_post):
    """Test notifier sends for failed status."""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_post.return_value = mock_response

    notifier = Notifier(webhook_url="http://example.com/webhook")
    run_data = {
        "id": 1,
        "pipeline_name": "test-pipeline",
        "status": "failed",
        "start_time": "2024-01-01T00:00:00Z",
        "end_time": "2024-01-01T00:01:00Z",
        "total_duration_seconds": 60.0,
        "error_message": "Stage 1 failed",
    }

    result = notifier.send_notification(run_data)
    assert result is True
    assert mock_post.called
    assert mock_post.call_args[0][0] == "http://example.com/webhook"

    # Check payload
    call_kwargs = mock_post.call_args[1]
    payload = call_kwargs['json']
    assert payload['event'] == 'validation_failure'
    assert payload['run_id'] == 1
    assert payload['status'] == 'failed'


@patch('src.notifier.requests.post')
def test_notifier_with_bearer_auth(mock_post):
    """Test notifier with Bearer token authentication."""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_post.return_value = mock_response

    notifier = Notifier(
        webhook_url="http://example.com/webhook",
        webhook_auth="my-secret-token"
    )
    run_data = {
        "id": 1,
        "pipeline_name": "test-pipeline",
        "status": "failed",
        "start_time": "2024-01-01T00:00:00Z",
    }

    result = notifier.send_notification(run_data)
    assert result is True

    # Check auth header
    call_kwargs = mock_post.call_args[1]
    headers = call_kwargs['headers']
    assert 'Authorization' in headers
    assert headers['Authorization'].startswith('Bearer')


@patch('src.notifier.requests.post')
def test_notifier_with_basic_auth(mock_post):
    """Test notifier with Basic authentication."""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_post.return_value = mock_response

    notifier = Notifier(
        webhook_url="http://example.com/webhook",
        webhook_auth="user:password"
    )
    run_data = {
        "id": 1,
        "pipeline_name": "test-pipeline",
        "status": "error",
        "start_time": "2024-01-01T00:00:00Z",
    }

    result = notifier.send_notification(run_data)
    assert result is True

    # Check auth header
    call_kwargs = mock_post.call_args[1]
    headers = call_kwargs['headers']
    assert 'Authorization' in headers
    assert headers['Authorization'].startswith('Basic')


@patch('src.notifier.requests.post')
def test_notifier_with_stage_results(mock_post):
    """Test notifier includes failed stage information."""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_post.return_value = mock_response

    notifier = Notifier(webhook_url="http://example.com/webhook")
    run_data = {
        "id": 1,
        "pipeline_name": "test-pipeline",
        "status": "failed",
        "start_time": "2024-01-01T00:00:00Z",
    }
    stage_results = [
        {
            "stage_name": "stage-1",
            "stage_type": "http",
            "status": "failed",
            "error_message": "Connection timeout",
            "duration_seconds": 30.0,
        },
        {
            "stage_name": "stage-2",
            "stage_type": "file",
            "status": "pending",
            "error_message": None,
            "duration_seconds": None,
        },
    ]

    result = notifier.send_notification(run_data, stage_results)
    assert result is True

    # Check payload includes failed stages
    call_kwargs = mock_post.call_args[1]
    payload = call_kwargs['json']
    assert 'failed_stages' in payload
    assert len(payload['failed_stages']) == 1
    assert payload['failed_stages'][0]['name'] == 'stage-1'
    assert payload['total_stages'] == 2


@patch('src.notifier.requests.post')
def test_notifier_request_failure(mock_post):
    """Test notifier handles request failures gracefully."""
    import requests
    mock_post.side_effect = requests.RequestException("Network error")

    notifier = Notifier(webhook_url="http://example.com/webhook")
    run_data = {
        "id": 1,
        "pipeline_name": "test-pipeline",
        "status": "failed",
        "start_time": "2024-01-01T00:00:00Z",
    }

    result = notifier.send_notification(run_data)
    assert result is False


@patch('src.notifier.requests.post')
def test_notifier_non_200_response(mock_post):
    """Test notifier handles non-200 responses."""
    mock_response = Mock()
    mock_response.status_code = 500
    mock_response.text = "Internal Server Error"
    mock_post.return_value = mock_response

    notifier = Notifier(webhook_url="http://example.com/webhook")
    run_data = {
        "id": 1,
        "pipeline_name": "test-pipeline",
        "status": "timeout",
        "start_time": "2024-01-01T00:00:00Z",
    }

    result = notifier.send_notification(run_data)
    assert result is False


@patch('src.notifier.requests.post')
def test_notifier_202_accepted(mock_post):
    """Test notifier accepts 202 Accepted as success."""
    mock_response = Mock()
    mock_response.status_code = 202
    mock_post.return_value = mock_response

    notifier = Notifier(webhook_url="http://example.com/webhook")
    run_data = {
        "id": 1,
        "pipeline_name": "test-pipeline",
        "status": "failed",
        "start_time": "2024-01-01T00:00:00Z",
    }

    result = notifier.send_notification(run_data)
    assert result is True


def test_notifier_rejects_localhost():
    """Test notifier rejects localhost URLs (SSRF protection)."""
    with pytest.raises(ValueError, match="loopback"):
        Notifier(webhook_url="http://localhost/webhook")


def test_notifier_rejects_127_0_0_1():
    """Test notifier rejects 127.0.0.1 URLs (SSRF protection)."""
    with pytest.raises(ValueError, match="loopback"):
        Notifier(webhook_url="http://127.0.0.1/webhook")


def test_notifier_rejects_private_ip():
    """Test notifier rejects private IP ranges (SSRF protection)."""
    with pytest.raises(ValueError, match="private"):
        Notifier(webhook_url="http://192.168.1.1/webhook")


def test_notifier_rejects_link_local():
    """Test notifier rejects link-local addresses (SSRF protection)."""
    with pytest.raises(ValueError, match="link-local"):
        Notifier(webhook_url="http://169.254.169.254/webhook")


def test_notifier_rejects_invalid_scheme():
    """Test notifier rejects non-http/https schemes (SSRF protection)."""
    with pytest.raises(ValueError, match="scheme"):
        Notifier(webhook_url="file:///etc/passwd")


def test_notifier_rejects_no_hostname():
    """Test notifier rejects URLs without hostname."""
    with pytest.raises(ValueError, match="hostname"):
        Notifier(webhook_url="http:///webhook")


def test_notifier_explicit_auth_type_bearer():
    """Test notifier with explicit bearer auth type."""
    with patch('src.notifier.requests.post') as mock_post:
        mock_response = Mock()
        mock_response.status_code = 200
        mock_post.return_value = mock_response

        notifier = Notifier(
            webhook_url="http://example.com/webhook",
            webhook_auth="my-token-123",
            auth_type="bearer"
        )
        run_data = {
            "id": 1,
            "pipeline_name": "test-pipeline",
            "status": "failed",
            "start_time": "2024-01-01T00:00:00Z",
        }

        result = notifier.send_notification(run_data)
        assert result is True

        # Check auth header uses Bearer
        call_kwargs = mock_post.call_args[1]
        headers = call_kwargs['headers']
        assert headers['Authorization'] == 'Bearer my-token-123'


def test_notifier_explicit_auth_type_basic():
    """Test notifier with explicit basic auth type."""
    with patch('src.notifier.requests.post') as mock_post:
        mock_response = Mock()
        mock_response.status_code = 200
        mock_post.return_value = mock_response

        notifier = Notifier(
            webhook_url="http://example.com/webhook",
            webhook_auth="user:pass",
            auth_type="basic"
        )
        run_data = {
            "id": 1,
            "pipeline_name": "test-pipeline",
            "status": "failed",
            "start_time": "2024-01-01T00:00:00Z",
        }

        result = notifier.send_notification(run_data)
        assert result is True

        # Check auth header uses Basic
        call_kwargs = mock_post.call_args[1]
        headers = call_kwargs['headers']
        assert headers['Authorization'].startswith('Basic')


def test_notifier_timeout_tuple():
    """Test notifier uses separate connect and read timeouts."""
    with patch('src.notifier.requests.post') as mock_post:
        mock_response = Mock()
        mock_response.status_code = 200
        mock_post.return_value = mock_response

        notifier = Notifier(webhook_url="http://example.com/webhook")
        run_data = {
            "id": 1,
            "pipeline_name": "test-pipeline",
            "status": "failed",
            "start_time": "2024-01-01T00:00:00Z",
        }

        result = notifier.send_notification(run_data)
        assert result is True

        # Check timeout is a tuple (connect, read)
        call_kwargs = mock_post.call_args[1]
        timeout = call_kwargs['timeout']
        assert timeout == (5, 10)
