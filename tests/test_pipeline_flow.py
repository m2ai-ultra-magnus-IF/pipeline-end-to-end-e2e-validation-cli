"""Integration tests for pipeline flow orchestration."""
import pytest
from pathlib import Path
from unittest.mock import Mock, patch
import yaml

from src.pipeline_flow import PipelineFlow, run_pipeline_flow
from src.config import StageConfig
from src.monitor import MonitorResult
from src.database import Database


@pytest.fixture
def sample_config_file(tmp_path):
    """Create a sample pipeline configuration file."""
    config = {
        'pipeline': {
            'name': 'test-pipeline',
            'description': 'Test pipeline for integration tests',
            'global_timeout': 300,
            'stages': [
                {
                    'name': 'http-stage',
                    'type': 'http',
                    'endpoint': 'http://example.com/api',
                    'timeout': 30,
                    'poll_interval': 2,
                    'success_criteria': {'status_code': 200}
                },
                {
                    'name': 'file-stage',
                    'type': 'file',
                    'watch_path': '/tmp/test_output',
                    'file_pattern': '*.done',
                    'timeout': 20,
                    'poll_interval': 1
                }
            ]
        }
    }

    config_path = tmp_path / "pipeline.yml"
    with open(config_path, 'w') as f:
        yaml.dump(config, f)

    return config_path


@pytest.fixture
def minimal_config_file(tmp_path):
    """Create a minimal pipeline configuration with no stages."""
    config = {
        'pipeline': {
            'name': 'minimal-pipeline',
            'description': 'Minimal test pipeline',
            'global_timeout': 60,
            'stages': []
        }
    }

    config_path = tmp_path / "minimal.yml"
    with open(config_path, 'w') as f:
        yaml.dump(config, f)

    return config_path


def test_pipeline_flow_initialization(tmp_path, sample_config_file):
    """Test that PipelineFlow initializes correctly."""
    db_path = tmp_path / "test.db"
    flow = PipelineFlow(str(sample_config_file), str(db_path))

    assert flow.config_path == sample_config_file
    assert flow.db_path == db_path
    assert flow._config is None
    assert flow._db is None


def test_pipeline_flow_context_manager(tmp_path, sample_config_file):
    """Test that PipelineFlow works as a context manager."""
    db_path = tmp_path / "test.db"

    with PipelineFlow(str(sample_config_file), str(db_path)) as flow:
        assert flow._db is not None
        # Database should be initialized
        assert db_path.exists()

    # After exiting context, database should be closed
    # (we can't easily verify this without accessing private state)


def test_pipeline_flow_load_config(tmp_path, sample_config_file):
    """Test config loading in PipelineFlow."""
    db_path = tmp_path / "test.db"

    with PipelineFlow(str(sample_config_file), str(db_path)) as flow:
        flow.load_config()

        assert flow._config is not None
        assert flow._config.name == 'test-pipeline'
        assert len(flow._config.stages) == 2


def test_pipeline_flow_load_config_file_not_found(tmp_path):
    """Test that loading non-existent config raises error."""
    db_path = tmp_path / "test.db"
    config_path = tmp_path / "nonexistent.yml"

    with PipelineFlow(str(config_path), str(db_path)) as flow:
        with pytest.raises(FileNotFoundError, match="not found"):
            flow.load_config()


def test_full_validation_flow_with_mock_monitors(tmp_path, sample_config_file):
    """Test complete validation flow with mocked monitors."""
    db_path = tmp_path / "test.db"

    # Mock the monitor creation to return successful results
    with patch('src.validator.create_monitor') as mock_create_monitor:
        mock_monitor = Mock()
        mock_monitor.wait_for_completion.return_value = MonitorResult(
            stage_name="test-stage",
            success=True,
            duration_seconds=1.5,
            details={"status": "ok"}
        )
        mock_create_monitor.return_value = mock_monitor

        with PipelineFlow(str(sample_config_file), str(db_path)) as flow:
            # Run the validation
            run_id = flow.run()

            # Verify run was created
            assert run_id is not None
            assert run_id > 0

            # Get the result
            result = flow.get_result(run_id)

            assert result is not None
            assert result.run_id == run_id
            assert result.pipeline_name == 'test-pipeline'
            assert result.status == 'passed'
            assert result.stage_count == 2
            assert result.passed_stages == 2
            assert result.failed_stages == 0

            # Verify stages are stored in DB
            stages = flow.get_stage_results(run_id)
            assert len(stages) == 2
            assert stages[0]['stage_name'] == 'http-stage'
            assert stages[0]['status'] == 'passed'
            assert stages[1]['stage_name'] == 'file-stage'
            assert stages[1]['status'] == 'passed'


