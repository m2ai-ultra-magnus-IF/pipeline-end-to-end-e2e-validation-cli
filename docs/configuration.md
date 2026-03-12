# Configuration Reference

## Pipeline YAML Structure

```yaml
pipeline:
  name: string          # Required: pipeline identifier
  description: string   # Optional: human-readable description
  global_timeout: int   # Optional: max seconds for entire run (default: 300)
  stages:
    - name: string      # Required: stage identifier
      type: string      # Required: 'http' or 'file' ('db' planned for future)
      timeout: int      # Optional: stage timeout in seconds (default: 60)
      poll_interval: int # Optional: polling interval (default: 2)

      # HTTP stages:
      endpoint: string  # Required: URL to poll
      method: string    # Optional: GET or POST (default: GET)
      headers:          # Optional: HTTP headers as key-value pairs
        Content-Type: application/json
      body: string      # Optional: Request body for POST requests
      success_criteria:
        status_code: int  # Expected HTTP status

      # File stages:
      watch_path: string  # Required: Directory to watch
      file_pattern: string # Optional: Glob pattern (default: *)
      success_criteria:
        file_pattern: string
```

## Field Details

### Pipeline Fields

- **name** (required): Unique identifier for the pipeline. Must be a non-empty string.
- **description** (optional): Human-readable description of the pipeline.
- **global_timeout** (optional): Maximum seconds for the entire pipeline run. Must be positive. Default: 300.
- **stages** (optional): List of stage configurations. Can be empty for a no-op pipeline.

### Stage Fields

#### Common Fields

- **name** (required): Unique identifier for the stage. Must be a non-empty string.
- **type** (required): Stage type. Currently supports `http` and `file`. (`db` type is planned but not yet implemented)
- **timeout** (optional): Maximum seconds to wait for stage completion. Must be positive. Default: 60.
- **poll_interval** (optional): Seconds between polling attempts. Must be positive. Default: 2.
- **success_criteria** (optional): Dictionary defining success conditions for the stage.

#### HTTP Stage Fields

- **endpoint** (required): URL to send HTTP requests to.
- **method** (optional): HTTP method - must be `GET` or `POST`. Default: `GET`.
- **headers** (optional): Dictionary of HTTP headers as key-value pairs.
- **body** (optional): Request body content for POST requests.

#### File Stage Fields

- **watch_path** (required): Directory path to monitor for file creation.
- **file_pattern** (optional): Glob pattern for matching files. Default: `*` (all files).
