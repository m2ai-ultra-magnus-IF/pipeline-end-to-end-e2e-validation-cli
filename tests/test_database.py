"""Tests for database.py module."""
import pytest
import json
from datetime import datetime, timezone
from pathlib import Path
from src.database import Database


@pytest.fixture
def db(tmp_path):
    """Create a temporary database for testing."""
    db_path = tmp_path / "test.db"
    database = Database(str(db_path))
    database.initialize()
    yield database
    database.close()


@pytest.fixture
def memory_db():
    """Create an in-memory database for testing."""
    database = Database(":memory:")
    database.initialize()
    yield database
    database.close()


class TestDatabaseInitialization:
    """Test database initialization and schema creation."""

    def test_initialize_creates_tables(self, tmp_path):
        """Test that initialize creates all required tables."""
        db_path = tmp_path / "test_init.db"
        db = Database(str(db_path))
        db.initialize()

        conn = db._get_conn()
        cursor = conn.cursor()

        # Check validation_runs table exists
        cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='validation_runs'"
        )
        assert cursor.fetchone() is not None

        # Check stage_results table exists
        cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='stage_results'"
        )
        assert cursor.fetchone() is not None

        # Check workload_tracking table exists
        cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='workload_tracking'"
        )
        assert cursor.fetchone() is not None

        db.close()

    def test_initialize_creates_indexes(self, tmp_path):
        """Test that initialize creates required indexes."""
        db_path = tmp_path / "test_indexes.db"
        db = Database(str(db_path))
        db.initialize()

        conn = db._get_conn()
        cursor = conn.cursor()

        # Check for indexes
        cursor.execute("SELECT name FROM sqlite_master WHERE type='index'")
        indexes = [row[0] for row in cursor.fetchall()]

        assert "idx_validation_runs_status" in indexes
        assert "idx_validation_runs_start_time" in indexes
        assert "idx_stage_results_run_id" in indexes
        assert "idx_workload_tracking_run_id" in indexes

        db.close()

    def test_initialize_wal_mode(self, tmp_path):
        """Test that WAL mode is enabled."""
        db_path = tmp_path / "test_wal.db"
        db = Database(str(db_path))
        db.initialize()

        conn = db._get_conn()
        cursor = conn.cursor()
        cursor.execute("PRAGMA journal_mode")
        result = cursor.fetchone()[0]

        assert result.lower() == "wal"
        db.close()

    def test_initialize_foreign_keys_enabled(self, tmp_path):
        """Test that foreign keys are enabled."""
        db_path = tmp_path / "test_fk.db"
        db = Database(str(db_path))
        db.initialize()

        conn = db._get_conn()
        cursor = conn.cursor()
        cursor.execute("PRAGMA foreign_keys")
        result = cursor.fetchone()[0]

        assert result == 1
        db.close()

    def test_initialize_creates_directory(self, tmp_path):
        """Test that initialize creates parent directory if needed."""
        db_path = tmp_path / "subdir" / "another" / "test.db"
        db = Database(str(db_path))
        db.initialize()

        assert db_path.exists()
        assert db_path.parent.exists()
        db.close()


