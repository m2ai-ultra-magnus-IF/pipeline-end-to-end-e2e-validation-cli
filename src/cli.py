"""CLI interface for the Pipeline E2E Validation Tool."""
import sys
import click
from pathlib import Path


class CliContext:
    """Context object for passing CLI options."""
    def __init__(self):
        self.verbose = False


@click.group()
@click.version_option(version="0.1.0", prog_name="pipeline-validator")
@click.option("--verbose", "-v", is_flag=True, default=False, help="Enable verbose output")
@click.pass_context
def cli(ctx, verbose):
    """Pipeline E2E Validation CLI - Validate multi-stage pipeline integrations."""
    ctx.ensure_object(CliContext)
    ctx.obj.verbose = verbose


@cli.command()
@click.option("--config", "-c", "configs", multiple=True, type=click.Path(exists=True),
              help="Path to pipeline configuration YAML file (can specify multiple for concurrent runs)")
@click.option("--timeout", "-t", default=None, type=int,
              help="Override global timeout in seconds")
@click.option("--output", "-o", default="text", type=click.Choice(["text", "json"]),
              help="Output format")
@click.option("--dry-run", is_flag=True, default=False,
              help="Validate config without running pipeline")
@click.option("--webhook", default=None, type=str,
              help="Webhook URL for failure notifications (overrides config)")
@click.option("--concurrent", is_flag=True, default=False,
              help="Run multiple validations concurrently")
