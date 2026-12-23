from unittest.mock import Mock, call

import pytest

from tools import pointer
from tools.targets import Clarify


def simulated_chrome(monkeypatch):
    ui = pointer.Pointer.__new__(pointer.Pointer)
    ui.mouse, ui.api, ui.user, ui.u = Mock(), Mock(), Mock(), Mock()
    ui.stopped = lambda: False
    ui.hwnd = 7
    ui.chrome_window = Mock(return_value=7)
    ui.click = Mock(return_value=(13,))
    field = ui.api.GetFocusedElement.return_value
    field.CurrentHasKeyboardFocus = True
    field.GetRuntimeId.return_value = [13]
    value = field.GetCurrentPattern.return_value.QueryInterface.return_value
    value.SetValue.side_effect = lambda text: setattr(value, "CurrentValue", text)
    monkeypatch.setattr(pointer.Path, "home", lambda: pointer.Path("Sandeepa Lakshan"))
    monkeypatch.setattr("tools.explorer.time.sleep", lambda _: None)
    return ui, value


def test_chrome_profile_delayed_transition_to_blank_tab(monkeypatch):
    ui, value = simulated_chrome(monkeypatch)
    picker = ("picker", ["Blue Bird", "Sandeepa", "Your Chrome"])
    ui.chrome_screen = Mock(side_effect=[None, picker, picker, None, ("browser", "New Tab - Google Chrome")])
    ui.search("dolor to lkr")
    assert ui.chrome_screen.call_count == 5
    assert ui.click.call_args_list == [call("Button", "Open Sandeepa profile"),
                                       call("Edit", "Address and search bar")]
    value.SetValue.assert_called_once_with("https://www.google.com/search?q=dolor+to+lkr")
    ui.mouse.press.assert_called_once_with("enter")


def test_existing_page_waits_for_new_tab(monkeypatch):
    ui, value = simulated_chrome(monkeypatch)
    ui.chrome_screen = Mock(return_value=("browser", "Existing - Google Chrome"))
    monkeypatch.setattr(pointer, "_title", Mock(side_effect=["Existing - Google Chrome", "New Tab - Google Chrome"]))
    ui.search("dolor to lkr", submit=False)
    assert ui.click.call_args_list == [call("Button", "New tab"), call("Edit", "Address and search bar")]
    value.SetValue.assert_called_once_with("dolor to lkr")
    ui.mouse.press.assert_not_called()


def test_ambiguous_profiles_do_not_guess(monkeypatch):
    ui, value = simulated_chrome(monkeypatch)
    ui.chrome_screen = Mock(return_value=("picker", ["Work", "Home"]))
    with pytest.raises(Clarify, match="Which Chrome profile"):
        ui.search("example")
    ui.click.assert_not_called()
    value.SetValue.assert_not_called()


def test_lost_focus_does_not_type(monkeypatch):
    ui, value = simulated_chrome(monkeypatch)
    ui.chrome_screen = Mock(return_value=("browser", "New Tab - Google Chrome"))
    ui.mouse.hotkey.side_effect = lambda *args: setattr(ui.chrome_window, "return_value", 8)
    with pytest.raises(Clarify, match="focus changed"):
        ui.search("example")
    value.SetValue.assert_not_called()
    ui.mouse.press.assert_not_called()


def test_picker_detection_checks_internal_document(monkeypatch):
    ui, _ = simulated_chrome(monkeypatch)
    doc = ui.api.ElementFromHandle.return_value.FindFirst.return_value
    value = doc.GetCurrentPattern.return_value.QueryInterface.return_value
    value.CurrentValue = "https://example.com"
    assert ui.profile_cards() == []
    doc.FindAll.assert_not_called()
    value.CurrentValue = "chrome://profile-picker/"
    cards = doc.FindAll.return_value
    cards.Length = 2
    cards.GetElement.side_effect = [Mock(CurrentName=name, CurrentIsEnabled=True, CurrentIsOffscreen=False)
                                   for name in ("Open Sandeepa profile", "Add")]
    assert ui.profile_cards() == ["Sandeepa"]