class TestValidationRuns:
    """Test validation run operations."""

    def test_create_run(self, db):
        """Test creating a new validation run."""
        run_id = db.create_run("test-pipeline", "/path/to/config.yaml")

        assert run_id > 0

        run = db.get_run(run_id)
        assert run is not None
        assert run["pipeline_name"] == "test-pipeline"
        assert run["status"] == "running"
        assert run["config_path"] == "/path/to/config.yaml"
        assert run["start_time"] is not None
        assert run["end_time"] is None

    def test_create_run_with_default_config(self, db):
        """Test creating a run with default empty config path."""
        run_id = db.create_run("test-pipeline")

        run = db.get_run(run_id)
        assert run["config_path"] == ""

    def test_update_run_success(self, db):
        """Test updating a run with success status."""
        run_id = db.create_run("test-pipeline")

        db.update_run(run_id, "success", total_duration=10.5)

        run = db.get_run(run_id)
        assert run["status"] == "success"
        assert run["end_time"] is not None
        assert run["total_duration_seconds"] == 10.5
        assert run["error_message"] is None

    def test_update_run_failure(self, db):
        """Test updating a run with failure status."""
        run_id = db.create_run("test-pipeline")

        db.update_run(run_id, "failed", error_message="Something went wrong", total_duration=5.2)

        run = db.get_run(run_id)
        assert run["status"] == "failed"
        assert run["error_message"] == "Something went wrong"
        assert run["total_duration_seconds"] == 5.2

    def test_get_run_nonexistent(self, db):
        """Test getting a non-existent run returns None."""
        run = db.get_run(9999)
        assert run is None

    def test_get_recent_runs(self, db):
        """Test getting recent runs with limit."""
        # Create multiple runs
        run_ids = []
        for i in range(5):
            run_id = db.create_run(f"pipeline-{i}")
            run_ids.append(run_id)

        # Get recent runs with default limit
        recent = db.get_recent_runs(limit=3)
        assert len(recent) == 3

        # Verify they're in reverse order (most recent first)
        assert recent[0]["id"] == run_ids[4]
        assert recent[1]["id"] == run_ids[3]
        assert recent[2]["id"] == run_ids[2]

    def test_get_recent_runs_default_limit(self, db):
        """Test getting recent runs with default limit of 10."""
        # Create 12 runs
        for i in range(12):
            db.create_run(f"pipeline-{i}")

        recent = db.get_recent_runs()
        assert len(recent) == 10

    def test_get_runs_by_status(self, db):
        """Test filtering runs by status."""
        # Create runs with different statuses
        run1 = db.create_run("pipeline-1")
        db.update_run(run1, "success")

        run2 = db.create_run("pipeline-2")
        db.update_run(run2, "failed")

        run3 = db.create_run("pipeline-3")
        db.update_run(run3, "success")

        run4 = db.create_run("pipeline-4")
        # Leave as running

        # Get successful runs
        successful = db.get_runs_by_status("success")
        assert len(successful) == 2
        assert all(r["status"] == "success" for r in successful)

        # Get failed runs
        failed = db.get_runs_by_status("failed")
        assert len(failed) == 1
        assert failed[0]["id"] == run2

        # Get running runs
        running = db.get_runs_by_status("running")
        assert len(running) == 1
        assert running[0]["id"] == run4

    def test_get_runs_by_status_with_limit(self, db):
        """Test filtering runs by status with limit."""
        # Create multiple successful runs
        for i in range(5):
            run_id = db.create_run(f"pipeline-{i}")
            db.update_run(run_id, "success")

        successful = db.get_runs_by_status("success", limit=2)
        assert len(successful) == 2

    def test_get_runs_by_pipeline(self, db):
        """Test filtering runs by pipeline name."""
        # Create runs with different pipeline names
        run1 = db.create_run("pipeline-A")
        run2 = db.create_run("pipeline-B")
        run3 = db.create_run("pipeline-A")
        run4 = db.create_run("pipeline-C")
        run5 = db.create_run("pipeline-A")

        # Get runs for pipeline-A
        pipeline_a_runs = db.get_runs_by_pipeline("pipeline-A")
        assert len(pipeline_a_runs) == 3
        assert all(r["pipeline_name"] == "pipeline-A" for r in pipeline_a_runs)

        # Verify they're in reverse order (most recent first)
        assert pipeline_a_runs[0]["id"] == run5
        assert pipeline_a_runs[1]["id"] == run3
        assert pipeline_a_runs[2]["id"] == run1

        # Get runs for pipeline-B
        pipeline_b_runs = db.get_runs_by_pipeline("pipeline-B")
        assert len(pipeline_b_runs) == 1
        assert pipeline_b_runs[0]["id"] == run2

        # Get runs for non-existent pipeline
        nonexistent = db.get_runs_by_pipeline("pipeline-XYZ")
        assert len(nonexistent) == 0

    def test_get_runs_by_pipeline_with_limit(self, db):
        """Test filtering runs by pipeline name with limit."""
        # Create multiple runs for same pipeline
        for i in range(5):
            db.create_run("test-pipeline")

        pipeline_runs = db.get_runs_by_pipeline("test-pipeline", limit=2)
        assert len(pipeline_runs) == 2

    def test_delete_run(self, db):
        """Test deleting a run."""
        run_id = db.create_run("test-pipeline")

        # Verify run exists
        run = db.get_run(run_id)
        assert run is not None

        # Delete run
        db.delete_run(run_id)

        # Verify run is deleted
        run = db.get_run(run_id)
        assert run is None

    def test_delete_run_cascades(self, db):
        """Test that deleting a run also deletes associated records."""
        run_id = db.create_run("test-pipeline")

        # Create associated stage results
        stage_id = db.create_stage_result(run_id, "stage-1", "validation")

        # Create associated workload tracking
        db.track_workload(run_id, "workload-123", "api-call")

        # Verify records exist
        stages = db.get_stage_results(run_id)
        workloads = db.get_workloads(run_id)
        assert len(stages) == 1
        assert len(workloads) == 1

        # Delete run
        db.delete_run(run_id)

        # Verify associated records are also deleted
        stages = db.get_stage_results(run_id)
        workloads = db.get_workloads(run_id)
        assert len(stages) == 0
        assert len(workloads) == 0


