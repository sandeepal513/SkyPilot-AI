import pytest

from models.groq_client import api_key_from_env
from safety.consent import has_consent, record_consent


def test_missing_groq_key_gives_clear_error(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GROQ_API_KEY is not set"):
        api_key_from_env()


def test_consent_is_recorded_and_read(tmp_path):
    path = tmp_path / "consent.json"
    assert has_consent(path, "screenshots_to_groq") is False
    record_consent(path, "screenshots_to_groq", True)
    assert has_consent(path, "screenshots_to_groq") is True
    record_consent(path, "screenshots_to_groq", False)
    assert has_consent(path, "screenshots_to_groq") is False
