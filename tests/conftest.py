import pytest


@pytest.fixture(autouse=True)
def isolated_keys(tmp_path, monkeypatch):
    monkeypatch.setattr("models.session_keys.ENV_FILE", tmp_path / ".env")