class TestStageResults:
    """Test stage result operations."""

    def test_create_stage_result(self, db):
        """Test creating a stage result."""
        run_id = db.create_run("test-pipeline")
        stage_id = db.create_stage_result(run_id, "validation", "http-check")

        assert stage_id > 0

        stages = db.get_stage_results(run_id)
        assert len(stages) == 1

        stage = stages[0]
        assert stage["run_id"] == run_id
        assert stage["stage_name"] == "validation"
        assert stage["stage_type"] == "http-check"
        assert stage["status"] == "running"
        assert stage["start_time"] is not None
        assert stage["end_time"] is None

    def test_update_stage_result_success(self, db):
        """Test updating a stage result with success."""
        run_id = db.create_run("test-pipeline")
        stage_id = db.create_stage_result(run_id, "validation", "http-check")

        details = {"response_code": 200, "latency_ms": 150}
        db.update_stage_result(stage_id, "success", duration=2.5, details=details)

        stages = db.get_stage_results(run_id)
        stage = stages[0]

        assert stage["status"] == "success"
        assert stage["duration_seconds"] == 2.5
        assert stage["end_time"] is not None
        assert stage["error_message"] is None

        # Verify details are stored as JSON
        stored_details = json.loads(stage["details"])
        assert stored_details["response_code"] == 200
        assert stored_details["latency_ms"] == 150

    def test_update_stage_result_failure(self, db):
        """Test updating a stage result with failure."""
        run_id = db.create_run("test-pipeline")
        stage_id = db.create_stage_result(run_id, "validation", "http-check")

        db.update_stage_result(
            stage_id,
            "failed",
            duration=1.2,
            error_message="Connection timeout"
        )

        stages = db.get_stage_results(run_id)
        stage = stages[0]

        assert stage["status"] == "failed"
        assert stage["error_message"] == "Connection timeout"
        assert stage["duration_seconds"] == 1.2

    def test_get_stage_results_multiple(self, db):
        """Test getting multiple stage results for a run."""
        run_id = db.create_run("test-pipeline")

        # Create multiple stages
        stage1 = db.create_stage_result(run_id, "setup", "create-workload")
        stage2 = db.create_stage_result(run_id, "validation", "http-check")
        stage3 = db.create_stage_result(run_id, "cleanup", "delete-workload")

        stages = db.get_stage_results(run_id)
        assert len(stages) == 3

        # Verify they're in order
        assert stages[0]["id"] == stage1
        assert stages[1]["id"] == stage2
        assert stages[2]["id"] == stage3

    def test_get_stage_results_empty(self, db):
        """Test getting stage results for a run with no stages."""
        run_id = db.create_run("test-pipeline")

        stages = db.get_stage_results(run_id)
        assert len(stages) == 0

    def test_stage_result_with_datetime_in_details(self, db):
        """Test that datetime objects in details are properly serialized."""
        run_id = db.create_run("test-pipeline")
        stage_id = db.create_stage_result(run_id, "validation", "http-check")

        details = {
            "timestamp": datetime.now(timezone.utc),
            "data": "test"
        }
        db.update_stage_result(stage_id, "success", details=details)

        stages = db.get_stage_results(run_id)
        stored_details = json.loads(stages[0]["details"])

        # Verify datetime was serialized
        assert "timestamp" in stored_details
        assert isinstance(stored_details["timestamp"], str)


