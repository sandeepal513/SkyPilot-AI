from unittest.mock import Mock

import pytest

from core.commands import direct_action
from core.config import Config
from core.executor import Executor
from safety.emergency_stop import EmergencyStop
from safety.permissions import Permissions
from safety.validator import validate
from tools import explorer
from tools.targets import Clarify


@pytest.mark.parametrize("goal,name,option", [
    ("create a folder in download", "New Folder", "Folder"),
    ("make a folder named Projects in Downloads", "Projects", "Folder"),
    ("create a file in download folder", "New File.txt", "Text Document"),
    ("create a text file in my downloads named Notes", "Notes.txt", "Text Document"),
])
def test_visible_creation(tmp_path, monkeypatch, goal, name, option):
    cfg = Config(explorer_creation=True)
    perms = Permissions(cfg, [], roots={"downloads": tmp_path})
    executor = Executor(cfg, perms, None, EmergencyStop(tmp_path / "STOP"), lambda _: True)
    action = validate(direct_action(goal), perms)
    ui = Mock()
    ui.wait.side_effect = lambda probe, description: probe() or pytest.fail(description)
    ui.at.side_effect = lambda parent: parent == tmp_path
    ui.rename.side_effect = lambda path, folder: path.mkdir() if folder else path.touch()
    monkeypatch.setattr(explorer, "_run", lambda *args: explorer._workflow(ui, *args[:3]))
    assert executor.execute(action).ok
    assert (tmp_path / name).exists()
    assert "already exists" in executor.execute(action).message
    ui.open.assert_called_once()
    assert [c.args for c in ui.click.call_args_list] == [
        ("TreeItem", "Downloads"), ("Button", "New"), ("MenuItem", option)]


def test_wrong_location_stops_before_new(tmp_path):
    ui = Mock()
    ui.at.return_value = False

    def wait(probe, message):
        if not probe():
            raise Clarify(message)

    ui.wait.side_effect = wait
    with pytest.raises(Clarify, match="verify"):
        explorer._workflow(ui, tmp_path / "Folder", "Downloads", True)
    ui.click.assert_called_once_with("TreeItem", "Downloads")
    ui.rename.assert_not_called()


def test_stop_before_click():
    ui = explorer.Explorer.__new__(explorer.Explorer)
    ui.stopped = lambda: True
    ui.mouse = Mock()
    with pytest.raises(Clarify, match="Stopped"):
        ui.click("Button", "New")
    ui.mouse.moveTo.assert_not_called()


def test_document_command(tmp_path, monkeypatch):
    cfg = Config(explorer_creation=True, mouse_commands=True)
    docs = tmp_path / "OneDrive" / "Documents"
    docs.mkdir(parents=True)
    perms = Permissions(cfg, [], roots={"documents": docs})
    executor = Executor(cfg, perms, None, EmergencyStop(tmp_path / "STOP"), lambda _: True)
    action = validate(direct_action("create a file in document folder"), perms)
    ui = Mock()
    ui.at.side_effect = lambda parent: parent == docs
    ui.wait.side_effect = lambda probe, reason: probe() or pytest.fail(reason)
    ui.rename.side_effect = lambda path, folder: path.touch()
    monkeypatch.setattr(explorer, "_run", lambda t, l, f, stop, root, text:
                        explorer._workflow(ui, t, l, f, root, text))
    assert executor.execute(action).ok
    assert (docs / "New File.txt").is_file()
    assert ui.click.call_args_list[0].args == ("TreeItem", "Documents")


def test_shell_dispatch_exposes_windows():
    import sys
    if sys.platform != "win32":
        pytest.skip("Windows COM")
    from tools.accessibility import _pool
    import comtypes

    def probe():
        comtypes.CoInitializeEx(0)
        try:
            return explorer.Explorer(lambda: False).shell.Windows().Count
        finally:
            comtypes.CoUninitialize()

    assert isinstance(_pool.submit(probe).result(), int)
