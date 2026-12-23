"""Read project credentials without exporting them to child applications."""
import os
from pathlib import Path

from dotenv import dotenv_values, set_key

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


def read_key(name):
    override = os.environ.get(name, "").strip()
    if override:
        return override
    try:
        values = dotenv_values(ENV_FILE, encoding="utf-8-sig", interpolate=False)
    except (OSError, UnicodeError):
        raise RuntimeError(f"Cannot read {ENV_FILE}. Check permissions and UTF-8 encoding.") from None
    return (values.get(name) or "").strip()


def execution_key():
    return read_key("GROQ_PLANNER_KEY_2") or read_key("GROQ_API_KEY")


def request_missing(config, prompt):
    required = []
    if config.provider == "groq":
        required.append(("GROQ_PLANNER_KEY_1", "Groq command planning"))
    if (config.provider == "groq" or config.cloud_enabled) and not execution_key():
        required.append(("GROQ_PLANNER_KEY_2", "Groq step execution or screen analysis"))
    for name, purpose in required:
        if not read_key(name):
            key = prompt(f"{name} for {purpose} (saved in plaintext in the project's .env)").strip()
            if not key:
                raise RuntimeError(f"{name} is required for {purpose}.")
            if not key.isprintable() or any(c.isspace() for c in key):
                raise RuntimeError(f"{name} must be a single key without spaces.")
            try:
                set_key(ENV_FILE, name, key, encoding="utf-8-sig")
            except (OSError, UnicodeError):
                raise RuntimeError(f"Cannot save {name} to {ENV_FILE}. Check file permissions.") from None
