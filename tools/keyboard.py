"""Keyboard input. Short ASCII text is typed key by key so you can watch it; long or
non-English text is pasted, which is fast and supports any language."""
import time

import pyautogui
from tools.targets import Clarify

SHORT_TEXT = 200


def type_text(text: str, stopped=lambda: False) -> None:
    if len(text) <= SHORT_TEXT and text.isascii():
        for char in text:
            if stopped():
                raise Clarify("Stopped typing.")
            pyautogui.write(char, interval=.03, _pause=False)
    else:
        paste(text, stopped)


def paste(text: str, stopped=lambda: False) -> None:
    import pyperclip
    if stopped():
        raise Clarify('Stopped before paste.')
    pyperclip.copy(text)
    time.sleep(0.15)
    if stopped():
        raise Clarify('Stopped before paste.')
    pyautogui.hotkey("ctrl", "v")


def press_key(key: str) -> None:
    parts = [p.strip() for p in key.lower().split("+")]
    if len(parts) > 1:
        pyautogui.hotkey(*parts)
    else:
        pyautogui.press(parts[0])
