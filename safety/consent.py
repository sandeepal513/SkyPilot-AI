"""Records the user's permission before any data leaves the PC."""
import json
import time
from pathlib import Path


def _read(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return {}


def has_consent(path: Path, key: str) -> bool:
    return bool(_read(path).get(key, {}).get("granted"))


def record_consent(path: Path, key: str, granted: bool) -> None:
    data = _read(path)
    data[key] = {"granted": granted, "time": time.strftime("%Y-%m-%d %H:%M:%S")}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
