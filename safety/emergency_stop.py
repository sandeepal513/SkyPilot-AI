"""Stop signal checked before every action.

Set from the UI thread, Ctrl+C, or ANY other process by creating the STOP file.
"""
import threading
import time
from concurrent.futures import Future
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

    def wait(self, seconds):
        deadline = time.monotonic() + seconds
        while not self.is_set():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            self._event.wait(min(.1, remaining))
        return True


def read_interruptibly(read, stopped):
    """Detach only a read, never a worker that can click, type or dispatch actions."""
    if stopped is None:
        return read()
    if stopped():
        raise RuntimeError("Stopped")
    result = Future()

    def run():
        try:
            result.set_result(read())
        except Exception as exc:
            result.set_exception(exc)

    threading.Thread(target=run, daemon=True, name="skypilot-read").start()
    while not result.done():
        if stopped():
            raise RuntimeError("Stopped")
        time.sleep(.04)
    if stopped():
        raise RuntimeError("Stopped")
    return result.result()