@click.pass_context
def validate(ctx, configs, timeout, output, dry_run, webhook, concurrent):
    """Run E2E pipeline validation(s)."""
    from src.validator import ValidationEngine
    from src.config import PipelineConfig
    from src.database import Database
    from src.notifier import Notifier
    import time
    from concurrent.futures import ThreadPoolExecutor, as_completed

    verbose = ctx.obj.verbose if ctx.obj else False

    # Validate input
    if not configs:
        click.echo(click.style("✗ Error: At least one --config is required", fg="red"), err=True)
        sys.exit(1)

    # Handle concurrent vs sequential execution
    if concurrent and len(configs) > 1:
        if verbose:
            click.echo(click.style(f"[VERBOSE] Running {len(configs)} validations concurrently", fg="cyan"))

        # Concurrent execution
        def run_single_validation(config_path):
            """Run a single validation and return results."""
            try:
                pipeline_config = PipelineConfig(config_path)
                pipeline_config.load()

                # Apply webhook override
                if webhook:
                    pipeline_config.data.webhook_url = webhook

                # Apply timeout override
                if timeout is not None:
                    pipeline_config.data.global_timeout = timeout

                with Database() as db:
                    db.initialize()
                    engine = ValidationEngine(pipeline_config, db)
                    run_id = engine.run()

                    # Send webhook notification if configured
                    webhook_url = pipeline_config.data.webhook_url
                    webhook_auth = pipeline_config.data.webhook_auth
                    webhook_auth_type = pipeline_config.data.webhook_auth_type
                    if webhook_url:
                        notifier = Notifier(webhook_url, webhook_auth, webhook_auth_type)
                        run_data = db.get_run(run_id)
                        stage_results = db.get_stage_results(run_id)
                        notifier.send_notification(run_data, stage_results)

                    result = engine.get_result_summary(run_id)
                    return {"config": config_path, "result": result, "success": True}

            except Exception as e:
                return {"config": config_path, "error": str(e), "success": False}

        # Execute concurrently
        all_results = []
        with ThreadPoolExecutor(max_workers=min(len(configs), 5)) as executor:
            futures = {executor.submit(run_single_validation, cfg): cfg for cfg in configs}

            for future in as_completed(futures):
                result = future.result()
                all_results.append(result)

        # Print results
        click.echo("=" * 60)
        click.echo(click.style("Concurrent Validation Results", bold=True))
        click.echo("=" * 60)

        overall_success = True
        for result in all_results:
            if result['success']:
                res = result['result']
                status_color = "green" if res.status == "passed" else "red"
                click.echo(f"\n{result['config']}:")
                click.echo(f"  Run ID: {res.run_id}")
                click.echo(f"  Status: {click.style(res.status.upper(), fg=status_color)}")
                click.echo(f"  Duration: {res.total_duration:.2f}s")
                if res.status != "passed":
                    overall_success = False
            else:
                click.echo(f"\n{result['config']}:")
                click.echo(click.style(f"  Error: {result['error']}", fg="red"))
                overall_success = False

        sys.exit(0 if overall_success else 1)

    # Sequential execution (original behavior) or single config
    config = configs[0]  # Use first config for backward compatibility

    if verbose:
        click.echo(click.style(f"[VERBOSE] Loading configuration from: {config}", fg="cyan"))

    if timeout and verbose:
        click.echo(click.style(f"[VERBOSE] Timeout override requested: {timeout}s", fg="cyan"))

    try:
        pipeline_config = PipelineConfig(config)
        pipeline_config.load()

        # Apply webhook override
        if webhook:
            pipeline_config.data.webhook_url = webhook

        # Apply timeout override if provided
        if timeout is not None:
            pipeline_config.data.global_timeout = timeout
            if verbose:
                click.echo(click.style(f"[VERBOSE] Global timeout overridden to: {timeout}s", fg="cyan"))

        if verbose:
            click.echo(click.style(f"[VERBOSE] Configuration loaded successfully", fg="cyan"))
            click.echo(click.style(f"[VERBOSE] Pipeline: {pipeline_config.name}", fg="cyan"))
            click.echo(click.style(f"[VERBOSE] Stages: {len(pipeline_config.stages)}", fg="cyan"))

        if dry_run:
            click.echo(click.style("✓ Dry run mode - configuration is valid", fg="green"))
            click.echo(f"  Pipeline: {click.style(pipeline_config.name, bold=True)}")
            click.echo(f"  Stages: {len(pipeline_config.stages)}")
            for i, stage in enumerate(pipeline_config.stages, 1):
                click.echo(f"    {i}. {stage.name} ({stage.stage_type})")
            return

        # Normal validation run
        click.echo(click.style(f"Starting validation for pipeline: {pipeline_config.name}", bold=True))
        click.echo(f"Stages to validate: {len(pipeline_config.stages)}")
        click.echo("")

        try:
            with Database() as db:
                db.initialize()

                # Create a custom validation engine with progress reporting
                run_id = db.create_run(
                    pipeline_name=pipeline_config.data.name,
                    config_path=str(pipeline_config.config_path),
                )

                click.echo(click.style(f"Run ID: {run_id}", fg="blue"))
                click.echo("")

                overall_status = "passed"
                error_message = None
                start_time = time.time()

                for i, stage in enumerate(pipeline_config.data.stages, 1):
                    click.echo(click.style(f"[{i}/{len(pipeline_config.data.stages)}] Processing stage: {stage.name} ({stage.stage_type})", bold=True))

                    stage_start = time.time()
                    stage_id = db.create_stage_result(
                        run_id=run_id,
                        stage_name=stage.name,
                        stage_type=stage.stage_type,
                    )

                    # Import and use workload generator and monitor
                    from src.workload import WorkloadGenerator
                    from src.monitor import create_monitor
                    import tempfile

                    workload_gen = WorkloadGenerator()

                    # Generate workload
                    if stage.stage_type == "http":
                        workload = workload_gen.generate_http_workload(pipeline_config.data.name)
                    elif stage.stage_type == "file":
                        workload = workload_gen.generate_file_workload(
                            pipeline_config.data.name,
                            stage.watch_path or str(Path(tempfile.gettempdir()) / "pipeline_test")
                        )
                    else:
                        workload = workload_gen.generate_http_workload(pipeline_config.data.name)

                    db.track_workload(
                        run_id=run_id,
                        workload_id=workload.workload_id,
                        workload_type=workload.workload_type,
                        payload=workload.payload,
                    )

                    if verbose:
                        click.echo(click.style(f"  [VERBOSE] Workload ID: {workload.workload_id}", fg="cyan"))

                    # Monitor stage
                    click.echo(f"  Monitoring stage (timeout: {stage.timeout}s)...")
                    monitor = create_monitor(stage)
                    result = monitor.wait_for_completion(workload.workload_id)

                    stage_duration = time.time() - stage_start

                    db.update_stage_result(
                        stage_id=stage_id,
                        status="passed" if result.success else "failed",
                        duration=result.duration_seconds,
                        error_message=result.error_message,
                        details=result.details,
                    )

                    if result.success:
                        click.echo(click.style(f"  ✓ PASSED", fg="green") + f" (duration: {stage_duration:.2f}s)")
                    else:
                        click.echo(click.style(f"  ✗ FAILED", fg="red") + f" (duration: {stage_duration:.2f}s)")
                        if result.error_message:
                            click.echo(click.style(f"  Error: {result.error_message}", fg="red"))
                        overall_status = "failed"
                        error_message = f"Stage '{stage.name}' failed: {result.error_message}"
                        break

                    click.echo("")

                total_duration = time.time() - start_time
                db.update_run(
                    run_id=run_id,
                    status=overall_status,
                    error_message=error_message,
                    total_duration=total_duration,
                )

                # Send webhook notification if configured
                webhook_url = pipeline_config.data.webhook_url
                webhook_auth = pipeline_config.data.webhook_auth
                webhook_auth_type = pipeline_config.data.webhook_auth_type
                if webhook_url:
                    from src.notifier import Notifier
                    notifier = Notifier(webhook_url, webhook_auth, webhook_auth_type)
                    run_data = db.get_run(run_id)
                    # Get all stage results for this run
                    all_stages = []
                    for i in range(1, len(pipeline_config.data.stages) + 1):
                        stage_data = db.get_stage_results(run_id)
                        if stage_data:
                            all_stages = stage_data
                            break
                    notifier.send_notification(run_data, all_stages)

                click.echo("=" * 60)
                if overall_status == "passed":
                    click.echo(click.style(f"✓ Validation PASSED!", fg="green", bold=True))
                    click.echo(f"Total duration: {total_duration:.2f}s")
                    click.echo(f"Run ID: {run_id}")
                    click.echo(f"\nUse 'pipeline-validator report --run-id {run_id}' to see detailed results.")
                    sys.exit(0)
                else:
                    click.echo(click.style(f"✗ Validation FAILED", fg="red", bold=True))
                    click.echo(f"Total duration: {total_duration:.2f}s")
                    click.echo(f"Run ID: {run_id}")
                    if error_message:
                        click.echo(click.style(f"Error: {error_message}", fg="red"))
                    click.echo(f"\nUse 'pipeline-validator report --run-id {run_id}' to see detailed results.")
                    sys.exit(1)

        except KeyboardInterrupt:
            click.echo(click.style("\n\n⚠ Validation interrupted by user", fg="yellow"))
            sys.exit(130)

    except FileNotFoundError as e:
        click.echo(click.style(f"✗ Configuration file not found: {config}", fg="red"), err=True)
        if verbose:
            click.echo(click.style(f"[VERBOSE] Error details: {e}", fg="cyan"), err=True)
        sys.exit(1)
    except ValueError as e:
        click.echo(click.style(f"✗ Invalid configuration: {e}", fg="red"), err=True)
        sys.exit(1)
    except Exception as e:
        click.echo(click.style(f"✗ Error: {e}", fg="red"), err=True)
        if verbose:
            import traceback
            click.echo(click.style(f"[VERBOSE] Traceback:", fg="cyan"), err=True)
            click.echo(traceback.format_exc(), err=True)
        sys.exit(1)


