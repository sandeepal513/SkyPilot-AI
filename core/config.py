"""Load config.yaml into a typed, immutable object."""
from dataclasses import dataclass
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"
DEFAULT_BLOCKED = (
    "command prompt", "windows powershell", "powershell", "terminal",
    "windows terminal", "registry editor", "task manager", "settings",
)


@dataclass(frozen=True)
class Config:
    max_steps: int = 15
    deadline_seconds: int = 120
    require_approval: bool = False
    max_type_length: int = 5000
    launch_method: str = "search"
    start_button: str = "left"
    start_x: object = None
    mouse_commands: bool = False
    explorer_creation: bool = False
    show_results: bool = True
    physical_fallback: bool = False
    blocked_apps: tuple = DEFAULT_BLOCKED
    catalog_file: Path = LOGS / "apps.json"
    emergency_stop_file: Path = ROOT / "STOP"
    provider: str = "mock"
    ollama_url: str = "http://localhost:11434"
    model: str = "qwen2.5:3b"
    timeout_seconds: int = 60
    cloud_enabled: bool = False
    cloud_text_model: str = "openai/gpt-oss-20b"
    cloud_vision_model: str = "meta-llama/llama-4-scout-17b-16e-instruct"
    log_screens: bool = False
    screen_interval: float = 1.0
    screenshot_max_width: int = 1280
    watch_interval_seconds: float = 5.0
    voice_enabled: bool = True
    voice_model: str = "base"
    voice_language: str = "en"
    voice_max_seconds: float = 8.0
    voice_auto_run: bool = True
    speak_voice_answers: bool = True
    speak_typed_answers: bool = False
    consent_file: Path = LOGS / "consent.json"
    lessons_file: Path = LOGS / "lessons.json"
    notes_file: Path = LOGS / "what_i_learned.md"
    command_log_file: Path = LOGS / "command_log.txt"


def load_config(path: Path = ROOT / "config.yaml") -> Config:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    screen_log = data.get("screen_log") or {}
    llm = data.get("llm") or {}
    cloud = data.get("cloud") or {}
    voice = data.get("voice") or {}
    ui = data.get("ui") or {}
    return Config(
        max_steps=int(data.get("max_steps", 15)),
        deadline_seconds=int(data.get("deadline_seconds", 120)),
        require_approval=bool(data.get("require_approval", False)),
        max_type_length=int(data.get("max_type_length", 5000)),
        start_button=str((data.get("desktop") or {}).get("start_button", "left")),
        start_x=(data.get("desktop") or {}).get("start_x"),
        mouse_commands=(data.get("desktop") or {}).get("mouse_commands") is True,
        explorer_creation=(data.get("desktop") or {}).get("explorer_creation") is True,
        show_results=bool((data.get("desktop") or {}).get("show_results", True)),
        physical_fallback=(data.get("desktop") or {}).get("physical_fallback") is True,
        launch_method=str(data.get("launch_method", "search")),
        blocked_apps=tuple(str(x).lower() for x in data.get("blocked_apps", DEFAULT_BLOCKED)),
        catalog_file=ROOT / str(data.get("catalog_file", "logs/apps.json")),
        emergency_stop_file=ROOT / str(data.get("emergency_stop_file", "STOP")),
        provider=str(llm.get("provider", "mock")),
        ollama_url=str(llm.get("ollama_url", "http://localhost:11434")),
        model=str(llm.get("model", "qwen2.5:3b")),
        timeout_seconds=int(llm.get("timeout_seconds", 60)),
        cloud_enabled=bool(cloud.get("enabled", False)),
        cloud_text_model=str(cloud.get("text_model", "openai/gpt-oss-20b")),
        cloud_vision_model=str(cloud.get("vision_model", "meta-llama/llama-4-scout-17b-16e-instruct")),
        log_screens=screen_log.get("enabled") is True,
        screen_interval=max(.25, min(60.0, float(screen_log.get("interval_seconds", 1)))),
        screenshot_max_width=int(cloud.get("screenshot_max_width", 1280)),
        watch_interval_seconds=float(cloud.get("watch_interval_seconds", 5)),
        voice_enabled=bool(voice.get("enabled", True)),
        voice_model=str(voice.get("model", "base")),
        voice_language=str(voice.get("language", "en")),
        voice_max_seconds=float(voice.get("max_seconds", 8)),
        voice_auto_run=bool(voice.get("auto_run", True)),
        speak_voice_answers=bool(ui.get("speak_voice_answers", True)),
        speak_typed_answers=bool(ui.get("speak_typed_answers", False)),
    )
