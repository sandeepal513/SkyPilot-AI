"""Mouse-driven desktop commands, using the same UIA worker as file creation."""
import ctypes
from urllib.parse import urlencode
from pathlib import Path
import re

from tools.explorer import Explorer, TargetChanged
from tools.targets import Clarify
from tools.windows import _title, visible_windows, focus_window


def choose_profile(names, account):
    """Only use a unique local account match or the only offered profile."""
    if not names:
        return None
    if len(names) == 1:
        return names[0]
    for candidate in (account, account.split()[0] if account.split() else ""):
        matches = [name for name in names if name.casefold() == candidate.casefold()]
        if len(matches) == 1:
            return matches[0]
        if matches:
            break
    raise Clarify("Which Chrome profile should I use? " + ", ".join(names))


def matches_document(title, path):
    return title.lstrip("*\u25cf ").casefold() in {
        f"{name} - Notepad".casefold() for name in (path.name, path.stem)
    }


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

        def surface():
            hwnd = self.user.GetForegroundWindow()
            return hwnd if _title(self.user, hwnd) in ("Start", "Search") else None

        self.hwnd = self.wait(surface, "open Start or Search")
        self.check()
        for char in name:
            self.check()
            if not surface():
                raise Clarify("Windows Search lost focus. Stopped typing.")
            self.mouse.write(char, interval=.06, _pause=False)

        def result():
            hwnd = surface()
            if not hwnd:
                return None
            self.hwnd = hwnd
            return next((role for role in ("ListItem", "Button", "Hyperlink")
                         if self.find(role, name)), None)

        self.search_app = name
        try:
            role = self.wait(result, f"find {name} in Search")
            try:
                self.click(role, name)
            except TargetChanged:
                # Windows may rebuild the result on hover. No click has been sent.
                self.click_best_app(name)
        finally:
            self.search_app = None

    def click_best_app(self, name):
        from ctypes import wintypes
        from safety.emergency_stop import read_interruptibly
        from tools.screen import ocr_lock, recognize
        from tools.search_result import best_app
        from tools.windows import window_rect

        def scan(bounds):
            import mss
            import numpy as np
            with ocr_lock, mss.mss() as capture:
                shot = capture.grab(bounds)
                return list(recognize(np.array(shot)[:, :, :3], bounds[0], bounds[1]))

        def locate():
            self.check()
            if (self.user.GetForegroundWindow() != self.hwnd
                    or _title(self.user, self.hwnd) != "Search"):
                raise Clarify("Windows Search lost focus.")
            bounds = window_rect(self.hwnd)
            if not bounds:
                return None
            lines = read_interruptibly(lambda: scan(bounds), self.stopped)
            return best_app(lines, name)

        point = self.wait(locate, f"verify the Best match app for {name}")
        self.check()
        self.mouse.moveTo(*point, duration=.4)
        again = locate()
        hit = self.user.WindowFromPoint(wintypes.POINT(*point))
        if (not again or max(abs(a-b) for a, b in zip(point, again)) > 4
                or self.user.GetForegroundWindow() != self.hwnd
                or self.user.GetAncestor(hit, 2) != self.hwnd
                or tuple(self.mouse.position()) != point):
            raise Clarify("Windows Search changed before the app click.")
        self.check()
        self.mouse.click()

    def focus(self, hwnd, name):
        if self.user.GetForegroundWindow() != hwnd:
            self.taskbar()
            self.click("Button", name)
            self.wait(lambda: self.user.GetForegroundWindow() == hwnd, f"focus {name}")
        self.hwnd = hwnd

    def close(self, hwnd, name):
        self.focus(hwnd, name)
        self.click("Button", "Close")

    def open_project(self, path):
        from core.verifier import window_matches

        owner = self.user.GetForegroundWindow()
        if not window_matches("Antigravity IDE", _title(self.user, owner)):
            raise Clarify("Antigravity IDE is not focused.")
        self.hwnd = owner
        self.check()
        if self.find("Button", "Open Folder"):
            self.click("Button", "Open Folder")
        else:
            self.mouse.hotkey("ctrl", "k")
            self.check()
            if self.user.GetForegroundWindow() != owner:
                raise Clarify("IDE focus changed.")
            self.mouse.hotkey("ctrl", "o")

        def folder_field():
            hwnd = self.user.GetForegroundWindow()
            if (hwnd == owner or self.user.GetAncestor(hwnd, 3) != owner
                    or _title(self.user, hwnd).casefold() not in ("open folder", "select folder")):
                return None
            field = self.api.GetFocusedElement()
            if (field and field.CurrentControlType == self.u.UIA_EditControlTypeId
                    and field.CurrentName.casefold().rstrip(": ") in ("folder", "folder name", "file name")):
                self.hwnd = hwnd
                return field

        field = self.wait(folder_field, "locate the project folder field")
        raw = field.GetCurrentPattern(self.u.UIA_ValuePatternId)
        value = raw.QueryInterface(self.u.IUIAutomationValuePattern)
        self.check()
        value.SetValue(str(path))
        current = folder_field()
        if (not current or not self.api.CompareElements(current, field) or value.CurrentValue != str(path)
                or not path.is_dir() or any(path.iterdir())):
            raise Clarify("Project selection changed.")
        self.click("Button", "Select Folder")

        def loaded():
            title = _title(self.user, self.user.GetForegroundWindow())
            return window_matches("Antigravity IDE", title) and path.name.casefold() in title.casefold().split(" - ")

        self.wait(loaded, "verify the project in Antigravity IDE", timeout=15)

    def open_text(self, path):
        owner = self.user.GetForegroundWindow()
        if not _title(self.user, owner).endswith(" - Notepad"):
            raise Clarify("Notepad must be in focus to open the file.")
        self.check()
        self.mouse.hotkey("ctrl", "o")

        def filename():
            hwnd = self.user.GetForegroundWindow()
            if (hwnd == owner or self.user.GetAncestor(hwnd, 3) != owner
                    or _title(self.user, hwnd) != "Open"):
                return None
            field = self.api.GetFocusedElement()
            if (field and field.CurrentControlType == self.u.UIA_EditControlTypeId
                    and field.CurrentName.lower().rstrip(": ") == "file name"):
                self.hwnd = hwnd
                return field

        field = self.wait(filename, "focus Notepad's file name field")
        raw = field.GetCurrentPattern(self.u.UIA_ValuePatternId)
        value = raw.QueryInterface(self.u.IUIAutomationValuePattern)
        self.check()
        value.SetValue(str(path))
        current = filename()
        if not current or not self.api.CompareElements(current, field) or value.CurrentValue != str(path):
            raise Clarify("Notepad's file selection changed.")
        if self.user.GetForegroundWindow() != self.hwnd:
            raise Clarify("Notepad's file dialog lost focus.")
        self.click("Button", "Open")
        self.wait(lambda: matches_document(_title(self.user, self.user.GetForegroundWindow()), path),
                  "verify the open document in Notepad")

    def chrome_window(self):
        hwnd = self.user.GetForegroundWindow()
        cls = ctypes.create_unicode_buffer(128)
        self.user.GetClassNameW(hwnd, cls, len(cls))
        if cls.value == "Chrome_WidgetWin_1" and _title(self.user, hwnd).endswith("Google Chrome"):
            return hwnd

    def profile_cards(self):
        # Only trust cards on Chrome's internal profile-picker document.
        u = self.u
        root = self.api.ElementFromHandle(self.hwnd)
        doc = root.FindFirst(u.TreeScope_Descendants, self.api.CreatePropertyCondition(
            u.UIA_ControlTypePropertyId, u.UIA_DocumentControlTypeId))
        if not doc:
            return []
        raw = doc.GetCurrentPattern(u.UIA_ValuePatternId)
        if not raw:
            return []
        url = raw.QueryInterface(u.IUIAutomationValuePattern).CurrentValue
        if url.split("?")[0].rstrip("/") != "chrome://profile-picker":
            return []
        cards = doc.FindAll(u.TreeScope_Descendants, self.api.CreatePropertyCondition(
            u.UIA_AutomationIdPropertyId, "profileCardButton"))
        names = []
        for i in range(cards.Length):
            card = cards.GetElement(i)
            match = re.fullmatch("Open (.+) profile", card.CurrentName or "")
            if match and card.CurrentIsEnabled and not card.CurrentIsOffscreen:
                names.append(match[1])
        return names

    def chrome_screen(self):
        hwnd = self.chrome_window()
        if not hwnd:
            return None
        self.hwnd = hwnd
        try:
            if _title(self.user, hwnd) == "Google Chrome":
                cards = self.profile_cards()
                if cards:
                    return ("picker", cards)
            if self.find("Edit", "Address and search bar"):
                return ("browser", _title(self.user, hwnd))
        except (ctypes.COMError, OSError):
            # Old UIA elements disappear as the profile window closes.
            return None

    def open_chrome(self):
        if not self.chrome_window():
            picker = next((h for h, t in visible_windows() if t == "Google Chrome"), None)
            if picker:
                self.check()
                focus_window(picker)
            if not self.chrome_window():
                self.launch("Google Chrome")
        screen, data = self.wait(self.chrome_screen, "recognize the Chrome window")
        if screen == "picker":
            name = choose_profile(data, Path.home().name)
            self.click("Button", f"Open {name} profile")

            def ready():
                screen = self.chrome_screen()
                if screen and screen[0] == "browser":
                    return screen[1]

            return self.wait(ready, "wait for the selected Chrome profile to open", timeout=20)
        return data

    def take_photo(self):
        from tools.camera import camera_files
        self.hwnd = self.user.GetForegroundWindow()

        def shutter():
            if (self.user.GetForegroundWindow() != self.hwnd
                    or _title(self.user, self.hwnd).casefold() not in ("camera", "windows camera")):
                raise Clarify("Camera is not the focused window. No photo taken.")
            return next((label for label in ("Take photo", "Take a photo", "Take picture",
                                              "Take a picture", "Capture photo")
                         if self.find("Button", label)), None)

        label = self.wait(shutter, "find the photo shutter in Camera")
        before = camera_files()
        self.check()
        self.click("Button", label)

        def saved():
            added = camera_files() - before
            if len(added) == 1:
                return next(iter(added))

        return self.wait(saved, "verify a new photo in Camera Roll. The shutter was clicked once",
                         timeout=15)

    def search_edge(self, query):
        def edge():
            hwnd = self.user.GetForegroundWindow()
            cls = ctypes.create_unicode_buffer(128)
            self.user.GetClassNameW(hwnd, cls, len(cls))
            title = _title(self.user, hwnd).replace("\u200b", "").casefold()
            if cls.value == "Chrome_WidgetWin_1" and title.endswith("microsoft edge"):
                return hwnd

        if not edge():
            self.launch("Microsoft Edge")
        self.hwnd = self.wait(edge, "focus Microsoft Edge", timeout=15)
        self.wait(lambda: self.find("Edit", "Address and search bar"), "find Edge's address bar")
        self._address(query, True, _title(self.user, self.hwnd), edge)
        from tools.targets import normalize
        prefix = normalize(query) + " - google"
        self.wait(lambda: edge() == self.hwnd and normalize(_title(self.user, self.hwnd)).startswith(prefix),
                  "confirm the Edge search results", timeout=15)

    def search(self, query, submit=True):
        title = self.open_chrome()
        return self._address(query, submit, title, self.chrome_window)

    def _address(self, query, submit, title, browser_window):
        if not title.casefold().startswith(("new tab - ", "new tab \u2014 ")):
            self.click("Button", "New tab")
            self.wait(lambda: browser_window() == self.hwnd and
                      _title(self.user, self.hwnd).casefold().startswith(("new tab - ", "new tab \u2014 ")),
                      "confirm a new browser tab")
        identity = self.click("Edit", "Address and search bar")

        def focused():
            field = self.api.GetFocusedElement()
            return (browser_window() == self.hwnd and field and field.CurrentHasKeyboardFocus
                    and tuple(field.GetRuntimeId()) == identity)

        self.wait(focused, "focus the browser address bar")
        url = ("https://www.google.com/search?" + urlencode({"q": query})) if submit else query
        self.mouse.hotkey("ctrl", "a")
        self.check()
        if not focused():
            raise Clarify("Address bar focus changed.")
        field = self.api.GetFocusedElement()
        raw = field.GetCurrentPattern(self.u.UIA_ValuePatternId)
        value = raw.QueryInterface(self.u.IUIAutomationValuePattern)
        self.check()
        value.SetValue(url)
        self.check()
        if not focused() or value.CurrentValue != url:
            raise Clarify("Could not verify the search address.")
        if submit:
            self.mouse.press("enter")
        return self.hwnd