@cli.command()
@click.option("--run-id", "-r", default=None, type=int,
              help="Show status for specific run ID")
@click.option("--limit", "-n", default=10, type=int,
              help="Number of recent runs to show")
@click.pass_context
def status(ctx, run_id, limit):
    """Check status of running or completed validations."""
    from src.database import Database
    from src.reporter import Reporter

    verbose = ctx.obj.verbose if ctx.obj else False

    try:
        with Database() as db:
            db.initialize()

            if run_id:
                run = db.get_run(run_id)
                if not run:
                    click.echo(click.style(f"✗ Run ID {run_id} not found.", fg="red"))
                    sys.exit(1)

                # Print detailed status with colors
                click.echo("=" * 60)
                status_text = run['status'].upper()
                if run['status'] == 'passed':
                    status_display = click.style(f"✓ {status_text}", fg="green", bold=True)
                elif run['status'] == 'failed':
                    status_display = click.style(f"✗ {status_text}", fg="red", bold=True)
                elif run['status'] == 'running':
                    status_display = click.style(f"⟳ {status_text}", fg="yellow", bold=True)
                else:
                    status_display = click.style(f"⚠ {status_text}", fg="yellow", bold=True)

                click.echo(f"Run #{run['id']}: {status_display}")
                click.echo(f"Pipeline: {click.style(run['pipeline_name'], bold=True)}")
                click.echo(f"Started: {run['start_time']}")

                if run.get('end_time'):
                    click.echo(f"Completed: {run['end_time']}")

                if run.get('total_duration_seconds'):
                    click.echo(f"Duration: {run['total_duration_seconds']:.2f}s")

                if run.get('error_message'):
                    click.echo(click.style(f"Error: {run['error_message']}", fg="red"))

                # Show stage results
                stages = db.get_stage_results(run['id'])
                if stages:
                    click.echo("\nStage Results:")
                    click.echo("-" * 40)
                    for stage in stages:
                        if stage['status'] == 'passed':
                            status_symbol = click.style("✓", fg="green")
                        elif stage['status'] == 'failed':
                            status_symbol = click.style("✗", fg="red")
                        elif stage['status'] == 'running':
                            status_symbol = click.style("⟳", fg="yellow")
                        else:
                            status_symbol = click.style("◦", fg="white")

                        duration_str = f"{stage['duration_seconds']:.2f}s" if stage.get('duration_seconds') else "N/A"
                        click.echo(f"  {status_symbol} {stage['stage_name']} ({stage['stage_type']}) - {duration_str}")

                        if stage.get('error_message') and verbose:
                            click.echo(click.style(f"    Error: {stage['error_message']}", fg="red"))

                click.echo("=" * 60)
            else:
                runs = db.get_recent_runs(limit=limit)
                if not runs:
                    click.echo(click.style("No validation runs found.", fg="yellow"))
                    return

                # Print colorized table
                click.echo(click.style(f"\nRecent Validation Runs (showing last {len(runs)}):", bold=True))
                click.echo("")
                click.echo(f"{'ID':<6} {'Status':<15} {'Pipeline':<30} {'Duration':<12} {'Started'}")
                click.echo("-" * 100)

                for run in runs:
                    status_text = run['status'].upper()
                    if run['status'] == 'passed':
                        status_display = click.style(f"✓ {status_text}", fg="green")
                    elif run['status'] == 'failed':
                        status_display = click.style(f"✗ {status_text}", fg="red")
                    elif run['status'] == 'running':
                        status_display = click.style(f"⟳ {status_text}", fg="yellow")
                    else:
                        status_display = click.style(f"⚠ {status_text}", fg="yellow")

                    duration = f"{run['total_duration_seconds']:.1f}s" if run.get('total_duration_seconds') else "N/A"
                    click.echo(f"{run['id']:<6} {status_display:<24} {run['pipeline_name']:<30} {duration:<12} {run['start_time']}")

                click.echo("")
                click.echo(f"Use 'pipeline-validator status --run-id <ID>' for detailed status")

    except Exception as e:
        click.echo(click.style(f"✗ Error: {e}", fg="red"), err=True)
        if verbose:
            import traceback
            click.echo(click.style(f"[VERBOSE] Traceback:", fg="cyan"), err=True)
            click.echo(traceback.format_exc(), err=True)
        sys.exit(1)