def test_pipeline_flow_with_failed_stage(tmp_path, sample_config_file):
    """Test pipeline flow with a failed stage."""
    db_path = tmp_path / "test.db"

    # Mock monitors: first passes, second fails
    with patch('src.validator.create_monitor') as mock_create_monitor:
        def create_mock_monitor(stage_config):
            mock_monitor = Mock()
            if stage_config.name == "http-stage":
                mock_monitor.wait_for_completion.return_value = MonitorResult(
                    stage_name="http-stage",
                    success=True,
                    duration_seconds=1.0
                )
            else:  # file-stage fails
                mock_monitor.wait_for_completion.return_value = MonitorResult(
                    stage_name="file-stage",
                    success=False,
                    duration_seconds=20.0,
                    error_message="File not found within timeout"
                )
            return mock_monitor

        mock_create_monitor.side_effect = create_mock_monitor

        with PipelineFlow(str(sample_config_file), str(db_path)) as flow:
            run_id = flow.run()

            # Get the result
            result = flow.get_result(run_id)

            assert result is not None
            assert result.status == 'failed'
            assert result.stage_count == 2
            assert result.passed_stages == 1
            assert result.failed_stages == 1
            assert result.error_message is not None
            assert 'file-stage' in result.error_message

            # Verify DB state
            run_data = flow.get_run_data(run_id)
            assert run_data['status'] == 'failed'
            assert run_data['error_message'] is not None


def test_pipeline_flow_config_loading(tmp_path):
    """Test that config validation happens correctly."""
    # Create invalid config (missing required field)
    invalid_config = {
        'pipeline': {
            'description': 'Missing name field',
            'stages': []
        }
    }

    config_path = tmp_path / "invalid.yml"
    with open(config_path, 'w') as f:
        yaml.dump(invalid_config, f)

    db_path = tmp_path / "test.db"

    with PipelineFlow(str(config_path), str(db_path)) as flow:
        with pytest.raises(ValueError, match="name"):
            flow.load_config()


def test_pipeline_flow_report_generation(tmp_path, sample_config_file):
    """Test that reporter can generate valid output from DB."""
    db_path = tmp_path / "test.db"

    with patch('src.validator.create_monitor') as mock_create_monitor:
        mock_monitor = Mock()
        mock_monitor.wait_for_completion.return_value = MonitorResult(
            stage_name="test-stage",
            success=True,
            duration_seconds=2.0
        )
        mock_create_monitor.return_value = mock_monitor

        with PipelineFlow(str(sample_config_file), str(db_path)) as flow:
            run_id = flow.run()

        # Re-open database to generate report
        from src.reporter import Reporter

        with Database(str(db_path)) as db:
            reporter = Reporter(db)

            # Generate text report
            text_report = reporter.generate_text_report(run_id)
            assert "test-pipeline" in text_report
            assert "PASSED" in text_report or "passed" in text_report
            assert "http-stage" in text_report
            assert "file-stage" in text_report

            # Generate JSON report
            json_report = reporter.generate_json_report(run_id)
            assert "test-pipeline" in json_report
            assert "passed" in json_report
            assert str(run_id) in json_report


def test_multi_stage_pipeline_flow(tmp_path):
    """Test pipeline with multiple stage types."""
    # Create config with HTTP, file, and db stages
    config = {
        'pipeline': {
            'name': 'multi-type-pipeline',
            'description': 'Pipeline with multiple stage types',
            'global_timeout': 200,
            'stages': [
                {
                    'name': 'http-check',
                    'type': 'http',
                    'endpoint': 'http://api.example.com/health',
                    'timeout': 30
                },
                {
                    'name': 'file-check',
                    'type': 'file',
                    'watch_path': '/tmp/output',
                    'timeout': 20
                },
                {
                    'name': 'db-check',
                    'type': 'db',
                    'timeout': 15,
                    'success_criteria': {
                        'db_path': '/tmp/test.db',
                        'query': 'SELECT COUNT(*) FROM records',
                        'expected_value': 10
                    }
                }
            ]
        }
    }

    config_path = tmp_path / "multi.yml"
    with open(config_path, 'w') as f:
        yaml.dump(config, f)

    db_path = tmp_path / "test.db"

    with patch('src.validator.create_monitor') as mock_create_monitor:
        # All stages pass
        mock_monitor = Mock()
        mock_monitor.wait_for_completion.return_value = MonitorResult(
            stage_name="test",
            success=True,
            duration_seconds=1.0
        )
        mock_create_monitor.return_value = mock_monitor

        with PipelineFlow(str(config_path), str(db_path)) as flow:
            run_id = flow.run()

            result = flow.get_result(run_id)
            assert result.status == 'passed'
            assert result.stage_count == 3

            stages = flow.get_stage_results(run_id)
            assert len(stages) == 3
            assert stages[0]['stage_type'] == 'http'
            assert stages[1]['stage_type'] == 'file'
            assert stages[2]['stage_type'] == 'db'


