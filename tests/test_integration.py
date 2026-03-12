"""End-to-end integration tests for CLI commands.

These tests verify the complete flow through the CLI interface,
including validate, status, and report commands.
"""
import pytest
from pathlib import Path
from unittest.mock import Mock, patch
from click.testing import CliRunner
import yaml
import json

from src.cli import cli
from src.database import Database
from src.monitor import MonitorResult


@pytest.fixture
def cli_runner():
    """Create a Click CLI test runner."""
    return CliRunner()


@pytest.fixture
def sample_config(tmp_path):
    """Create a sample pipeline configuration file."""
    config = {
        'pipeline': {
            'name': 'cli-test-pipeline',
            'description': 'Test pipeline for CLI integration tests',
            'global_timeout': 120,
            'stages': [
                {
                    'name': 'api-check',
                    'type': 'http',
                    'endpoint': 'http://example.com/api',
                    'timeout': 30,
                    'poll_interval': 2
                },
                {
                    'name': 'output-check',
                    'type': 'file',
                    'watch_path': '/tmp/test_output',
                    'file_pattern': '*.done',
                    'timeout': 20
                }
            ]
        }
    }

    config_path = tmp_path / "pipeline.yml"
    with open(config_path, 'w') as f:
        yaml.dump(config, f)

    return config_path


@pytest.fixture
def empty_config(tmp_path):
    """Create a config with no stages."""
    config = {
        'pipeline': {
            'name': 'empty-pipeline',
            'stages': []
        }
    }

    config_path = tmp_path / "empty.yml"
    with open(config_path, 'w') as f:
        yaml.dump(config, f)

    return config_path


def test_validate_command_dry_run(cli_runner, sample_config):
    """Test validate command in dry-run mode."""
    result = cli_runner.invoke(cli, [
        'validate',
        '--config', str(sample_config),
        '--dry-run'
    ])

    assert result.exit_code == 0
    assert 'Dry run mode' in result.output
    assert 'cli-test-pipeline' in result.output
    assert 'api-check' in result.output
    assert 'output-check' in result.output
    assert 'configuration is valid' in result.output


def test_validate_command_dry_run_verbose(cli_runner, sample_config):
    """Test validate command in dry-run mode with verbose output."""
    result = cli_runner.invoke(cli, [
        '--verbose',
        'validate',
        '--config', str(sample_config),
        '--dry-run'
    ])

    assert result.exit_code == 0
    assert 'VERBOSE' in result.output
    assert 'Configuration loaded successfully' in result.output


def test_validate_command_with_mocked_stages(cli_runner, sample_config, tmp_path):
    """Test full validate command flow with mocked monitors."""
    # Patch monitor creation at the module level
    with patch('src.monitor.create_monitor') as mock_create_monitor:
        # Mock successful monitors
        mock_monitor = Mock()
        mock_monitor.wait_for_completion.return_value = MonitorResult(
            stage_name="test",
            success=True,
            duration_seconds=1.5,
            details={"status": "ok"}
        )
        mock_create_monitor.return_value = mock_monitor

        # Use isolated filesystem to avoid interfering with main DB
        with cli_runner.isolated_filesystem(temp_dir=tmp_path):
            result = cli_runner.invoke(cli, [
                'validate',
                '--config', str(sample_config)
            ])

            # Should succeed
            assert result.exit_code == 0
            assert 'Validation PASSED' in result.output or 'PASSED' in result.output
            assert 'cli-test-pipeline' in result.output


def test_validate_command_with_failed_stage(cli_runner, sample_config, tmp_path):
    """Test validate command when a stage fails."""
    with patch('src.monitor.create_monitor') as mock_create_monitor:
        def create_monitor_side_effect(stage_config):
            mock_monitor = Mock()
            if stage_config.name == "api-check":
                mock_monitor.wait_for_completion.return_value = MonitorResult(
                    stage_name="api-check",
                    success=True,
                    duration_seconds=1.0
                )
            else:  # output-check fails
                mock_monitor.wait_for_completion.return_value = MonitorResult(
                    stage_name="output-check",
                    success=False,
                    duration_seconds=20.0,
                    error_message="File not found"
                )
            return mock_monitor

        mock_create_monitor.side_effect = create_monitor_side_effect

        with cli_runner.isolated_filesystem(temp_dir=tmp_path):
            result = cli_runner.invoke(cli, [
                'validate',
                '--config', str(sample_config)
            ])

            # Should fail
            assert result.exit_code == 1
            assert 'FAILED' in result.output
            assert 'output-check' in result.output or 'File not found' in result.output


