# Usage Guide

## Basic Usage

### Running a Validation
```bash
pipeline-validator validate --config config/pipeline-example.yml
```

### Checking Status
```bash
# List recent runs
pipeline-validator status

# Check specific run
pipeline-validator status --run-id 1
```

### Generating Reports
```bash
# Text report
pipeline-validator report --run-id 1

# JSON report
pipeline-validator report --run-id 1 --output json

# Save to file
pipeline-validator report --run-id 1 --file report.txt
```
