"""Stop signal checked before every action.

Set from the UI thread, Ctrl+C, or ANY other process by creating the STOP file.
"""
import threading
from pathlib import Path


class EmergencyStop:
    def __init__(self, stop_file: Path):
        self._event = threading.Event()
        self.stop_file = stop_file

    def trigger(self) -> None:
        self._event.set()

    def reset(self) -> None:
        self._event.clear()
        self.stop_file.unlink(missing_ok=True)

    def is_set(self) -> bool:
        return self._event.is_set() or self.stop_file.exists()