class TestWorkloadTracking:
    """Test workload tracking operations."""

    def test_track_workload(self, db):
        """Test tracking a workload."""
        run_id = db.create_run("test-pipeline")

        payload = {"endpoint": "/api/test", "method": "POST"}
        db.track_workload(run_id, "workload-123", "api-call", payload=payload)

        workloads = db.get_workloads(run_id)
        assert len(workloads) == 1

        workload = workloads[0]
        assert workload["run_id"] == run_id
        assert workload["workload_id"] == "workload-123"
        assert workload["workload_type"] == "api-call"
        assert workload["created_at"] is not None

        # Verify payload is stored as JSON
        stored_payload = json.loads(workload["payload"])
        assert stored_payload["endpoint"] == "/api/test"
        assert stored_payload["method"] == "POST"

    def test_track_workload_without_payload(self, db):
        """Test tracking a workload without payload."""
        run_id = db.create_run("test-pipeline")

        db.track_workload(run_id, "workload-456", "file-upload")

        workloads = db.get_workloads(run_id)
        assert len(workloads) == 1
        assert workloads[0]["payload"] is None

    def test_track_multiple_workloads(self, db):
        """Test tracking multiple workloads."""
        run_id = db.create_run("test-pipeline")

        db.track_workload(run_id, "workload-1", "api-call")
        db.track_workload(run_id, "workload-2", "file-upload")
        db.track_workload(run_id, "workload-3", "api-call")

        workloads = db.get_workloads(run_id)
        assert len(workloads) == 3

    def test_get_workloads_empty(self, db):
        """Test getting workloads for a run with no workloads."""
        run_id = db.create_run("test-pipeline")

        workloads = db.get_workloads(run_id)
        assert len(workloads) == 0

    def test_workload_with_datetime_in_payload(self, db):
        """Test that datetime objects in payload are properly serialized."""
        run_id = db.create_run("test-pipeline")

        payload = {
            "created": datetime.now(timezone.utc),
            "data": "test"
        }
        db.track_workload(run_id, "workload-789", "api-call", payload=payload)

        workloads = db.get_workloads(run_id)
        stored_payload = json.loads(workloads[0]["payload"])

        # Verify datetime was serialized
        assert "created" in stored_payload
        assert isinstance(stored_payload["created"], str)


class TestContextManager:
    """Test context manager functionality."""

    def test_context_manager_usage(self, tmp_path):
        """Test using database as context manager."""
        db_path = tmp_path / "context_test.db"

        with Database(str(db_path)) as db:
            db.initialize()
            run_id = db.create_run("test-pipeline")
            assert run_id > 0

        # Connection should be closed after exiting context
        # Open a new connection to verify data persisted
        with Database(str(db_path)) as db:
            run = db.get_run(run_id)
            assert run is not None
            assert run["pipeline_name"] == "test-pipeline"

    def test_context_manager_exception_handling(self, tmp_path):
        """Test that context manager closes connection even on exception."""
        db_path = tmp_path / "exception_test.db"

        try:
            with Database(str(db_path)) as db:
                db.initialize()
                db.create_run("test-pipeline")
                raise ValueError("Test exception")
        except ValueError:
            pass

        # Database should still be usable after exception
        with Database(str(db_path)) as db:
            runs = db.get_recent_runs()
            assert len(runs) == 1


