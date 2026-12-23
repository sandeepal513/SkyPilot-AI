"""Spoken answers through Windows speech voices (pyttsx3 uses SAPI5 offline)."""
import sys


def speak(text: str) -> None:
    try:
        import pyttsx3
        engine = pyttsx3.init()
        engine.say(text)
        engine.runAndWait()
        engine.stop()
    except Exception as exc:  # speech must never break the app
        print(f"(speech unavailable: {exc})", file=sys.stderr)
