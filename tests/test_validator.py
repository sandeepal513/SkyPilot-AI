import pytest

from core.config import Config
from safety.permissions import PermissionDenied, Permissions
from safety.validator import validate

CATALOG = [
    {"name": "Notepad", "source": "test", "launch": "lnk", "target": "x.lnk"},
    {"name": "Command Prompt", "source": "test", "launch": None, "target": None},
]


def perms():
    return Permissions(Config(), CATALOG)


def test_installed_app_passes():
    assert validate({"tool": "open_application", "args": {"name": "Notepad"}}, perms()).tool == "open_application"


def test_typo_in_app_name_passes():
    assert validate({"tool": "open_application", "args": {"name": "notpad"}}, perms()).tool == "open_application"


def test_close_is_allowed_for_installed_app():
    assert validate({"tool": "close_application", "args": {"name": "notepad"}}, perms()).tool == "close_application"


def test_not_installed_app_rejected():
    with pytest.raises(PermissionDenied):
        validate({"tool": "open_application", "args": {"name": "ldplayer"}}, perms())


def test_blocked_app_rejected():
    with pytest.raises(PermissionDenied):
        validate({"tool": "open_application", "args": {"name": "command prompt"}}, perms())


def test_unknown_tool_rejected():
    with pytest.raises(ValueError):
        validate({"tool": "rm_rf", "args": {}}, perms())


def test_blocked_key_rejected_and_normalised_key_accepted():
    with pytest.raises(PermissionDenied):
        validate({"tool": "press_key", "args": {"key": "alt+f4"}}, perms())
    assert validate({"tool": "press_key", "args": {"key": "Ctrl + S"}}, perms()).tool == "press_key"


def test_text_limits():
    with pytest.raises(PermissionDenied):
        validate({"tool": "type_text", "args": {"text": "x" * 5001}}, perms())
    assert validate({"tool": "type_text", "args": {"text": "x" * 3000}}, perms()).tool == "type_text"
    assert validate({"tool": "type_text", "args": {"text": "නමස්තේ"}}, perms()).tool == "type_text"


def test_wait_bounds():
    with pytest.raises(ValueError):
        validate({"tool": "wait", "args": {"seconds": 30}}, perms())


def test_answer_needs_text():
    assert validate({"tool": "answer", "args": {"text": "It is noon."}}, perms()).tool == "answer"
    with pytest.raises(ValueError):
        validate({"tool": "answer", "args": {"text": "  "}}, perms())


def test_complete_may_carry_a_spoken_reply():
    assert validate({"tool": "complete", "args": {"text": "Opened it."}}, perms()).tool == "complete"


def test_clicks_on_destructive_labels_are_blocked():
    with pytest.raises(PermissionDenied):
        validate({"tool": "click_text", "args": {"text": "Delete account"}}, perms())
    with pytest.raises(PermissionDenied):
        validate({"tool": "click_text", "args": {"text": "Buy now"}}, perms())
    assert validate({"tool": "click_text", "args": {"text": "COD Mobile"}}, perms()).tool == "click_text"
