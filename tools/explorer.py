"""Visible Windows 11 Explorer creation. Keep all UIA objects on the COM worker."""
import ctypes
import re
import time
from pathlib import Path

from tools.targets import Clarify


class TargetChanged(Clarify):
    """Raised before input when hover changes the UI Automation target."""


def taskbar_matches(label, name, automation_id):
    app_id = automation_id.removeprefix("Appid: ").casefold()
    expected = {"file explorer": "microsoft.windows.explorer", "google chrome": "chrome",
                "microsoft edge": "msedge"}
    key = label.casefold()
    if key in expected and automation_id.startswith("Appid: "):
        return app_id == expected[key]
    title = name.split(",")[0].strip().casefold()
    return title == key or title.startswith(key + " - ") or title.endswith(" - " + key)


def create(target, location, folder, stopped, root=None, text=""):
    from tools.accessibility import _pool
    try:
        _pool.submit(_run, target, location, folder, stopped, root, text).result()
    except Clarify:
        raise
    except Exception as exc:
        raise Clarify(f"Explorer creation interrupted ({exc}). Check {location} before retrying.") from exc


def _run(target, location, folder, stopped, root, text):
    import comtypes
    comtypes.CoInitializeEx(0)
    try:
        _workflow(Explorer(stopped), target, location, folder, root, text)
    finally:
        comtypes.CoUninitialize()


def _workflow(ui, target, location, folder, root=None, text=""):
    if target.exists() or not target.parent.is_dir() or target.name.endswith("."):
        raise Clarify(f"Check the destination and name for {target}.")
    ui.open()
    ui.click("TreeItem", location)
    root = root or target.parent
    ui.wait(lambda: ui.at(root), f"verify {root}")
    if target.parent != root:
        ui.navigate(target.parent)
        ui.wait(lambda: ui.at(target.parent), f"verify {target.parent}")
    if not folder and (text or target.suffix.lower() != ".txt"):
        # Preserve exclusive creation for custom formats and contents.
        from tools.files import make_file
        ui.check()
        if not ui.at(target.parent) or not make_file(target, text):
            raise Clarify(f"Could not create {target} exclusively.")
        return
    ui.click("Button", "New", parent=target.parent)
    ui.click("MenuItem", "Folder" if folder else "Text Document", parent=target.parent,
             target=target)
    ui.rename(target, folder)
    ui.wait(target.is_dir if folder else target.is_file, f"verify creation of {target}")


