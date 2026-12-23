"""Keyboard input. Short ASCII text is typed key by key so you can watch it; long or
non-English text is pasted, which is fast and supports any language."""
import time

import pyautogui

SHORT_TEXT = 200


def type_text(text: str) -> None:
    if len(text) <= SHORT_TEXT and text.isascii():
        pyautogui.write(text, interval=0.03)
    else:
        paste(text)


def paste(text: str) -> None:
    import pyperclip
    pyperclip.copy(text)
    time.sleep(0.15)
    pyautogui.hotkey("ctrl", "v")


def press_key(key: str) -> None:
    parts = [p.strip() for p in key.lower().split("+")]
    if len(parts) > 1:
        pyautogui.hotkey(*parts)
    else:
        pyautogui.press(parts[0])
