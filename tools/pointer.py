"""Mouse-driven desktop commands, using the same UIA worker as file creation."""
import ctypes
from urllib.parse import urlencode

from tools.explorer import Explorer
from tools.targets import Clarify
from tools.windows import _title, visible_windows


def perform(stopped, command, *args):
    from tools.accessibility import _pool
    try:
        return _pool.submit(_run, stopped, command, args).result()
    except Clarify:
        raise
    except Exception as exc:
        raise Clarify(f"Mouse command interrupted ({exc}). Check the active window.") from exc


def _run(stopped, command, args):
    import comtypes
    comtypes.CoInitializeEx(0)
    try:
        pointer = Pointer(stopped)
        return getattr(pointer, command)(*args)
    finally:
        comtypes.CoUninitialize()


class Pointer(Explorer):
    def taskbar(self):
        self.hwnd = self.user.FindWindowW("Shell_TrayWnd", None)
        if not self.hwnd:
            raise Clarify("Windows taskbar unavailable.")

    def desktop(self):
        self.taskbar()
        self.click("Button", "Show desktop")

    def launch(self, name):
        self.taskbar()
        if self.find("Button", name):
            self.click("Button", name)
            return
        self.click("Button", "Start")

        def surface(title):
            hwnd = self.user.GetForegroundWindow()
            return hwnd if _title(self.user, hwnd) == title else None

        self.wait(lambda: surface("Start"), "open Start")
        self.check()
        self.mouse.write(name, interval=.06)
        self.hwnd = self.wait(lambda: surface("Search"), "open Windows Search")
        role = self.wait(lambda: next((r for r in ("ListItem", "Button", "Hyperlink")
                                      if self.find(r, name)), None), f"find {name} in Search")
        self.click(role, name)

    def focus(self, hwnd, name):
        if self.user.GetForegroundWindow() != hwnd:
            self.taskbar()
            self.click("Button", name)
            self.wait(lambda: self.user.GetForegroundWindow() == hwnd, f"focus {name}")
        self.hwnd = hwnd

    def close(self, hwnd, name):
        self.focus(hwnd, name)
        self.click("Button", "Close")

    def search(self, query):
        def chrome():
            hwnd = self.user.GetForegroundWindow()
            cls = ctypes.create_unicode_buffer(128)
            self.user.GetClassNameW(hwnd, cls, len(cls))
            if cls.value == "Chrome_WidgetWin_1" and _title(self.user, hwnd).endswith("Google Chrome"):
                return hwnd

        if not chrome():
            if any(t.endswith("Google Chrome") for _, t in visible_windows()):
                self.taskbar()
                self.click("Button", "Google Chrome")
            else:
                self.launch("Google Chrome")
        self.hwnd = self.wait(chrome, "focus Google Chrome")
        self.click("Button", "New tab")
        identity = self.click("Edit", "Address and search bar")

        def focused():
            field = self.api.GetFocusedElement()
            return (chrome() == self.hwnd and field and field.CurrentHasKeyboardFocus
                    and tuple(field.GetRuntimeId()) == identity)

        self.wait(focused, "focus Chrome's address bar")
        url = "https://www.google.com/search?" + urlencode({"q": query})
        self.mouse.hotkey("ctrl", "a")
        self.check()
        if not focused():
            raise Clarify("Address bar focus changed.")
        field = self.api.GetFocusedElement()
        raw = field.GetCurrentPattern(self.u.UIA_ValuePatternId)
        value = raw.QueryInterface(self.u.IUIAutomationValuePattern)
        value.SetValue(url)
        self.check()
        if not focused() or value.CurrentValue != url:
            raise Clarify("Could not verify the search address.")
        self.mouse.press("enter")
