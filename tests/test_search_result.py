from unittest.mock import Mock

import pytest

from tools import pointer
from tools.explorer import TargetChanged
from tools.search_result import best_app
from tools.targets import Region, Clarify


def search_lines():
    return [Region("Best match", (511, 263, 605, 286), .86),
            Region("Camera", (948, 280, 1016, 304), .81),
            Region("App", (948, 306, 982, 329), .70),
            Region("Camera", (582, 309, 647, 334), .84),
            Region("App", (582, 337, 616, 359), .65),
            Region("camera", (583, 387, 643, 404), .84),
            Region("Web search", (580, 408, 664, 429), .82)]


def test_best_match_excludes_web_and_details_pane():
    lines = search_lines()
    assert best_app(lines, "Camera") == (614, 321)
    assert best_app(lines[1:], "Camera") is None
    assert best_app(lines[:4] + lines[5:], "Camera") is None
    assert best_app(lines, "Cam") is None


def test_search_hover_recovery_before_input_only(monkeypatch):
    ui = pointer.Pointer.__new__(pointer.Pointer)
    ui.user, ui.mouse = Mock(), Mock()
    ui.stopped = lambda: False
    monkeypatch.setattr(pointer, "_title", lambda *_: "Search")
    ui.find = Mock(side_effect=lambda role, label: role == "ListItem")
    ui.click = Mock(side_effect=[None, TargetChanged("hover")])
    ui.click_best_app = Mock()
    ui.launch("Camera")
    ui.click_best_app.assert_called_once_with("Camera")
    ui.click_best_app.reset_mock()
    ui.click.side_effect = [None, Clarify("unknown outcome")]
    with pytest.raises(Clarify):
        ui.launch("Camera")
    ui.click_best_app.assert_not_called()


@pytest.mark.parametrize("case", ["matched", "covered", "moved"])
def test_search_ocr_click_rechecks_target(monkeypatch, case):
    ui = pointer.Pointer.__new__(pointer.Pointer)
    ui.hwnd = 33
    ui.user, ui.mouse = Mock(), Mock()
    ui.stopped = lambda: False
    ui.user.GetForegroundWindow.return_value = 33
    ui.user.GetAncestor.return_value = 44 if case == "covered" else 33
    ui.mouse.position.return_value = (614, 321)
    monkeypatch.setattr(pointer, "_title", lambda *_: "Search")
    monkeypatch.setattr("tools.windows.window_rect", lambda _: (475, 97, 1445, 1005))
    monkeypatch.setattr("safety.emergency_stop.read_interruptibly",
                        Mock(side_effect=[search_lines(), [] if case == "moved" else search_lines()]))
    if case == "matched":
        ui.click_best_app("Camera")
        ui.mouse.click.assert_called_once_with()
    else:
        with pytest.raises(Clarify):
            ui.click_best_app("Camera")
        ui.mouse.click.assert_not_called()


def test_ide_folder_dialog_and_verification(monkeypatch, tmp_path):
    ui = pointer.Pointer.__new__(pointer.Pointer)
    ui.user, ui.mouse, ui.api, ui.u = Mock(), Mock(), Mock(), Mock()
    ui.stopped = lambda: False
    ui.user.GetForegroundWindow.return_value = 1
    ui.user.GetAncestor.return_value = 1
    ui.find = Mock(return_value=True)
    ui.click = Mock(side_effect=lambda role, name: setattr(ui.user.GetForegroundWindow, "return_value",
                                                          2 if name == "Open Folder" else 3))
    monkeypatch.setattr(pointer, "_title", lambda _, h: {1:"Antigravity IDE", 2:"Open Folder",
                                                       3:"saneepa - Antigravity IDE"}[h])
    path = tmp_path / "saneepa"
    path.mkdir()
    field = ui.api.GetFocusedElement.return_value
    field.CurrentName = "Folder:"
    field.CurrentControlType = ui.u.UIA_EditControlTypeId
    value = field.GetCurrentPattern.return_value.QueryInterface.return_value
    value.SetValue.side_effect = lambda text: setattr(value, "CurrentValue", text)
    ui.open_project(path)
    value.SetValue.assert_called_once_with(str(path))
    ui.click.assert_called_with("Button", "Select Folder")
