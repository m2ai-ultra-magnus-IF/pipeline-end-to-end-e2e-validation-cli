# Examples

## Example 1: HTTP Pipeline

```yaml
pipeline:
  name: api-pipeline
  stages:
    - name: submit
      type: http
      endpoint: http://api/submit
      timeout: 30
    - name: verify
      type: http
      endpoint: http://api/status
      timeout: 60
      success_criteria:
        status_code: 200
```

## Example 2: File Pipeline

```yaml
pipeline:
  name: file-pipeline
  stages:
    - name: input
      type: file
      watch_path: /tmp/input
      file_pattern: "*.json"
      timeout: 30
```
