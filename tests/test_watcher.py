"""Tests for file system watcher."""
import threading
import time
from pathlib import Path
from src.watcher import FileWatcher, PipelineFileHandler


def test_file_watcher_detects_file(tmp_path):
    """Test that FileWatcher detects newly created files."""
    watcher = FileWatcher(str(tmp_path), file_pattern="*.txt", timeout=5)

    result = []

    def run_watcher():
        detected = watcher.wait_for_file()
        result.append(detected)

    thread = threading.Thread(target=run_watcher)
    thread.start()

    time.sleep(0.5)

    # Create a file
    test_file = tmp_path / "test.txt"
    test_file.write_text("hello")

    thread.join(timeout=10)

    assert len(result) > 0
    assert result[0] is not None