def test_pipeline_flow_empty_stages(tmp_path, minimal_config_file):
    """Test pipeline flow with no stages configured."""
    db_path = tmp_path / "test.db"

    with PipelineFlow(str(minimal_config_file), str(db_path)) as flow:
        run_id = flow.run()

        result = flow.get_result(run_id)
        assert result is not None
        assert result.status == 'passed'
        assert result.stage_count == 0
        assert result.passed_stages == 0
        assert result.failed_stages == 0


def test_run_pipeline_flow_convenience_function(tmp_path, sample_config_file):
    """Test the run_pipeline_flow convenience function."""
    db_path = tmp_path / "test.db"

    with patch('src.validator.create_monitor') as mock_create_monitor:
        mock_monitor = Mock()
        mock_monitor.wait_for_completion.return_value = MonitorResult(
            stage_name="test",
            success=True,
            duration_seconds=1.0
        )
        mock_create_monitor.return_value = mock_monitor

        with run_pipeline_flow(str(sample_config_file), str(db_path)) as run_id:
            assert run_id is not None
            assert run_id > 0

        # Verify run was recorded in database
        with Database(str(db_path)) as db:
            run = db.get_run(run_id)
            assert run is not None
            assert run['pipeline_name'] == 'test-pipeline'


def test_pipeline_flow_run_without_context_manager(tmp_path, sample_config_file):
    """Test that running without context manager raises error."""
    db_path = tmp_path / "test.db"
    flow = PipelineFlow(str(sample_config_file), str(db_path))

    with pytest.raises(RuntimeError, match="Database not initialized"):
        flow.run()


def test_pipeline_flow_get_result_without_context_manager(tmp_path, sample_config_file):
    """Test that getting result without context manager raises error."""
    db_path = tmp_path / "test.db"
    flow = PipelineFlow(str(sample_config_file), str(db_path))

    with pytest.raises(RuntimeError, match="Database not initialized"):
        flow.get_result(1)


def test_pipeline_flow_error_handling(tmp_path, sample_config_file):
    """Test that errors during validation are handled properly."""
    db_path = tmp_path / "test.db"

    with patch('src.validator.create_monitor') as mock_create_monitor:
        # Simulate an exception during monitoring
        mock_create_monitor.side_effect = Exception("Monitor creation failed")

        with PipelineFlow(str(sample_config_file), str(db_path)) as flow:
            run_id = flow.run()

            result = flow.get_result(run_id)
            assert result is not None
            assert result.status == 'error'
            assert result.error_message is not None
            assert 'Monitor creation failed' in result.error_message


def test_pipeline_flow_workload_tracking(tmp_path, sample_config_file):
    """Test that workloads are tracked in the database."""
    db_path = tmp_path / "test.db"

    with patch('src.validator.create_monitor') as mock_create_monitor:
        mock_monitor = Mock()
        mock_monitor.wait_for_completion.return_value = MonitorResult(
            stage_name="test",
            success=True,
            duration_seconds=1.0
        )
        mock_create_monitor.return_value = mock_monitor

        with PipelineFlow(str(sample_config_file), str(db_path)) as flow:
            run_id = flow.run()

            # Verify workloads were tracked
            with Database(str(db_path)) as db:
                workloads = db.get_workloads(run_id)
                assert len(workloads) == 2  # Two stages
                assert workloads[0]['workload_type'] in ['http', 'file']
                assert workloads[1]['workload_type'] in ['http', 'file']


def test_pipeline_flow_get_result_before_run(tmp_path, sample_config_file):
    """Test getting result for a run_id before running validation."""
    db_path = tmp_path / "test.db"

    with PipelineFlow(str(sample_config_file), str(db_path)) as flow:
        # Try to get result for non-existent run
        result = flow.get_result(99999)
        assert result is None
