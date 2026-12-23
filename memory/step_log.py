"""Plain-text record of every step: what was on screen, where the cursor was, what was done.

    [09:15:02] open notepad
        step 2: window='Desktop' cursor=(512, 1040)
        action: click_text {"text": "Notepad", "double": false}
        result: ok - clicked 'Notepad' (checked under the cursor)
"""
import json
import threading
import time
from pathlib import Path


class StepLog:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()

    def record(self, goal: str, step: int, observation: dict, tool: str, args: dict,
               ok: bool, message: str) -> None:
        obs = observation if isinstance(observation, dict) else {}
        lines = [
            f"[{time.strftime('%H:%M:%S')}] {goal}",
            f"    step {step}: window={obs.get('active_window', '')!r} cursor={obs.get('cursor')}",
            f"    action: {tool} {json.dumps(args, ensure_ascii=False)}",
            f"    result: {'ok' if ok else 'FAILED'} - {message}",
        ]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock, self.path.open("a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n\n")