class TestInMemoryDatabase:
    """Test in-memory database functionality."""

    def test_memory_db_basic_operations(self, memory_db):
        """Test that in-memory database works for basic operations."""
        run_id = memory_db.create_run("test-pipeline")

        run = memory_db.get_run(run_id)
        assert run is not None
        assert run["pipeline_name"] == "test-pipeline"

    def test_memory_db_full_workflow(self, memory_db):
        """Test complete workflow with in-memory database."""
        # Create run
        run_id = memory_db.create_run("test-pipeline", "/path/to/config.yaml")

        # Create stage results
        stage1 = memory_db.create_stage_result(run_id, "setup", "create-workload")
        memory_db.update_stage_result(stage1, "success", duration=1.5)

        stage2 = memory_db.create_stage_result(run_id, "validation", "http-check")
        memory_db.update_stage_result(stage2, "success", duration=2.0)

        # Track workloads
        memory_db.track_workload(run_id, "workload-123", "api-call")

        # Update run
        memory_db.update_run(run_id, "success", total_duration=3.5)

        # Verify everything
        run = memory_db.get_run(run_id)
        assert run["status"] == "success"
        assert run["total_duration_seconds"] == 3.5

        stages = memory_db.get_stage_results(run_id)
        assert len(stages) == 2

        workloads = memory_db.get_workloads(run_id)
        assert len(workloads) == 1


class TestDatabaseIntegration:
    """Integration tests for database operations."""

    def test_complete_validation_workflow(self, db):
        """Test a complete validation workflow from start to finish."""
        # Create validation run
        run_id = db.create_run("e2e-pipeline", "/config/pipeline.yaml")

        # Setup stage
        setup_stage = db.create_stage_result(run_id, "setup", "create-workload")
        db.track_workload(run_id, "workload-001", "document", payload={"doc_id": "123"})
        db.update_stage_result(setup_stage, "success", duration=2.1)

        # Validation stages
        val_stage1 = db.create_stage_result(run_id, "validation-1", "http-check")
        db.update_stage_result(
            val_stage1,
            "success",
            duration=1.5,
            details={"status_code": 200, "latency_ms": 120}
        )

        val_stage2 = db.create_stage_result(run_id, "validation-2", "data-check")
        db.update_stage_result(val_stage2, "success", duration=0.8)

        # Cleanup stage
        cleanup_stage = db.create_stage_result(run_id, "cleanup", "delete-workload")
        db.update_stage_result(cleanup_stage, "success", duration=1.2)

        # Complete run
        db.update_run(run_id, "success", total_duration=5.6)

        # Verify complete state
        run = db.get_run(run_id)
        assert run["status"] == "success"
        assert run["total_duration_seconds"] == 5.6

        stages = db.get_stage_results(run_id)
        assert len(stages) == 4
        assert all(s["status"] == "success" for s in stages)

        workloads = db.get_workloads(run_id)
        assert len(workloads) == 1

    def test_concurrent_runs(self, db):
        """Test handling multiple concurrent validation runs."""
        # Create multiple runs
        run1 = db.create_run("pipeline-1")
        run2 = db.create_run("pipeline-2")
        run3 = db.create_run("pipeline-3")

        # Add stages to different runs
        db.create_stage_result(run1, "stage-1", "validation")
        db.create_stage_result(run2, "stage-1", "validation")
        db.create_stage_result(run1, "stage-2", "validation")

        # Verify isolation
        assert len(db.get_stage_results(run1)) == 2
        assert len(db.get_stage_results(run2)) == 1
        assert len(db.get_stage_results(run3)) == 0

        # Complete runs with different statuses
        db.update_run(run1, "success")
        db.update_run(run2, "failed", error_message="Test error")
        # run3 stays running

        # Verify status filtering
        assert len(db.get_runs_by_status("success")) == 1
        assert len(db.get_runs_by_status("failed")) == 1
        assert len(db.get_runs_by_status("running")) == 1


# Phase 3 feature tests

