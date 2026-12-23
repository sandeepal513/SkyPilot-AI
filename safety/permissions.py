"""Static policy: what the agent may touch. Enforced in code, never by the model or the learner."""
import re

from core.config import Config
from core.resolver import resolve_app
from tools.files import allowed_roots, resolve_file as _resolve_file, resolve_folder as _resolve_folder

ALLOWED_KEYS = {
    "enter", "tab", "escape", "backspace", "delete", "left", "right", "up", "down",
    "home", "end", "ctrl+a", "ctrl+c", "ctrl+v", "ctrl+z", "ctrl+s",
}
BLOCKED_KEYS = {"alt+f4", "win", "win+r", "ctrl+alt+delete", "ctrl+shift+esc", "ctrl+w"}


class PermissionDenied(Exception):
    pass


# Buttons that destroy data, spend money or send something. The agent never clicks these.
BLOCKED_LABEL = re.compile(
    r"\b(delete|remove|uninstall|format|erase|wipe|reset|shut ?down|restart|sign ?out|log ?out|"
    r"buy|purchase|pay|payment|send|submit|transfer)\b", re.IGNORECASE)

def _normalise_key(key: str) -> str:
    return "+".join(part.strip() for part in key.lower().split("+"))


class Permissions:
    def __init__(self, config: Config, catalog: list, learner=None, roots=None):
        self.catalog = catalog
        self.blocked = set(config.blocked_apps)
        self.max_type_length = config.max_type_length
        self.learner = learner          # only supplies aliases; cannot change the blocked list
        self.roots = roots if roots is not None else allowed_roots()

    def resolve(self, name: str) -> dict:
        aliases = self.learner.alias_map() if self.learner else None
        res = resolve_app(name, self.catalog, self.blocked, aliases)
        if res.entry is None:
            hint = f" Did you mean: {', '.join(res.suggestions)}?" if res.suggestions else ""
            raise PermissionDenied(f"'{name}' is not an allowed installed app.{hint}")
        return res.entry

    def resolve_folder(self, path):
        try:
            return _resolve_folder(path, self.roots)
        except ValueError as exc:
            raise PermissionDenied(str(exc)) from None

    def resolve_file(self, path):
        try:
            return _resolve_file(path, self.roots)
        except ValueError as exc:
            raise PermissionDenied(str(exc)) from None

    def check_click(self, label) -> None:
        if not isinstance(label, str) or not label.strip():
            raise PermissionDenied("click target must be text")
        if len(label) > 60:
            raise PermissionDenied("click target is too long")
        if BLOCKED_LABEL.search(label):
            raise PermissionDenied(f"clicking '{label}' is blocked for safety")

    def check_key(self, key) -> None:
        if not isinstance(key, str):
            raise PermissionDenied("key must be text")
        k = _normalise_key(key)
        if k in BLOCKED_KEYS:
            raise PermissionDenied(f"key '{key}' is blocked")
        if k not in ALLOWED_KEYS:
            raise PermissionDenied(f"key '{key}' is not allowlisted")

    def check_text(self, text) -> None:
        if not isinstance(text, str) or not text:
            raise PermissionDenied("text must be non-empty")
        if len(text) > self.max_type_length:
            raise PermissionDenied(f"text exceeds {self.max_type_length} characters")
