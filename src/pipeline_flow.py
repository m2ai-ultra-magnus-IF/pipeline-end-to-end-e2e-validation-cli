"""High-level pipeline flow orchestration.

This module provides a convenient interface for running complete end-to-end
pipeline validation flows, handling configuration loading, database initialization,
validation execution, and result retrieval.
"""
import logging
from pathlib import Path
from typing import Optional, Dict, Any
from contextlib import contextmanager

from src.config import PipelineConfig
from src.database import Database
from src.validator import ValidationEngine, ValidationResult

logger = logging.getLogger(__name__)


class PipelineFlow:
    """High-level orchestrator for complete pipeline validation flows.

    This class manages the full lifecycle of a pipeline validation run:
    1. Load and validate configuration
    2. Initialize database
    3. Execute validation via ValidationEngine
    4. Retrieve and return results

    Example:
        >>> flow = PipelineFlow("config/pipeline.yml", "data/validator.db")
        >>> with flow:
        >>>     run_id = flow.run()
        >>>     result = flow.get_result(run_id)
        >>>     print(f"Status: {result.status}")
    """

    def __init__(self, config_path: str, db_path: str = "data/pipeline_validator.db"):
        """Initialize pipeline flow with configuration and database paths.

        Args:
            config_path: Path to YAML configuration file
            db_path: Path to SQLite database file (default: data/pipeline_validator.db)
        """
        self.config_path = Path(config_path)
        self.db_path = Path(db_path)

        self._config: Optional[PipelineConfig] = None
        self._db: Optional[Database] = None
        self._engine: Optional[ValidationEngine] = None

        logger.debug(f"PipelineFlow initialized with config={config_path}, db={db_path}")

    def __enter__(self):
        """Enter context manager - initializes database."""
        self._db = Database(str(self.db_path))
        self._db.__enter__()
        self._db.initialize()
        logger.debug("Database initialized and opened")
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Exit context manager - closes database."""
        if self._db:
            self._db.__exit__(exc_type, exc_val, exc_tb)
            logger.debug("Database closed")
        return False

    def load_config(self) -> None:
        """Load and validate the pipeline configuration.

        Raises:
            FileNotFoundError: If config file doesn't exist
            ValueError: If config is invalid
        """
        if not self.config_path.exists():
            raise FileNotFoundError(f"Configuration file not found: {self.config_path}")

        self._config = PipelineConfig(str(self.config_path))
        self._config.load()

        logger.info(f"Configuration loaded: {self._config.name}")
        logger.info(f"Stages: {len(self._config.stages)}")

    def run(self) -> int:
        """Execute the complete validation flow.

        This method:
        1. Loads configuration if not already loaded
        2. Creates a ValidationEngine
        3. Runs the validation
        4. Returns the run ID

        Returns:
            int: The database run_id for this validation run

        Raises:
            RuntimeError: If database is not initialized (use context manager)
            FileNotFoundError: If config file doesn't exist
            ValueError: If config is invalid
        """
        if self._db is None:
            raise RuntimeError(
                "Database not initialized. Use PipelineFlow as a context manager:\n"
                "  with PipelineFlow(config_path, db_path) as flow:\n"
                "      run_id = flow.run()"
            )

        # Load config if not already loaded
        if self._config is None:
            self.load_config()

        # Create validation engine
        self._engine = ValidationEngine(self._config, self._db)

        logger.info(f"Starting validation flow for pipeline: {self._config.name}")

        # Run validation
        run_id = self._engine.run()

        logger.info(f"Validation flow completed with run_id: {run_id}")

        return run_id

    def get_result(self, run_id: int) -> Optional[ValidationResult]:
        """Get validation result summary for a run.

        Args:
            run_id: The database run_id to retrieve results for

        Returns:
            ValidationResult with summary data, or None if run not found

        Raises:
            RuntimeError: If database is not initialized or validation engine not created
        """
        if self._db is None:
            raise RuntimeError("Database not initialized. Use context manager.")

        if self._engine is None:
            # Create a temporary engine just for result retrieval
            # This is safe because get_result_summary only queries the database
            if self._config is None:
                self.load_config()
            self._engine = ValidationEngine(self._config, self._db)

        return self._engine.get_result_summary(run_id)

    def get_run_data(self, run_id: int) -> Optional[Dict[str, Any]]:
        """Get raw database run data.

        Args:
            run_id: The database run_id to retrieve

        Returns:
            Dictionary with run data, or None if not found

        Raises:
            RuntimeError: If database is not initialized
        """
        if self._db is None:
            raise RuntimeError("Database not initialized. Use context manager.")

        return self._db.get_run(run_id)

    def get_stage_results(self, run_id: int) -> list:
        """Get all stage results for a run.

        Args:
            run_id: The database run_id to retrieve stage results for

        Returns:
            List of stage result dictionaries

        Raises:
            RuntimeError: If database is not initialized
        """
        if self._db is None:
            raise RuntimeError("Database not initialized. Use context manager.")

        return self._db.get_stage_results(run_id)


@contextmanager
def run_pipeline_flow(config_path: str, db_path: str = "data/pipeline_validator.db"):
    """Context manager for running a complete pipeline validation flow.

    This is a convenience function that handles the full flow:
    - Opens database
    - Loads configuration
    - Runs validation
    - Yields the run_id
    - Closes database

    Args:
        config_path: Path to YAML configuration file
        db_path: Path to SQLite database file

    Yields:
        int: The database run_id for the validation run

    Raises:
        FileNotFoundError: If config file doesn't exist
        ValueError: If config is invalid

    Example:
        >>> with run_pipeline_flow("config/pipeline.yml") as run_id:
        >>>     print(f"Validation run {run_id} completed")
    """
    with PipelineFlow(config_path, db_path) as flow:
        run_id = flow.run()
        yield run_id
