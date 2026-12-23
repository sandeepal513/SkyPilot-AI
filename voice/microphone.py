"""Records from the default microphone until a time limit or until the stop event is set."""
import time

import numpy as np

SAMPLE_RATE = 16000


def record(max_seconds: float, stop_event) -> np.ndarray:
    import sounddevice as sd

    frames = []

    def on_audio(indata, _frames, _time, _status):
        frames.append(indata.copy())

    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=on_audio):
        end = time.monotonic() + max_seconds
        while time.monotonic() < end and not stop_event.is_set():
            time.sleep(0.05)
    if not frames:
        return np.zeros(0, dtype="float32")
    return np.concatenate(frames).reshape(-1)
