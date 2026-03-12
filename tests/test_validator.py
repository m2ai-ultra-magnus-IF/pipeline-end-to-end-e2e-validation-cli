"""Tests for validation engine."""
import pytest
from unittest.mock import MagicMock, patch, Mock
from src.validator import ValidationEngine, ValidationResult
from src.config import PipelineConfig, PipelineConfigData, StageConfig
from src.database import Database
from src.monitor import MonitorResult


def test_validation_engine_creates_run(tmp_path):
    """Test that validation engine creates a database run."""
    with Database(str(tmp_path / "test.db")) as db:
        db.initialize()

        mock_config = MagicMock(spec=PipelineConfig)
        mock_config.config_path = tmp_path / "config.yml"
        mock_config.data = PipelineConfigData(name="test-pipeline", stages=[])

        engine = ValidationEngine(mock_config, db)
        run_id = engine.run()

        assert run_id is not None
        assert run_id > 0

        run = db.get_run(run_id)
        assert run is not None
        assert run['pipeline_name'] == 'test-pipeline'


def test_validation_engine_with_empty_stages(tmp_path):
    """Test that validation passes with no stages configured."""
    with Database(str(tmp_path / "test.db")) as db:
        db.initialize()

        mock_config = MagicMock(spec=PipelineConfig)
        mock_config.config_path = tmp_path / "config.yml"
        mock_config.data = PipelineConfigData(
            name="empty-pipeline",
            stages=[],
            global_timeout=60
        )

        engine = ValidationEngine(mock_config, db)
        run_id = engine.run()

        run = db.get_run(run_id)
        assert run['status'] == 'passed'
        assert run['total_duration_seconds'] is not None


def test_validation_engine_with_http_stage_success(tmp_path):
    """Test validation with a successful HTTP stage."""
    with Database(str(tmp_path / "test.db")) as db:
        db.initialize()

        # Create config with HTTP stage
        http_stage = StageConfig(
            name="http-test",
            stage_type="http",
            endpoint="http://example.com/test",
            timeout=30,
            poll_interval=1
        )

        mock_config = MagicMock(spec=PipelineConfig)
        mock_config.config_path = tmp_path / "config.yml"
        mock_config.data = PipelineConfigData(
            name="http-pipeline",
            stages=[http_stage],
            global_timeout=60
        )

        engine = ValidationEngine(mock_config, db)

        # Mock the monitor to return success
        with patch('src.validator.create_monitor') as mock_create_monitor:
            mock_monitor = Mock()
            mock_monitor.wait_for_completion.return_value = MonitorResult(
                stage_name="http-test",
                success=True,
                duration_seconds=2.5,
                details={"status_code": 200}
            )
            mock_create_monitor.return_value = mock_monitor

            run_id = engine.run()

            run = db.get_run(run_id)
            assert run['status'] == 'passed'

            stages = db.get_stage_results(run_id)
            assert len(stages) == 1
            assert stages[0]['status'] == 'passed'
            assert stages[0]['stage_name'] == 'http-test'


def test_validation_engine_with_failed_stage(tmp_path):
    """Test validation with a failed stage."""
    with Database(str(tmp_path / "test.db")) as db:
        db.initialize()

        stage = StageConfig(
            name="failing-stage",
            stage_type="http",
            endpoint="http://example.com/fail",
            timeout=10
        )

        mock_config = MagicMock(spec=PipelineConfig)
        mock_config.config_path = tmp_path / "config.yml"
        mock_config.data = PipelineConfigData(
            name="failing-pipeline",
            stages=[stage],
            global_timeout=60
        )

        engine = ValidationEngine(mock_config, db)

        # Mock the monitor to return failure
        with patch('src.validator.create_monitor') as mock_create_monitor:
            mock_monitor = Mock()
            mock_monitor.wait_for_completion.return_value = MonitorResult(
                stage_name="failing-stage",
                success=False,
                duration_seconds=10.0,
                error_message="Timeout after 10s"
            )
            mock_create_monitor.return_value = mock_monitor

            run_id = engine.run()

            run = db.get_run(run_id)
            assert run['status'] == 'failed'
            assert 'failed' in run['error_message']

            stages = db.get_stage_results(run_id)
            assert len(stages) == 1
            assert stages[0]['status'] == 'failed'


def test_validation_engine_stops_on_failure(tmp_path):
    """Test that validation stops processing stages after a failure."""
    with Database(str(tmp_path / "test.db")) as db:
        db.initialize()

        stage1 = StageConfig(name="stage1", stage_type="http", endpoint="http://example.com/1")
        stage2 = StageConfig(name="stage2", stage_type="http", endpoint="http://example.com/2")
        stage3 = StageConfig(name="stage3", stage_type="http", endpoint="http://example.com/3")

        mock_config = MagicMock(spec=PipelineConfig)
        mock_config.config_path = tmp_path / "config.yml"
        mock_config.data = PipelineConfigData(
            name="multi-stage-pipeline",
            stages=[stage1, stage2, stage3],
            global_timeout=120
        )

        engine = ValidationEngine(mock_config, db)

        # Mock monitors: stage1 passes, stage2 fails, stage3 should not run
        with patch('src.validator.create_monitor') as mock_create_monitor:
            def create_mock_monitor(stage_config):
                mock_monitor = Mock()
                if stage_config.name == "stage1":
                    mock_monitor.wait_for_completion.return_value = MonitorResult(
                        stage_name="stage1", success=True, duration_seconds=1.0
                    )
                elif stage_config.name == "stage2":
                    mock_monitor.wait_for_completion.return_value = MonitorResult(
                        stage_name="stage2", success=False, duration_seconds=2.0,
                        error_message="Stage 2 failed"
                    )
                return mock_monitor

            mock_create_monitor.side_effect = create_mock_monitor

            run_id = engine.run()

            run = db.get_run(run_id)
            assert run['status'] == 'failed'

            stages = db.get_stage_results(run_id)
            # Only 2 stages should be processed (stage1 and stage2)
            assert len(stages) == 2
            assert stages[0]['stage_name'] == 'stage1'
            assert stages[0]['status'] == 'passed'
            assert stages[1]['stage_name'] == 'stage2'
            assert stages[1]['status'] == 'failed'


