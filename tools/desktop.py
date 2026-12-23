"""Windows desktop backend. Physical pointer movement is an explicit opt-in."""
import os
import subprocess
from safety.emergency_stop import read_interruptibly
import sys
import time

if sys.platform == "win32":
    import ctypes
    # CLI startup, before PyAutoGUI requests system-only DPI awareness.
    # Qt already chose the process mode in the desktop application.
    if hasattr(ctypes.windll.user32, "SetProcessDpiAwarenessContext"):
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

import pyautogui

from tools import accessibility
from tools.browser import submit_search
from tools.keyboard import press_key, type_text
from tools.screen import read_screen_text, scan_screen, ocr_lock
from tools.targets import Clarify, choose, normalize
from tools.windows import foreground_title, request_close, visible_windows, focus_window

pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.05


class DesktopBackend:
    def __init__(self, start_button="left", start_x=None, physical_fallback=False):
        self.mouse_commands = False
        self.stopped = lambda: False
        self.physical_fallback = physical_fallback
        self.preview = lambda point: None
        self.goal = ""
        self.lines = None

    @staticmethod
    def _external_lines(lines):
        # Exclude SkyPilot's command and status text from the executor's OCR.
        if sys.platform != "win32":
            return lines
        from ctypes import wintypes
        user = ctypes.windll.user32
        pid = wintypes.DWORD()
        result = []
        for line in lines:
            hwnd = user.WindowFromPoint(wintypes.POINT(*line.point))
            user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value != os.getpid():
                result.append(line)
        return result

    def _screen_lines(self):
        # RapidOCR has a shared engine. Don't start a second scan over one
        # still finishing after cancellation.
        def scan():
            with ocr_lock:
                if self.stopped():
                    raise Clarify("Stopped during screen scan.")
                return scan_screen()

        return self._external_lines(read_interruptibly(scan, self.stopped))

    def wait_for_screen(self):
        from tools.screen import wait_for_screen
        try:
            wait_for_screen(self.stopped)
        except (ImportError, OSError, RuntimeError):
            # OCR and accessibility probes can still observe the next step.
            pass

    def observe(self) -> dict:
        try:
            self.lines = self._screen_lines()
            visible = read_screen_text(60, self.goal, self.lines)
        except Exception:
            self.lines = None
            visible = []
        try:
            cursor = self.cursor()
        except Exception:
            cursor = None
        return {
            "active_window": foreground_title(),
            "open_windows": [t for _, t in visible_windows()][:15],
            "visible_text": visible,
            "cursor": cursor,
        }

    def search_and_launch(self, name: str, settle: float = 1.2) -> None:
        if self.mouse_commands:
            return self.pointer("launch", name)
        # Let Windows launch its selected result. Never guess an OCR result by index.
        pyautogui.press("win")
        time.sleep(0.8)
        type_text(name, self.stopped)
        time.sleep(settle)
        if self.stopped():
            raise Clarify('Stopped before launch.')
        pyautogui.press("enter")

    def launch_entry(self, entry: dict) -> None:
        if entry["launch"] == "lnk":
            os.startfile(entry["target"])
        elif entry["launch"] == "uwp":
            subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{entry['target']}"])
        else:
            raise ValueError(f"no direct launch for {entry['name']}")

    def find_windows(self, name: str) -> list:
        if name.casefold() == "camera":
            return [(h, t) for h, t in visible_windows() if t.casefold() in ("camera", "windows camera")]
        return [(h, t) for h, t in visible_windows() if name.lower() in t.lower()]

    def search_chrome(self, query, stopped):
        """Open a new search tab, even if Chrome is already showing another site."""
        if stopped():
            return False
        search_window = None
        if self.mouse_commands:
            search_window = self.pointer("search", query)
        else:
            submit_search(query)
        deadline = time.monotonic() + 10
        prefix = normalize(query) + " - google"
        while not stopped() and time.monotonic() < deadline:
            if any((search_window is None or hwnd == search_window) and normalize(title).startswith(prefix)
                   for hwnd, title in self.find_windows("Google Chrome")):
                return True
            time.sleep(.25)
        return False

    def cursor(self) -> tuple:
        p = pyautogui.position()
        return int(p.x), int(p.y)

    def show_desktop(self) -> None:
        if self.mouse_commands:
            return self.pointer("desktop")
        pyautogui.hotkey("win", "d")
        time.sleep(0.8)

    def _resolve(self, label, lines):
        if lines is None:
            raise Clarify("Screen text is unavailable. Check the OCR installation.")
        points = [line.point for line in lines if normalize(line.text) == normalize(label)]
        return choose(label, self.goal, lines, accessibility.inspect_points(points))

    def click_label(self, label, double, stopped):
        # A control can finish loading while the model is responding.
        for attempt in range(3):
            if stopped():
                raise Clarify("Stopped before looking for the label.")
            if self.lines is not None and any(normalize(r.text) == normalize(label) for r in self.lines):
                break
            if attempt < 2:
                time.sleep(.25)
                self.lines = self._screen_lines()
        target = self._resolve(label, self.lines)
        if stopped():
            raise Clarify("Stopped before preview.")
        self.preview(target.region.point)
        if stopped():
            raise Clarify("Stopped during preview.")
        try:
            # The overlay has been hidden before capturing again.
            current = self._resolve(label, self._screen_lines())
        except Clarify:
            raise
        except Exception as exc:
            raise Clarify("Unable to recheck the screen. Please retry.") from exc
        if not target.stable(current):
            raise Clarify("The target changed or moved. Please repeat the command.")
        if stopped():
            raise Clarify("Stopped before activation.")
        pyautogui.failSafeCheck()
        if self.mouse_commands:
            point = current.region.point
            pyautogui.moveTo(*point, duration=.55)
            if (tuple(pyautogui.position()) != point or
                    accessibility.inspect_points([point]).get(point) != current.control or stopped()):
                raise Clarify("Stopped or the click target changed.")
            pyautogui.click(clicks=2 if double else 1, interval=.08)
            return f"Clicked '{label}' at {point}"
        if accessibility.activate(current, double, stopped):
            return f"Activated '{label}' via Windows UI Automation at {current.region.point}"
        if not self.physical_fallback:
            raise Clarify(f"Found '{label}' at {current.region.point}, but this control does "
                          "not support independent activation. Please click it manually.")
        if stopped():
            raise Clarify("Stopped before click.")
        pyautogui.click(*current.region.point, clicks=2 if double else 1, interval=0.08)
        return f"Used the system mouse on '{label}' at {current.region.point}"

    def pointer(self, command, *args):
        from tools.pointer import perform
        return perform(self.stopped, command, *args)

    def focus_window(self, hwnd) -> None:
        focus_window(hwnd)

    def request_close(self, hwnd) -> None:
        request_close(hwnd)

    def type_text(self, text: str) -> None:
        type_text(text, self.stopped)

    def press_key(self, key: str) -> None:
        press_key(key)

    def foreground_title(self) -> str:
        return foreground_title()
