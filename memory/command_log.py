"""Plain-text record of every command given and what SkyPilot replied, or the error.

Each entry looks like this:

    [2026-12-22 09:15:02] (typed) create a folder on desktop named Test
        status: completed
        reply:  Created the folder Test on your Desktop.
"""
import threading
import time
from pathlib import Path


class CommandLog:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()

    def record(self, source: str, command: str, status: str, reply: str = "", error: str = "", review: str = "") -> None:
        lines = [f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] ({source}) {command}",
                 f"    status: {status}"]
        if review:
            lines.append(f"    review: {review}")
        if reply:
            lines.append(f"    reply:  {reply}")
        if error:
            lines.append(f"    error:  {error}")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock, self.path.open("a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n\n")

    def tail(self, entries: int = 30) -> str:
        if not self.path.exists():
            return "No commands logged yet."
        text = self.path.read_text(encoding="utf-8")
        blocks = [b for b in text.split("\n\n") if b.strip()]
        return "\n\n".join(blocks[-entries:])