def test_only_one_available_profile():
    assert pointer.choose_profile(["Home"], "User") == "Home"


def test_local_frames_wait_for_visual_change_then_settle(monkeypatch):
    import mss
    from unittest.mock import Mock
    from tools.screen import wait_for_screen
    capture = Mock()
    capture.monitors = [{"left": 0, "top": 0, "width": 96, "height": 54}]
    capture.grab.side_effect = [Mock(size=(96, 54), rgb=bytes([v]) * (96 * 54 * 3))
                                for v in (0, 255, 255, 0, 0, 0)]
    from contextlib import nullcontext
    monkeypatch.setattr(mss, "mss", lambda: nullcontext(capture))
    monkeypatch.setattr("tools.windows.foreground_rect", lambda: (0, 0, 96, 54))
    monkeypatch.setattr("time.sleep", lambda _: None)
    wait_for_screen(lambda: False)
    assert capture.grab.call_count == 6
    wait_for_screen(lambda: True)
    assert capture.grab.call_count == 6


@pytest.mark.parametrize("surface", ["Search", "Start"])
def test_start_accepts_search_window(monkeypatch, surface):
    ui, _ = simulated_chrome(monkeypatch)
    ui.user.GetForegroundWindow.return_value = 42
    monkeypatch.setattr(pointer, "_title", lambda user, hwnd: surface)
    ui.find = Mock(side_effect=lambda role, label: role == "ListItem" and label == "Camera")
    ui.launch("Camera")
    assert ui.click.call_args_list == [call("Button", "Start"), call("ListItem", "Camera")]
    assert "".join(c.args[0] for c in ui.mouse.write.call_args_list) == "Camera"


def test_start_focus_loss(monkeypatch):
    ui, _ = simulated_chrome(monkeypatch)
    monkeypatch.setattr(pointer, "_title", Mock(side_effect=["Search", "Other"]))
    ui.find = Mock(return_value=None)
    with pytest.raises(Clarify, match="lost focus"):
        ui.launch("Camera")
    ui.mouse.write.assert_not_called()


def test_edge_uses_verified_address_bar(monkeypatch):
    ui, value = simulated_chrome(monkeypatch)
    ui.user.GetForegroundWindow.return_value = 7
    ui.user.GetClassNameW.side_effect = lambda h, buf, n: setattr(buf, "value", "Chrome_WidgetWin_1")
    ui.find = Mock(return_value=True)
    def title(user, hwnd):
        if ui.mouse.press.called:
            return "iron man - Google Search - Personal - Microsoft Edge"
        return "New tab - Personal - Microsoft Edge"
    monkeypatch.setattr(pointer, "_title", title)
    ui.search_edge("iron man")
    ui.click.assert_called_once_with("Edit", "Address and search bar")
    value.SetValue.assert_called_once_with("https://www.google.com/search?q=iron+man")
    ui.mouse.press.assert_called_once_with("enter")


def test_new_photo_verified_once(monkeypatch, tmp_path):
    ui, _ = simulated_chrome(monkeypatch)
    monkeypatch.setattr(pointer, "_title", lambda user, hwnd: "Camera")
    monkeypatch.setattr("tools.camera.roll_folders", lambda: {tmp_path})
    (tmp_path / "old.jpg").write_bytes(b"old")
    new = tmp_path / "new.jpg"
    ui.find = Mock(return_value=True)
    ui.click.side_effect = lambda *args: new.write_bytes(b"test")
    assert ui.take_photo() == new
    ui.click.assert_called_once_with("Button", "Take photo")


def test_camera_wrong_window_never_clicks(monkeypatch):
    ui, _ = simulated_chrome(monkeypatch)
    monkeypatch.setattr(pointer, "_title", lambda user, hwnd: "Camera - Google Chrome")
    with pytest.raises(Clarify, match="No photo"):
        ui.take_photo()
    ui.click.assert_not_called()
