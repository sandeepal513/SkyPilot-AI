from pathlib import Path

import pytest

from core.actions import Action
from core.config import Config
from core.executor import Executor
from models.groq_client import GroqClient
from safety.emergency_stop import EmergencyStop
from safety.permissions import Permissions
from tools.files import make_file, resolve_file

CATALOG = []


def _executor(tmp_path):
    cfg = Config(require_approval=False, emergency_stop_file=tmp_path / "STOP")
    perms = Permissions(cfg, CATALOG, None, roots={"downloads": tmp_path, "desktop": tmp_path})
    return Executor(cfg, perms, None, EmergencyStop(cfg.emergency_stop_file), approver=lambda a: True)


def test_file_name_without_extension_becomes_txt(tmp_path):
    assert resolve_file("Downloads/sandeepa", {"downloads": tmp_path}).name == "sandeepa.txt"


def test_disallowed_file_types_are_refused(tmp_path):
    with pytest.raises(ValueError):
        resolve_file("Downloads/run.exe", {"downloads": tmp_path})


def test_make_file_never_overwrites(tmp_path):
    target = tmp_path / "notes.txt"
    assert make_file(target, "first") is True
    assert make_file(target, "second") is False
    assert target.read_text(encoding="utf-8") == "first"


def test_executor_creates_file_in_downloads(tmp_path):
    ex = _executor(tmp_path)
    result = ex.execute(Action(tool="create_file", args={"path": "Downloads/sandeepa"}))
    assert result.ok and (tmp_path / "sandeepa.txt").is_file()


def test_groq_gpt_oss_requests_low_reasoning_and_no_reasoning_text():
    client = GroqClient("key", "openai/gpt-oss-20b", "vision", 5)
    sent = {}
    client._post = lambda payload: sent.update(payload) or "{}"
    client.chat([{"role": "user", "content": "{}"}])
    assert sent["reasoning_effort"] == "low"
    assert sent["include_reasoning"] is False


def test_reveal_is_safe_off_windows(tmp_path, monkeypatch):
    from tools.files import reveal
    monkeypatch.setattr("tools.files.sys.platform", "linux")
    monkeypatch.setattr("tools.files.subprocess.Popen", lambda *_: pytest.fail("unexpected launch"))
    reveal(tmp_path)   # must not raise on non-Windows systems
