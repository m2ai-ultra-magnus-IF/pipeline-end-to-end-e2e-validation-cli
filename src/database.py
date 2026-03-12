"""SQLite database for storing validation results."""
import sqlite3
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional, Dict, Any


class DatetimeEncoder(json.JSONEncoder):
    """Custom JSON encoder to handle datetime objects."""
    def default(self, obj):
        if isinstance(obj, datetime):
            return obj.isoformat()
        return super().default(obj)


class Database:
    """SQLite database for storing pipeline validation results."""

    def __init__(self, db_path: str = "data/pipeline_validator.db"):
        self.db_path = Path(db_path)
        self._conn: Optional[sqlite3.Connection] = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False

    def initialize(self) -> None:
        """Create database tables if they don't exist."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.executescript("""
            CREATE TABLE IF NOT EXISTS validation_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pipeline_name TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'running',
                start_time TEXT NOT NULL,
                end_time TEXT,
                total_duration_seconds REAL,
                error_message TEXT,
                config_path TEXT
            );

            CREATE TABLE IF NOT EXISTS stage_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id INTEGER NOT NULL,
                stage_name TEXT NOT NULL,
                stage_type TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                start_time TEXT,
                end_time TEXT,
                duration_seconds REAL,
                error_message TEXT,
                details TEXT,
                FOREIGN KEY (run_id) REFERENCES validation_runs(id)
            );

            CREATE TABLE IF NOT EXISTS workload_tracking (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id INTEGER NOT NULL,
                workload_id TEXT NOT NULL,
                workload_type TEXT NOT NULL,
                created_at TEXT NOT NULL,
                payload TEXT,
                FOREIGN KEY (run_id) REFERENCES validation_runs(id)
            );

            -- Create indexes for better query performance
            CREATE INDEX IF NOT EXISTS idx_validation_runs_status ON validation_runs(status);
            CREATE INDEX IF NOT EXISTS idx_validation_runs_start_time ON validation_runs(start_time);
            CREATE INDEX IF NOT EXISTS idx_stage_results_run_id ON stage_results(run_id);
            CREATE INDEX IF NOT EXISTS idx_workload_tracking_run_id ON workload_tracking(run_id);
        """)
        conn.commit()

    def _get_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            # Enable WAL mode for better concurrency
            self._conn.execute("PRAGMA journal_mode=WAL")
            # Enable foreign key constraints
            self._conn.execute("PRAGMA foreign_keys=ON")
        return self._conn

    def create_run(self, pipeline_name: str, config_path: str = "") -> int:
        """Create a new validation run record."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO validation_runs (pipeline_name, status, start_time, config_path) VALUES (?, ?, ?, ?)",
            (pipeline_name, "running", datetime.now(timezone.utc).isoformat(), config_path)
        )
        conn.commit()
        return cursor.lastrowid

    def update_run(self, run_id: int, status: str, error_message: str = None,
                   total_duration: float = None) -> None:
        """Update a validation run with final status."""
        conn = self._get_conn()
        conn.execute(
            """UPDATE validation_runs SET status=?, end_time=?, total_duration_seconds=?,
               error_message=? WHERE id=?""",
            (status, datetime.now(timezone.utc).isoformat(), total_duration, error_message, run_id)
        )
        conn.commit()

    def create_stage_result(self, run_id: int, stage_name: str, stage_type: str) -> int:
        """Create a stage result record."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            """INSERT INTO stage_results (run_id, stage_name, stage_type, status, start_time)
               VALUES (?, ?, ?, ?, ?)""",
            (run_id, stage_name, stage_type, "running", datetime.now(timezone.utc).isoformat())
        )
        conn.commit()
        return cursor.lastrowid

    def update_stage_result(self, stage_id: int, status: str, duration: float = None,
                            error_message: str = None, details: Dict = None) -> None:
        """Update a stage result."""
        conn = self._get_conn()
        conn.execute(
            """UPDATE stage_results SET status=?, end_time=?, duration_seconds=?,
               error_message=?, details=? WHERE id=?""",
            (status, datetime.now(timezone.utc).isoformat(), duration, error_message,
             json.dumps(details, cls=DatetimeEncoder) if details else None, stage_id)
        )
        conn.commit()

    def track_workload(self, run_id: int, workload_id: str, workload_type: str,
                       payload: Dict = None) -> None:
        """Record a synthetic workload."""
        conn = self._get_conn()
        conn.execute(
            """INSERT INTO workload_tracking (run_id, workload_id, workload_type, created_at, payload)
               VALUES (?, ?, ?, ?, ?)""",
            (run_id, workload_id, workload_type, datetime.now(timezone.utc).isoformat(),
             json.dumps(payload, cls=DatetimeEncoder) if payload else None)
        )
        conn.commit()

    def get_run(self, run_id: int) -> Optional[Dict]:
        """Get a validation run by ID."""
        conn = self._get_conn()
        row = conn.execute(
            "SELECT * FROM validation_runs WHERE id=?", (run_id,)
        ).fetchone()
        return dict(row) if row else None

    def get_recent_runs(self, limit: int = 10) -> List[Dict]:
        """Get recent validation runs."""
        conn = self._get_conn()
        rows = conn.execute(
            "SELECT * FROM validation_runs ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(row) for row in rows]

    def get_stage_results(self, run_id: int) -> List[Dict]:
        """Get all stage results for a run."""
        conn = self._get_conn()
        rows = conn.execute(
            "SELECT * FROM stage_results WHERE run_id=? ORDER BY id", (run_id,)
        ).fetchall()
        return [dict(row) for row in rows]

    def get_workloads(self, run_id: int) -> List[Dict]:
        """Get workload tracking records for a run."""
        conn = self._get_conn()
        rows = conn.execute(
            "SELECT * FROM workload_tracking WHERE run_id=?", (run_id,)
        ).fetchall()
        return [dict(row) for row in rows]

    def get_runs_by_status(self, status: str, limit: int = 10) -> List[Dict]:
        """Get validation runs filtered by status."""
        conn = self._get_conn()
        rows = conn.execute(
            "SELECT * FROM validation_runs WHERE status=? ORDER BY id DESC LIMIT ?",
            (status, limit)
        ).fetchall()
        return [dict(row) for row in rows]

    def get_runs_by_pipeline(self, pipeline_name: str, limit: int = 10) -> List[Dict]:
        """Get validation runs filtered by pipeline name."""
        conn = self._get_conn()
        rows = conn.execute(
            "SELECT * FROM validation_runs WHERE pipeline_name=? ORDER BY id DESC LIMIT ?",
            (pipeline_name, limit)
        ).fetchall()
        return [dict(row) for row in rows]

    def delete_run(self, run_id: int) -> None:
        """Delete a validation run and all associated records."""
        conn = self._get_conn()
        # Delete related records first (foreign key constraint)
        conn.execute("DELETE FROM stage_results WHERE run_id=?", (run_id,))
        conn.execute("DELETE FROM workload_tracking WHERE run_id=?", (run_id,))
        conn.execute("DELETE FROM validation_runs WHERE id=?", (run_id,))
        conn.commit()

    def get_pipeline_stats(self, pipeline_name: str = None, days: int = 7) -> Dict[str, Any]:
        """Get pipeline health statistics over a time range.

        Args:
            pipeline_name: Optional filter by pipeline name
            days: Number of days to look back (default: 7)

        Returns:
            Dictionary with statistics including success rate, avg duration, etc.
        """
        conn = self._get_conn()

        # Build query based on filters
        from datetime import datetime, timedelta, timezone
        cutoff_date = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()

        if pipeline_name:
            runs = conn.execute(
                """SELECT * FROM validation_runs
                   WHERE pipeline_name=? AND start_time >= ?
                   ORDER BY start_time DESC""",
                (pipeline_name, cutoff_date)
            ).fetchall()
        else:
            runs = conn.execute(
                """SELECT * FROM validation_runs
                   WHERE start_time >= ?
                   ORDER BY start_time DESC""",
                (cutoff_date,)
            ).fetchall()

        runs = [dict(row) for row in runs]

        if not runs:
            return {
                "total_runs": 0,
                "passed": 0,
                "failed": 0,
                "success_rate": 0.0,
                "average_duration": 0.0,
                "time_range_days": days,
                "pipeline_name": pipeline_name,
            }

        total = len(runs)
        passed = sum(1 for r in runs if r['status'] == 'passed')
        failed = sum(1 for r in runs if r['status'] == 'failed')

        durations = [r['total_duration_seconds'] for r in runs if r.get('total_duration_seconds')]
        avg_duration = sum(durations) / len(durations) if durations else 0.0

        return {
            "total_runs": total,
            "passed": passed,
            "failed": failed,
            "success_rate": (passed / total * 100) if total > 0 else 0.0,
            "average_duration": avg_duration,
            "min_duration": min(durations) if durations else 0.0,
            "max_duration": max(durations) if durations else 0.0,
            "time_range_days": days,
            "pipeline_name": pipeline_name,
        }

    def get_pipeline_trend(self, pipeline_name: str = None, limit: int = 30) -> List[Dict]:
        """Get per-run data for trend analysis.

        Args:
            pipeline_name: Optional filter by pipeline name
            limit: Maximum number of runs to return

        Returns:
            List of run data ordered by time (oldest to newest)
        """
        conn = self._get_conn()

        if pipeline_name:
            runs = conn.execute(
                """SELECT id, pipeline_name, status, start_time, total_duration_seconds
                   FROM validation_runs
                   WHERE pipeline_name=?
                   ORDER BY start_time ASC
                   LIMIT ?""",
                (pipeline_name, limit)
            ).fetchall()
        else:
            runs = conn.execute(
                """SELECT id, pipeline_name, status, start_time, total_duration_seconds
                   FROM validation_runs
                   ORDER BY start_time ASC
                   LIMIT ?""",
                (limit,)
            ).fetchall()

        # Also get stage failure patterns
        trend_data = []
        for run in runs:
            run_dict = dict(run)
            # Get failed stages for this run
            stages = conn.execute(
                """SELECT stage_name, stage_type, status
                   FROM stage_results
                   WHERE run_id=? AND status='failed'""",
                (run_dict['id'],)
            ).fetchall()
            run_dict['failed_stages'] = [dict(s) for s in stages]
            trend_data.append(run_dict)

        return trend_data

    def close(self) -> None:
        """Close database connection."""
        if self._conn:
            self._conn.close()
            self._conn = None
