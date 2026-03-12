"""File system watcher using watchdog library."""
import threading
import time
import logging
from pathlib import Path
from typing import Callable, Optional, List

from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler, FileCreatedEvent, FileModifiedEvent

logger = logging.getLogger(__name__)


class PipelineFileHandler(FileSystemEventHandler):
    """Handler for filesystem events in pipeline monitoring."""

    def __init__(self, callback: Callable, file_pattern: str = "*"):
        super().__init__()
        self.callback = callback
        self.file_pattern = file_pattern
        self.detected_files: List[str] = []

    def on_created(self, event):
        if not event.is_directory:
            path = Path(event.src_path)
            if self._matches_pattern(path):
                logger.debug(f"File created: {event.src_path}")
                self.detected_files.append(event.src_path)
                self.callback(event.src_path)

    def _matches_pattern(self, path: Path) -> bool:
        if self.file_pattern == "*":
            return True
        return path.match(self.file_pattern)


class FileWatcher:
    """Watches a directory for file changes using watchdog."""

    def __init__(self, watch_path: str, file_pattern: str = "*",
                 timeout: int = 60):
        self.watch_path = Path(watch_path)
        self.file_pattern = file_pattern
        self.timeout = timeout
        self._observer: Optional[Observer] = None
        self._detected_files: List[str] = []
        self._event = threading.Event()

    def _on_file_detected(self, filepath: str):
        self._detected_files.append(filepath)
        self._event.set()

    def wait_for_file(self) -> Optional[str]:
        """Block until a matching file appears, or timeout."""
        self.watch_path.mkdir(parents=True, exist_ok=True)

        handler = PipelineFileHandler(
            callback=self._on_file_detected,
            file_pattern=self.file_pattern,
        )

        self._observer = Observer()
        self._observer.schedule(handler, str(self.watch_path), recursive=False)
        self._observer.start()

        try:
            detected = self._event.wait(timeout=self.timeout)
            if detected and self._detected_files:
                return self._detected_files[0]
            return None
        finally:
            self._observer.stop()
            self._observer.join()

    def stop(self):
        if self._observer:
            self._observer.stop()
            self._observer.join()