def test_validate_command_config_not_found(cli_runner, tmp_path):
    """Test validate command with non-existent config file."""
    nonexistent = tmp_path / "nonexistent.yml"

    result = cli_runner.invoke(cli, [
        'validate',
        '--config', str(nonexistent)
    ])

    # Click returns exit code 2 for missing required file paths
    assert result.exit_code in [1, 2]
    assert 'does not exist' in result.output or 'not found' in result.output.lower()


def test_validate_command_invalid_config(cli_runner, tmp_path):
    """Test validate command with invalid config."""
    # Create invalid config (missing required field)
    invalid_config = {
        'pipeline': {
            'description': 'Missing name',
            'stages': []
        }
    }

    config_path = tmp_path / "invalid.yml"
    with open(config_path, 'w') as f:
        yaml.dump(invalid_config, f)

    result = cli_runner.invoke(cli, [
        'validate',
        '--config', str(config_path)
    ])

    assert result.exit_code == 1
    assert 'Invalid configuration' in result.output or 'name' in result.output


def test_status_command_no_runs(cli_runner, tmp_path):
    """Test status command when no runs exist."""
    # Use isolated filesystem with empty database
    with cli_runner.isolated_filesystem(temp_dir=tmp_path):
        # Initialize empty database in the default location
        with Database() as db:
            db.initialize()

        result = cli_runner.invoke(cli, ['status'])

        assert result.exit_code == 0
        assert 'No validation runs found' in result.output


def test_status_command_with_runs(cli_runner, tmp_path, sample_config):
    """Test status command showing recent runs."""
    with cli_runner.isolated_filesystem(temp_dir=tmp_path):
        # Create a run in the default database location
        with Database() as db:
            db.initialize()
            run_id = db.create_run("test-pipeline", str(sample_config))
            db.update_run(run_id, "passed", total_duration=5.5)

        result = cli_runner.invoke(cli, ['status'])

        assert result.exit_code == 0
        assert 'test-pipeline' in result.output
        assert 'PASSED' in result.output or 'passed' in result.output


def test_status_command_specific_run(cli_runner, tmp_path):
    """Test status command for a specific run ID."""
    with cli_runner.isolated_filesystem(temp_dir=tmp_path):
        # Create a run with stage results
        with Database() as db:
            db.initialize()
            run_id = db.create_run("detailed-pipeline", "/path/to/config.yml")
            stage_id = db.create_stage_result(run_id, "test-stage", "http")
            db.update_stage_result(stage_id, "passed", duration=2.5)
            db.update_run(run_id, "passed", total_duration=3.0)

        result = cli_runner.invoke(cli, [
            'status',
            '--run-id', str(run_id)
        ])

        assert result.exit_code == 0
        assert 'detailed-pipeline' in result.output
        assert 'test-stage' in result.output
        assert 'PASSED' in result.output or 'passed' in result.output


def test_status_command_run_not_found(cli_runner, tmp_path):
    """Test status command for non-existent run ID."""
    with cli_runner.isolated_filesystem(temp_dir=tmp_path):
        with Database() as db:
            db.initialize()

        result = cli_runner.invoke(cli, [
            'status',
            '--run-id', '99999'
        ])

        assert result.exit_code == 1
        assert 'not found' in result.output


def test_report_command_for_completed_run(cli_runner, tmp_path):
    """Test report generation for a completed run."""
    with cli_runner.isolated_filesystem(temp_dir=tmp_path):
        # Create a complete run with stages
        with Database() as db:
            db.initialize()
            run_id = db.create_run("report-test-pipeline", "/path/to/config.yml")

            # Add stage results
            stage1_id = db.create_stage_result(run_id, "stage1", "http")
            db.update_stage_result(stage1_id, "passed", duration=1.5)

            stage2_id = db.create_stage_result(run_id, "stage2", "file")
            db.update_stage_result(stage2_id, "passed", duration=2.0)

            db.update_run(run_id, "passed", total_duration=3.5)

        # Generate text report
        result = cli_runner.invoke(cli, [
            'report',
            '--run-id', str(run_id),
            '--output', 'text'
        ])

        assert result.exit_code == 0
        assert 'report-test-pipeline' in result.output
        assert 'stage1' in result.output
        assert 'stage2' in result.output
        assert 'PASSED' in result.output or 'passed' in result.output