class TestPipelineTrending:
    """Tests for pipeline health trending features."""

    def test_get_pipeline_stats_basic(self, memory_db):
        """Test basic pipeline statistics."""
        # Create several runs
        run1 = memory_db.create_run("test-pipeline")
        run2 = memory_db.create_run("test-pipeline")
        run3 = memory_db.create_run("test-pipeline")

        # Complete runs with different statuses
        memory_db.update_run(run1, "passed", total_duration=10.0)
        memory_db.update_run(run2, "failed", total_duration=5.0)
        memory_db.update_run(run3, "passed", total_duration=15.0)

        # Get stats
        stats = memory_db.get_pipeline_stats(pipeline_name="test-pipeline", days=7)

        assert stats["total_runs"] == 3
        assert stats["passed"] == 2
        assert stats["failed"] == 1
        assert stats["success_rate"] == pytest.approx(66.67, rel=0.1)
        assert stats["average_duration"] == 10.0
        assert stats["min_duration"] == 5.0
        assert stats["max_duration"] == 15.0

    def test_get_pipeline_stats_no_runs(self, memory_db):
        """Test pipeline stats with no runs."""
        stats = memory_db.get_pipeline_stats(pipeline_name="nonexistent", days=7)

        assert stats["total_runs"] == 0
        assert stats["success_rate"] == 0.0
        assert stats["average_duration"] == 0.0

    def test_get_pipeline_stats_filter_by_pipeline(self, memory_db):
        """Test pipeline stats filtered by pipeline name."""
        # Create runs for different pipelines
        run1 = memory_db.create_run("pipeline-A")
        run2 = memory_db.create_run("pipeline-B")
        run3 = memory_db.create_run("pipeline-A")

        memory_db.update_run(run1, "passed", total_duration=10.0)
        memory_db.update_run(run2, "passed", total_duration=20.0)
        memory_db.update_run(run3, "failed", total_duration=5.0)

        # Get stats for pipeline-A only
        stats = memory_db.get_pipeline_stats(pipeline_name="pipeline-A", days=7)

        assert stats["total_runs"] == 2
        assert stats["passed"] == 1
        assert stats["failed"] == 1
        assert stats["pipeline_name"] == "pipeline-A"

    def test_get_pipeline_trend_basic(self, memory_db):
        """Test basic trend data retrieval."""
        # Create runs
        run1 = memory_db.create_run("test-pipeline")
        run2 = memory_db.create_run("test-pipeline")

        # Add stage results
        stage1 = memory_db.create_stage_result(run1, "stage-1", "http")
        memory_db.update_stage_result(stage1, "failed", duration=5.0, error_message="Timeout")

        stage2 = memory_db.create_stage_result(run2, "stage-1", "http")
        memory_db.update_stage_result(stage2, "passed", duration=3.0)

        # Complete runs
        memory_db.update_run(run1, "failed", total_duration=10.0)
        memory_db.update_run(run2, "passed", total_duration=5.0)

        # Get trend data
        trend_data = memory_db.get_pipeline_trend(pipeline_name="test-pipeline", limit=10)

        assert len(trend_data) == 2
        # Data should be ordered by time (oldest first)
        assert trend_data[0]["id"] == run1
        assert trend_data[1]["id"] == run2

        # Check failed stages included
        assert len(trend_data[0]["failed_stages"]) == 1
        assert trend_data[0]["failed_stages"][0]["stage_name"] == "stage-1"
        assert len(trend_data[1]["failed_stages"]) == 0

    def test_get_pipeline_trend_limit(self, memory_db):
        """Test trend data respects limit."""
        # Create many runs
        for i in range(10):
            run_id = memory_db.create_run("test-pipeline")
            memory_db.update_run(run_id, "passed", total_duration=1.0)

        # Get trend data with limit
        trend_data = memory_db.get_pipeline_trend(pipeline_name="test-pipeline", limit=5)

        assert len(trend_data) == 5

    def test_get_pipeline_trend_all_pipelines(self, memory_db):
        """Test trend data across all pipelines."""
        run1 = memory_db.create_run("pipeline-A")
        run2 = memory_db.create_run("pipeline-B")

        memory_db.update_run(run1, "passed", total_duration=5.0)
        memory_db.update_run(run2, "passed", total_duration=10.0)

        # Get trend data without filter
        trend_data = memory_db.get_pipeline_trend(limit=10)

        assert len(trend_data) == 2
        assert trend_data[0]["pipeline_name"] == "pipeline-A"
        assert trend_data[1]["pipeline_name"] == "pipeline-B"
