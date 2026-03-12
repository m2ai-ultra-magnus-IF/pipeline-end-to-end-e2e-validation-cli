"""Core validation engine."""
import time
import logging
import threading
from typing import Optional
from dataclasses import dataclass

from src.config import PipelineConfig
from src.database import Database
from src.workload import WorkloadGenerator
from src.monitor import create_monitor

logger = logging.getLogger(__name__)


@dataclass
class ValidationResult:
    """Summary of a validation run."""
    run_id: int
    pipeline_name: str
    status: str  # 'passed', 'failed', 'error', 'timeout'
    total_duration: float
    stage_count: int
    passed_stages: int
    failed_stages: int
    error_message: Optional[str] = None


class ValidationEngine:
    """Orchestrates end-to-end pipeline validation."""

    def __init__(self, config: PipelineConfig, db: Database):
        self.config = config
        self.db = db
        self.workload_gen = WorkloadGenerator()
        self._timeout_timer: Optional[threading.Timer] = None
        self._timeout_exception: Optional[TimeoutError] = None

    def _timeout_callback(self):
        """Callback for global timeout (cross-platform using threading.Timer)."""
        self._timeout_exception = TimeoutError("Global timeout exceeded")

    def run(self) -> int:
        """Run a complete validation and return run_id."""
        pipeline_data = self.config.data
        run_id = self.db.create_run(
            pipeline_name=pipeline_data.name,
            config_path=str(self.config.config_path),
        )

        logger.info(f"Starting validation run {run_id} for pipeline '{pipeline_data.name}'")
        logger.info(f"Pipeline has {len(pipeline_data.stages)} stage(s) to validate")
        start_time = time.time()

        overall_status = "passed"
        error_message = None

        # Set global timeout if configured (cross-platform using threading.Timer)
        if pipeline_data.global_timeout and pipeline_data.global_timeout > 0:
            logger.info(f"Global timeout set to {pipeline_data.global_timeout}s")
            self._timeout_timer = threading.Timer(pipeline_data.global_timeout, self._timeout_callback)
            self._timeout_timer.daemon = True
            self._timeout_timer.start()

        try:
            # Handle empty stages case
            if not pipeline_data.stages:
                logger.info("No stages configured - validation passes by default")
                overall_status = "passed"
            else:
                # Process each stage
                for stage_idx, stage in enumerate(pipeline_data.stages, 1):
                    # Check if global timeout occurred
                    if self._timeout_exception:
                        raise self._timeout_exception

                    logger.info(f"[{stage_idx}/{len(pipeline_data.stages)}] Processing stage: {stage.name}")
                    stage_start_time = time.time()

                    stage_id = self.db.create_stage_result(
                        run_id=run_id,
                        stage_name=stage.name,
                        stage_type=stage.stage_type,
                    )

                    # Generate workload
                    logger.debug(f"Generating {stage.stage_type} workload for stage '{stage.name}'")
                    if stage.stage_type == "http":
                        workload = self.workload_gen.generate_http_workload(pipeline_data.name)
                    elif stage.stage_type == "file":
                        # watch_path is required for file stages (validated in config)
                        workload = self.workload_gen.generate_file_workload(
                            pipeline_data.name, stage.watch_path
                        )
                    elif stage.stage_type == "db":
                        # For db type, use a simple http workload since we're monitoring a DB not injecting into it
                        workload = self.workload_gen.generate_http_workload(pipeline_data.name)
                    else:
                        raise ValueError(f"Unknown stage type: {stage.stage_type}")

                    self.db.track_workload(
                        run_id=run_id,
                        workload_id=workload.workload_id,
                        workload_type=workload.workload_type,
                        payload=workload.payload,
                    )

                    # Monitor stage
                    logger.debug(f"Starting monitor for stage '{stage.name}' (timeout: {stage.timeout}s)")
                    monitor = create_monitor(stage)
                    result = monitor.wait_for_completion(workload.workload_id)

                    # Use consistent duration tracking (wall clock time for this stage)
                    stage_duration = time.time() - stage_start_time
                    self.db.update_stage_result(
                        stage_id=stage_id,
                        status="passed" if result.success else "failed",
                        duration=stage_duration,
                        error_message=result.error_message,
                        details=result.details,
                    )

                    if result.success:
                        logger.info(f"Stage '{stage.name}' PASSED in {stage_duration:.2f}s")
                    else:
                        overall_status = "failed"
                        error_message = f"Stage '{stage.name}' failed: {result.error_message}"
                        logger.error(f"Stage '{stage.name}' FAILED in {stage_duration:.2f}s: {result.error_message}")
                        # Stop on failure
                        logger.info("Stopping validation due to stage failure")
                        break

        except TimeoutError as e:
            overall_status = "timeout"
            error_message = f"Global timeout of {pipeline_data.global_timeout}s exceeded"
            logger.error(error_message)
        except Exception as e:
            overall_status = "error"
            error_message = str(e)
            logger.error(f"Validation error: {e}", exc_info=True)
        finally:
            # Cancel the timeout timer if it's still running
            if self._timeout_timer is not None:
                self._timeout_timer.cancel()

        total_duration = time.time() - start_time
        self.db.update_run(
            run_id=run_id,
            status=overall_status,
            error_message=error_message,
            total_duration=total_duration,
        )

        logger.info(f"Validation run {run_id} completed: {overall_status.upper()} ({total_duration:.2f}s)")
        return run_id

    def get_result_summary(self, run_id: int) -> Optional[ValidationResult]:
        """Get a structured summary of a validation run.

        Args:
            run_id: The validation run ID to summarize

        Returns:
            ValidationResult with summary data, or None if run not found
        """
        run = self.db.get_run(run_id)
        if not run:
            logger.warning(f"Run {run_id} not found")
            return None

        stage_results = self.db.get_stage_results(run_id)

        passed_count = sum(1 for s in stage_results if s['status'] == 'passed')
        failed_count = sum(1 for s in stage_results if s['status'] == 'failed')

        return ValidationResult(
            run_id=run_id,
            pipeline_name=run['pipeline_name'],
            status=run['status'],
            total_duration=run['total_duration_seconds'] or 0.0,
            stage_count=len(stage_results),
            passed_stages=passed_count,
            failed_stages=failed_count,
            error_message=run['error_message'],
        )