@cli.command()
@click.option("--run-id", "-r", required=True, type=int,
              help="Run ID to generate report for")
@click.option("--output", "-o", default="text", type=click.Choice(["text", "json"]),
              help="Output format")
@click.option("--file", "-f", default=None, type=click.Path(),
              help="Save report to file")
@click.pass_context
def report(ctx, run_id, output, file):
    """Generate pass/fail report with timing data for a validation run."""
    from src.database import Database
    from src.reporter import Reporter

    verbose = ctx.obj.verbose if ctx.obj else False

    if verbose:
        click.echo(click.style(f"[VERBOSE] Generating {output} report for run ID {run_id}", fg="cyan"))

    try:
        with Database() as db:
            db.initialize()

            run = db.get_run(run_id)
            if not run:
                click.echo(click.style(f"✗ Run ID {run_id} not found.", fg="red"))
                sys.exit(1)

            if verbose:
                click.echo(click.style(f"[VERBOSE] Found run: {run['pipeline_name']} ({run['status']})", fg="cyan"))

            reporter = Reporter(db)

            if output == "json":
                content = reporter.generate_json_report(run_id)
            else:
                content = reporter.generate_text_report(run_id)

        if file:
            # Resolve path and ensure parent directory exists
            file_path = Path(file).resolve()

            # Basic security check: warn about system directories
            file_path_str = str(file_path)
            dangerous_paths = ['/etc/', '/.ssh/', '/root/', '/sys/', '/proc/']
            if any(file_path_str.startswith(dp) for dp in dangerous_paths):
                click.echo(click.style(f"✗ Error: Cannot write to system directory: {file_path}", fg="red"), err=True)
                sys.exit(1)

            # Create parent directory if needed
            file_path.parent.mkdir(parents=True, exist_ok=True)

            # Write the file
            file_path.write_text(content)
            click.echo(click.style(f"✓ Report saved to: {file}", fg="green"))
            if verbose:
                click.echo(click.style(f"[VERBOSE] Resolved path: {file_path}", fg="cyan"))
                click.echo(click.style(f"[VERBOSE] File size: {len(content)} bytes", fg="cyan"))
        else:
            click.echo(content)

    except Exception as e:
        click.echo(click.style(f"✗ Error: {e}", fg="red"), err=True)
        if verbose:
            import traceback
            click.echo(click.style(f"[VERBOSE] Traceback:", fg="cyan"), err=True)
            click.echo(traceback.format_exc(), err=True)
        sys.exit(1)