def test_get_result_summary(tmp_path):
    """Test get_result_summary method."""
    with Database(str(tmp_path / "test.db")) as db:
        db.initialize()

        stage1 = StageConfig(name="stage1", stage_type="http", endpoint="http://example.com/1")
        stage2 = StageConfig(name="stage2", stage_type="http", endpoint="http://example.com/2")

        mock_config = MagicMock(spec=PipelineConfig)
        mock_config.config_path = tmp_path / "config.yml"
        mock_config.data = PipelineConfigData(
            name="test-summary-pipeline",
            stages=[stage1, stage2],
            global_timeout=60
        )

        engine = ValidationEngine(mock_config, db)

        # Mock monitors: both pass
        with patch('src.validator.create_monitor') as mock_create_monitor:
            mock_monitor = Mock()
            mock_monitor.wait_for_completion.return_value = MonitorResult(
                stage_name="test", success=True, duration_seconds=1.0
            )
            mock_create_monitor.return_value = mock_monitor

            run_id = engine.run()

            # Get result summary
            summary = engine.get_result_summary(run_id)

            assert summary is not None
            assert isinstance(summary, ValidationResult)
            assert summary.run_id == run_id
            assert summary.pipeline_name == 'test-summary-pipeline'
            assert summary.status == 'passed'
            assert summary.stage_count == 2
            assert summary.passed_stages == 2
            assert summary.failed_stages == 0
            assert summary.total_duration > 0


def test_get_result_summary_with_failures(tmp_path):
    """Test get_result_summary with failed stages."""
    with Database(str(tmp_path / "test.db")) as db:
        db.initialize()

        stage1 = StageConfig(name="stage1", stage_type="http", endpoint="http://example.com/1")
        stage2 = StageConfig(name="stage2", stage_type="http", endpoint="http://example.com/2")

        mock_config = MagicMock(spec=PipelineConfig)
        mock_config.config_path = tmp_path / "config.yml"
        mock_config.data = PipelineConfigData(
            name="failed-summary-pipeline",
            stages=[stage1, stage2],
            global_timeout=60
        )

        engine = ValidationEngine(mock_config, db)

        # Mock monitors: first passes, second fails
        with patch('src.validator.create_monitor') as mock_create_monitor:
            def create_mock_monitor(stage_config):
                mock_monitor = Mock()
                if stage_config.name == "stage1":
                    mock_monitor.wait_for_completion.return_value = MonitorResult(
                        stage_name="stage1", success=True, duration_seconds=1.0
                    )
                else:
                    mock_monitor.wait_for_completion.return_value = MonitorResult(
                        stage_name="stage2", success=False, duration_seconds=2.0,
                        error_message="Failed"
                    )
                return mock_monitor

            mock_create_monitor.side_effect = create_mock_monitor

            run_id = engine.run()

            # Get result summary
            summary = engine.get_result_summary(run_id)

            assert summary is not None
            assert summary.status == 'failed'
            assert summary.stage_count == 2
            assert summary.passed_stages == 1
            assert summary.failed_stages == 1
            assert summary.error_message is not None


def test_get_result_summary_not_found(tmp_path):
    """Test get_result_summary with non-existent run_id."""
    with Database(str(tmp_path / "test.db")) as db:
        db.initialize()

        mock_config = MagicMock(spec=PipelineConfig)
        mock_config.config_path = tmp_path / "config.yml"
        mock_config.data = PipelineConfigData(name="test-pipeline", stages=[])

        engine = ValidationEngine(mock_config, db)

        # Try to get summary for non-existent run
        summary = engine.get_result_summary(99999)
        assert summary is None


def test_validation_engine_error_handling(tmp_path):
    """Test that validation handles exceptions properly."""
    with Database(str(tmp_path / "test.db")) as db:
        db.initialize()

        stage = StageConfig(name="error-stage", stage_type="http", endpoint="http://example.com/test")

        mock_config = MagicMock(spec=PipelineConfig)
        mock_config.config_path = tmp_path / "config.yml"
        mock_config.data = PipelineConfigData(
            name="error-pipeline",
            stages=[stage],
            global_timeout=60
        )

        engine = ValidationEngine(mock_config, db)

        # Mock the monitor to raise an exception
        with patch('src.validator.create_monitor') as mock_create_monitor:
            mock_create_monitor.side_effect = Exception("Unexpected error")

            run_id = engine.run()

            run = db.get_run(run_id)
            assert run['status'] == 'error'
            assert 'Unexpected error' in run['error_message']