class Explorer:
    def __init__(self, stopped):
        import pyautogui
        from comtypes.client import CreateObject, GetModule
        self.mouse = pyautogui
        self.stopped = stopped
        self.user = ctypes.windll.user32
        self.u = GetModule("UIAutomationCore.dll")
        self.api = CreateObject(self.u.CUIAutomation, interface=self.u.IUIAutomation)
        self.shell = CreateObject("Shell.Application", dynamic=True)
        self.hwnd = None

    def check(self):
        if self.stopped():
            raise Clarify("Stopped before desktop input.")

    def wait(self, probe, description, timeout=10):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.check()
            value = probe()
            if value:
                return value
            time.sleep(.12)
        raise Clarify(f"Could not {description}. Check the screen before retrying.")

    def open(self):
        def foreground():
            hwnd = self.user.GetForegroundWindow()
            name = ctypes.create_unicode_buffer(128)
            self.user.GetClassNameW(hwnd, name, len(name))
            return hwnd if name.value == "CabinetWClass" else None

        self.hwnd = foreground()
        if self.hwnd:
            return
        self.hwnd = self.user.FindWindowW("Shell_TrayWnd", None)
        if not self.hwnd:
            raise Clarify("The Windows taskbar is unavailable.")
        # Shift-click a grouped icon to avoid minimizing Explorer or opening thumbnails.
        existing = self.user.FindWindowW("CabinetWClass", None)
        self.click("Button", "File Explorer", shift=bool(existing))

        self.hwnd = self.wait(foreground, "open File Explorer from the taskbar")

    def at(self, parent):
        # Dynamic IDispatch exposes Windows even when no generated Shell typelib exists.
        windows = self.shell.Windows()
        for i in range(windows.Count):
            view = windows.Item(i)
            try:
                if view and int(view.HWND) == self.hwnd:
                    return Path(view.Document.Folder.Self.Path) == parent
            except (AttributeError, OSError, ctypes.COMError):
                # A closing window or Explorer Home may lack a filesystem path.
                continue
        return False

    def find(self, role, label):
        u = self.u
        def by_role(kind):
            return self.api.CreatePropertyCondition(
                u.UIA_ControlTypePropertyId, getattr(u, f"UIA_{kind}ControlTypeId"))
        condition = by_role(role)
        if role == "MenuItem":
            condition = self.api.CreateOrCondition(condition, by_role("ListItem"))
        if role == "Button" and label in ("Open", "New", "Select Folder"):
            condition = self.api.CreateOrCondition(condition, by_role("SplitButton"))
        handles = [self.hwnd]
        if role == "MenuItem":
            # WinUI flyouts can live in an owned popup outside the main UIA tree.
            popup = self.user.GetWindow(self.hwnd, 0)  # GW_HWNDFIRST
            while popup:
                if (popup != self.hwnd and self.user.IsWindowVisible(popup)
                        and self.user.GetAncestor(popup, 3) == self.hwnd):
                    handles.insert(0, popup)
                popup = self.user.GetWindow(popup, 2)  # GW_HWNDNEXT
        taskbar = self.hwnd == self.user.FindWindowW("Shell_TrayWnd", None)
        for hwnd in handles:
            root = self.api.ElementFromHandle(hwnd)
            controls = root.FindAll(u.TreeScope_Descendants, condition)
            for i in range(controls.Length):
                item = controls.GetElement(i)
                name = (item.CurrentName or "").strip()
                if taskbar:
                    if not taskbar_matches(label, name, item.CurrentAutomationId or ""):
                        continue
                    name = label
                if getattr(self, "search_app", None) == label:
                    # Windows Search appends the result category and keyboard hint.
                    name = re.sub(r"(?i)(?:, *| +)app(?:,.*)?$", "", name)
                if label.startswith("Open ") and label.endswith(" profile"):
                    if item.CurrentAutomationId != "profileCardButton":
                        continue
                if label == "New tab":
                    name = name.removesuffix(" (Ctrl+T)")
                if name.removesuffix(" (pinned)").casefold() != label.casefold():
                    continue
                if label in ("New tab", "Address and search bar", "Close"):
                    # Exclude lookalike controls in browser content.
                    ancestor = self.api.ControlViewWalker.GetParentElement(item)
                    while ancestor and ancestor.CurrentControlType not in (
                            u.UIA_DocumentControlTypeId, u.UIA_WindowControlTypeId):
                        ancestor = self.api.ControlViewWalker.GetParentElement(ancestor)
                    if not ancestor or ancestor.CurrentControlType == u.UIA_DocumentControlTypeId:
                        continue
                if role == "Button" and label == "Close":
                    bounds = root.CurrentBoundingRectangle
                    rect = item.CurrentBoundingRectangle
                    if bounds.right - rect.right > 24 or rect.top - bounds.top > 24:
                        continue
                if item.CurrentIsOffscreen or not item.CurrentIsEnabled:
                    continue
                r = item.CurrentBoundingRectangle
                if r.right > r.left and r.bottom > r.top:
                    return ((r.left + r.right)//2, (r.top + r.bottom)//2), tuple(item.GetRuntimeId())

    def click(self, role, label, parent=None, target=None, shift=False):
        from tools.accessibility import _hit
        point, identity = self.wait(lambda: self.find(role, label), f"find {label}")
        self.mouse.moveTo(*point, duration=.55)
        info, _ = _hit(self.api, self.u, point)
        if not info or info.identity[1] != identity or not info.enabled:
            raise TargetChanged(f"{label} moved or is covered.")
        if parent and not self.at(parent):
            raise Clarify("The Explorer destination changed.")
        if target and target.exists():
            raise Clarify(f"{target} already exists.")
        self.check()
        if tuple(self.mouse.position()) != point:
            raise Clarify("Mouse moved before the click.")
        if shift:
            with self.mouse.hold("shift"):
                self.mouse.click()
        else:
            self.mouse.click()
        return identity

    def navigate(self, parent):
        self.check()
        if self.user.GetForegroundWindow() != self.hwnd or not parent.is_dir():
            raise Clarify("Check the Explorer window and folder.")
        self.mouse.hotkey("ctrl", "l")
        u = self.u

        def address():
            field = self.api.GetFocusedElement()
            if (self.user.GetForegroundWindow() == self.hwnd and field
                    and field.CurrentControlType == u.UIA_EditControlTypeId
                    and "address" in field.CurrentName.lower()):
                return field

        field = self.wait(address, "focus Explorer's address field")
        raw = field.GetCurrentPattern(u.UIA_ValuePatternId)
        value = raw.QueryInterface(u.IUIAutomationValuePattern)
        self.check()
        value.SetValue(str(parent))
        self.check()
        current = address()
        if not current or not self.api.CompareElements(current, field) or value.CurrentValue != str(parent):
            raise Clarify("Explorer address changed.")
        self.mouse.press("enter")

    def rename(self, target, folder):
        u = self.u

        def editor():
            el = self.api.GetFocusedElement()
            if (self.user.GetForegroundWindow() == self.hwnd and el
                    and el.CurrentControlType == u.UIA_EditControlTypeId
                    and el.CurrentHasKeyboardFocus):
                raw = el.GetCurrentPattern(u.UIA_ValuePatternId)
                if raw:
                    value = raw.QueryInterface(u.IUIAutomationValuePattern).CurrentValue
                    return tuple(el.GetRuntimeId()), value

        identity, initial = self.wait(editor, "locate the new item's name field")
        pattern = r"New folder" if folder else r"New Text Document"
        if not re.fullmatch(pattern + r"(?: \(\d+\))?" + ("" if folder else r"(?:\.txt)?"), initial, re.I):
            raise Clarify("Unexpected rename field. Check Explorer.")
        name = target.name if folder or initial.lower().endswith(".txt") else target.stem
        if not self.at(target.parent) or editor() != (identity, initial):
            raise Clarify("Explorer focus changed before naming.")
        self.check()
        if name != initial:
            # Address the verified edit control directly, preserving clipboard contents.
            field = self.api.GetFocusedElement()
            pattern = field.GetCurrentPattern(u.UIA_ValuePatternId)
            value = pattern.QueryInterface(u.IUIAutomationValuePattern)
            self.check()
            if tuple(field.GetRuntimeId()) != identity or editor() != (identity, initial):
                raise Clarify("Explorer focus changed before naming.")
            value.SetValue(name)
            self.wait(lambda: editor() == (identity, name), "verify the new name")
        if not self.at(target.parent) or editor() != (identity, name):
            raise Clarify("Explorer focus changed before confirming.")
        self.check()
        self.mouse.press("enter")