@cli.command()
@click.option("--limit", "-n", default=20, type=int,
              help="Number of recent runs to show")
@click.option("--pipeline", "-p", default=None, type=str,
              help="Filter by pipeline name")
@click.option("--output", "-o", default="text", type=click.Choice(["text", "json"]),
              help="Output format")
@click.pass_context
def history(ctx, limit, pipeline, output):
    """Show validation history with summary statistics."""
    from src.database import Database
    from src.reporter import Reporter
    import json

    verbose = ctx.obj.verbose if ctx.obj else False

    if verbose:
        click.echo(click.style(f"[VERBOSE] Fetching validation history (limit: {limit})", fg="cyan"))
        if pipeline:
            click.echo(click.style(f"[VERBOSE] Filtering by pipeline: {pipeline}", fg="cyan"))

    try:
        with Database() as db:
            db.initialize()

            # Get runs based on filter
            if pipeline:
                runs = db.get_runs_by_pipeline(pipeline, limit=limit)
                if not runs:
                    click.echo(click.style(f"No validation runs found for pipeline: {pipeline}", fg="yellow"))
                    return
            else:
                runs = db.get_recent_runs(limit=limit)
                if not runs:
                    click.echo(click.style("No validation runs found.", fg="yellow"))
                    return

            if output == "json":
                # Generate JSON output with runs list and summary stats
                total_runs = len(runs)
                passed_runs = sum(1 for r in runs if r['status'] == 'passed')
                failed_runs = sum(1 for r in runs if r['status'] == 'failed')

                durations = [r.get('total_duration_seconds') for r in runs if r.get('total_duration_seconds')]
                duration_stats = {}
                if durations:
                    duration_stats = {
                        "average": sum(durations) / len(durations),
                        "minimum": min(durations),
                        "maximum": max(durations)
                    }

                # Pipeline breakdown
                pipeline_stats = {}
                for run in runs:
                    p = run['pipeline_name']
                    if p not in pipeline_stats:
                        pipeline_stats[p] = {'total': 0, 'passed': 0, 'failed': 0}
                    pipeline_stats[p]['total'] += 1
                    if run['status'] == 'passed':
                        pipeline_stats[p]['passed'] += 1
                    elif run['status'] == 'failed':
                        pipeline_stats[p]['failed'] += 1

                result = {
                    "summary": {
                        "total_runs": total_runs,
                        "passed": passed_runs,
                        "failed": failed_runs,
                        "pass_rate": (passed_runs / total_runs * 100) if total_runs > 0 else 0,
                        "duration_stats": duration_stats,
                        "by_pipeline": pipeline_stats
                    },
                    "runs": runs
                }
                click.echo(json.dumps(result, indent=2))
            else:
                # Generate text output using Reporter
                reporter = Reporter(db)
                summary_report = reporter.generate_summary_report(runs)
                click.echo(summary_report)
                click.echo("")

                # Also show run list
                reporter.print_run_list(runs)
                click.echo("")
                click.echo(f"Use 'pipeline-validator status --run-id <ID>' for detailed status")

    except Exception as e:
        click.echo(click.style(f"✗ Error: {e}", fg="red"), err=True)
        if verbose:
            import traceback
            click.echo(click.style(f"[VERBOSE] Traceback:", fg="cyan"), err=True)
            click.echo(traceback.format_exc(), err=True)
        sys.exit(1)


