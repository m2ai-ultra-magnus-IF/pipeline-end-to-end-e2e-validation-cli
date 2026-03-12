"""Tests for CLI interface."""
import json
import tempfile
from pathlib import Path
from click.testing import CliRunner
from src.cli import cli


def test_cli_help():
    """Test that CLI shows help."""
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "validate" in result.output
    assert "status" in result.output
    assert "report" in result.output


def test_cli_version():
    """Test that CLI shows version."""
    runner = CliRunner()
    result = runner.invoke(cli, ["--version"])
    assert result.exit_code == 0
    assert "0.1.0" in result.output


def test_cli_verbose_flag():
    """Test that verbose flag is recognized."""
    runner = CliRunner()
    result = runner.invoke(cli, ["--verbose", "--help"])
    assert result.exit_code == 0


def test_validate_help():
    """Test validate command help."""
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--help"])
    assert result.exit_code == 0
    assert "--config" in result.output
    assert "--timeout" in result.output
    assert "--dry-run" in result.output


def test_status_help():
    """Test status command help."""
    runner = CliRunner()
    result = runner.invoke(cli, ["status", "--help"])
    assert result.exit_code == 0
    assert "--run-id" in result.output
    assert "--limit" in result.output


def test_report_help():
    """Test report command help."""
    runner = CliRunner()
    result = runner.invoke(cli, ["report", "--help"])
    assert result.exit_code == 0
    assert "--run-id" in result.output
    assert "--output" in result.output
    assert "--file" in result.output


def test_validate_missing_config():
    """Test validate with missing config file."""
    runner = CliRunner()
    result = runner.invoke(cli, ["validate", "--config", "nonexistent.yml"])
    assert result.exit_code != 0
    assert "not found" in result.output.lower() or "does not exist" in result.output.lower()


def test_validate_config_required():
    """Test validate requires --config option."""
    runner = CliRunner()
    result = runner.invoke(cli, ["validate"])
    assert result.exit_code != 0
    assert "Missing option" in result.output or "required" in result.output.lower()


def test_validate_dry_run():
    """Test validate with --dry-run flag using real config."""
    runner = CliRunner()
    config_path = "config/pipeline-example.yml"

    # Check if config exists
    if not Path(config_path).exists():
        # Create a temporary config for the test
        with runner.isolated_filesystem():
            config_content = """pipeline:
  name: test-pipeline
  description: Test pipeline
  global_timeout: 300
  stages:
    - name: test-stage
      type: http
      endpoint: http://example.com
      timeout: 30
"""
            Path("test-config.yml").write_text(config_content)
            config_path = "test-config.yml"

            result = runner.invoke(cli, ["validate", "--config", config_path, "--dry-run"])
    else:
        result = runner.invoke(cli, ["validate", "--config", config_path, "--dry-run"])

    assert result.exit_code == 0
    assert "valid" in result.output.lower() or "dry run" in result.output.lower()


def test_validate_dry_run_verbose():
    """Test validate with --dry-run and --verbose flags."""
    runner = CliRunner()

    with runner.isolated_filesystem():
        config_content = """pipeline:
  name: verbose-test-pipeline
  description: Test pipeline for verbose mode
  global_timeout: 300
  stages:
    - name: http-stage
      type: http
      endpoint: http://example.com
      timeout: 30
    - name: file-stage
      type: file
      watch_path: /tmp/test
      timeout: 10
"""
        Path("test-config.yml").write_text(config_content)

        result = runner.invoke(cli, ["--verbose", "validate", "--config", "test-config.yml", "--dry-run"])

    assert result.exit_code == 0
    assert "[VERBOSE]" in result.output or "verbose" in result.output.lower()


