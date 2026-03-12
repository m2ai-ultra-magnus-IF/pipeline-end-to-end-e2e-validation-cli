# Pipeline E2E Validation CLI

A Python CLI tool that automates end-to-end validation of multi-stage autonomous pipelines by injecting synthetic workloads and monitoring their progression through each stage.

## Overview

This tool identifies integration failures early in the development lifecycle by:
- Injecting synthetic HTTP/file-based workloads into pipeline entry points
- Monitoring workload progression through each pipeline stage
- Measuring timing between stages
- Generating pass/fail reports with detailed timing information

## Tech Stack

- Python 3.11+
- Click (CLI framework)
- PyYAML (configuration parsing)
- requests (HTTP client)
- watchdog (filesystem monitoring)
- SQLite (results storage)

## Installation

```bash
pip install -r requirements.txt
pip install -e .
```

## Usage

### Run a validation
```bash
python -m src.cli validate --config config/pipeline-example.yml
```

### Check validation status
```bash
python -m src.cli status
python -m src.cli status --run-id <id>
```

### Generate report
```bash
python -m src.cli report --run-id <id>
python -m src.cli report --run-id <id> --output json
```

## Configuration

Create a YAML config file defining your pipeline stages:

```yaml
pipeline:
  name: my-pipeline
  stages:
    - name: stage-1
      type: http
      endpoint: http://localhost:8080/api/process
      timeout: 30
      success_criteria:
        status_code: 200
    - name: stage-2
      type: file
      watch_path: /tmp/output
      timeout: 60
      success_criteria:
        file_pattern: "*.done"
```

## Project Structure

```
src/
├── main.py        # Entry point
├── cli.py         # Click CLI commands
├── pipeline.py    # Pipeline management
├── validator.py   # Validation engine
├── config.py      # YAML config parser
├── watcher.py     # Stage monitor/watcher
└── reporter.py    # Report generator
tests/
config/
├── pipeline-example.yml
docs/
```