@cli.command()
@click.option("--pipeline", "-p", default=None, type=str,
              help="Filter by pipeline name")
@click.option("--days", "-d", default=7, type=int,
              help="Number of days to analyze (default: 7)")
@click.option("--limit", "-n", default=30, type=int,
              help="Maximum number of runs to analyze (default: 30)")
@click.option("--output", "-o", default="text", type=click.Choice(["text", "json"]),
              help="Output format")
@click.pass_context
def trend(ctx, pipeline, days, limit, output):
    """Show pipeline health trends over time."""
    from src.database import Database
    from src.reporter import Reporter
    import json

    verbose = ctx.obj.verbose if ctx.obj else False

    if verbose:
        click.echo(click.style(f"[VERBOSE] Analyzing trends for last {days} days", fg="cyan"))
        if pipeline:
            click.echo(click.style(f"[VERBOSE] Filtering by pipeline: {pipeline}", fg="cyan"))

    try:
        with Database() as db:
            db.initialize()

            # Get statistics and trend data
            stats = db.get_pipeline_stats(pipeline_name=pipeline, days=days)
            trend_data = db.get_pipeline_trend(pipeline_name=pipeline, limit=limit)

            if stats['total_runs'] == 0:
                msg = f"No validation runs found for pipeline '{pipeline}'" if pipeline else "No validation runs found"
                click.echo(click.style(msg, fg="yellow"))
                return

            if output == "json":
                # JSON output
                result = {
                    "statistics": stats,
                    "trend_data": trend_data,
                }
                click.echo(json.dumps(result, indent=2))
            else:
                # Text output
                reporter = Reporter(db)
                report = reporter.generate_trend_report(stats, trend_data)
                click.echo(report)

    except Exception as e:
        click.echo(click.style(f"✗ Error: {e}", fg="red"), err=True)
        if verbose:
            import traceback
            click.echo(click.style(f"[VERBOSE] Traceback:", fg="cyan"), err=True)
            click.echo(traceback.format_exc(), err=True)
        sys.exit(1)


if __name__ == "__main__":
    cli()