def test_validate_invalid_config():
    """Test validate with invalid YAML config."""
    runner = CliRunner()

    with runner.isolated_filesystem():
        # Create invalid config (missing required fields)
        config_content = """pipeline:
  description: Missing name field
  stages: []
"""
        Path("invalid-config.yml").write_text(config_content)

        result = runner.invoke(cli, ["validate", "--config", "invalid-config.yml", "--dry-run"])

    assert result.exit_code != 0
    assert "invalid" in result.output.lower() or "error" in result.output.lower()


def test_status_no_runs():
    """Test status command with no runs in database."""
    runner = CliRunner()

    with runner.isolated_filesystem():
        # Create isolated data directory
        Path("data").mkdir(exist_ok=True)

        result = runner.invoke(cli, ["status"])

    # Should succeed but show "no runs" message
    assert result.exit_code == 0
    assert "no" in result.output.lower() or "found" in result.output.lower()


def test_status_nonexistent_run_id():
    """Test status command with nonexistent run ID."""
    runner = CliRunner()

    with runner.isolated_filesystem():
        # Create isolated data directory
        Path("data").mkdir(exist_ok=True)

        result = runner.invoke(cli, ["status", "--run-id", "999999"])

    assert result.exit_code != 0
    assert "not found" in result.output.lower()


def test_status_with_limit():
    """Test status command with --limit flag."""
    runner = CliRunner()

    with runner.isolated_filesystem():
        Path("data").mkdir(exist_ok=True)
        result = runner.invoke(cli, ["status", "--limit", "5"])

    # Should succeed (even with no runs)
    assert result.exit_code == 0


def test_report_missing_run_id():
    """Test report command requires --run-id option."""
    runner = CliRunner()
    result = runner.invoke(cli, ["report"])
    assert result.exit_code != 0
    assert "Missing option" in result.output or "required" in result.output.lower()


def test_report_nonexistent_run_id():
    """Test report command with nonexistent run ID."""
    runner = CliRunner()

    with runner.isolated_filesystem():
        Path("data").mkdir(exist_ok=True)
        result = runner.invoke(cli, ["report", "--run-id", "999999"])

    assert result.exit_code != 0
    assert "not found" in result.output.lower()


def test_report_json_output():
    """Test report command with JSON output format."""
    runner = CliRunner()

    with runner.isolated_filesystem():
        Path("data").mkdir(exist_ok=True)
        result = runner.invoke(cli, ["report", "--run-id", "999999", "--output", "json"])

    # Should still fail because run doesn't exist
    assert result.exit_code != 0


def test_report_save_to_file():
    """Test report command with --file option."""
    runner = CliRunner()

    with runner.isolated_filesystem():
        Path("data").mkdir(exist_ok=True)
        result = runner.invoke(cli, ["report", "--run-id", "999999", "--file", "report.txt"])

    # Should fail because run doesn't exist
    assert result.exit_code != 0


def test_verbose_flag_propagation():
    """Test that --verbose flag is properly propagated to commands."""
    runner = CliRunner()

    with runner.isolated_filesystem():
        config_content = """pipeline:
  name: test-pipeline
  stages:
    - name: test-stage
      type: http
      endpoint: http://example.com
"""
        Path("config.yml").write_text(config_content)
        Path("data").mkdir(exist_ok=True)

        # Test with validate
        result = runner.invoke(cli, ["--verbose", "validate", "--config", "config.yml", "--dry-run"])
        assert result.exit_code == 0

        # Test with status
        result = runner.invoke(cli, ["--verbose", "status"])
        assert result.exit_code == 0


def test_validate_invalid_timeout():
    """Test validate with invalid timeout value."""
    runner = CliRunner()

    with runner.isolated_filesystem():
        config_content = """pipeline:
  name: test-pipeline
  stages:
    - name: test-stage
      type: http
      endpoint: http://example.com
"""
        Path("config.yml").write_text(config_content)

        # Timeout should be an integer
        result = runner.invoke(cli, ["validate", "--config", "config.yml", "--timeout", "abc", "--dry-run"])

    assert result.exit_code != 0


