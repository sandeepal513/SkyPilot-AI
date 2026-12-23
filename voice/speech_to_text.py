"""Speech to text with faster-whisper. The model downloads once on first use."""
import numpy as np

SAMPLE_RATE = 16000
_model = None
_model_name = None


def transcribe(audio: np.ndarray, language: str = "en", model_size: str = "base") -> str:
    global _model, _model_name
    if audio.size < SAMPLE_RATE * 0.3:        # under 0.3 s: nothing was said
        return ""
    from faster_whisper import WhisperModel

    if _model is None or _model_name != model_size:
        _model = WhisperModel(model_size, device="cpu", compute_type="int8")
        _model_name = model_size
    segments, _info = _model.transcribe(
        audio,
        language=language or None,   # empty string = detect the language (e.g. Sinhala "si")
        vad_filter=True,
        beam_size=1,
    )
    return " ".join(s.text.strip() for s in segments).strip()