def test_report_command_json_format(cli_runner, tmp_path):
    """Test report generation in JSON format."""
    with cli_runner.isolated_filesystem(temp_dir=tmp_path):
        with Database() as db:
            db.initialize()
            run_id = db.create_run("json-test-pipeline", "/path/to/config.yml")
            stage_id = db.create_stage_result(run_id, "test-stage", "http")
            db.update_stage_result(stage_id, "passed", duration=1.0)
            db.update_run(run_id, "passed", total_duration=1.5)

        result = cli_runner.invoke(cli, [
            'report',
            '--run-id', str(run_id),
            '--output', 'json'
        ])

        assert result.exit_code == 0

        # Verify it's valid JSON
        try:
            report_data = json.loads(result.output)
            assert report_data['pipeline_name'] == 'json-test-pipeline'
            assert report_data['status'] == 'passed'
        except json.JSONDecodeError:
            pytest.fail("Report output is not valid JSON")


def test_report_command_save_to_file(cli_runner, tmp_path):
    """Test saving report to a file."""
    with cli_runner.isolated_filesystem(temp_dir=tmp_path):
        with Database() as db:
            db.initialize()
            run_id = db.create_run("file-report-pipeline", "/path/to/config.yml")
            db.update_run(run_id, "passed", total_duration=1.0)

        report_path = Path("report.txt")

        result = cli_runner.invoke(cli, [
            'report',
            '--run-id', str(run_id),
            '--file', str(report_path)
        ])

        assert result.exit_code == 0
        assert report_path.exists()
        assert 'Report saved' in result.output

        # Verify file contents
        content = report_path.read_text()
        assert 'file-report-pipeline' in content


def test_report_command_run_not_found(cli_runner, tmp_path):
    """Test report command for non-existent run."""
    with cli_runner.isolated_filesystem(temp_dir=tmp_path):
        with Database() as db:
            db.initialize()

        result = cli_runner.invoke(cli, [
            'report',
            '--run-id', '99999'
        ])

        assert result.exit_code == 1
        assert 'not found' in result.output


def test_cli_version_option(cli_runner):
    """Test --version option."""
    result = cli_runner.invoke(cli, ['--version'])

    assert result.exit_code == 0
    assert '0.1.0' in result.output


def test_validate_command_empty_pipeline(cli_runner, empty_config, tmp_path):
    """Test validate command with empty pipeline (no stages)."""
    with cli_runner.isolated_filesystem(temp_dir=tmp_path):
        result = cli_runner.invoke(cli, [
            'validate',
            '--config', str(empty_config)
        ])

        # Empty pipeline should pass
        assert result.exit_code == 0
        assert 'PASSED' in result.output or 'passed' in result.output


def test_end_to_end_full_workflow(cli_runner, sample_config, tmp_path):
    """Test complete end-to-end workflow: validate -> status -> report."""
    import re

    with cli_runner.isolated_filesystem(temp_dir=tmp_path):
        with patch('src.monitor.create_monitor') as mock_create_monitor:
            mock_monitor = Mock()
            mock_monitor.wait_for_completion.return_value = MonitorResult(
                stage_name="test",
                success=True,
                duration_seconds=1.0
            )
            mock_create_monitor.return_value = mock_monitor

            # Step 1: Run validation
            result = cli_runner.invoke(cli, [
                'validate',
                '--config', str(sample_config)
            ])

            assert result.exit_code == 0
            assert 'PASSED' in result.output

            # Extract run_id from output
            match = re.search(r'Run ID: (\d+)', result.output)
            assert match is not None
            run_id = match.group(1)

        # Step 2: Check status
        result = cli_runner.invoke(cli, [
            'status',
            '--run-id', run_id
        ])

        assert result.exit_code == 0
        assert 'cli-test-pipeline' in result.output
        assert 'PASSED' in result.output

        # Step 3: Generate report
        result = cli_runner.invoke(cli, [
            'report',
            '--run-id', run_id
        ])

        assert result.exit_code == 0
        assert 'cli-test-pipeline' in result.output
        assert 'api-check' in result.output
        assert 'output-check' in result.output