def test_status_invalid_limit():
    """Test status with invalid limit value."""
    runner = CliRunner()

    result = runner.invoke(cli, ["status", "--limit", "abc"])

    assert result.exit_code != 0


def test_colorized_output_in_status():
    """Test that status command uses colorized output markers."""
    runner = CliRunner()

    with runner.isolated_filesystem():
        Path("data").mkdir(exist_ok=True)
        result = runner.invoke(cli, ["status"])

    # Should succeed, output may contain color codes or symbols
    assert result.exit_code == 0


def test_history_help():
    """Test history command help."""
    runner = CliRunner()
    result = runner.invoke(cli, ["history", "--help"])
    assert result.exit_code == 0
    assert "--limit" in result.output
    assert "--pipeline" in result.output
    assert "--output" in result.output


def test_history_no_runs():
    """Test history command with no runs in database."""
    runner = CliRunner()

    with runner.isolated_filesystem():
        Path("data").mkdir(exist_ok=True)
        result = runner.invoke(cli, ["history"])

    assert result.exit_code == 0
    assert "no" in result.output.lower() or "found" in result.output.lower()


def test_history_with_limit():
    """Test history command with --limit flag."""
    runner = CliRunner()

    with runner.isolated_filesystem():
        Path("data").mkdir(exist_ok=True)
        result = runner.invoke(cli, ["history", "--limit", "5"])

    # Should succeed (even with no runs)
    assert result.exit_code == 0


def test_history_with_pipeline_filter():
    """Test history command with --pipeline filter."""
    runner = CliRunner()

    with runner.isolated_filesystem():
        Path("data").mkdir(exist_ok=True)
        result = runner.invoke(cli, ["history", "--pipeline", "test-pipeline"])

    # Should succeed but show no runs found
    assert result.exit_code == 0
    assert "no" in result.output.lower() or "found" in result.output.lower()


def test_history_json_output():
    """Test history command with JSON output format."""
    runner = CliRunner()

    with runner.isolated_filesystem():
        Path("data").mkdir(exist_ok=True)

        # Create a database with some test runs
        from src.database import Database

        with Database("data/pipeline_validator.db") as db:
            db.initialize()
            run_id = db.create_run("test-pipeline", "/config/test.yml")
            db.update_run(run_id, "passed", total_duration=5.5)

        result = runner.invoke(cli, ["history", "--output", "json"])

    assert result.exit_code == 0

    # Verify JSON output
    import json
    output_data = json.loads(result.output)
    assert "summary" in output_data
    assert "runs" in output_data
    assert "total_runs" in output_data["summary"]
    assert output_data["summary"]["total_runs"] == 1


def test_validate_timeout_override():
    """Test validate command with --timeout override."""
    runner = CliRunner()

    with runner.isolated_filesystem():
        config_content = """pipeline:
  name: timeout-test-pipeline
  description: Test pipeline for timeout override
  global_timeout: 300
  stages:
    - name: test-stage
      type: http
      endpoint: http://example.com
      timeout: 30
"""
        Path("test-config.yml").write_text(config_content)

        # Test dry-run with timeout override
        result = runner.invoke(cli, ["validate", "--config", "test-config.yml", "--timeout", "60", "--dry-run"])

    assert result.exit_code == 0


def test_validate_timeout_override_verbose():
    """Test validate command with --timeout override in verbose mode."""
    runner = CliRunner()

    with runner.isolated_filesystem():
        config_content = """pipeline:
  name: timeout-test-pipeline
  description: Test pipeline for timeout override
  global_timeout: 300
  stages:
    - name: test-stage
      type: http
      endpoint: http://example.com
      timeout: 30
"""
        Path("test-config.yml").write_text(config_content)

        # Test verbose mode shows timeout override
        result = runner.invoke(cli, ["--verbose", "validate", "--config", "test-config.yml", "--timeout", "120", "--dry-run"])

    assert result.exit_code == 0
    assert "timeout" in result.output.lower() or "[VERBOSE]" in result.output
