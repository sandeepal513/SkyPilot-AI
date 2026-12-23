"""Runs slow work off the UI thread and reports back through Qt signals."""
from PySide6.QtCore import QThread, Signal


class Task(QThread):
    progress = Signal(str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn            # fn(progress_callback) -> result

    def run(self):
        try:
            self.done.emit(self.fn(self.progress.emit))
        except Exception as exc:
            self.failed.emit(str(exc) or exc.__class__.__name__)
