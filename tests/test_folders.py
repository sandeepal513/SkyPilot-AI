import json

import pytest

from core.actions import Action
from core.config import Config
from core.executor import Executor
from models.mock_llm import MockClient
from safety.emergency_stop import EmergencyStop
from safety.permissions import PermissionDenied, Permissions
from safety.validator import validate
from tools.files import resolve_folder

CATALOG = [{"name": "VMCreate", "source": "test", "launch": None, "target": None},
           {"name": "Notepad", "source": "test", "launch": None, "target": None}]


def setup(tmp_path):
    cfg = Config(require_approval=False, show_results=False, emergency_stop_file=tmp_path / "STOP")
    roots = {"desktop": tmp_path, "documents": tmp_path / "docs", "downloads": tmp_path / "dl"}
    perms = Permissions(cfg, CATALOG, None, roots=roots)
    stop = EmergencyStop(cfg.emergency_stop_file)
    return cfg, perms, Executor(cfg, perms, None, stop, approver=lambda a: True)


def test_folder_path_stays_inside_allowed_locations(tmp_path):
    roots = {"desktop": tmp_path}
    assert resolve_folder("Desktop/Projects", roots) == tmp_path / "Projects"
    assert resolve_folder("Projects", roots) == tmp_path / "Projects"
    for bad in ("../secret", "Desktop/../../x", "C:/Windows/x", "/etc/x", "Desktop/bad:name"):
        with pytest.raises(ValueError):
            resolve_folder(bad, roots)


def test_executor_creates_folder_and_is_idempotent(tmp_path):
    _, _, ex = setup(tmp_path)
    first = ex.execute(Action(tool="create_folder", args={"path": "Desktop/Projects"}))
    assert first.ok and (tmp_path / "Projects").is_dir()
    second = ex.execute(Action(tool="create_folder", args={"path": "Desktop/Projects"}))
    assert second.ok and "already exists" in second.message


def test_validator_refuses_folders_outside_allowed_locations(tmp_path):
    _, perms, _ = setup(tmp_path)
    with pytest.raises(PermissionDenied):
        validate({"tool": "create_folder", "args": {"path": "../outside"}}, perms)


def test_mock_creates_folder_instead_of_opening_an_app(tmp_path):
    payload = {"goal": "create a folder in desktop", "allowed_apps": ["VMCreate", "Notepad"],
               "observation": {}, "history": []}
    reply = json.loads(MockClient().chat([{"role": "user", "content": json.dumps(payload)}]))
    assert reply["tool"] == "create_folder"
    assert reply["args"]["path"] == "Desktop/New Folder"


def test_mock_uses_the_folder_name_from_the_request(tmp_path):
    payload = {"goal": 'create a folder named "Client Notes" on desktop', "allowed_apps": [],
               "observation": {}, "history": []}
    reply = json.loads(MockClient().chat([{"role": "user", "content": json.dumps(payload)}]))
    assert reply["args"]["path"] == "Desktop/Client Notes"
