"""Exercise the real desktop orchestration without moving a physical mouse."""
import sys

import pytest

from tools.targets import Clarify, Region, Control

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows desktop backend")
LINE = Region("Orbit", (10, 20, 60, 40))
BUTTON = Control("Orbit", "button", LINE.box, (1, (3, 4)), True)


@pytest.fixture
def desktop(monkeypatch):
    from tools import desktop as module
    backend = module.DesktopBackend()
    backend.goal = 'click "Orbit"'
    backend.lines = [LINE]
    events = []
    backend.preview = lambda point: events.append(("preview", point))
    monkeypatch.setattr(module, "scan_screen", lambda: [LINE])
    monkeypatch.setattr(module.accessibility, "inspect_points", lambda points: {LINE.point: BUTTON})
    monkeypatch.setattr(module.pyautogui, "failSafeCheck", lambda: None)
    monkeypatch.setattr(module.pyautogui, "click",
                        lambda x, y, **kwargs: events.append(("physical", x, y, kwargs["clicks"])))

    def activate(target, double, stopped):
        events.append(("uia", target.control))
        return True

    monkeypatch.setattr(module.accessibility, "activate", activate)
    return backend, events, module


def test_independent_click(desktop):
    backend, events, _ = desktop
    backend.click_label("Orbit", False, lambda: False)
    assert events == [("preview", LINE.point), ("uia", BUTTON)]


def test_moved_target_stops_before_input(desktop, monkeypatch):
    backend, events, module = desktop
    monkeypatch.setattr(module, "scan_screen", lambda: [Region("Orbit", (110, 120, 160, 140))])
    with pytest.raises(Clarify):
        backend.click_label("Orbit", False, lambda: False)
    assert events == [("preview", LINE.point)]


def test_stop_after_preview(desktop):
    backend, events, _ = desktop
    with pytest.raises(Clarify):
        backend.click_label("Orbit", False, lambda: bool(events))
    assert events == [("preview", LINE.point)]


def test_optional_fallback_only_for_unsupported_pattern(desktop, monkeypatch):
    backend, events, module = desktop
    monkeypatch.setattr(module.accessibility, "activate", lambda *args: False)
    with pytest.raises(Clarify):
        backend.click_label("Orbit", True, lambda: False)
    assert events == [("preview", LINE.point)]
    backend.physical_fallback = True
    backend.click_label("Orbit", True, lambda: False)
    assert events[-1] == ("physical", *LINE.point, 2)


def test_unknown_invocation_outcome_never_retries(desktop, monkeypatch):
    backend, events, module = desktop
    backend.physical_fallback = True

    def error(*args):
        raise Clarify("control changed")

    monkeypatch.setattr(module.accessibility, "activate", error)
    with pytest.raises(Clarify):
        backend.click_label("Orbit", False, lambda: False)
    assert events == [("preview", LINE.point)]


def test_mouse_mode_moves_before_click(desktop, monkeypatch):
    backend, events, module = desktop
    backend.mouse_commands = True
    monkeypatch.setattr(module.pyautogui, "moveTo", lambda *p, **kw: events.append(("move", p)))
    monkeypatch.setattr(module.pyautogui, "position", lambda: LINE.point)
    monkeypatch.setattr(module.pyautogui, "click", lambda **kw: events.append(("click", kw["clicks"])))
    backend.click_label("Orbit", True, lambda: False)
    assert events == [("preview", LINE.point), ("move", LINE.point), ("click", 2)]


def test_mouse_mode_search_and_launch(desktop, monkeypatch):
    backend, events, module = desktop
    backend.mouse_commands = True
    monkeypatch.setattr(backend, "pointer", lambda *args: events.append(args))
    monkeypatch.setattr(backend, "find_windows", lambda _: [(1, "cats - Google Search - Google Chrome")])
    monkeypatch.setattr(module, "submit_search", lambda _: pytest.fail("direct launch"))
    backend.search_and_launch("Notepad")
    assert backend.search_chrome("cats", lambda: False)
    backend.show_desktop()
    assert events == [("launch", "Notepad"), ("search", "cats"), ("desktop",)]


def test_stop_during_typing_prevents_remaining_keystrokes(monkeypatch):
    from tools import keyboard
    typed = []
    monkeypatch.setattr(keyboard.pyautogui, "write", lambda char, **kw: typed.append(char))
    with pytest.raises(Clarify, match="Stopped"):
        keyboard.type_text("example", lambda: len(typed) == 2)
    assert typed == ["e", "x"]
