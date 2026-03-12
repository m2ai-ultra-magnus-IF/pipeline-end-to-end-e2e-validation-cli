"""Report generator for validation results."""
import json
from typing import List, Dict, Optional
from datetime import datetime


class Reporter:
    """Generates human-readable and JSON validation reports."""

    def __init__(self, db):
        self.db = db

    @staticmethod
    def format_duration(seconds: Optional[float]) -> str:
        """Format duration in human-readable form.

        Args:
            seconds: Duration in seconds

        Returns:
            Formatted string like "1m 23.4s" or "234.5ms"
        """
        if seconds is None:
            return "N/A"

        if seconds < 0.001:
            return f"{seconds * 1000000:.1f}us"
        elif seconds < 1.0:
            return f"{seconds * 1000:.1f}ms"
        elif seconds < 60:
            return f"{seconds:.2f}s"
        elif seconds < 3600:
            minutes = int(seconds // 60)
            remaining_seconds = seconds % 60
            return f"{minutes}m {remaining_seconds:.1f}s"
        else:
            hours = int(seconds // 3600)
            remaining_minutes = int((seconds % 3600) // 60)
            remaining_seconds = seconds % 60
            return f"{hours}h {remaining_minutes}m {remaining_seconds:.1f}s"

    def generate_text_report(self, run_id: int) -> str:
        """Generate a human-readable text report with detailed breakdowns."""
        run = self.db.get_run(run_id)
        if not run:
            return f"Run {run_id} not found."

        stages = self.db.get_stage_results(run_id)
        workloads = self.db.get_workloads(run_id)

        lines = []
        lines.append("=" * 70)
        lines.append(f"Pipeline Validation Report - Run #{run_id}")
        lines.append("=" * 70)
        lines.append(f"Pipeline: {run['pipeline_name']}")
        lines.append(f"Started: {run['start_time']}")

        if run.get('end_time'):
            lines.append(f"Completed: {run['end_time']}")

        # Enhanced overall health status
        if run['status'] == 'passed':
            status_symbol = "✓ PASSED"
            health_icon = "[HEALTHY]"
        elif run['status'] == 'failed':
            status_symbol = "✗ FAILED"
            health_icon = "[UNHEALTHY]"
        else:
            status_symbol = f"⧗ {run['status'].upper()}"
            health_icon = "[UNKNOWN]"

        lines.append(f"Overall Health: {health_icon} {status_symbol}")

        if run.get('total_duration_seconds'):
            formatted_duration = self.format_duration(run['total_duration_seconds'])
            lines.append(f"Total Duration: {formatted_duration}")

        # Workload summary
        if workloads:
            lines.append(f"Workloads Tracked: {len(workloads)}")
            workload_types = {}
            for wl in workloads:
                wl_type = wl.get('workload_type', 'unknown')
                workload_types[wl_type] = workload_types.get(wl_type, 0) + 1
            workload_summary = ", ".join([f"{count} {wtype}" for wtype, count in workload_types.items()])
            lines.append(f"  Types: {workload_summary}")

        lines.append("")
        lines.append("Per-Stage Timing Breakdown:")
        lines.append("-" * 70)

        if stages:
            slowest_stage = None
            slowest_duration = 0
            error_stages = []

            # Calculate total stage duration for percentage
            total_stage_duration = sum(s.get('duration_seconds', 0) for s in stages if s.get('duration_seconds'))

            for stage in stages:
                stage_status = "✓" if stage['status'] == 'passed' else "✗"
                duration = stage.get('duration_seconds')
                duration_str = self.format_duration(duration)

                # Calculate percentage of total time
                percentage_str = ""
                if duration and total_stage_duration > 0:
                    percentage = (duration / total_stage_duration) * 100
                    percentage_str = f" ({percentage:.1f}%)"

                # Visual bar for relative timing
                bar_width = 20
                if duration and total_stage_duration > 0:
                    bar_fill = int((duration / total_stage_duration) * bar_width)
                    bar = "█" * bar_fill + "░" * (bar_width - bar_fill)
                else:
                    bar = "░" * bar_width

                lines.append(f"  {stage_status} {stage['stage_name']:<25} [{bar}] {duration_str:>12}{percentage_str}")
                lines.append(f"     Type: {stage['stage_type']}")

                if stage.get('error_message'):
                    lines.append(f"     Error: {stage['error_message']}")
                    error_stages.append(stage)

                if stage.get('duration_seconds') and stage['duration_seconds'] > slowest_duration:
                    slowest_duration = stage['duration_seconds']
                    slowest_stage = stage['stage_name']

            # Bottleneck identification
            if slowest_stage and len(stages) > 1:
                lines.append("")
                lines.append(f"⚠ Bottleneck Identified: {slowest_stage}")
                lines.append(f"  Duration: {self.format_duration(slowest_duration)}")
                if total_stage_duration > 0:
                    bottleneck_percentage = (slowest_duration / total_stage_duration) * 100
                    lines.append(f"  Impact: {bottleneck_percentage:.1f}% of total stage time")
                lines.append(f"  Recommendation: Optimize '{slowest_stage}' stage for better performance")

            # Error summary with actionable details
            if error_stages:
                lines.append("")
                lines.append("Error Summary:")
                lines.append("-" * 70)
                for idx, stage in enumerate(error_stages, 1):
                    lines.append(f"{idx}. Stage: {stage['stage_name']}")
                    lines.append(f"   Status: {stage['status']}")
                    lines.append(f"   Message: {stage['error_message']}")
                    lines.append(f"   Action: Review stage configuration and logs for '{stage['stage_name']}'")
                    if idx < len(error_stages):
                        lines.append("")
        else:
            lines.append("  No stage results recorded.")

        if run.get('error_message'):
            lines.append("")
            lines.append("Run-Level Error:")
            lines.append(f"  {run['error_message']}")
            lines.append("  Action: Check pipeline configuration and ensure all dependencies are available")

        lines.append("=" * 70)
        return "\n".join(lines)

    def generate_json_report(self, run_id: int) -> str:
        """Generate a comprehensive JSON report for programmatic consumption."""
        run = self.db.get_run(run_id)
        if not run:
            return json.dumps({"error": f"Run {run_id} not found"})

        stages = self.db.get_stage_results(run_id)
        workloads = self.db.get_workloads(run_id)

        # Find bottleneck
        bottleneck = None
        if stages:
            slowest = max(stages, key=lambda s: s.get('duration_seconds') or 0)
            total_stage_duration = sum(s.get('duration_seconds', 0) for s in stages if s.get('duration_seconds'))

            bottleneck_percentage = 0
            if slowest.get('duration_seconds') and total_stage_duration > 0:
                bottleneck_percentage = (slowest['duration_seconds'] / total_stage_duration) * 100

            bottleneck = {
                "stage": slowest['stage_name'],
                "stage_type": slowest['stage_type'],
                "duration_seconds": slowest.get('duration_seconds'),
                "percentage_of_total": round(bottleneck_percentage, 2),
            }

        # Collect error summary
        error_summary = []
        for stage in stages:
            if stage.get('error_message'):
                error_summary.append({
                    "stage": stage['stage_name'],
                    "stage_type": stage['stage_type'],
                    "status": stage['status'],
                    "error_message": stage['error_message'],
                })

        if run.get('error_message'):
            error_summary.append({
                "stage": "run_level",
                "stage_type": "pipeline",
                "status": run['status'],
                "error_message": run['error_message'],
            })

        # Workload statistics
        workload_stats = {
            "total": len(workloads),
            "by_type": {}
        }
        for wl in workloads:
            wl_type = wl.get('workload_type', 'unknown')
            workload_stats['by_type'][wl_type] = workload_stats['by_type'].get(wl_type, 0) + 1

        report = {
            "run_id": run_id,
            "pipeline_name": run['pipeline_name'],
            "status": run['status'],
            "start_time": run['start_time'],
            "end_time": run.get('end_time'),
            "total_duration_seconds": run.get('total_duration_seconds'),
            "config_path": run.get('config_path'),
            "stages": stages,
            "workloads": workloads,
            "bottleneck": bottleneck,
            "error_summary": error_summary,
            "workload_stats": workload_stats,
        }
        return json.dumps(report, indent=2)

    def generate_summary_report(self, runs: List[Dict]) -> str:
        """Generate a summary report across multiple runs.

        Args:
            runs: List of run dictionaries

        Returns:
            Human-readable summary report
        """
        if not runs:
            return "No runs to summarize."

        lines = []
        lines.append("=" * 70)
        lines.append("Pipeline Validation Summary")
        lines.append("=" * 70)

        # Calculate statistics
        total_runs = len(runs)
        passed_runs = sum(1 for r in runs if r['status'] == 'passed')
        failed_runs = sum(1 for r in runs if r['status'] == 'failed')
        other_runs = total_runs - passed_runs - failed_runs

        pass_rate = (passed_runs / total_runs * 100) if total_runs > 0 else 0

        lines.append(f"Total Runs: {total_runs}")
        lines.append(f"  Passed: {passed_runs} ({pass_rate:.1f}%)")
        lines.append(f"  Failed: {failed_runs} ({(failed_runs / total_runs * 100):.1f}%)")
        if other_runs > 0:
            lines.append(f"  Other: {other_runs}")

        # Duration statistics
        durations = [r.get('total_duration_seconds') for r in runs if r.get('total_duration_seconds')]
        if durations:
            avg_duration = sum(durations) / len(durations)
            min_duration = min(durations)
            max_duration = max(durations)

            lines.append("")
            lines.append("Duration Statistics:")
            lines.append(f"  Average: {self.format_duration(avg_duration)}")
            lines.append(f"  Minimum: {self.format_duration(min_duration)}")
            lines.append(f"  Maximum: {self.format_duration(max_duration)}")

        # Pipeline breakdown
        pipeline_stats = {}
        for run in runs:
            pipeline = run['pipeline_name']
            if pipeline not in pipeline_stats:
                pipeline_stats[pipeline] = {'total': 0, 'passed': 0, 'failed': 0}
            pipeline_stats[pipeline]['total'] += 1
            if run['status'] == 'passed':
                pipeline_stats[pipeline]['passed'] += 1
            elif run['status'] == 'failed':
                pipeline_stats[pipeline]['failed'] += 1

        if pipeline_stats:
            lines.append("")
            lines.append("By Pipeline:")
            for pipeline, stats in pipeline_stats.items():
                pipeline_pass_rate = (stats['passed'] / stats['total'] * 100) if stats['total'] > 0 else 0
                lines.append(f"  {pipeline}: {stats['total']} runs, {pipeline_pass_rate:.1f}% pass rate")

        lines.append("=" * 70)
        return "\n".join(lines)

    def print_run_status(self, run: Dict):
        """Print status for a single run."""
        import click
        status_symbol = "✓" if run['status'] == 'passed' else "✗"
        click.echo(f"Run #{run['id']}: {status_symbol} {run['status'].upper()}")
        click.echo(f"  Pipeline: {run['pipeline_name']}")
        click.echo(f"  Started: {run['start_time']}")
        if run.get('total_duration_seconds'):
            click.echo(f"  Duration: {run['total_duration_seconds']:.2f}s")
        if run.get('error_message'):
            click.echo(f"  Error: {run['error_message']}")

    def print_run_list(self, runs: List[Dict]):
        """Print a list of recent runs."""
        import click
        click.echo(f"{'ID':<6} {'Status':<10} {'Pipeline':<30} {'Duration':<12} {'Started'}")
        click.echo("-" * 80)
        for run in runs:
            status = run['status'].upper()
            duration = f"{run['total_duration_seconds']:.1f}s" if run.get('total_duration_seconds') else "N/A"
            click.echo(f"{run['id']:<6} {status:<10} {run['pipeline_name']:<30} {duration:<12} {run['start_time']}")

    def generate_trend_report(self, stats: Dict, trend_data: List[Dict]) -> str:
        """Generate a pipeline health trend report.

        Args:
            stats: Statistics from Database.get_pipeline_stats()
            trend_data: Trend data from Database.get_pipeline_trend()

        Returns:
            Human-readable trend report
        """
        lines = []
        lines.append("=" * 70)
        lines.append("Pipeline Health Trend Report")
        lines.append("=" * 70)

        # Overall statistics
        pipeline_name = stats.get('pipeline_name', 'All Pipelines')
        lines.append(f"Pipeline: {pipeline_name}")
        lines.append(f"Time Range: Last {stats.get('time_range_days', 7)} days")
        lines.append(f"Total Runs: {stats.get('total_runs', 0)}")
        lines.append("")

        # Health status
        success_rate = stats.get('success_rate', 0.0)
        if success_rate >= 90:
            health_status = "HEALTHY ✓"
        elif success_rate >= 70:
            health_status = "DEGRADED ⚠"
        else:
            health_status = "UNHEALTHY ✗"

        lines.append(f"Overall Health: {health_status}")
        lines.append(f"Success Rate: {success_rate:.1f}%")
        lines.append(f"  Passed: {stats.get('passed', 0)}")
        lines.append(f"  Failed: {stats.get('failed', 0)}")
        lines.append("")

        # Duration statistics
        avg_duration = stats.get('average_duration', 0.0)
        min_duration = stats.get('min_duration', 0.0)
        max_duration = stats.get('max_duration', 0.0)

        lines.append("Duration Statistics:")
        lines.append(f"  Average: {self.format_duration(avg_duration)}")
        lines.append(f"  Minimum: {self.format_duration(min_duration)}")
        lines.append(f"  Maximum: {self.format_duration(max_duration)}")
        lines.append("")

        # Stage failure patterns
        if trend_data:
            stage_failures = {}
            for run in trend_data:
                for failed_stage in run.get('failed_stages', []):
                    stage_name = failed_stage['stage_name']
                    stage_failures[stage_name] = stage_failures.get(stage_name, 0) + 1

            if stage_failures:
                lines.append("Stage Failure Patterns:")
                lines.append("-" * 70)
                sorted_failures = sorted(stage_failures.items(), key=lambda x: x[1], reverse=True)
                for stage_name, failure_count in sorted_failures[:5]:  # Top 5
                    failure_rate = (failure_count / len(trend_data)) * 100
                    lines.append(f"  {stage_name}: {failure_count} failures ({failure_rate:.1f}% of runs)")
                lines.append("")

        # Recent trend (last 10 runs)
        if trend_data:
            lines.append("Recent Trend (last 10 runs):")
            lines.append("-" * 70)
            recent_runs = trend_data[-10:] if len(trend_data) > 10 else trend_data

            for run in recent_runs:
                status_symbol = "✓" if run['status'] == 'passed' else "✗"
                duration = self.format_duration(run.get('total_duration_seconds'))
                run_time = run.get('start_time', 'Unknown')[:19]  # Truncate timestamp
                lines.append(f"  {status_symbol} Run #{run['id']:<4} | {run_time} | {duration:>10}")

            lines.append("")

            # Trend direction
            if len(recent_runs) >= 3:
                recent_success_rate = sum(1 for r in recent_runs if r['status'] == 'passed') / len(recent_runs) * 100
                if recent_success_rate > success_rate:
                    trend_direction = "IMPROVING ↑"
                elif recent_success_rate < success_rate:
                    trend_direction = "DECLINING ↓"
                else:
                    trend_direction = "STABLE →"

                lines.append(f"Trend Direction: {trend_direction}")
                lines.append(f"Recent Success Rate: {recent_success_rate:.1f}%")

        # Recommendations
        lines.append("")
        lines.append("Recommendations:")
        lines.append("-" * 70)

        if success_rate < 90:
            lines.append("  • Investigate frequent failures and improve reliability")

        if avg_duration > 60:
            lines.append("  • Consider optimizing slow stages to reduce validation time")

        if stage_failures:
            top_failure = sorted(stage_failures.items(), key=lambda x: x[1], reverse=True)[0]
            lines.append(f"  • Focus on '{top_failure[0]}' stage (most frequent failure)")

        if success_rate >= 90 and avg_duration < 30:
            lines.append("  • Pipeline is performing well! No immediate action needed.")

        lines.append("=" * 70)
        return "\n".join(lines)
